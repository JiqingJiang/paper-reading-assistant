"""Research workflows application service: PaperCard, CompareTable, ReviewDraft, Notes, QuickAsk & Import."""

from __future__ import annotations

import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.llm.client import LLMClient
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import (
    CollectionPaperORM,
    ComparisonTableORM,
    NoteORM,
    PaperCardORM,
    PaperORM,
    ReviewDraftORM,
)
from app.domain.common import AppError
from app.domain.paper import PaperSummary
from app.domain.workflows import (
    CompareCellRegenerateRequest,
    CompareCellUpdateRequest,
    CompareCreateRequest,
    CompareTablePublic,
    NoteCreateRequest,
    NotePublic,
    NoteUpdateRequest,
    PaperCardPublic,
    PaperImportRequest,
    QuickAskRequest,
    QuickAskResponse,
    ReviewCreateRequest,
    ReviewDraftPublic,
    ReviewOutlineUpdateRequest,
)
from app.retrieval.pipeline import RetrievalPipeline, make_paper_short_name
from app.services.paper_service import PaperService
from app.workflows.citation_style.formatter import CitationMeta, format_bibliography
from app.workflows.exporters import (
    export_compare_csv,
    export_compare_markdown,
    export_compare_xlsx,
    export_review_docx,
    export_review_markdown,
)


