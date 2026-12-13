"""Background worker loop (embedded thread or standalone process).

Must NOT import `app.api.*` (enforced by tests/test_architecture_rules.py).
"""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Callable

import structlog
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db.models import PaperORM
from app.db.session import get_session_factory
from app.domain.job import JobRecord
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

JobHandler = Callable[[Session, JobRecord], None]


def _default_parse_handler(db: Session, job: JobRecord) -> None:
    """M1 skeleton handler; replaced by MinerU + indexing pipeline in M2/M3."""
    paper_id = str(job.payload.get("paper_id", ""))
    paper = db.get(PaperORM, paper_id)
    if paper is None:
        return
    paper.status = "parsing"
    paper.status_detail = f"正在识别版面（第 1/{max(1, paper.page_count)} 页）"
    paper.progress = 50
    db.commit()

    paper.status = "ready"
    paper.status_detail = "已完成（M1 骨架）"
    paper.progress = 100
    paper.parser = "skeleton"
    paper.parser_version = "0.2.0"
    db.commit()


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
        self.handlers: dict[str, JobHandler] = handlers or {"parse": _default_parse_handler}
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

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
                logger.exception("worker.job_failed", job_id=job.id, job_type=job.type)
                JobQueue.mark_failed(db, job.id, str(exc))
            finally:
                hb_stop.set()
                hb_thread.join(timeout=1.0)
            return True

    def run_forever(self) -> None:
        logger.info("worker.started", worker_id=self.worker_id)
        while not self._stop_event.is_set():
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
