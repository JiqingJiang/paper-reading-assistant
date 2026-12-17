"""6 controlled read-only academic tools for the LangGraph Research Agent (specs/12 §3).

Every local tool enforces `user_id` and `allowed_paper_ids` injected by the runner.
`python_calc` uses strict AST allowlisting — zero exec/eval/import/attribute access.
"""

from __future__ import annotations

import ast
import math
import operator
import re
import statistics
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.adapters.llm.client import LLMClient
from app.adapters.storage.local import LocalFileStorage
from app.config import Settings
from app.domain.chunk import RerankSource, RetrievedChunk
from app.domain.document import BlockType, ParsedDocument
from app.indexing.tokenizer import count_tokens
from app.retrieval.pipeline import RetrievalPipeline

# Strictly whitelisted AST operators and math/statistics functions for python_calc
_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sum": sum,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "mean": statistics.mean,
    "median": statistics.median,
    "stdev": statistics.stdev,
    "pstdev": statistics.pstdev,
}


def safe_python_calc(expression: str) -> float:
    """Evaluate a pure mathematical expression via strict AST allowlist (specs/12 §3 T4)."""
    if not expression or len(expression) > 256:
        raise ValueError("数学表达式为空或过长。")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"数学表达式语法错误：{exc}") from exc

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ):
            return node.value
        if isinstance(node, (ast.List, ast.Tuple)):
            return [_eval(elt) for elt in node.elts]
        if isinstance(node, ast.BinOp):
            op_fn = _BIN_OPS.get(type(node.op))
            if op_fn is None:
                raise ValueError(f"不允许的运算符：{type(node.op).__name__}")
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("指数超出安全范围。")
            return float(op_fn(left, right))
        if isinstance(node, ast.UnaryOp):
            u_fn = _UNARY_OPS.get(type(node.op))
            if u_fn is None:
                raise ValueError(f"不允许的一元运算符：{type(node.op).__name__}")
            return float(u_fn(_eval(node.operand)))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("禁止属性调用或动态函数调用。")
            fn = _SAFE_FUNCS.get(node.func.id)
            if fn is None:
                raise ValueError(f"不在安全白名单内的函数：{node.func.id}")
            if node.keywords:
                raise ValueError("不支持关键字参数。")
            args = [_eval(a) for a in node.args]
            return float(fn(*args))
        raise ValueError(f"禁止的语法节点：{type(node).__name__}")

    result = _eval(tree)
    if not isinstance(result, (int, float)) or math.isnan(result) or math.isinf(result):
        raise ValueError("计算结果无效。")
    return round(float(result), 6)


def _parse_numeric(cell: str) -> float | None:
    cleaned = re.sub(r"[%*,±].*$", "", cell.replace("**", "").strip())
    m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(m.group(0)) if m else None


