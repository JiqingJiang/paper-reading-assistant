"""Background worker loop (embedded thread or standalone process).

Must NOT import `app.api.*` (enforced by tests/test_architecture_rules.py).
"""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.storage.local import LocalFileStorage
from app.adapters.vectorstore.qdrant_store import QdrantVectorStore
from app.config import Settings, get_settings
from app.db.base import new_uuid7
from app.db.models import PaperORM, ReferenceORM
from app.db.session import get_session_factory
from app.domain.document import ParseOptions
from app.domain.job import JobRecord
from app.indexing.indexer import IndexingPipeline
from app.parsing.pipeline import ParsingPipeline
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

JobHandler = Callable[[Session, JobRecord], None]


def build_default_handlers(settings: Settings) -> dict[str, JobHandler]:
    storage = LocalFileStorage(settings.data_dir)
    _pipeline: ParsingPipeline | None = None
    _indexer: IndexingPipeline | None = None

    def _get_pipeline() -> ParsingPipeline:
        nonlocal _pipeline
        if _pipeline is None:
            _pipeline = ParsingPipeline(settings)
        return _pipeline

    def _get_indexer() -> IndexingPipeline:
        nonlocal _indexer
        if _indexer is None:
            _indexer = IndexingPipeline(settings)
        return _indexer

    def handle_parse(db: Session, job: JobRecord) -> None:
        pipeline = _get_pipeline()
        indexer = _get_indexer()
        paper_id = str(job.payload.get("paper_id", ""))
        paper = db.get(PaperORM, paper_id)
        if paper is None:
            return

        pdf_path = storage.get_path(paper.storage_key)
        if not pdf_path.exists():
            paper.status = "failed"
            paper.error_message = "原始 PDF 文件缺失，请重新上传。"
            db.commit()
            return

        tier = str(job.payload.get("tier", paper.parse_tier or "standard"))
        paper.status = "parsing"
        paper.status_detail = f"正在识别版面（第 0/{max(1, paper.page_count)} 页）"
        paper.progress = 5
        paper.error_message = None
        db.commit()

        def on_progress(done_pages: int, total_pages: int) -> None:
            pct = min(85, max(5, int(done_pages / max(1, total_pages) * 80) + 5))
            paper.progress = pct
            paper.status_detail = f"正在识别版面（第 {done_pages}/{total_pages} 页）"
            db.commit()

        try:
            opts = ParseOptions(
                tier=tier
                if tier in {"fast", "standard", "high", "accurate", "baseline"}
                else "standard",  # type: ignore[arg-type]
                order_repair=settings.order_repair,
            )
            parsed = pipeline.parse_pdf(
                paper_id,
                pdf_path,
                options=opts,
                fallback_title=paper.title or Path(paper.filename).stem,
                progress=on_progress,
                persist_artifacts=True,
            )

            paper.parser = parsed.parser
            paper.parser_version = parsed.parser_version
            paper.page_count = len(parsed.pages) or paper.page_count
            paper.quality_score = parsed.quality.score
            paper.quality_report = parsed.quality.model_dump()

            meta = parsed.metadata
            if meta.title:
                paper.title = meta.title
            if meta.title_alt:
                paper.title_alt = meta.title_alt
            if meta.authors:
                paper.authors = meta.authors
            if meta.year:
                paper.year = meta.year
            if meta.venue:
                paper.venue = meta.venue
            if meta.doi:
                paper.doi = meta.doi
            if meta.arxiv_id:
                paper.arxiv_id = meta.arxiv_id
            if meta.abstract:
                paper.abstract = meta.abstract
            if meta.keywords:
                paper.keywords = meta.keywords
            paper.lang = meta.lang

            # Idempotently replace references
            db.execute(delete(ReferenceORM).where(ReferenceORM.paper_id == paper.id))
            for ref in parsed.references:
                db.add(
                    ReferenceORM(
                        id=new_uuid7(),
                        paper_id=paper.id,
                        seq=ref.seq,
                        raw_text=ref.raw_text,
                        parsed=ref.model_dump(),
                    )
                )

            paper.status = "indexing"
            paper.status_detail = "正在建立结构感知索引"
            paper.progress = 88
            db.commit()

            chunks = indexer.index_document(db, user_id=paper.user_id, doc=parsed)
            if chunks:
                paper.index_version = chunks[0].index_version

            paper.status = "ready"
            paper.status_detail = "可研读"
            paper.progress = 100
            db.commit()
        except Exception as exc:
            db.rollback()
            fresh_paper = db.get(PaperORM, paper_id)
            if fresh_paper is not None:
                fresh_paper.status = "failed"
                fresh_paper.status_detail = "解析或索引失败"
                fresh_paper.error_message = str(exc)[:1000]
                db.commit()
            raise

    return {"parse": handle_parse}


