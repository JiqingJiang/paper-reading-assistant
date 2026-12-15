"""Domain models for zero-friction implicit telemetry and the data flywheel."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TelemetryEventType = Literal[
    "citation_click",
    "citation_flag_error",
    "answer_copy",
    "answer_save_note",
    "answer_regenerate",
    "refusal_override",
    "trace_expanded",
    "onboarding_sample_loaded",
    "onboarding_first_citation_jump",
]


class TelemetryEventIn(BaseModel):
    event_type: TelemetryEventType
    paper_id: str | None = Field(default=None, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)
    message_id: str | None = Field(default=None, max_length=64)
    citation_id: int | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class TelemetryBatchRequest(BaseModel):
    events: list[TelemetryEventIn] = Field(default_factory=list, max_length=50)


class TelemetryBatchResponse(BaseModel):
    accepted: int


class FlywheelCandidate(BaseModel):
    message_id: str
    session_id: str
    priority: Literal["high", "medium", "low"]
    reasons: list[str] = Field(default_factory=list)
    query_preview: str = ""
    verdicts_summary: dict[str, Any] = Field(default_factory=dict)
    feedback_rating: str | None = None
    already_in_eval: bool = False
    created_at: str = ""


class FlywheelOverviewResponse(BaseModel):
    window_days: int
    total_qa_messages: int
    total_telemetry_events: int
    event_counts: dict[str, int] = Field(default_factory=dict)
    implicit_positive_rate: float
    citation_click_rate: float
    citation_locate_rate: float
    citation_error_rate: float
    onboarding_completion_rate: float
    budget_hit_rate: float
    pending_badcase_count: int
    badcase_candidates: list[FlywheelCandidate] = Field(default_factory=list)


class FlywheelHarvestRequest(BaseModel):
    message_ids: list[str] = Field(default_factory=list, max_length=100)
    limit: int = Field(default=20, ge=1, le=100)


class FlywheelHarvestResponse(BaseModel):
    harvested_count: int
    dataset: str = "badcases"
    item_ids: list[str] = Field(default_factory=list)
