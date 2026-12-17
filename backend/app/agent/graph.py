"""LangGraph Adaptive Research Engine (specs/12-agentic-research.md §1–§6).

All `langgraph` imports are strictly isolated inside `app/agent/`.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.adapters.llm.client import LLMClient
from app.agent.tools import AcademicToolKit
from app.config import Settings
from app.domain.agent import AgentBudgetSnapshot, AgentPlan, AgentRunResult, AgentStep
from app.domain.chunk import RerankSource, RetrievedChunk
from app.retrieval.pipeline import RetrievalPipeline

_AGENTIC_TRIGGER_RE = re.compile(
    r"(对比|比较|差异|不同|差值|提升|百分比|最高|最低|计算|平均|总计|详细|结合|综合|参考文献|消融|分别|compare|versus|vs\.?|difference|improve|percentage|calculate|table|multi-hop|ablation|reference)",
    re.IGNORECASE,
)
_CALC_EXPR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:和|与|vs\.?|比|减|-)\s*(\d+(?:\.\d+)?)")


class _GraphState(TypedDict):
    question: str
    mode: Literal["fast_rag", "agentic"]
    sub_questions: list[str]
    steps: list[AgentStep]
    evidences: list[RetrievedChunk]
    seen_chunk_ids: set[str]
    extra_observations: list[str]
    step_count: int
    consecutive_empty: int
    max_steps: int
    token_budget_remaining: int
    start_ts: float
    timeout_s: int
    termination_reason: Literal["sufficient", "max_steps", "token_budget", "timeout", "error"]
    max_score: float
    rerank_source: RerankSource


def decide_research_mode(
    question: str,
    paper_count: int,
    requested_mode: Literal["auto", "fast", "agentic"] = "auto",
) -> AgentPlan:
    if requested_mode == "fast":
        return AgentPlan(mode="fast_rag", sub_questions=[question], reason="用户指定快速模式")
    if requested_mode == "agentic":
        sub_qs = _decompose_sub_questions(question)
        return AgentPlan(mode="agentic", sub_questions=sub_qs, reason="用户指定深度研究模式")
    if paper_count >= 2 or _AGENTIC_TRIGGER_RE.search(question):
        sub_qs = _decompose_sub_questions(question)
        return AgentPlan(
            mode="agentic",
            sub_questions=sub_qs,
            reason="检测到多篇对比、表格数值或多片段综合推理意图",
        )
    return AgentPlan(mode="fast_rag", sub_questions=[question], reason="单篇常规事实问答")


def _decompose_sub_questions(question: str) -> list[str]:
    # Split multi-clause synthesis questions into focused sub-queries while keeping original intent
    raw_parts = [
        p.strip()
        for p in re.split(r"[；;？?，,]\s*|以及|并且|并在|且| and ", question)
        if len(p.strip()) >= 5
    ]
    sub_qs: list[str] = []
    # Always keep the full question first for global context, then add focused facet queries
    if len(raw_parts) <= 1:
        return [question]
    sub_qs.append(question)
    for part in raw_parts:
        # Skip pure framing prefixes like "结合论文的架构设计" unless informative
        if part not in sub_qs and len(part) >= 6:
            sub_qs.append(part)
        if len(sub_qs) >= 4:
            break
    if re.search(r"(参考文献|reference|cited)", question, re.I) and len(sub_qs) < 4:
        # Add a reference-targeted sub-query retaining Latin technical tokens
        latin_terms = " ".join(re.findall(r"[A-Za-z][A-Za-z0-9\-_]{1,}", question)[:6])
        ref_q = f"References {latin_terms}".strip()
        if ref_q not in sub_qs:
            sub_qs.append(ref_q)
    return sub_qs[:4]


class AgentRunner:
    """Executes the LangGraph state machine and emits pure-Pydantic events to services."""

    def __init__(
        self,
        *,
        db: Session,
        settings: Settings,
        retrieval: RetrievalPipeline,
    ) -> None:
        self.db = db
        self.settings = settings
        self.retrieval = retrieval

    def run(
        self,
        *,
        user_id: str,
        question: str,
        paper_ids: list[str],
        requested_mode: Literal["auto", "fast", "agentic"] = "auto",
        on_step: Callable[[AgentStep], None] | None = None,
        llm_client: LLMClient | None = None,
    ) -> AgentRunResult:
        plan = decide_research_mode(question, len(paper_ids), requested_mode)
        if plan.mode == "fast_rag":
            return AgentRunResult(mode="fast_rag", sub_questions=[question])

        toolkit = AcademicToolKit(
            db=self.db,
            settings=self.settings,
            user_id=user_id,
            allowed_paper_ids=paper_ids,
            retrieval=self.retrieval,
            llm_client=llm_client,
        )

        def act_node(state: _GraphState) -> dict[str, Any]:
            step_no = state["step_count"] + 1
            t0 = time.perf_counter()
            new_evidences = list(state["evidences"])
            seen = set(state["seen_chunk_ids"])
            obs_list = list(state["extra_observations"])
            max_score = state["max_score"]
            rerank_source: RerankSource = state["rerank_source"]

            new_ids: list[str] = []
            status: Literal["ok", "empty", "error"] = "ok"

            try:
                if step_no <= len(state["sub_questions"]):
                    sub_q = state["sub_questions"][step_no - 1]
                    thought = f"针对子问题进行混合检索：{sub_q[:50]}"
                    tool_name = "search_papers"
                    tool_args: dict[str, Any] = {"query": sub_q}
                    evs, obs_summary = toolkit.search_papers(sub_q)
                    if toolkit.last_rerank_source == "api" or (
                        rerank_source == "none" and toolkit.last_rerank_source != "none"
                    ):
                        rerank_source = toolkit.last_rerank_source
                    for e in evs:
                        max_score = max(max_score, e.rerank_score)
                        if e.chunk.id not in seen:
                            seen.add(e.chunk.id)
                            new_ids.append(e.chunk.id)
                            new_evidences.append(e)
                    if not new_ids:
                        status = "empty"
                elif step_no == len(state["sub_questions"]) + 1 and re.search(
                    r"(表|数值|最高|F1|Recall|MRR|对比|table|metric)", state["question"], re.I
                ):
                    thought = "查询论文中的结构化实验数据表以核实精确数值"
                    tool_name = "table_query"
                    tool_args = {"action": "list"}
                    tbl_res = toolkit.table_query("list")
                    tbl_list = tbl_res.get("tables") or []
                    if tbl_list:
                        first_tid = tbl_list[0]["table_id"]
                        full_tbl = toolkit.table_query("get", table_block_id=first_tid)
                        obs_summary = f"读取到 {len(tbl_list)} 张表格，已获取 {first_tid} 完整网格"
                        obs_list.append(
                            f"辅助表格核对数据（table_id={first_tid}，仅用于核对精确数值，引用时请标对应论文证据数字编号 [n]，禁止输出非数字方括号标签）：{full_tbl}"
                        )
                        # Also run python_calc if explicit numbers exist
                        m_calc = _CALC_EXPR_RE.search(state["question"])
                        if m_calc:
                            a, b = m_calc.group(1), m_calc.group(2)
                            c_res = toolkit.python_calc(f"round({a} - {b}, 4)")
                            obs_list.append(
                                f"辅助算术计算结果（仅作数值校验，不可作为引用编号）：{c_res}"
                            )
                    else:
                        obs_summary = "未检测到结构化表格"
                        status = "empty"
                else:
                    # Try python_calc if question asks for arithmetic comparison
                    m_calc = _CALC_EXPR_RE.search(state["question"])
                    if m_calc:
                        a, b = m_calc.group(1), m_calc.group(2)
                        thought = f"使用受限数学计算器精确计算 {a} 与 {b} 的差值"
                        tool_name = "python_calc"
                        tool_args = {"expression": f"abs({a} - {b})"}
                        c_res = toolkit.python_calc(tool_args["expression"])
                        obs_summary = f"计算结果：{c_res['result']}"
                        obs_list.append(
                            f"辅助算术计算结果（仅作数值校验，不可作为引用编号）：{c_res}"
                        )
                    else:
                        thought = "无更多补充工具需要调用"
                        tool_name = "search_papers"
                        tool_args = {"query": state["question"]}
                        obs_summary = "已有证据已覆盖核心子问题"
                        status = "empty"
            except Exception as exc:
                thought = "工具执行异常，记录并继续"
                tool_name = "error"
                tool_args = {}
                obs_summary = str(exc)[:180]
                status = "error"

            latency_ms = int((time.perf_counter() - t0) * 1000)
            step = AgentStep(
                step_no=step_no,
                thought=thought,
                tool_name=tool_name,
                tool_args=tool_args,
                observation_summary=obs_summary[:200],
                new_chunk_ids=new_ids,
                latency_ms=latency_ms,
                status=status,
            )
            if on_step:
                on_step(step)

            consec_empty = (
                state["consecutive_empty"] + 1
                if (not new_ids and tool_name == "search_papers")
                else 0
            )
            return {
                "steps": [*state["steps"], step],
                "evidences": new_evidences,
                "seen_chunk_ids": seen,
                "extra_observations": obs_list,
                "step_count": step_no,
                "consecutive_empty": consec_empty,
                "token_budget_remaining": max(0, state["token_budget_remaining"] - 1200),
                "max_score": max_score,
                "rerank_source": rerank_source,
            }

        def reflect_edge(state: _GraphState) -> Literal["act", "end"]:
            elapsed = time.perf_counter() - state["start_ts"]
            if elapsed >= state["timeout_s"]:
                return "end"
            if state["step_count"] >= state["max_steps"]:
                return "end"
            if state["token_budget_remaining"] <= 0:
                return "end"
            if state["consecutive_empty"] >= 2:
                return "end"
            # Continue if we still have sub-questions or haven't checked tables yet
            target_steps = len(state["sub_questions"]) + (
                1
                if re.search(
                    r"(表|数值|最高|F1|Recall|MRR|对比|table|metric)", state["question"], re.I
                )
                else 0
            )
            if state["step_count"] < target_steps:
                return "act"
            return "end"

        builder: StateGraph[_GraphState] = StateGraph(_GraphState)
        builder.add_node("act", act_node)
        builder.add_edge(START, "act")
        builder.add_conditional_edges("act", reflect_edge, {"act": "act", "end": END})
        graph = builder.compile()

        init_state: _GraphState = {
            "question": question,
            "mode": "agentic",
            "sub_questions": plan.sub_questions,
            "steps": [],
            "evidences": [],
            "seen_chunk_ids": set(),
            "extra_observations": [],
            "step_count": 0,
            "consecutive_empty": 0,
            "max_steps": self.settings.agent_max_steps,
            "token_budget_remaining": self.settings.agent_token_budget,
            "start_ts": time.perf_counter(),
            "timeout_s": self.settings.agent_timeout_s,
            "termination_reason": "sufficient",
            "max_score": 0.0,
            "rerank_source": "none",
        }

        final_state = graph.invoke(init_state)

        # Re-number collected evidences cleanly 1..N
        reindexed: list[RetrievedChunk] = []
        for idx, ev in enumerate(final_state["evidences"][:12], start=1):
            reindexed.append(ev.model_copy(update={"evidence_id": idx}))

        elapsed_ms = int((time.perf_counter() - final_state["start_ts"]) * 1000)
        tokens_used = max(
            0, self.settings.agent_token_budget - final_state["token_budget_remaining"]
        )
        term: Literal["sufficient", "max_steps", "token_budget", "timeout", "error"] = "sufficient"
        if final_state["steps"] and all(st.status == "error" for st in final_state["steps"]):
            term = "error"
        elif final_state["step_count"] >= final_state["max_steps"]:
            term = "max_steps"
        elif final_state["token_budget_remaining"] <= 0:
            term = "token_budget"
        elif (time.perf_counter() - final_state["start_ts"]) >= final_state["timeout_s"]:
            term = "timeout"

        budget_snapshot = AgentBudgetSnapshot(
            steps_used=final_state["step_count"],
            max_steps=final_state["max_steps"],
            tokens_used=tokens_used,
            token_budget=self.settings.agent_token_budget,
            elapsed_ms=elapsed_ms,
            timeout_s=final_state["timeout_s"],
            termination_reason=term,
        )

        return AgentRunResult(
            mode="agentic",
            sub_questions=final_state["sub_questions"],
            steps=final_state["steps"],
            evidences=reindexed,
            extra_observations=final_state["extra_observations"],
            termination_reason=term,
            max_score=final_state["max_score"],
            rerank_source=final_state["rerank_source"],
            tokens_used=tokens_used,
            elapsed_ms=elapsed_ms,
            budget_snapshot=budget_snapshot,
        )