class WorkflowService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        llm_client: LLMClient | None = None,
        retrieval: RetrievalPipeline | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.llm = llm_client or LLMClient(settings)
        self.retrieval = retrieval or RetrievalPipeline(settings, llm_client=self.llm)

    def _get_owned_papers(self, user_id: str, paper_ids: list[str]) -> list[PaperORM]:
        rows = list(
            self.db.scalars(
                select(PaperORM).where(PaperORM.user_id == user_id, PaperORM.id.in_(paper_ids))
            ).all()
        )
        if len(rows) != len(set(paper_ids)):
            raise AppError("PAPER_NOT_FOUND", "包含不存在或无权访问的论文。", 404)
        by_id = {r.id: r for r in rows}
        return [by_id[pid] for pid in paper_ids]

    # === FR-23: Paper Speed-Reading Card ===
    def get_or_generate_card(
        self, user_id: str, paper_id: str, *, force_regenerate: bool = False
    ) -> PaperCardPublic:
        paper = self._get_owned_papers(user_id, [paper_id])[0]
        existing = self.db.get(PaperCardORM, paper.id)
        if existing is not None and not force_regenerate:
            return PaperCardPublic.model_validate(existing)

        queries = {
            "one_liner": "本文的主要贡献 main contribution abstract",
            "problem": "研究动机与要解决的问题 problem motivation",
            "method": "提出的方法 模型结构 method architecture framework",
            "experiments": "数据集 基线 评价指标 dataset baseline metric",
            "conclusions": "实验结果与结论 result conclusion",
            "limitations": "limitations future work 局限 不足",
        }
        content: dict[str, Any] = {}
        for key, q in queries.items():
            res = self.retrieval.retrieve(
                self.db, user_id=user_id, query=q, paper_ids=[paper.id], top_k_single=2
            )
            if not res.evidences:
                content[key] = {
                    "text": "论文未明确说明" if key == "limitations" else "未检索到相关内容",
                    "citations": [],
                }
                continue

            top = res.evidences[0]
            if key == "limitations" and not re.search(
                r"(limit|future|weakness|shortcoming|局限|不足|未来)", top.chunk.text, re.I
            ):
                content[key] = {"text": "论文未明确说明", "citations": []}
                continue

            snippet = re.sub(r"\s+", " ", top.chunk.text.strip())[:160]
            content[key] = {
                "text": f"{snippet} [1]",
                "citations": [
                    {
                        "id": 1,
                        "chunk_id": top.chunk.id,
                        "paper_id": paper.id,
                        "page_start": top.chunk.page_start,
                        "snippet": snippet,
                    }
                ],
            }

        if existing is None:
            card = PaperCardORM(
                paper_id=paper.id,
                content=content,
                status="ready",
                prompt_version="card.v1",
            )
            self.db.add(card)
        else:
            existing.content = content
            existing.status = "ready"
            card = existing
        self.db.commit()
        self.db.refresh(card)
        return PaperCardPublic.model_validate(card)

    # === FR-20: Multi-paper Comparison Table ===
    def _extract_cell(self, user_id: str, paper: PaperORM, dimension: str) -> dict[str, Any]:
        query = f"{paper.title or paper.filename} {dimension}"
        res = self.retrieval.retrieve(
            self.db, user_id=user_id, query=query, paper_ids=[paper.id], top_k_single=2
        )
        if not res.evidences:
            return {"value": "未提及", "citations": [], "status": "empty"}
        top = res.evidences[0]
        if dimension == "局限" and not re.search(
            r"(limit|future|weakness|局限|不足)", top.chunk.text, re.I
        ):
            return {"value": "未提及", "citations": [], "status": "empty"}
        snippet = re.sub(r"\s+", " ", top.chunk.text.strip())[:100]
        return {
            "value": f"{snippet} [1]",
            "citations": [
                {
                    "id": 1,
                    "chunk_id": top.chunk.id,
                    "paper_id": paper.id,
                    "paper_short": make_paper_short_name(paper),
                    "page_start": top.chunk.page_start,
                }
            ],
            "status": "supported",
        }

    def list_compares(self, user_id: str) -> list[CompareTablePublic]:
        rows = self.db.scalars(
            select(ComparisonTableORM)
            .where(ComparisonTableORM.user_id == user_id)
            .order_by(ComparisonTableORM.created_at.desc())
        ).all()
        return [CompareTablePublic.model_validate(r) for r in rows]

    def create_compare(self, user_id: str, req: CompareCreateRequest) -> CompareTablePublic:
        papers = self._get_owned_papers(user_id, req.paper_ids)
        cells: dict[str, Any] = {}
        for p in papers:
            for dim in req.dimensions:
                cells[f"{p.id}::{dim}"] = self._extract_cell(user_id, p, dim)

        summary = (
            f"本次共对比 {len(papers)} 篇论文、{len(req.dimensions)} 个维度，"
            "每个非空单元格均附可溯源原文切片引用。"
        )
        tbl = ComparisonTableORM(
            id=new_uuid7(),
            user_id=user_id,
            title=req.title.strip() or "多篇论文对比表",
            paper_ids=req.paper_ids,
            dimensions=req.dimensions,
            cells=cells,
            summary=summary,
            status="ready",
        )
        self.db.add(tbl)
        self.db.commit()
        self.db.refresh(tbl)
        return CompareTablePublic.model_validate(tbl)

    def get_compare(self, user_id: str, compare_id: str) -> CompareTablePublic:
        tbl = self.db.scalar(
            select(ComparisonTableORM).where(
                ComparisonTableORM.id == compare_id,
                ComparisonTableORM.user_id == user_id,
            )
        )
        if tbl is None:
            raise AppError("COMPARE_NOT_FOUND", "未找到该对比表。", 404)
        return CompareTablePublic.model_validate(tbl)

    def update_compare_cell(
        self, user_id: str, compare_id: str, req: CompareCellUpdateRequest
    ) -> CompareTablePublic:
        tbl = self.db.scalar(
            select(ComparisonTableORM).where(
                ComparisonTableORM.id == compare_id,
                ComparisonTableORM.user_id == user_id,
            )
        )
        if tbl is None:
            raise AppError("COMPARE_NOT_FOUND", "未找到该对比表。", 404)
        cells = dict(tbl.cells or {})
        cells[f"{req.paper_id}::{req.dimension}"] = {
            "value": req.value,
            "citations": [],
            "status": "edited",
        }
        tbl.cells = cells
        self.db.commit()
        self.db.refresh(tbl)
        return CompareTablePublic.model_validate(tbl)

    def regenerate_compare_cell(
        self, user_id: str, compare_id: str, req: CompareCellRegenerateRequest
    ) -> CompareTablePublic:
        tbl = self.db.scalar(
            select(ComparisonTableORM).where(
                ComparisonTableORM.id == compare_id,
                ComparisonTableORM.user_id == user_id,
            )
        )
        if tbl is None:
            raise AppError("COMPARE_NOT_FOUND", "未找到该对比表。", 404)
        paper = self._get_owned_papers(user_id, [req.paper_id])[0]
        cells = dict(tbl.cells or {})
        cells[f"{req.paper_id}::{req.dimension}"] = self._extract_cell(
            user_id, paper, req.dimension
        )
        tbl.cells = cells
        self.db.commit()
        self.db.refresh(tbl)
        return CompareTablePublic.model_validate(tbl)

    def export_compare(self, user_id: str, compare_id: str, fmt: str) -> tuple[bytes, str, str]:
        tbl = self.get_compare(user_id, compare_id)
        papers = self._get_owned_papers(user_id, tbl.paper_ids)
        labels = [(p.id, make_paper_short_name(p)) for p in papers]
        if fmt == "csv":
            return (
                export_compare_csv(labels, tbl.dimensions, tbl.cells),
                "text/csv; charset=utf-8",
                f"compare-{compare_id[:8]}.csv",
            )
        if fmt == "xlsx":
            return (
                export_compare_xlsx(tbl.title, labels, tbl.dimensions, tbl.cells),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"compare-{compare_id[:8]}.xlsx",
            )
        md = export_compare_markdown(tbl.title, labels, tbl.dimensions, tbl.cells, tbl.summary)
        return md.encode("utf-8"), "text/markdown; charset=utf-8", f"compare-{compare_id[:8]}.md"

    # === FR-21: Literature Review Draft (Human-in-the-Loop Outline -> Sections -> Export) ===
    def list_reviews(self, user_id: str) -> list[ReviewDraftPublic]:
        rows = self.db.scalars(
            select(ReviewDraftORM)
            .where(ReviewDraftORM.user_id == user_id)
            .order_by(ReviewDraftORM.created_at.desc())
        ).all()
        return [ReviewDraftPublic.model_validate(r) for r in rows]

    def create_review(self, user_id: str, req: ReviewCreateRequest) -> ReviewDraftPublic:
        paper_ids = list(req.paper_ids)
        if req.collection_id and not paper_ids:
            paper_ids = list(
                self.db.scalars(
                    select(CollectionPaperORM.paper_id)
                    .join(PaperORM, PaperORM.id == CollectionPaperORM.paper_id)
                    .where(
                        CollectionPaperORM.collection_id == req.collection_id,
                        PaperORM.user_id == user_id,
                    )
                ).all()
            )
        if not paper_ids:
            paper_ids = list(
                self.db.scalars(
                    select(PaperORM.id).where(PaperORM.user_id == user_id).limit(10)
                ).all()
            )

        outline = [
            {"title": "1. 研究背景与问题演进", "paper_ids": paper_ids},
            {"title": "2. 核心方法与技术路线对比", "paper_ids": paper_ids},
            {"title": "3. 实验评估、现有局限与未来方向", "paper_ids": paper_ids},
        ]
        draft = ReviewDraftORM(
            id=new_uuid7(),
            user_id=user_id,
            collection_id=req.collection_id,
            topic=req.topic.strip(),
            outline=outline,
            sections=[],
            citation_style=req.citation_style,
            status="outline_pending",
        )
        self.db.add(draft)
        self.db.commit()
        self.db.refresh(draft)
        return ReviewDraftPublic.model_validate(draft)

    def get_review(self, user_id: str, review_id: str) -> ReviewDraftPublic:
        row = self.db.scalar(
            select(ReviewDraftORM).where(
                ReviewDraftORM.id == review_id,
                ReviewDraftORM.user_id == user_id,
            )
        )
        if row is None:
            raise AppError("REVIEW_NOT_FOUND", "未找到该综述草稿。", 404)
        return ReviewDraftPublic.model_validate(row)

    def update_review_outline(
        self, user_id: str, review_id: str, req: ReviewOutlineUpdateRequest
    ) -> ReviewDraftPublic:
        row = self.db.scalar(
            select(ReviewDraftORM).where(
                ReviewDraftORM.id == review_id,
                ReviewDraftORM.user_id == user_id,
            )
        )
        if row is None:
            raise AppError("REVIEW_NOT_FOUND", "未找到该综述草稿。", 404)
        row.outline = req.outline
        if req.citation_style:
            row.citation_style = req.citation_style
        row.status = "outline_confirmed"
        self.db.commit()
        self.db.refresh(row)
        return ReviewDraftPublic.model_validate(row)

    def generate_review_draft(self, user_id: str, review_id: str) -> ReviewDraftPublic:
        row = self.db.scalar(
            select(ReviewDraftORM).where(
                ReviewDraftORM.id == review_id,
                ReviewDraftORM.user_id == user_id,
            )
        )
        if row is None:
            raise AppError("REVIEW_NOT_FOUND", "未找到该综述草稿。", 404)

        sections: list[dict[str, Any]] = []
        for sec in row.outline or []:
            sec_title = str(sec.get("title", "小节"))
            pids = [str(x) for x in (sec.get("paper_ids") or [])]
            res = self.retrieval.retrieve(
                self.db,
                user_id=user_id,
                query=f"{row.topic} {sec_title}",
                paper_ids=pids,
                top_k_multi=4,
            )
            if not res.evidences:
                content = f"围绕「{sec_title}」，当前所选文献中暂无直接相关段落，请补充文献后重试。"
            else:
                parts = []
                for idx, ev in enumerate(res.evidences[:3], start=1):
                    snippet = re.sub(r"\s+", " ", ev.chunk.text.strip())[:180]
                    parts.append(f"{ev.paper_short} 指出：{snippet} [{idx}]。")
                content = "\n\n".join(parts)
            sections.append(
                {
                    "title": sec_title,
                    "content": content,
                    "paper_ids": list({e.chunk.paper_id for e in res.evidences}),
                }
            )
        row.sections = sections
        row.status = "ready"
        self.db.commit()
        self.db.refresh(row)
        return ReviewDraftPublic.model_validate(row)

    def export_review(
        self, user_id: str, review_id: str, fmt: str, style: str | None = None
    ) -> tuple[bytes, str, str]:
        draft = self.get_review(user_id, review_id)
        used_style = style or draft.citation_style or "gbt7714"
        all_pids: list[str] = []
        for sec in draft.sections:
            for pid in sec.get("paper_ids") or []:
                if pid not in all_pids:
                    all_pids.append(pid)
        papers = self._get_owned_papers(user_id, all_pids) if all_pids else []
        metas = [
            CitationMeta(
                authors=p.authors or [],
                title=p.title or p.filename,
                year=p.year,
                venue=p.venue,
                doi=p.doi,
            )
            for p in papers
        ]
        bib = format_bibliography(metas, style=used_style)
        if fmt == "docx":
            return (
                export_review_docx(draft.topic, draft.sections, bib),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                f"review-{review_id[:8]}.docx",
            )
        md = export_review_markdown(draft.topic, draft.sections, bib)
        return md.encode("utf-8"), "text/markdown; charset=utf-8", f"review-{review_id[:8]}.md"

    # === FR-22: Notes CRUD & Export ===
    def list_notes(
        self,
        user_id: str,
        *,
        paper_id: str | None = None,
        collection_id: str | None = None,
        q: str | None = None,
    ) -> list[NotePublic]:
        stmt = select(NoteORM).where(NoteORM.user_id == user_id)
        if paper_id:
            stmt = stmt.where(NoteORM.paper_id == paper_id)
        if collection_id:
            stmt = stmt.where(NoteORM.collection_id == collection_id)
        if q:
            stmt = stmt.where(NoteORM.content_md.ilike(f"%{q.strip()}%"))
        rows = self.db.scalars(stmt.order_by(NoteORM.created_at.desc())).all()
        return [NotePublic.model_validate(r) for r in rows]

    def create_note(self, user_id: str, req: NoteCreateRequest) -> NotePublic:
        if req.paper_id:
            self._get_owned_papers(user_id, [req.paper_id])
        note = NoteORM(
            id=new_uuid7(),
            user_id=user_id,
            paper_id=req.paper_id,
            collection_id=req.collection_id,
            source_type=req.source_type,
            source_ref=dict(req.source_ref),
            content_md=req.content_md,
            tags=list(req.tags),
        )
        self.db.add(note)
        self.db.commit()
        self.db.refresh(note)
        return NotePublic.model_validate(note)

    def update_note(self, user_id: str, note_id: str, req: NoteUpdateRequest) -> NotePublic:
        note = self.db.scalar(
            select(NoteORM).where(NoteORM.id == note_id, NoteORM.user_id == user_id)
        )
        if note is None:
            raise AppError("NOTE_NOT_FOUND", "未找到该笔记。", 404)
        fields = req.model_fields_set
        if req.content_md is not None:
            note.content_md = req.content_md
        if req.tags is not None:
            note.tags = req.tags
        if "paper_id" in fields:
            if req.paper_id:
                self._get_owned_papers(user_id, [req.paper_id])
            note.paper_id = req.paper_id
        if "collection_id" in fields:
            note.collection_id = req.collection_id
        if "source_ref" in fields and req.source_ref is not None:
            note.source_ref = dict(req.source_ref)
        self.db.commit()
        self.db.refresh(note)
        return NotePublic.model_validate(note)

    def delete_note(self, user_id: str, note_id: str) -> None:
        note = self.db.scalar(
            select(NoteORM).where(NoteORM.id == note_id, NoteORM.user_id == user_id)
        )
        if note is None:
            raise AppError("NOTE_NOT_FOUND", "未找到该笔记。", 404)
        self.db.delete(note)
        self.db.commit()

    def export_notes_markdown(self, user_id: str, paper_id: str | None = None) -> bytes:
        notes = self.list_notes(user_id, paper_id=paper_id)
        lines = ["# PaperLens 研究笔记", ""]
        for n in notes:
            tags_str = f"  `{'` `'.join(n.tags)}`" if n.tags else ""
            lines.append(f"## 笔记 ({n.source_type}){tags_str}")
            lines.append("")
            lines.append(n.content_md)
            lines.append("")
            lines.append("---")
            lines.append("")
        return "\n".join(lines).encode("utf-8")

    # === FR-17: Selection Quick Ask ===
    def quick_ask(self, user_id: str, req: QuickAskRequest) -> QuickAskResponse:
        self._get_owned_papers(user_id, [req.paper_id])
        if req.action == "translate":
            ans, _ = self.llm.chat_completion(
                [
                    {
                        "role": "system",
                        "content": "将以下学术论文片段准确翻译为中文，关键专业术语保留英文原文。",
                    },
                    {"role": "user", "content": req.text},
                ],
                max_tokens=500,
            )
            if not self.llm.is_configured:
                ans = f"【翻译预览】{req.text}"
            return QuickAskResponse(action="translate", answer=ans, evidences=[])

        scope_ids = [req.paper_id]
        if req.action == "related" and req.collection_id:
            col_pids = list(
                self.db.scalars(
                    select(CollectionPaperORM.paper_id).where(
                        CollectionPaperORM.collection_id == req.collection_id
                    )
                ).all()
            )
            if col_pids:
                scope_ids = col_pids

        res = self.retrieval.retrieve(
            self.db, user_id=user_id, query=req.text, paper_ids=scope_ids, top_k_single=3
        )
        evs = [
            {
                "id": e.evidence_id,
                "paper_id": e.chunk.paper_id,
                "paper_short": e.paper_short,
                "page_start": e.chunk.page_start,
                "snippet": e.chunk.text[:220],
            }
            for e in res.evidences
        ]
        if not res.evidences:
            return QuickAskResponse(
                action=req.action, answer="未找到相关上下文段落。", evidences=[]
            )
        summary = f"结合论文上下文解释：{res.evidences[0].chunk.text[:200]} [1]。"
        return QuickAskResponse(action=req.action, answer=summary, evidences=evs)

    # === FR-03(P1): arXiv / DOI Import ===
    def import_paper(self, user_id: str, req: PaperImportRequest) -> PaperSummary:
        if not req.arxiv_id and not req.doi:
            raise AppError("INVALID_IMPORT", "请提供 arXiv 编号或 DOI。", 400)

        pdf_url: str | None = None
        filename = "imported.pdf"
        if req.arxiv_id:
            clean_id = req.arxiv_id.strip().removeprefix("arXiv:")
            pdf_url = f"https://arxiv.org/pdf/{clean_id}.pdf"
            filename = f"arxiv_{clean_id.replace('/', '_')}.pdf"
        elif req.doi:
            # Query Unpaywall/Crossref metadata for OA PDF link
            clean_doi = req.doi.strip()
            try:
                with httpx.Client(timeout=12.0, follow_redirects=True) as client:
                    r = client.get(f"https://api.crossref.org/works/{clean_doi}")
                    r.raise_for_status()
                    links = r.json().get("message", {}).get("link") or []
                    for lk in links:
                        if "pdf" in str(lk.get("content-type", "")).lower():
                            pdf_url = str(lk.get("URL"))
                            break
            except Exception as exc:
                raise AppError("DOI_LOOKUP_FAILED", f"无法查询该 DOI：{exc}", 400) from exc
            if not pdf_url:
                raise AppError(
                    "NO_OA_PDF",
                    "未找到该 DOI 对应的开放获取 PDF 链接，请手动下载后上传。",
                    400,
                )
            filename = f"doi_{re.sub(r'[^A-Za-z0-9._-]', '_', clean_doi)}.pdf"

        assert pdf_url is not None
        try:
            with httpx.Client(timeout=30.0, follow_redirects=True) as client:
                resp = client.get(pdf_url)
                resp.raise_for_status()
                content = resp.content
        except Exception as exc:
            raise AppError("IMPORT_DOWNLOAD_FAILED", f"下载 PDF 失败：{exc}", 400) from exc

        paper_svc = PaperService(self.db, self.settings)
        results = paper_svc.upload_batch(user_id, [(filename, content)])
        item = results[0]
        if item.paper is None:
            raise AppError(
                item.error_code or "IMPORT_REJECTED",
                item.error_message or "导入的 PDF 未通过校验。",
                400,
            )
        return item.paper
