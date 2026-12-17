"""Agentic Research Engine domain models (specs/12-agentic-research.md §2).

Pure Pydantic — zero LangGraph types leak outside `app/agent/`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.chunk import RerankSource, RetrievedChunk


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


class AgentBudgetSnapshot(BaseModel):
    steps_used: int = 0
    max_steps: int = 0
    tokens_used: int = 0
    token_budget: int = 0
    elapsed_ms: int = 0
    timeout_s: int = 0
    termination_reason: Literal["sufficient", "max_steps", "token_budget", "timeout", "error"] = (
        "sufficient"
    )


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
    rerank_source: RerankSource = "none"
    tokens_used: int = 0
    elapsed_ms: int = 0
    budget_snapshot: AgentBudgetSnapshot | None = None
