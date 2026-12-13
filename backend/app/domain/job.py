"""Background job queue domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

JobType = Literal[
    "parse",
    "index",
    "card",
    "reindex_all",
    "eval_run",
    "compare",
    "review_section",
]

JobStatus = Literal["pending", "running", "done", "failed", "cancelled"]


class JobRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: JobType
    payload: dict[str, Any] = Field(default_factory=dict)
    status: JobStatus
    priority: int = 0
    attempts: int = 0
    max_attempts: int = 3
    locked_by: str | None = None
    locked_at: datetime | None = None
    heartbeat_at: datetime | None = None
    run_after: datetime | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
