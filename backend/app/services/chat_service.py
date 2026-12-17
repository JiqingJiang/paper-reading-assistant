"""Chat session management and SSE grounded QA service (FR-10, 11, 12, 13, 14, 16, 33)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm.client import LLMClient
from app.adapters.storage.local import LocalFileStorage
from app.agent.graph import AgentRunner, decide_research_mode
from app.answering.context_manager import (
    needs_query_rewrite,
    prepare_session_context,
    rewrite_followup_query,
    update_session_memory_from_messages,
)
from app.answering.postprocess import parse_answer_sentences
from app.answering.verifier import (
    CitationVerifier,
    aggregate_citation_verdicts,
    apply_strict_mode,
)
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import (
    ChatMessageORM,
    ChatSessionORM,
    CollectionORM,
    CollectionPaperORM,
    FeedbackORM,
    NoteORM,
    PaperORM,
    QaTraceORM,
    UsageDailyORM,
)
from app.domain.chunk import RetrievedChunk
from app.domain.citation import (
    ChatMessageCreateRequest,
    ChatMessagePublic,
    ChatSessionCreateRequest,
    ChatSessionPublic,
    ChatSessionUpdateRequest,
    Citation,
    FeedbackCreateRequest,
    FeedbackPublic,
)
from app.domain.common import AppError
from app.prompts.loader import load_prompt
from app.retrieval.locator import locate_quote_with_diagnostics
from app.retrieval.pipeline import RetrievalPipeline
from app.services.llm_provider_service import LLMProviderService
from app.services.methodology_service import MethodologyService, build_methodology_instruction


def _sse_event(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class ChatService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        retrieval: RetrievalPipeline | None = None,
        llm_client: LLMClient | None = None,
        verifier: CitationVerifier | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.storage = LocalFileStorage(settings.data_dir)
        self._has_custom_llm = llm_client is not None
        self._has_custom_verifier = verifier is not None
        self.llm = llm_client or LLMClient(settings)
        self.retrieval = retrieval or RetrievalPipeline(settings, llm_client=self.llm)
        self.verifier = verifier or CitationVerifier(settings, llm_client=self.llm)

    def _get_owned_session(self, user_id: str, session_id: str) -> ChatSessionORM:
        sess = self.db.scalar(
            select(ChatSessionORM).where(
                ChatSessionORM.id == session_id,
                ChatSessionORM.user_id == user_id,
            )
        )
        if sess is None:
            raise AppError("SESSION_NOT_FOUND", "未找到该对话会话。", 404)
        return sess

    def list_sessions(self, user_id: str) -> list[ChatSessionPublic]:
        rows = self.db.scalars(
            select(ChatSessionORM)
            .where(ChatSessionORM.user_id == user_id)
            .order_by(ChatSessionORM.updated_at.desc())
        ).all()
        return [ChatSessionPublic.model_validate(r) for r in rows]

    def create_session(self, user_id: str, req: ChatSessionCreateRequest) -> ChatSessionPublic:
        sess = ChatSessionORM(
            id=new_uuid7(),
            user_id=user_id,
            title=req.title.strip() or "新对话",
            scope_type=req.scope_type,
            scope_ids=list(req.scope_ids),
            settings=dict(req.settings),
        )
        self.db.add(sess)
        self.db.commit()
        self.db.refresh(sess)
        return ChatSessionPublic.model_validate(sess)

    def update_session(
        self, user_id: str, session_id: str, req: ChatSessionUpdateRequest
    ) -> ChatSessionPublic:
        sess = self._get_owned_session(user_id, session_id)
        if req.title is not None:
            sess.title = req.title.strip()
        if req.scope_type is not None:
            sess.scope_type = req.scope_type
        if req.scope_ids is not None:
            deduped = list(dict.fromkeys(str(x).strip() for x in req.scope_ids if str(x).strip()))
            effective_scope = req.scope_type or sess.scope_type
            if effective_scope in ("paper", "custom") and deduped:
                owned_ids = set(
                    self.db.scalars(
                        select(PaperORM.id).where(
                            PaperORM.user_id == user_id,
                            PaperORM.id.in_(deduped),
                        )
                    ).all()
                )
                sess.scope_ids = [pid for pid in deduped if pid in owned_ids]
            else:
                sess.scope_ids = deduped
        if req.settings is not None:
            sess.settings = dict(req.settings)
        self.db.commit()
        self.db.refresh(sess)
        return ChatSessionPublic.model_validate(sess)

    def refresh_session_memory(self, user_id: str, session_id: str) -> ChatSessionPublic:
        """Auto-extract/refresh rolling summary and persistent pinned notes from session messages."""
        sess = self._get_owned_session(user_id, session_id)
        all_rows = list(
            self.db.scalars(
                select(ChatMessageORM)
                .where(ChatMessageORM.session_id == sess.id)
                .order_by(ChatMessageORM.created_at.asc())
            ).all()
        )
        if not self._has_custom_llm:
            active_llm, _, _ = LLMProviderService(self.db, self.settings).resolve_runtime_llm(
                user_id
            )
        else:
            active_llm = self.llm
        mutated = update_session_memory_from_messages(sess, all_rows, active_llm, force=True)
        if mutated:
            self.db.commit()
            self.db.refresh(sess)
        return ChatSessionPublic.model_validate(sess)

    def delete_session(self, user_id: str, session_id: str) -> None:
        sess = self._get_owned_session(user_id, session_id)
        self.db.delete(sess)
        self.db.commit()

    def list_messages(self, user_id: str, session_id: str) -> list[ChatMessagePublic]:
        self._get_owned_session(user_id, session_id)
        rows = self.db.scalars(
            select(ChatMessageORM)
            .where(ChatMessageORM.session_id == session_id)
            .order_by(ChatMessageORM.created_at.asc())
        ).all()
        return [ChatMessagePublic.model_validate(r) for r in rows]

    def _resolve_scope_paper_ids(self, user_id: str, sess: ChatSessionORM) -> list[str]:
        if sess.scope_type == "library":
            return list(
                self.db.scalars(select(PaperORM.id).where(PaperORM.user_id == user_id)).all()
            )
        if sess.scope_type == "collection" and sess.scope_ids:
            col_id = sess.scope_ids[0]
            return list(
                self.db.scalars(
                    select(CollectionPaperORM.paper_id)
                    .join(PaperORM, PaperORM.id == CollectionPaperORM.paper_id)
                    .where(
                        CollectionPaperORM.collection_id == col_id,
                        PaperORM.user_id == user_id,
                    )
                ).all()
            )
        return list(
            self.db.scalars(
                select(PaperORM.id).where(
                    PaperORM.user_id == user_id,
                    PaperORM.id.in_(sess.scope_ids or []),
                )
            ).all()
        )

    def _build_citations(
        self,
        evidences: list[RetrievedChunk],
        quotes_by_ev: dict[int, str],
        paper_files: dict[str, str],
        citation_verdicts: dict[int, dict[str, object]] | None = None,
    ) -> list[Citation]:
        citations: list[Citation] = []
        cv_map = citation_verdicts or {}
        for ev in evidences:
            cv = cv_map.get(ev.evidence_id, {})
            quote = str(cv.get("aligned_quote") or quotes_by_ev.get(ev.evidence_id, "")).strip()
            storage_key = paper_files.get(ev.chunk.paper_id)
            pdf_path = self.storage.get_path(storage_key) if storage_key else None
            highlights, match_level, locate_status, loc_reason = locate_quote_with_diagnostics(
                pdf_path, quote, ev.chunk.spans
            )
            asset_block_id = (
                ev.chunk.block_ids[-1]
                if ev.chunk.kind in ("figure", "table") and ev.chunk.block_ids
                else None
            )
            table_md = ev.chunk.text if ev.chunk.kind == "table" else None
            verdict_label = str(cv.get("verdict_label") or "unverified")
            raw_conf = cv.get("confidence", 0.0)
            confidence = float(raw_conf) if isinstance(raw_conf, (int, float)) else 0.0
            verdict_reason = cv.get("failure_reason")
            failure_reason = str(verdict_reason) if verdict_reason else loc_reason
            citations.append(
                Citation(
                    id=ev.evidence_id,
                    chunk_id=ev.chunk.id,
                    paper_id=ev.chunk.paper_id,
                    paper_short=ev.paper_short,
                    kind=ev.chunk.kind,
                    asset_block_id=asset_block_id,
                    table_md=table_md,
                    section_path=ev.chunk.section_path,
                    page_start=ev.chunk.page_start,
                    snippet=ev.chunk.text[:300],
                    highlights=highlights,
                    match_level=match_level,
                    locate_status=locate_status,
                    verdict_label=verdict_label,  # type: ignore[arg-type]
                    confidence=confidence,
                    aligned_quote=quote,
                    failure_reason=failure_reason,
                )
            )
        return citations

    def _record_usage(self, user_id: str, tokens_in: int, tokens_out: int) -> None:
        today = datetime.now(UTC).date()
        row = self.db.get(UsageDailyORM, (user_id, today))
        if row is None:
            row = UsageDailyORM(
                user_id=user_id,
                date=today,
                qa_count=1,
                llm_tokens_in=tokens_in,
                llm_tokens_out=tokens_out,
                est_cost=round((tokens_in * 0.001 + tokens_out * 0.002) / 1000.0, 6),
            )
            self.db.add(row)
        else:
            row.qa_count += 1
            row.llm_tokens_in += tokens_in
            row.llm_tokens_out += tokens_out
            row.est_cost = round(
                row.est_cost + (tokens_in * 0.001 + tokens_out * 0.002) / 1000.0, 6
            )
        self.db.commit()

    def _persist_refusal_events(
        self,
        sess: ChatSessionORM,
        reason: str,
        ev_preview: list[dict[str, object]],
        payload: dict[str, object],
        prompt_version: str,
        model: str,
        t_start: float,
    ) -> list[str]:
        assistant_msg = ChatMessageORM(
            id=new_uuid7(),
            session_id=sess.id,
            role="assistant",
            content=reason,
            agent_steps=[],
            sentences=[],
            citations=[],
            verdicts=[],
            status="refused",
            usage={},
        )
        trace = QaTraceORM(
            id=new_uuid7(),
            message_id=assistant_msg.id,
            payload=payload,
            prompt_version=prompt_version,
            model=model,
            latency_ms=int((time.perf_counter() - t_start) * 1000),
        )
        self.db.add(assistant_msg)
        self.db.add(trace)
        self.db.commit()
        return [
            _sse_event("refusal", {"reason": reason, "nearest": ev_preview[:3]}),
            _sse_event(
                "done",
                {
                    "message_id": assistant_msg.id,
                    "trace_id": trace.id,
                    "usage": {},
                    "timings_ms": {"total_ms": trace.latency_ms},
                },
            ),
        ]

    def stream_answer(
        self,
        user_id: str,
        session_id: str,
        req: ChatMessageCreateRequest,
    ) -> Iterator[str]:
        """Execute grounded QA pipeline and yield SSE events per specs/05 §6."""
        sess = self._get_owned_session(user_id, session_id)
        t_start = time.perf_counter()

        # Persist user message
        user_msg = ChatMessageORM(
            id=new_uuid7(),
            session_id=sess.id,
            role="user",
            content=req.content,
            agent_steps=[],
            sentences=[],
            citations=[],
            verdicts=[],
            status="complete",
            usage={},
        )
        self.db.add(user_msg)
        self.db.commit()

        # Resolve runtime LLM client from user's selected/default provider or .env fallback
        if not self._has_custom_llm or req.provider_id or req.model:
            active_llm, active_model, active_provider_name = LLMProviderService(
                self.db, self.settings
            ).resolve_runtime_llm(user_id, provider_id=req.provider_id, model=req.model)
        else:
            active_llm = self.llm
            active_model = self.settings.llm_model
            active_provider_name = "自定义客户端"

        # Load prior session history, incrementally compress early turns into rolling summary,
        # and enforce token budget on recent turns.
        prior_rows = list(
            self.db.scalars(
                select(ChatMessageORM)
                .where(ChatMessageORM.session_id == sess.id, ChatMessageORM.id != user_msg.id)
                .order_by(ChatMessageORM.created_at.asc())
            ).all()
        )
        rolling_summary, history, summary_mutated = prepare_session_context(
            sess, prior_rows, active_llm, keep_recent=6, history_budget_tokens=2400
        )
        if summary_mutated:
            self.db.commit()

        if sess.scope_type == "notes":
            yield from self._stream_notes_discussion(
                user_id=user_id,
                sess=sess,
                req=req,
                user_msg=user_msg,
                prior_rows=prior_rows,
                active_llm=active_llm,
                active_model=active_model,
                active_provider_name=active_provider_name,
                rolling_summary=rolling_summary,
                history=history,
                t_start=t_start,
            )
            return

        # Unified upfront coreference resolution covering both fast_rag and agentic modes
        t_rewrite = time.perf_counter()
        standalone_query = req.content.strip()
        if needs_query_rewrite(standalone_query, bool(history or rolling_summary)):
            yield _sse_event("status", {"stage": "rewriting"})
            standalone_query = rewrite_followup_query(
                standalone_query, history, rolling_summary, active_llm
            )
            if standalone_query != req.content.strip():
                yield _sse_event(
                    "query_rewritten",
                    {"original": req.content.strip(), "rewritten": standalone_query},
                )
        rewrite_ms = int((time.perf_counter() - t_rewrite) * 1000)

        yield _sse_event("status", {"stage": "routing"})

        paper_ids = self._resolve_scope_paper_ids(user_id, sess)
        scope_hint = "paper" if sess.scope_type == "paper" or len(paper_ids) <= 1 else "multi"
        active_methodology, methodology_source = MethodologyService(
            self.db
        ).resolve_methodology_for_query(
            user_id,
            req.content,
            scope=scope_hint,
            explicit_id=req.methodology_id,
        )
        if active_methodology is not None:
            yield _sse_event(
                "methodology_selected",
                {
                    "id": active_methodology.id,
                    "name": active_methodology.name,
                    "source": methodology_source,
                },
            )
        requested_mode = req.mode or self.settings.agent_default_mode
        if active_methodology and requested_mode == "auto":
            requested_mode = active_methodology.recommended_mode
        plan = decide_research_mode(standalone_query, len(paper_ids), requested_mode)

        agent_steps_dicts: list[dict[str, object]] = []
        agent_budget_dict: dict[str, object] | None = None
        extra_obs: list[str] = []
        t_ret = time.perf_counter()
        agent_ms = 0
        retrieval_ms = 0

        if plan.mode == "agentic" and paper_ids:
            yield _sse_event("status", {"stage": "planning"})
            yield _sse_event(
                "agent_plan",
                {"mode": "agentic", "sub_questions": plan.sub_questions, "reason": plan.reason},
            )
            runner = AgentRunner(db=self.db, settings=self.settings, retrieval=self.retrieval)
            emitted_steps: list[dict[str, object]] = []
            agent_res = runner.run(
                user_id=user_id,
                question=standalone_query,
                paper_ids=paper_ids,
                requested_mode=requested_mode,
                on_step=lambda st: emitted_steps.append(st.model_dump()),
                llm_client=active_llm,
            )
            for st_dict in emitted_steps:
                yield _sse_event("agent_step", st_dict)
            agent_steps_dicts = emitted_steps
            extra_obs = agent_res.extra_observations
            agent_ms = int((time.perf_counter() - t_ret) * 1000)
            if agent_res.budget_snapshot is not None:
                agent_budget_dict = agent_res.budget_snapshot.model_dump()
                yield _sse_event("agent_summary", {"budget": agent_budget_dict})
            from app.domain.chunk import RetrievalResult

            retrieval_res = RetrievalResult(
                queries=agent_res.sub_questions,
                evidences=agent_res.evidences,
                max_score=agent_res.max_score,
                rerank_source=agent_res.rerank_source,
                route="general",
                timings_ms={"agent_ms": agent_ms},
            )
        else:
            yield _sse_event("status", {"stage": "retrieving"})
            retrieval_res = self.retrieval.retrieve(
                self.db,
                user_id=user_id,
                query=standalone_query,
                paper_ids=paper_ids,
                history=history,
                skip_rewrite=True,
                llm_client=active_llm,
            )
            retrieval_ms = int((time.perf_counter() - t_ret) * 1000)

        # Build evidence preview + preliminary citations inside `evidence` event so inline [n]
        # links are immediately clickable during streaming without breaking SSE event ordering
        # (`evidence < token < citations < verification`, specs/05 §6).
        papers_rows = self.db.scalars(select(PaperORM).where(PaperORM.id.in_(paper_ids))).all()
        paper_files = {p.id: p.storage_key for p in papers_rows}
        prelim_citations = (
            self._build_citations(retrieval_res.evidences, {}, paper_files)
            if retrieval_res.evidences
            else []
        )
        ev_preview = [
            {
                "id": ev.evidence_id,
                "paper_short": ev.paper_short,
                "page": ev.chunk.page_start,
                "section": " > ".join(ev.chunk.section_path),
                "snippet": ev.chunk.text[:240],
            }
            for ev in retrieval_res.evidences
        ]
        yield _sse_event(
            "evidence",
            {
                "evidences": ev_preview,
                "citations": [c.model_dump() for c in prelim_citations],
            },
        )

        is_exploratory = req.reasoning_mode == "exploratory" or (
            active_methodology is not None
            and (
                active_methodology.id in {"builtin:paper_reviewer", "builtin:multi_innovation_gap"}
                or active_methodology.name
                in {"潜在缺陷与遗漏审计", "找论文创新点（Research Gap）"}
            )
        )

        # Refusal condition 1: retrieval gate
        # - Online (active_llm configured): only hard-refuse on empty evidence or extreme irrelevance
        #   from real Rerank API (< 0.05); gray-zone scores (0.05..threshold) and lexical_fallback
        #   are delegated to the LLM's semantic `<<NO_ANSWER>>` check (Condition 2) to prevent
        #   cross-lingual false refusals.
        # - Offline (no active LLM, e.g. CI smoke20): preserve strict refusal_threshold gate.
        online_extreme_floor = min(0.05, self.settings.refusal_threshold)
        low_score_refusal = False
        if not is_exploratory:
            if active_llm.is_configured:
                low_score_refusal = (
                    retrieval_res.rerank_source == "api"
                    and retrieval_res.max_score < online_extreme_floor
                )
            else:
                low_score_refusal = retrieval_res.max_score < self.settings.refusal_threshold

        should_refuse_retrieval = (
            not req.allow_general_knowledge
            and self.settings.rerank_provider != "none"
            and (len(retrieval_res.evidences) == 0 or low_score_refusal)
        )
        if should_refuse_retrieval:
            reason = f"在所选的 {len(paper_ids)} 篇论文中未找到与该问题直接相关的内容。"
            yield from self._persist_refusal_events(
                sess,
                reason,
                ev_preview,
                payload={
                    "query": req.content,
                    "queries": retrieval_res.queries,
                    "max_score": retrieval_res.max_score,
                    "rerank_source": retrieval_res.rerank_source,
                    "refusal_trigger": "low_retrieval_score",
                },
                prompt_version="answer_system.v2",
                model=active_model,
                t_start=t_start,
            )
            return

        # Build grounded prompt with explicit <EVIDENCE> delimiters (anti prompt injection)
        yield _sse_event("status", {"stage": "generating"})
        sys_prompt, prompt_ver = load_prompt("answer_system", "v2")
        pinned_notes = [
            str(x).strip()
            for x in ((sess.settings or {}).get("pinned_notes") or [])
            if str(x).strip()
        ]
        if pinned_notes:
            pinned_block = "\n".join(f"- {note}" for note in pinned_notes)
            sys_prompt += f"\n\n【用户钉选的持久记忆与约束（全程必须遵守）】\n{pinned_block}"
        if rolling_summary:
            sys_prompt += f"\n\n【早期对话压缩摘要（仅供参考上下文约束与实体）】\n{rolling_summary}"
        if active_methodology is not None:
            sys_prompt += "\n" + build_methodology_instruction(active_methodology)
        if is_exploratory:
            sys_prompt += (
                "\n\n【深度思辨与发散推演模式（双轨分层输出）】\n"
                "1. 事实锚点层：凡引用论文已有方法、公式、实验设置与结论的句子，仍必须标注原文编号 [n]，严禁编造论文未写的数字或实验。\n"
                "2. 思辨推演层：在充分理解上述证据后，请结合该领域的专业直觉与方法论进行深度批判、边界推演与发散启发（如隐含假设漏洞、规模化/极端场景失效、缺失的消融实验、可延伸的新研究方向）。所有非论文直接陈述的推理与建议句子，必须以 `〔批判推演〕`、`〔延伸假设〕` 或 `〔研究启发〕` 开头，且句尾不要附 [n]。\n"
                "3. 不要因为论文未显式讨论局限性或后续方向就输出 <<NO_ANSWER>>；请先简述论文已覆盖的边界 [n]，再展开 `〔批判推演〕` / `〔延伸假设〕` / `〔研究启发〕`。"
            )
        if req.allow_general_knowledge:
            sys_prompt += (
                "\n当前已开启通用知识模式：非证据来源句子必须以〔通用知识〕开头且不带 [n]。"
            )

        ev_lines = []
        for ev in retrieval_res.evidences:
            sec = " > ".join(ev.chunk.section_path) or "正文"
            ev_lines.append(
                f"[{ev.evidence_id}] ({ev.paper_short}, p.{ev.chunk.page_start + 1}, {sec})\n{ev.chunk.text}"
            )
        extra_block = (
            "\n\n<TOOL_AUXILIARY_DATA>\n" + "\n".join(extra_obs) + "\n</TOOL_AUXILIARY_DATA>"
            if extra_obs
            else ""
        )
        question_block = (
            f"用户原始追问：{req.content}\n结合上下文后的完整意图：{standalone_query}"
            if standalone_query != req.content.strip()
            else f"用户问题：{req.content}"
        )
        user_prompt = (
            "<EVIDENCE>\n"
            + "\n\n".join(ev_lines)
            + "\n</EVIDENCE>"
            + extra_block
            + "\n\n"
            + question_block
        )

        llm_messages = [{"role": "system", "content": sys_prompt}]
        llm_messages.extend(history)
        llm_messages.append({"role": "user", "content": user_prompt})

        t_llm = time.perf_counter()
        ttft_ms: int | None = None
        tokens_buf: list[str] = []
        thinking_buf: list[str] = []
        if hasattr(active_llm, "stream_chat_events"):
            for ev_kind, delta in active_llm.stream_chat_events(
                llm_messages, model=active_model, thinking_depth=req.thinking_depth
            ):
                if ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - t_llm) * 1000)
                if ev_kind == "thinking":
                    thinking_buf.append(delta)
                    yield _sse_event("thinking", {"text": delta})
                else:
                    tokens_buf.append(delta)
                    yield _sse_event("token", {"text": delta})
        else:
            for delta in active_llm.stream_chat_completion(llm_messages, model=active_model):
                if ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - t_llm) * 1000)
                tokens_buf.append(delta)
                yield _sse_event("token", {"text": delta})
        llm_ms = int((time.perf_counter() - t_llm) * 1000)
        raw_answer = "".join(tokens_buf).strip()
        thinking_text = "".join(thinking_buf).strip()
        if not raw_answer:
            raw_answer = "模型本次未返回有效正文内容，请点击重试或缩小提问范围。"
            yield _sse_event("token", {"text": raw_answer})

        # Refusal condition 2: model emits <<NO_ANSWER>>
        if raw_answer.startswith("<<NO_ANSWER>>"):
            reason = raw_answer.replace("<<NO_ANSWER>>", "").strip() or (
                f"在所选的 {len(paper_ids)} 篇论文中未找到直接答案。"
            )
            yield from self._persist_refusal_events(
                sess,
                reason,
                ev_preview,
                payload={"query": req.content, "refusal_trigger": "model_no_answer"},
                prompt_version=prompt_ver,
                model=active_model,
                t_start=t_start,
            )
            return

        # Post-process citations & run batch verification
        t_verify = time.perf_counter()
        yield _sse_event("status", {"stage": "verifying"})
        valid_ids = {e.evidence_id for e in retrieval_res.evidences}
        cleaned_answer, sentences, invalid_cit_count = parse_answer_sentences(raw_answer, valid_ids)
        active_verifier = (
            self.verifier
            if self._has_custom_verifier
            else CitationVerifier(self.settings, llm_client=active_llm)
        )
        verdicts = active_verifier.verify_sentences(sentences, retrieval_res.evidences)

        # Map quotes for sentence-level PDF highlighting
        quotes_by_ev: dict[int, str] = {}
        for v in verdicts:
            for q_item in v.quotes:
                eid = int(q_item.get("evidence", 0))
                qt = str(q_item.get("quote", "")).strip()
                if eid and qt and eid not in quotes_by_ev:
                    quotes_by_ev[eid] = qt

        citation_verdicts = aggregate_citation_verdicts(sentences, verdicts)
        citations = self._build_citations(
            retrieval_res.evidences,
            quotes_by_ev,
            paper_files,
            citation_verdicts=citation_verdicts,
        )
        verify_ms = int((time.perf_counter() - t_verify) * 1000)

        final_content = cleaned_answer
        status = "complete"
        if req.strict:
            strict_text, _removed = apply_strict_mode(sentences, verdicts)
            if not strict_text:
                # Refusal condition 3: strict mode removed all sentences
                status = "refused"
                final_content = "严格模式下所有陈述均未能通过原文核验，已拒绝输出。"
                yield _sse_event("refusal", {"reason": final_content, "nearest": ev_preview[:3]})
            else:
                final_content = strict_text

        yield _sse_event("citations", {"citations": [c.model_dump() for c in citations]})
        yield _sse_event(
            "verification",
            {
                "sentences": [s.model_dump() for s in sentences],
                "verdicts": [v.model_dump() for v in verdicts],
            },
        )

        total_ms = int((time.perf_counter() - t_start) * 1000)
        prompt_tokens = len(user_prompt) // 4
        completion_tokens = len(raw_answer) // 3
        usage: dict[str, object] = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "model": active_model,
            "provider": active_provider_name,
            "thinking_depth": req.thinking_depth,
        }
        full_timings: dict[str, int] = {
            **retrieval_res.timings_ms,
            "rewrite_ms": rewrite_ms,
            "retrieval_ms": retrieval_ms,
            "agent_ms": agent_ms,
            "ttft_ms": ttft_ms or 0,
            "llm_ms": llm_ms,
            "verify_ms": verify_ms,
            "total_ms": total_ms,
        }
        verdicts_summary = {
            "supported": sum(1 for v in verdicts if v.label == "supported"),
            "partial": sum(1 for v in verdicts if v.label == "partial"),
            "unsupported": sum(1 for v in verdicts if v.label == "unsupported"),
            "total": len(verdicts),
        }
        evidences_detail = [
            {
                "id": e.evidence_id,
                "chunk_id": e.chunk.id,
                "paper_id": e.chunk.paper_id,
                "paper_short": e.paper_short,
                "kind": e.chunk.kind,
                "page": e.chunk.page_start + 1,
                "section": " > ".join(e.chunk.section_path),
                "dense_score": round(e.dense_score, 4),
                "sparse_score": round(e.sparse_score, 4),
                "rrf_score": round(e.rrf_score, 4),
                "rerank_score": round(e.rerank_score, 4),
                "snippet": e.chunk.text[:280],
            }
            for e in retrieval_res.evidences
        ]
        assistant_msg = ChatMessageORM(
            id=new_uuid7(),
            session_id=sess.id,
            role="assistant",
            content=final_content,
            agent_steps=agent_steps_dicts,
            sentences=[s.model_dump() for s in sentences],
            citations=[c.model_dump() for c in citations],
            verdicts=[v.model_dump() for v in verdicts],
            status=status,
            usage=usage,
        )
        trace = QaTraceORM(
            id=new_uuid7(),
            message_id=assistant_msg.id,
            payload={
                "query": req.content,
                "standalone_query": standalone_query,
                "has_rolling_summary": bool(rolling_summary),
                "queries": retrieval_res.queries,
                "route": plan.mode,
                "plan_reason": plan.reason,
                "methodology": active_methodology.name if active_methodology else None,
                "provider": active_provider_name,
                "thinking_depth": req.thinking_depth,
                "thinking_text": thinking_text[:2000],
                "agent_steps": agent_steps_dicts,
                "agent_budget": agent_budget_dict,
                "termination_reason": (agent_budget_dict or {}).get("termination_reason"),
                "max_score": retrieval_res.max_score,
                "rerank_source": retrieval_res.rerank_source,
                "invalid_citation_count": invalid_cit_count,
                "evidence_chunk_ids": [e.chunk.id for e in retrieval_res.evidences],
                "evidences_detail": evidences_detail,
                "verdicts_summary": verdicts_summary,
                "system_prompt_preview": sys_prompt[:1800],
                "user_prompt_preview": user_prompt[:3000],
                "answer_preview": final_content[:2000],
                "usage": usage,
                "timings_ms": full_timings,
            },
            prompt_version=prompt_ver,
            model=active_model,
            latency_ms=total_ms,
        )
        self.db.add(assistant_msg)
        self.db.add(trace)
        self.db.commit()
        self._record_usage(user_id, prompt_tokens, completion_tokens)

        # Auto-extract and persist session memory (summary + key constraints/conclusions) after each turn
        memory_updated = False
        try:
            all_turn_rows = [*prior_rows, user_msg, assistant_msg]
            memory_updated = update_session_memory_from_messages(sess, all_turn_rows, active_llm)
            if memory_updated:
                self.db.commit()
        except Exception:
            memory_updated = False

        yield _sse_event(
            "done",
            {
                "message_id": assistant_msg.id,
                "trace_id": trace.id,
                "model": active_model,
                "provider": active_provider_name,
                "thinking_depth": req.thinking_depth,
                "memory_updated": memory_updated,
                "usage": usage,
                "timings_ms": full_timings,
                "agent_budget": agent_budget_dict,
            },
        )

    def _build_notes_context(
        self,
        user_id: str,
        note_ids: list[str],
        draft_override: str | None = None,
    ) -> tuple[str, list[str]]:
        if note_ids:
            rows = list(
                self.db.scalars(
                    select(NoteORM).where(
                        NoteORM.user_id == user_id,
                        NoteORM.id.in_(note_ids),
                    )
                ).all()
            )
            order_map = {nid: idx for idx, nid in enumerate(note_ids)}
            rows.sort(key=lambda r: order_map.get(r.id, 999))
        else:
            rows = list(
                self.db.scalars(
                    select(NoteORM)
                    .where(NoteORM.user_id == user_id)
                    .order_by(NoteORM.updated_at.desc())
                    .limit(8)
                ).all()
            )

        paper_ids = {r.paper_id for r in rows if r.paper_id}
        col_ids = {r.collection_id for r in rows if r.collection_id}
        paper_titles: dict[str, str] = {}
        if paper_ids:
            for p in self.db.scalars(select(PaperORM).where(PaperORM.id.in_(paper_ids))).all():
                paper_titles[p.id] = p.title or p.filename
        col_names: dict[str, str] = {}
        if col_ids:
            for c in self.db.scalars(
                select(CollectionORM).where(CollectionORM.id.in_(col_ids))
            ).all():
                col_names[c.id] = c.name

        blocks: list[str] = []
        used_ids: list[str] = []
        total_chars = 0
        max_chars = 28000

        for idx, note in enumerate(rows, start=1):
            body = (
                draft_override.strip()
                if idx == 1 and draft_override and draft_override.strip()
                else (note.content_md or "").strip()
            )
            if not body:
                continue
            first_line = next(
                (ln.lstrip("# ").strip() for ln in body.splitlines() if ln.strip()),
                f"笔记 {idx}",
            )
            meta_parts: list[str] = []
            if note.paper_id and note.paper_id in paper_titles:
                meta_parts.append(f"关联论文：{paper_titles[note.paper_id]}")
            if note.collection_id and note.collection_id in col_names:
                meta_parts.append(f"文献集：{col_names[note.collection_id]}")
            if note.tags:
                meta_parts.append(f"标签：{', '.join(str(t) for t in note.tags)}")
            meta_line = f"（{' | '.join(meta_parts)}）" if meta_parts else ""

            ref_cits = (note.source_ref or {}).get("citations")
            cit_lines: list[str] = []
            if isinstance(ref_cits, list):
                for c in ref_cits[:8]:
                    if isinstance(c, dict):
                        cid = c.get("id", "")
                        pshort = c.get("paper_short", "")
                        pg = int(c.get("page_start", 0) or 0) + 1
                        snip = str(c.get("snippet", ""))[:180]
                        cit_lines.append(f"  - [{cid}] {pshort} p.{pg}: {snip}")

            section = f"### [笔记 {idx}] {first_line[:60]}{meta_line}\n{body}"
            if cit_lines:
                section += "\n\n附：该笔记关联的原文摘录\n" + "\n".join(cit_lines)

            if total_chars + len(section) > max_chars:
                remain = max(0, max_chars - total_chars)
                if remain > 300:
                    blocks.append(section[:remain] + "\n…（内容过长已截断）")
                    used_ids.append(note.id)
                break
            blocks.append(section)
            used_ids.append(note.id)
            total_chars += len(section)

        if not blocks and draft_override and draft_override.strip():
            blocks.append(f"### [当前草稿]\n{draft_override.strip()[:12000]}")

        return "\n\n---\n\n".join(blocks), used_ids

    def _stream_notes_discussion(
        self,
        *,
        user_id: str,
        sess: ChatSessionORM,
        req: ChatMessageCreateRequest,
        user_msg: ChatMessageORM,
        prior_rows: list[ChatMessageORM],
        active_llm: LLMClient,
        active_model: str,
        active_provider_name: str,
        rolling_summary: str,
        history: list[dict[str, str]],
        t_start: float,
    ) -> Iterator[str]:
        yield _sse_event("status", {"stage": "generating"})
        target_note_ids = req.note_ids if req.note_ids is not None else list(sess.scope_ids or [])
        notes_context, used_note_ids = self._build_notes_context(
            user_id, target_note_ids, draft_override=req.note_draft_override
        )

        sys_prompt = (
            "你是 PaperLens 的科研笔记共创伙伴。你正在阅读用户的研究笔记，并与用户一起深入探讨、梳理脉络、启发新思路。\n"
            "请遵循以下原则：\n"
            "1. 紧密结合 <NOTES> 中的笔记内容展开讨论，引用笔记观点时用「笔记标题」或 [笔记 n] 指明出处，不编造笔记里没写的实验数据。\n"
            "2. 积极发挥科研同行（peer collaborator）的作用：帮助用户发现逻辑漏洞、隐含假设、不同笔记间的关联与矛盾，并主动提出可落地的延伸问题、实验设计或写作改写建议。\n"
            "3. 对超出笔记原文的延伸推演或建议，可用 `〔延伸思考〕` 或 `〔建议补充〕` 自然标出，方便用户区分已有记录与新启发。\n"
            "4. 输出简洁、结构清晰、支持 Markdown 与 LaTeX 公式，方便用户一键追加回笔记。"
        )
        pinned_notes = [
            str(x).strip()
            for x in ((sess.settings or {}).get("pinned_notes") or [])
            if str(x).strip()
        ]
        if pinned_notes:
            sys_prompt += "\n\n【用户钉选的持久约束】\n" + "\n".join(f"- {p}" for p in pinned_notes)
        if rolling_summary:
            sys_prompt += f"\n\n【早期讨论摘要】\n{rolling_summary}"

        if notes_context:
            user_prompt = f"<NOTES>\n{notes_context}\n</NOTES>\n\n用户消息：{req.content}"
        else:
            user_prompt = f"<NOTES>（当前尚未选中具体笔记内容）</NOTES>\n\n用户消息：{req.content}"

        llm_messages = [{"role": "system", "content": sys_prompt}]
        llm_messages.extend(history)
        llm_messages.append({"role": "user", "content": user_prompt})

        t_llm = time.perf_counter()
        ttft_ms: int | None = None
        tokens_buf: list[str] = []
        thinking_buf: list[str] = []
        if hasattr(active_llm, "stream_chat_events"):
            for ev_kind, delta in active_llm.stream_chat_events(
                llm_messages, model=active_model, thinking_depth=req.thinking_depth
            ):
                if ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - t_llm) * 1000)
                if ev_kind == "thinking":
                    thinking_buf.append(delta)
                    yield _sse_event("thinking", {"text": delta})
                else:
                    tokens_buf.append(delta)
                    yield _sse_event("token", {"text": delta})
        else:
            for delta in active_llm.stream_chat_completion(llm_messages, model=active_model):
                if ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - t_llm) * 1000)
                tokens_buf.append(delta)
                yield _sse_event("token", {"text": delta})

        llm_ms = int((time.perf_counter() - t_llm) * 1000)
        raw_answer = "".join(tokens_buf).strip()
        thinking_text = "".join(thinking_buf).strip()
        if not raw_answer:
            raw_answer = "模型本次未返回有效正文内容，请点击重试。"
            yield _sse_event("token", {"text": raw_answer})

        total_ms = int((time.perf_counter() - t_start) * 1000)
        prompt_tokens = len(user_prompt) // 4
        completion_tokens = len(raw_answer) // 3
        usage: dict[str, object] = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "model": active_model,
            "provider": active_provider_name,
            "thinking_depth": req.thinking_depth,
        }
        assistant_msg = ChatMessageORM(
            id=new_uuid7(),
            session_id=sess.id,
            role="assistant",
            content=raw_answer,
            agent_steps=[],
            sentences=[],
            citations=[],
            verdicts=[],
            status="complete",
            usage=usage,
        )
        trace = QaTraceORM(
            id=new_uuid7(),
            message_id=assistant_msg.id,
            payload={
                "query": req.content,
                "route": "notes_discussion",
                "note_ids": used_note_ids,
                "provider": active_provider_name,
                "thinking_depth": req.thinking_depth,
                "thinking_text": thinking_text[:2000],
                "usage": usage,
                "timings_ms": {"ttft_ms": ttft_ms or 0, "llm_ms": llm_ms, "total_ms": total_ms},
            },
            prompt_version="notes_discussion.v1",
            model=active_model,
            latency_ms=total_ms,
        )
        self.db.add(assistant_msg)
        self.db.add(trace)
        self.db.commit()
        self._record_usage(user_id, prompt_tokens, completion_tokens)

        memory_updated = False
        try:
            all_turn_rows = [*prior_rows, user_msg, assistant_msg]
            memory_updated = update_session_memory_from_messages(sess, all_turn_rows, active_llm)
            if memory_updated:
                self.db.commit()
        except Exception:
            memory_updated = False

        yield _sse_event(
            "done",
            {
                "message_id": assistant_msg.id,
                "trace_id": trace.id,
                "model": active_model,
                "provider": active_provider_name,
                "thinking_depth": req.thinking_depth,
                "memory_updated": memory_updated,
                "usage": usage,
                "timings_ms": {"ttft_ms": ttft_ms or 0, "llm_ms": llm_ms, "total_ms": total_ms},
            },
        )

    def submit_feedback(
        self, user_id: str, message_id: str, req: FeedbackCreateRequest
    ) -> FeedbackPublic:
        msg = self.db.get(ChatMessageORM, message_id)
        if msg is None:
            raise AppError("MESSAGE_NOT_FOUND", "未找到该消息。", 404)
        self._get_owned_session(user_id, msg.session_id)
        structured_parts: list[str] = []
        if req.citation_id is not None:
            structured_parts.append(f"[cite:{req.citation_id}]")
        if req.error_category:
            structured_parts.append(f"[cat:{req.error_category}]")
        prefix = " ".join(structured_parts)
        comment_text = req.comment.strip()
        if prefix and not comment_text.startswith(prefix):
            comment_text = f"{prefix} {comment_text}".strip()
        fb = FeedbackORM(
            id=new_uuid7(),
            message_id=message_id,
            user_id=user_id,
            rating=req.rating,
            comment=comment_text,
            added_to_eval=req.added_to_eval,
        )
        self.db.add(fb)
        self.db.commit()
        self.db.refresh(fb)
        return FeedbackPublic.model_validate(fb)
