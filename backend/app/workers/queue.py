"""Lightweight DB-backed job queue with atomic claim, heartbeat, stale reclaim & backoff.

See specs/07-data-model-and-api.md §2 and docs/decisions/ADR-0005-lightweight-db-queue.md.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import CursorResult, or_, select, update
from sqlalchemy.orm import Session

from app.db.base import new_uuid7, utcnow
from app.db.models import JobORM, PaperORM
from app.domain.job import JobRecord, JobType

BACKOFF_SECONDS = (30, 120, 600)


class JobQueue:
    """Stateless queue operations over SQLAlchemy Session (SQLite & PostgreSQL safe)."""

    @staticmethod
    def enqueue(
        db: Session,
        job_type: JobType,
        payload: dict[str, object],
        *,
        priority: int = 0,
        max_attempts: int = 3,
    ) -> JobRecord:
        job = JobORM(
            id=new_uuid7(),
            type=job_type,
            payload=dict(payload),
            status="pending",
            priority=priority,
            attempts=0,
            max_attempts=max_attempts,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return JobRecord.model_validate(job)

    @staticmethod
    def claim_next(db: Session, worker_id: str) -> JobRecord | None:
        now = utcnow()
        dialect = db.bind.dialect.name if db.bind is not None else "sqlite"

        if dialect == "postgresql":
            stmt = (
                select(JobORM)
                .where(
                    JobORM.status == "pending",
                    or_(JobORM.run_after.is_(None), JobORM.run_after <= now),
                )
                .order_by(JobORM.priority.desc(), JobORM.created_at.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = db.scalar(stmt)
            if job is None:
                return None
            job.status = "running"
            job.locked_by = worker_id
            job.locked_at = now
            job.heartbeat_at = now
            job.attempts += 1
            db.commit()
            db.refresh(job)
            return JobRecord.model_validate(job)

        # SQLite optimistic atomic UPDATE loop
        for _ in range(10):
            candidate_id = db.scalar(
                select(JobORM.id)
                .where(
                    JobORM.status == "pending",
                    or_(JobORM.run_after.is_(None), JobORM.run_after <= now),
                )
                .order_by(JobORM.priority.desc(), JobORM.created_at.asc())
                .limit(1)
            )
            if candidate_id is None:
                return None

            res: CursorResult[object] = db.execute(
                update(JobORM)
                .where(JobORM.id == candidate_id, JobORM.status == "pending")
                .values(
                    status="running",
                    locked_by=worker_id,
                    locked_at=now,
                    heartbeat_at=now,
                    attempts=JobORM.attempts + 1,
                    updated_at=now,
                )
            )
            db.commit()
            if res.rowcount == 1:
                claimed = db.get(JobORM, candidate_id)
                if claimed is not None:
                    return JobRecord.model_validate(claimed)
        return None

    @staticmethod
    def heartbeat(db: Session, job_id: str, worker_id: str) -> bool:
        now = utcnow()
        res: CursorResult[object] = db.execute(
            update(JobORM)
            .where(
                JobORM.id == job_id,
                JobORM.status == "running",
                JobORM.locked_by == worker_id,
            )
            .values(heartbeat_at=now, updated_at=now)
        )
        db.commit()
        return res.rowcount == 1

    @staticmethod
    def reclaim_stale(db: Session, stale_timeout_s: float = 120.0) -> int:
        now = utcnow()
        cutoff = now - timedelta(seconds=stale_timeout_s)
        stale_jobs = db.scalars(
            select(JobORM).where(
                JobORM.status == "running",
                or_(JobORM.heartbeat_at.is_(None), JobORM.heartbeat_at < cutoff),
            )
        ).all()

        reclaimed = 0
        for job in stale_jobs:
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.error = "任务执行超时且已达到最大重试次数。"
                if job.type == "parse":
                    paper_id = str((job.payload or {}).get("paper_id", ""))
                    paper = db.get(PaperORM, paper_id) if paper_id else None
                    if paper is not None and paper.status in ("queued", "parsing", "indexing"):
                        paper.status = "failed"
                        paper.status_detail = "解析或索引超时"
                        paper.error_message = job.error
            else:
                job.status = "pending"
                job.locked_by = None
                job.locked_at = None
                job.heartbeat_at = None
                job.run_after = now
            reclaimed += 1

        if reclaimed > 0:
            db.commit()
        return reclaimed

    @staticmethod
    def mark_done(db: Session, job_id: str) -> None:
        now = utcnow()
        db.execute(
            update(JobORM)
            .where(JobORM.id == job_id)
            .values(status="done", error=None, updated_at=now)
        )
        db.commit()

    @staticmethod
    def mark_failed(db: Session, job_id: str, error_msg: str) -> None:
        job = db.get(JobORM, job_id)
        if job is None:
            return
        now = utcnow()
        job.error = error_msg[:2000]
        if job.attempts >= job.max_attempts:
            job.status = "failed"
        else:
            delay_idx = min(max(job.attempts - 1, 0), len(BACKOFF_SECONDS) - 1)
            job.status = "pending"
            job.locked_by = None
            job.locked_at = None
            job.heartbeat_at = None
            job.run_after = now + timedelta(seconds=BACKOFF_SECONDS[delay_idx])
        db.commit()
