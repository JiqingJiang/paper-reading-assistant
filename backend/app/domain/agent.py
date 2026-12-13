"""Agentic Research Engine domain models (specs/12-agentic-research.md §2).

Pure Pydantic — zero LangGraph types leak outside `app/agent/`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.chunk import RetrievedChunk


class AgentStep(BaseModel):
    step_no: int
    thought: str
    tool_name: str
    tool_args: dict[str, Any] = Field(default_factory=dict)
    observation_summary: str = ""
    new_chunk_ids: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    status: Literal["ok", "empty", "error"] = "ok"


class AgentPlan(BaseModel):
    mode: Literal["fast_rag", "agentic"]
    sub_questions: list[str] = Field(default_factory=list)
    reason: str = ""


class AgentRunResult(BaseModel):
    mode: Literal["fast_rag", "agentic"]
    sub_questions: list[str] = Field(default_factory=list)
    steps: list[AgentStep] = Field(default_factory=list)
    evidences: list[RetrievedChunk] = Field(default_factory=list)
    extra_observations: list[str] = Field(default_factory=list)
    termination_reason: Literal["sufficient", "max_steps", "token_budget", "timeout", "error"] = (
        "sufficient"
    )
    max_score: float = 0.0