class AcademicToolKit:
    """Tenant-isolated toolkit for the Research Agent."""

    def __init__(
        self,
        *,
        db: Session,
        settings: Settings,
        user_id: str,
        allowed_paper_ids: list[str],
        retrieval: RetrievalPipeline,
        llm_client: LLMClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.user_id = user_id
        self.allowed_paper_ids = list(allowed_paper_ids)
        self.allowed_set = set(allowed_paper_ids)
        self.retrieval = retrieval
        self.llm_client = llm_client
        self.last_rerank_source: RerankSource = "none"
        self.storage = LocalFileStorage(settings.data_dir)

    def _assert_paper_allowed(self, paper_id: str) -> None:
        if paper_id not in self.allowed_set:
            raise PermissionError(f"越权拒绝：论文 {paper_id} 不在当前会话允许范围内。")

    def _load_parsed(self, paper_id: str) -> ParsedDocument | None:
        self._assert_paper_allowed(paper_id)
        key = str(Path("papers") / paper_id / "parsed.json")
        if not self.storage.exists(key):
            return None
        return ParsedDocument.model_validate_json(self.storage.read_text(key))

    # T1: search_papers
    def search_papers(
        self,
        query: str,
        paper_ids: list[str] | None = None,
        kind: str | None = None,
    ) -> tuple[list[RetrievedChunk], str]:
        target_ids = self.allowed_paper_ids
        if paper_ids:
            for pid in paper_ids:
                self._assert_paper_allowed(pid)
            target_ids = paper_ids

        res = self.retrieval.retrieve(
            self.db,
            user_id=self.user_id,
            query=query,
            paper_ids=target_ids,
            top_k_single=5,
            top_k_multi=6,
            llm_client=self.llm_client,
        )
        self.last_rerank_source = res.rerank_source
        evs = res.evidences
        if kind:
            filtered = [e for e in evs if e.chunk.kind == kind]
            if filtered:
                evs = filtered
        summary = f"检索到 {len(evs)} 条候选证据（最高相关分 {res.max_score:.2f}）"
        return evs, summary

    # T2: read_section
    def read_section(self, paper_id: str, section_hint: str, max_tokens: int = 2500) -> str:
        doc = self._load_parsed(paper_id)
        if doc is None:
            return "该论文尚未完成解析。"
        hint_low = section_hint.lower().strip()
        matched = [
            b
            for b in sorted(doc.blocks, key=lambda x: x.order)
            if b.order >= 0 and any(hint_low in sec.lower() for sec in b.section_path)
        ]
        if not matched:
            return f"未找到包含 '{section_hint}' 的章节。"

        out: list[str] = []
        tokens = 0
        for b in matched:
            t = count_tokens(b.text)
            if out and tokens + t > max_tokens:
                break
            out.append(b.text)
            tokens += t
        return "\n\n".join(out)

    # T3: table_query (list / get / lookup / rank / diff)
    def table_query(
        self,
        action: str,
        *,
        paper_id: str | None = None,
        table_block_id: str | None = None,
        row_contains: str = "",
        col_contains: str = "",
        order: str = "desc",
        top_k: int = 5,
    ) -> dict[str, Any]:
        target_pids = [paper_id] if paper_id else self.allowed_paper_ids
        tables: list[dict[str, Any]] = []
        for pid in target_pids:
            doc = self._load_parsed(pid)
            if not doc:
                continue
            by_id = {b.id: b for b in doc.blocks}
            for b in doc.blocks:
                if b.type == BlockType.TABLE and b.table_cells:
                    cap = by_id.get(b.caption_block_id or "")
                    tables.append(
                        {
                            "table_id": b.id,
                            "paper_id": pid,
                            "caption": cap.text if cap else "",
                            "headers": b.table_cells[0] if b.table_cells else [],
                            "rows": b.table_cells,
                        }
                    )

        if action == "list":
            return {
                "tables": [
                    {"table_id": t["table_id"], "caption": t["caption"], "headers": t["headers"]}
                    for t in tables
                ]
            }

        target = next(
            (t for t in tables if (not table_block_id or t["table_id"] == table_block_id)),
            None,
        )
        if target is None:
            return {"error": "未找到匹配的表格。"}

        rows: list[list[str]] = target["rows"]
        headers = rows[0] if rows else []

        if action == "get":
            return {"table_id": target["table_id"], "rows": rows}

        if action == "lookup":
            col_idx = next(
                (i for i, h in enumerate(headers) if col_contains.lower() in h.lower()), -1
            )
            matches = []
            for r in rows[1:]:
                if not row_contains or any(row_contains.lower() in c.lower() for c in r):
                    val = r[col_idx] if 0 <= col_idx < len(r) else r
                    matches.append({"row": r[0] if r else "", "value": val})
            return {"table_id": target["table_id"], "matches": matches}

        if action == "rank":
            col_idx = next(
                (i for i, h in enumerate(headers) if col_contains.lower() in h.lower()), 1
            )
            scored = []
            for r in rows[1:]:
                if col_idx < len(r):
                    num = _parse_numeric(r[col_idx])
                    if num is not None:
                        scored.append({"row": r[0], "raw": r[col_idx], "value": num})
            scored.sort(key=lambda x: x["value"], reverse=(order != "asc"))
            return {"table_id": target["table_id"], "ranked": scored[:top_k]}

        return {"error": f"不支持的表格操作：{action}"}

    # T4: python_calc
    def python_calc(self, expression: str) -> dict[str, Any]:
        val = safe_python_calc(expression)
        return {"expression": expression, "result": val}

    # T5: inspect_figure
    def inspect_figure(self, paper_id: str, block_id: str, question: str) -> str:
        doc = self._load_parsed(paper_id)
        if not doc:
            return "论文未解析。"
        by_id = {b.id: b for b in doc.blocks}
        fig = by_id.get(block_id)
        if not fig or fig.type != BlockType.FIGURE:
            return "未找到指定图片块。"
        cap = by_id.get(fig.caption_block_id or "")
        cap_text = cap.text if cap else fig.text
        desc = fig.description or "（未配置 VLM_MODEL，已基于图注返回信息）"
        return f"图注：{cap_text}\n视觉描述：{desc}\n问题：{question}"

    # T6: lookup_external_ref
    def lookup_external_ref(self, query_or_doi: str) -> dict[str, Any]:
        if not self.settings.enable_external_ref_lookup:
            return {"source": "external_disabled", "message": "管理员已禁用外部文献查询。"}
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.get(
                    "https://api.crossref.org/works",
                    params={"query": query_or_doi, "rows": 1},
                )
                resp.raise_for_status()
                items = resp.json().get("message", {}).get("items", [])
                if not items:
                    return {"source": "external", "found": False}
                it = items[0]
                return {
                    "source": "external (未在当前文献库)",
                    "found": True,
                    "title": (it.get("title") or [""])[0],
                    "doi": it.get("DOI"),
                    "year": (it.get("issued", {}).get("date-parts") or [[None]])[0][0],
                }
        except Exception as exc:
            return {"source": "external", "found": False, "error": str(exc)}
