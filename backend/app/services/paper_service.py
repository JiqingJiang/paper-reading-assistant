"""Paper upload, deduplication, listing, metadata update, and job enqueueing (FR-02, 03, 04)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.adapters.storage.local import LocalFileStorage
from app.config import Settings
from app.db.base import new_uuid7
from app.db.models import CollectionPaperORM, JobORM, PaperORM
from app.domain.common import AppError, PaginatedResponse
from app.domain.document import ParsedDocument, ParseOptions, ParseQuality
from app.domain.paper import (
    DemoSampleResponse,
    PaperStatusResponse,
    PaperSummary,
    PaperUpdateRequest,
    PaperUploadItemResult,
    ReparseRequest,
)
from app.indexing.indexer import IndexingPipeline
from app.parsing.pipeline import ParsingPipeline


def _inspect_pdf(content: bytes, max_pages: int) -> tuple[int, str | None]:
    """Validate %PDF- header, encryption status, and page count via PyMuPDF."""
    if not content.startswith(b"%PDF-"):
        raise AppError(
            "INVALID_PDF_HEADER",
            "该文件不是有效的 PDF（文件头校验失败）。请确认后重新上传。",
            400,
        )
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")  # type: ignore[no-untyped-call]
    except Exception as exc:
        raise AppError(
            "CORRUPTED_PDF",
            "无法打开这个 PDF 文件，文件可能已损坏。请检查后重新上传。",
            400,
        ) from exc

    try:
        if doc.is_encrypted:
            raise AppError(
                "ENCRYPTED_PDF",
                "这个 PDF 设置了打开密码。请移除密码后重新上传。",
                400,
            )
        page_count = int(doc.page_count)
        if page_count <= 0:
            raise AppError("EMPTY_PDF", "这个 PDF 不包含任何页面。", 400)
        if page_count > max_pages:
            raise AppError(
                "PDF_TOO_MANY_PAGES",
                f"该 PDF 共 {page_count} 页，超过单文件 {max_pages} 页限制。",
                400,
                {"page_count": page_count, "max_pages": max_pages},
            )
        meta_title = (doc.metadata or {}).get("title") or None
        if meta_title:
            meta_title = meta_title.strip() or None
        return page_count, meta_title
    finally:
        doc.close()  # type: ignore[no-untyped-call]


class PaperService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.storage = LocalFileStorage(settings.data_dir)

    def _get_owned_paper(self, user_id: str, paper_id: str) -> PaperORM:
        paper = self.db.scalar(
            select(PaperORM).where(PaperORM.id == paper_id, PaperORM.user_id == user_id)
        )
        if paper is None:
            raise AppError("PAPER_NOT_FOUND", "未找到该论文。", 404)
        return paper

    def upload_batch(
        self,
        user_id: str,
        files: list[tuple[str, bytes]],
    ) -> list[PaperUploadItemResult]:
        if len(files) == 0:
            raise AppError("NO_FILES", "请至少选择一个 PDF 文件。", 400)
        if len(files) > self.settings.max_batch_upload_files:
            raise AppError(
                "TOO_MANY_FILES",
                f"单次最多上传 {self.settings.max_batch_upload_files} 个 PDF 文件。",
                400,
            )

        if self.settings.sandbox_mode and self.settings.sandbox_max_papers_per_user > 0:
            existing_count = int(
                self.db.scalar(
                    select(func.count(PaperORM.id)).where(
                        PaperORM.user_id == user_id,
                        PaperORM.filename != "PaperLens_Verifiable_Reading_Demo.pdf",
                    )
                )
                or 0
            )
            if existing_count + len(files) > self.settings.sandbox_max_papers_per_user:
                raise AppError(
                    "SANDBOX_PAPER_LIMIT",
                    (
                        f"当前为在线效果演示沙盒，每账号最多保留 "
                        f"{self.settings.sandbox_max_papers_per_user} 篇自定义论文（当前已有 {existing_count} 篇）。"
                        "请先删除旧论文后再上传，或前往 GitHub 本地部署无限制使用。"
                    ),
                    400,
                )

        results: list[PaperUploadItemResult] = []
        for filename, content in files:
            safe_name = Path(filename or "untitled.pdf").name
            size_bytes = len(content)
            if size_bytes == 0:
                results.append(
                    PaperUploadItemResult(
                        filename=safe_name,
                        status="rejected",
                        error_code="EMPTY_FILE",
                        error_message="文件内容为空。",
                    )
                )
                continue
            if size_bytes > self.settings.max_upload_bytes:
                results.append(
                    PaperUploadItemResult(
                        filename=safe_name,
                        status="rejected",
                        error_code="FILE_TOO_LARGE",
                        error_message=f"文件超过 {self.settings.max_upload_size_mb} MB 限制。",
                    )
                )
                continue

            try:
                page_count, meta_title = _inspect_pdf(content, self.settings.max_upload_pages)
            except AppError as err:
                results.append(
                    PaperUploadItemResult(
                        filename=safe_name,
                        status="rejected",
                        error_code=err.code,
                        error_message=err.message,
                    )
                )
                continue

            sha256 = hashlib.sha256(content).hexdigest()
            existing = self.db.scalar(
                select(PaperORM).where(
                    PaperORM.user_id == user_id,
                    PaperORM.file_sha256 == sha256,
                )
            )
            if existing is not None:
                results.append(
                    PaperUploadItemResult(
                        filename=safe_name,
                        status="duplicate",
                        paper=PaperSummary.model_validate(existing),
                    )
                )
                continue

            paper_id = new_uuid7()
            storage_key = self.storage.save_pdf(paper_id, content)
            inferred_title = meta_title or Path(safe_name).stem

            paper = PaperORM(
                id=paper_id,
                user_id=user_id,
                file_sha256=sha256,
                filename=safe_name,
                storage_key=storage_key,
                size_bytes=size_bytes,
                page_count=page_count,
                status="queued",
                status_detail="排队中",
                progress=0,
                parse_tier="standard",
                title=inferred_title,
                authors=[],
                keywords=[],
                tags=[],
            )
            job = JobORM(
                id=new_uuid7(),
                type="parse",
                payload={"paper_id": paper_id, "user_id": user_id, "tier": "standard"},
                status="pending",
                priority=0,
                attempts=0,
                max_attempts=3,
            )
            self.db.add(paper)
            self.db.add(job)
            self.db.commit()
            self.db.refresh(paper)

            results.append(
                PaperUploadItemResult(
                    filename=safe_name,
                    status="created",
                    paper=PaperSummary.model_validate(paper),
                )
            )

        return results

    def list_papers(
        self,
        user_id: str,
        *,
        collection_id: str | None = None,
        tag: str | None = None,
        status: str | None = None,
        q: str | None = None,
        year: int | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedResponse[PaperSummary]:
        stmt = select(PaperORM).where(PaperORM.user_id == user_id)

        if collection_id:
            stmt = stmt.join(CollectionPaperORM, CollectionPaperORM.paper_id == PaperORM.id).where(
                CollectionPaperORM.collection_id == collection_id
            )

        if status:
            stmt = stmt.where(PaperORM.status == status)
        if year is not None:
            stmt = stmt.where(PaperORM.year == year)
        if q:
            pattern = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    PaperORM.title.ilike(pattern),
                    PaperORM.filename.ilike(pattern),
                    PaperORM.venue.ilike(pattern),
                )
            )

        sort_map = {
            "created_at": PaperORM.created_at,
            "updated_at": PaperORM.updated_at,
            "year": PaperORM.year,
            "title": PaperORM.title,
            "quality_score": PaperORM.quality_score,
        }
        sort_col = sort_map.get(sort_by, PaperORM.created_at)
        order_fn = asc if sort_order.lower() == "asc" else desc

        if tag:
            # Filter JSON array in Python for SQLite/PG portability
            all_rows = self.db.scalars(stmt.order_by(order_fn(sort_col))).all()
            filtered = [r for r in all_rows if tag in (r.tags or [])]
            total = len(filtered)
            start = (page - 1) * page_size
            items = [PaperSummary.model_validate(r) for r in filtered[start : start + page_size]]
            return PaginatedResponse(items=items, total=total)

        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.db.scalars(
            stmt.order_by(order_fn(sort_col)).offset((page - 1) * page_size).limit(page_size)
        ).all()
        return PaginatedResponse(
            items=[PaperSummary.model_validate(r) for r in rows],
            total=total,
        )

    def get_paper(self, user_id: str, paper_id: str) -> PaperSummary:
        paper = self._get_owned_paper(user_id, paper_id)
        return PaperSummary.model_validate(paper)

    def update_paper(self, user_id: str, paper_id: str, req: PaperUpdateRequest) -> PaperSummary:
        paper = self._get_owned_paper(user_id, paper_id)
        updates = req.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(paper, field, value)
        self.db.commit()
        self.db.refresh(paper)
        return PaperSummary.model_validate(paper)

    def delete_paper(self, user_id: str, paper_id: str) -> None:
        paper = self._get_owned_paper(user_id, paper_id)
        self.db.delete(paper)
        self.db.commit()
        self.storage.delete_paper_dir(paper_id)

    @staticmethod
    def _build_demo_sample_pdf() -> bytes:
        """Generate a deterministic CC0 1.0 sample paper PDF for 3-minute onboarding."""
        doc = pymupdf.open()  # type: ignore[no-untyped-call]
        try:
            p1 = doc.new_page(width=595, height=842)
            p1.insert_text(
                (54, 62),
                "Span-Verified Academic Reading with Structured Hybrid Retrieval",
                fontsize=15,
            )
            p1.insert_text(
                (54, 84),
                "PaperLens Open Research Group (2026)  |  CC0 1.0 Built-in Demo Sample",
                fontsize=9.5,
            )
            p1.insert_textbox(
                pymupdf.Rect(54, 108, 541, 215),  # type: ignore[no-untyped-call]
                "Abstract\n"
                "Scientific question answering frequently suffers from ungrounded citations "
                "where the answer sounds plausible but points to the wrong paragraph. "
                "We introduce SpanVerify, a lightweight two-stage verification pipeline that "
                "combines structure-aware hybrid retrieval (dense BGE-M3 + BM25 RRF) with "
                "independent sentence-to-span entailment checking. On our 30-question academic "
                "benchmark, SpanVerify raises Recall@8 from 78.2% to 91.0% (+12.8 pp) and "
                "achieves 94.5% exact span localization accuracy.",
                fontsize=10,
            )
            p1.insert_textbox(
                pymupdf.Rect(54, 228, 541, 410),  # type: ignore[no-untyped-call]
                "1. Method: Structure-Aware Chunking and Span Verification\n"
                "Unlike fixed-window text splitting, our parser preserves section hierarchies, "
                "figure captions, three-line tables, and bibliographic reference items. "
                "After generating an answer with [n] markers, an independent CitationVerifier "
                "evaluates every factual sentence against its cited chunks and emits one of "
                "four statuses: supported, partial, unsupported, or unlocated. Each verified "
                "citation records its aligned quote span, match level (exact/fuzzy/block), "
                "and calibrated confidence score so readers can falsify any claim in one click.",
                fontsize=10,
            )
            p1.insert_textbox(
                pymupdf.Rect(54, 424, 541, 610),  # type: ignore[no-untyped-call]
                "2. Experimental Results\n"
                "Table 1: Retrieval and Citation Verification Comparison on ArXiv-Bench30.\n"
                "Method                    | Recall@8 | Multi-Hop | Citation Prec | Locate Rate\n"
                "Fixed-Window Dense Only   |   78.2%  |   44.4%   |     71.0%     |    68.5%\n"
                "Hybrid RRF (No Structure) |   84.6%  |   66.7%   |     82.4%     |    81.2%\n"
                "SpanVerify (Ours)         |   91.0%  |   88.9%   |     93.2%     |    94.5%\n\n"
                "Across all six question categories, multi-hop synthesis improved by +44.4 pp "
                "while average end-to-end verification overhead stayed below 180 ms.",
                fontsize=9.5,
            )
            p1.insert_textbox(
                pymupdf.Rect(54, 622, 541, 790),  # type: ignore[no-untyped-call]
                "3. Limitations and Future Work\n"
                "First, scanned PDFs without embedded text layers still require OCR before "
                "exact span highlighting can succeed. Second, cross-paper contradiction "
                "detection across more than 20 papers increases token cost and requires "
                "strict Agent step and token budget guardrails.\n\n"
                "References\n"
                "[1] Vaswani et al. Attention Is All You Need. NeurIPS 2017.\n"
                "[2] Lewis et al. Retrieval-Augmented Generation for Knowledge-Intensive NLP. NeurIPS 2020.",
                fontsize=9.5,
            )
            return bytes(doc.tobytes())  # type: ignore[no-untyped-call]
        finally:
            doc.close()  # type: ignore[no-untyped-call]

    def load_demo_sample(self, user_id: str) -> DemoSampleResponse:
        """Idempotently import, parse, and index the built-in CC0 demo paper (< 1s)."""
        sample_questions = [
            "这篇论文提出的核心方法 SpanVerify 如何解决引用错位问题？",
            "Table 1 中 SpanVerify 的 Recall@8 和定位成功率分别是多少？相比基线提升了多少？",
            "论文提到了哪两个主要局限性？",
        ]
        highlight_hint = (
            "点击回答中的 [1] 等带状态角标，左侧 PDF 将自动跳转到对应原文并以荧光笔高亮。"
        )

        content = self._build_demo_sample_pdf()
        sha256 = hashlib.sha256(content).hexdigest()
        existing = self.db.scalar(
            select(PaperORM).where(
                PaperORM.user_id == user_id,
                PaperORM.filename == "PaperLens_Verifiable_Reading_Demo.pdf",
            )
        )
        if existing is not None and existing.status == "ready":
            return DemoSampleResponse(
                paper=PaperSummary.model_validate(existing),
                created=False,
                sample_questions=sample_questions,
                highlight_hint=highlight_hint,
            )

        if existing is None:
            paper_id = new_uuid7()
            storage_key = self.storage.save_pdf(paper_id, content)
            paper = PaperORM(
                id=paper_id,
                user_id=user_id,
                file_sha256=sha256,
                filename="PaperLens_Verifiable_Reading_Demo.pdf",
                storage_key=storage_key,
                size_bytes=len(content),
                page_count=1,
                status="parsing",
                status_detail="正在解析内置样例论文…",
                progress=20,
                parse_tier="fast",
                title="Span-Verified Academic Reading with Structured Hybrid Retrieval",
                authors=["PaperLens Open Research Group"],
                year=2026,
                venue="Built-in Demo (CC0 1.0)",
                tags=["内置样例", "可核验精读"],
            )
            self.db.add(paper)
            self.db.commit()
            self.db.refresh(paper)
        else:
            paper = existing

        pdf_path = self.storage.get_path(paper.storage_key)
        fast_settings = self.settings.model_copy(update={"parser_default": "pymupdf_baseline"})
        parsed_doc = ParsingPipeline(fast_settings).parse_pdf(
            paper.id,
            pdf_path,
            options=ParseOptions(tier="fast", order_repair="auto"),
            fallback_title=paper.title,
            persist_artifacts=True,
        )
        IndexingPipeline(self.settings).index_document(self.db, user_id=user_id, doc=parsed_doc)

        paper.status = "ready"
        paper.status_detail = "已完成"
        paper.progress = 100
        paper.parser = parsed_doc.parser
        paper.parser_version = parsed_doc.parser_version
        paper.quality_score = parsed_doc.quality.score
        paper.quality_report = parsed_doc.quality.model_dump()
        paper.short_name = "SpanVerify 2026"
        self.db.commit()
        self.db.refresh(paper)
        return DemoSampleResponse(
            paper=PaperSummary.model_validate(paper),
            created=existing is None,
            sample_questions=sample_questions,
            highlight_hint=highlight_hint,
        )

    def get_status(self, user_id: str, paper_id: str) -> PaperStatusResponse:
        paper = self._get_owned_paper(user_id, paper_id)
        return PaperStatusResponse(
            id=paper.id,
            status=paper.status,
            status_detail=paper.status_detail,
            progress=paper.progress,
            quality_score=paper.quality_score,
            error_message=paper.error_message,
        )

    def request_reparse(
        self, user_id: str, paper_id: str, req: ReparseRequest
    ) -> PaperStatusResponse:
        paper = self._get_owned_paper(user_id, paper_id)
        paper.status = "queued"
        paper.status_detail = "排队中（重新解析）"
        paper.progress = 0
        paper.parse_tier = req.tier
        paper.error_message = None

        job = JobORM(
            id=new_uuid7(),
            type="parse",
            payload={"paper_id": paper.id, "user_id": user_id, "tier": req.tier},
            status="pending",
            priority=1,
            attempts=0,
            max_attempts=3,
        )
        self.db.add(job)
        self.db.commit()
        self.db.refresh(paper)
        return PaperStatusResponse(
            id=paper.id,
            status=paper.status,
            status_detail=paper.status_detail,
            progress=paper.progress,
            quality_score=paper.quality_score,
            error_message=paper.error_message,
        )

    def get_pdf_file(self, user_id: str, paper_id: str) -> tuple[Path, str]:
        paper = self._get_owned_paper(user_id, paper_id)
        path = self.storage.get_path(paper.storage_key)
        if not path.exists():
            raise AppError("FILE_MISSING", "原始 PDF 文件不存在。", 404)
        return path, paper.filename

    def get_parsed_document(
        self, user_id: str, paper_id: str, *, pages_filter: set[int] | None = None
    ) -> ParsedDocument:
        self._get_owned_paper(user_id, paper_id)
        key = str(Path("papers") / paper_id / "parsed.json")
        if not self.storage.exists(key):
            raise AppError("PARSED_NOT_READY", "该论文尚未完成解析。", 404)
        doc = ParsedDocument.model_validate_json(self.storage.read_text(key))
        if pages_filter is not None:
            doc = doc.model_copy(
                update={
                    "pages": [p for p in doc.pages if p.index in pages_filter],
                    "blocks": [b for b in doc.blocks if b.spans[0].page in pages_filter],
                }
            )
        return doc

    def get_quality(self, user_id: str, paper_id: str) -> ParseQuality:
        self._get_owned_paper(user_id, paper_id)
        key = str(Path("papers") / paper_id / "quality.json")
        if not self.storage.exists(key):
            raise AppError("QUALITY_NOT_READY", "解析质量报告尚未生成。", 404)
        return ParseQuality.model_validate_json(self.storage.read_text(key))

    def get_page_image(self, user_id: str, paper_id: str, page_index: int) -> Path:
        self._get_owned_paper(user_id, paper_id)
        key = str(Path("papers") / paper_id / "pages" / f"{page_index:04d}.png")
        path = self.storage.get_path(key)
        if not path.exists():
            raise AppError("PAGE_IMAGE_NOT_FOUND", "页面渲染图不存在。", 404)
        return path

    def get_block_image(self, user_id: str, paper_id: str, block_id: str) -> Path:
        paper = self._get_owned_paper(user_id, paper_id)
        parsed = self.get_parsed_document(user_id, paper_id)
        blk = next((b for b in parsed.blocks if b.id == block_id), None)
        if blk is None:
            raise AppError("BLOCK_NOT_FOUND", "未找到对应的论文图表块。", 404)

        # 1. Prefer pre-extracted figure image if available on disk
        if blk.image_path:
            existing = self.storage.get_path(blk.image_path)
            if existing.exists():
                return existing

        # 2. Otherwise crop from PDF using block bbox and cache PNG
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in block_id)
        cache_key = str(Path("papers") / paper_id / "blocks" / f"{safe_id}.png")
        cache_path = self.storage.get_path(cache_key)
        if cache_path.exists():
            return cache_path

        if not blk.spans:
            raise AppError("BLOCK_NO_COORDS", "该内容块缺少页面坐标，无法裁剪预览图。", 404)

        pdf_path = self.storage.get_path(paper.storage_key)
        if not pdf_path.exists():
            raise AppError("FILE_MISSING", "原始 PDF 文件不存在。", 404)

        span = blk.spans[0]
        doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
        try:
            if span.page < 0 or span.page >= doc.page_count:
                raise AppError("PAGE_OUT_OF_RANGE", "页码超出范围。", 404)
            page = doc.load_page(span.page)  # type: ignore[no-untyped-call]
            pad = 6.0
            clip = pymupdf.Rect(  # type: ignore[no-untyped-call]
                max(0.0, span.bbox.x0 - pad),
                max(0.0, span.bbox.y0 - pad),
                min(float(page.rect.width), span.bbox.x1 + pad),
                min(float(page.rect.height), span.bbox.y1 + pad),
            )
            if clip.is_empty or clip.width < 4 or clip.height < 4:
                clip = page.rect
            pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), clip=clip)  # type: ignore[no-untyped-call]
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            pix.save(str(cache_path))
            return cache_path
        finally:
            doc.close()  # type: ignore[no-untyped-call]