class WorkerRunner:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        *,
        worker_id: str | None = None,
        handlers: dict[str, JobHandler] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        default_id = f"{socket.gethostname()}-{os.getpid()}-{threading.get_ident()}"
        self.worker_id = worker_id or default_id
        self.handlers: dict[str, JobHandler] = (
            handlers if handlers is not None else build_default_handlers(settings)
        )
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sandbox_cleanup: float = 0.0

    def cleanup_expired_sandbox_papers(self) -> int:
        if not self.settings.sandbox_mode or self.settings.sandbox_retention_hours <= 0:
            return 0
        cutoff = datetime.now(UTC) - timedelta(hours=self.settings.sandbox_retention_hours)
        storage = LocalFileStorage(self.settings.data_dir)
        vector_store: QdrantVectorStore | None = None
        removed = 0
        with self.session_factory() as db:
            papers = list(
                db.scalars(
                    select(PaperORM).where(
                        PaperORM.filename != "PaperLens_Verifiable_Reading_Demo.pdf"
                    )
                )
            )
            expired = []
            for p in papers:
                created = p.created_at
                if created.tzinfo is None:
                    created = created.replace(tzinfo=UTC)
                if created < cutoff:
                    expired.append(p)
            if not expired:
                return 0
            try:
                vector_store = QdrantVectorStore(self.settings)
            except Exception:
                logger.warning("worker.sandbox_cleanup_qdrant_init_failed")
            for p in expired:
                pid, uid = p.id, p.user_id
                if vector_store is not None:
                    try:
                        vector_store.delete_paper(user_id=uid, paper_id=pid)
                    except Exception:
                        logger.warning("worker.sandbox_cleanup_vector_failed", paper_id=pid)
                db.delete(p)
                db.commit()
                try:
                    storage.delete_paper_dir(pid)
                except Exception:
                    logger.warning("worker.sandbox_cleanup_file_failed", paper_id=pid)
                removed += 1
        if removed:
            logger.info(
                "worker.sandbox_cleanup_done",
                removed=removed,
                retention_hours=self.settings.sandbox_retention_hours,
            )
        return removed

    def process_one(self) -> bool:
        with self.session_factory() as db:
            JobQueue.reclaim_stale(db, self.settings.worker_stale_timeout_s)
            job = JobQueue.claim_next(db, self.worker_id)
            if job is None:
                return False

            handler = self.handlers.get(job.type)
            if handler is None:
                JobQueue.mark_failed(db, job.id, f"未注册的任务类型: {job.type}")
                return True

            hb_stop = threading.Event()

            def _heartbeat_loop() -> None:
                while not hb_stop.wait(self.settings.worker_heartbeat_interval_s):
                    try:
                        with self.session_factory() as hb_db:
                            JobQueue.heartbeat(hb_db, job.id, self.worker_id)
                    except Exception:
                        logger.warning("worker.heartbeat_error", job_id=job.id)

            hb_thread = threading.Thread(target=_heartbeat_loop, daemon=True)
            hb_thread.start()
            try:
                handler(db, job)
                JobQueue.mark_done(db, job.id)
                logger.info("worker.job_done", job_id=job.id, job_type=job.type)
            except Exception as exc:
                db.rollback()
                logger.exception("worker.job_failed", job_id=job.id, job_type=job.type)
                JobQueue.mark_failed(db, job.id, str(exc))
            finally:
                hb_stop.set()
                hb_thread.join(timeout=1.0)
            return True

    def run_forever(self) -> None:
        logger.info("worker.started", worker_id=self.worker_id)
        while not self._stop_event.is_set():
            if self.settings.sandbox_mode and self.settings.sandbox_retention_hours > 0:
                now_mono = time.monotonic()
                if (
                    now_mono - self._last_sandbox_cleanup >= 600.0
                    or self._last_sandbox_cleanup == 0.0
                ):
                    self._last_sandbox_cleanup = now_mono
                    try:
                        self.cleanup_expired_sandbox_papers()
                    except Exception:
                        logger.exception("worker.sandbox_cleanup_error", worker_id=self.worker_id)
            try:
                did_work = self.process_one()
            except Exception:
                logger.exception("worker.loop_error", worker_id=self.worker_id)
                did_work = False
            if not did_work:
                self._stop_event.wait(self.settings.worker_poll_interval_s)
        logger.info("worker.stopped", worker_id=self.worker_id)

    def start_background(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self.run_forever,
            name=f"paperlens-worker-{self.worker_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None


def main() -> None:
    settings = get_settings()
    runner = WorkerRunner(get_session_factory(), settings)
    try:
        runner.run_forever()
    except KeyboardInterrupt:
        runner.stop()
        time.sleep(0.1)


if __name__ == "__main__":
    main()
