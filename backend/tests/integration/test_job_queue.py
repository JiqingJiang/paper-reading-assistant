"""Concurrency and stale-heartbeat recovery tests for the DB job queue (specs/07 §5)."""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from pathlib import Path

from sqlalchemy import update

from app.config import Settings
from app.db.base import utcnow
from app.db.models import JobORM
from app.db.session import get_session_factory, init_db_engine, reset_db_engine
from app.domain.job import JobRecord
from app.workers.main import WorkerRunner
from app.workers.queue import JobQueue
from tests.conftest import run_alembic_upgrade


def test_3_concurrent_workers_claim_10_jobs_exactly_once(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'queue.db'}"
    run_alembic_upgrade(db_url)
    settings = Settings(
        app_env="test",
        app_embedded_worker=False,
        database_url=db_url,
        data_dir=tmp_path / "data",
        worker_poll_interval_s=0.05,
        worker_heartbeat_interval_s=0.2,
    )
    init_db_engine(settings)

    try:
        factory = get_session_factory()
        with factory() as db:
            job_ids = [JobQueue.enqueue(db, "parse", {"index": i}).id for i in range(10)]

        executed: list[str] = []
        lock = threading.Lock()

        def handler(_db, job: JobRecord) -> None:  # type: ignore[no-untyped-def]
            time.sleep(0.03)
            with lock:
                executed.append(job.id)

        def worker_fn(idx: int) -> None:
            runner = WorkerRunner(
                factory,
                settings,
                worker_id=f"worker-{idx}",
                handlers={"parse": handler},
            )
            while runner.process_one():
                pass

        threads = [threading.Thread(target=worker_fn, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        assert len(executed) == 10
        assert set(executed) == set(job_ids)
    finally:
        reset_db_engine()


def test_stale_running_job_reclaimed_after_heartbeat_timeout(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'stale.db'}"
    run_alembic_upgrade(db_url)
    settings = Settings(
        app_env="test",
        app_embedded_worker=False,
        database_url=db_url,
        data_dir=tmp_path / "data",
        worker_stale_timeout_s=120.0,
    )
    init_db_engine(settings)

    try:
        factory = get_session_factory()
        with factory() as db:
            job = JobQueue.enqueue(db, "parse", {"paper_id": "p-1"})
            claimed = JobQueue.claim_next(db, "dead-worker-1")
            assert claimed is not None
            assert claimed.id == job.id

            # Simulate worker crash: backdate heartbeat by 5 minutes
            old_hb = utcnow() - timedelta(minutes=5)
            db.execute(update(JobORM).where(JobORM.id == job.id).values(heartbeat_at=old_hb))
            db.commit()

            reclaimed = JobQueue.reclaim_stale(db, stale_timeout_s=120.0)
            assert reclaimed == 1

            # New worker can now claim it
            reclaimed_job = JobQueue.claim_next(db, "alive-worker-2")
            assert reclaimed_job is not None
            assert reclaimed_job.id == job.id
            assert reclaimed_job.locked_by == "alive-worker-2"
            assert reclaimed_job.attempts == 2
    finally:
        reset_db_engine()
