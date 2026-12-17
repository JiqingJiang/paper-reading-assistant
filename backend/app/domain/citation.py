"""Citation, verification, and chat domain models (specs/05 §3 & specs/07 §3)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.document import Span

MatchLevel = Literal["exact", "fuzzy", "block", "none"]
LocateStatus = Literal["located", "fallback_block", "unlocated"]
VerdictLabel = Literal[
    "supported", "partial", "unsupported", "uncited", "unverified", "not_required"
]
VerificationMethod = Literal["llm_judge", "lexical_entailment", "rule"]
CitationErrorCategory = Literal[
    "wrong_span", "unsupported_claim", "unlocated", "wrong_paper", "other"
]


class Citation(BaseModel):
    id: int  # 1-based [n]
    chunk_id: str
    paper_id: str
    paper_short: str
    kind: Literal["text", "abstract", "table", "figure", "equation_context"] = "text"
    asset_block_id: str | None = None
    table_md: str | None = None
    section_path: list[str] = Field(default_factory=list)
    page_start: int = 0
    snippet: str = ""
    highlights: list[Span] = Field(default_factory=list)
    match_level: MatchLevel = "block"
    locate_status: LocateStatus = "fallback_block"
    verdict_label: VerdictLabel = "unverified"
    confidence: float = 0.0
    aligned_quote: str = ""
    failure_reason: str | None = None


class AnswerSentence(BaseModel):
    idx: int
    text: str
    citation_ids: list[int] = Field(default_factory=list)
    is_factual: bool = True
    block_idx: int = 0


class SentenceVerdict(BaseModel):
    sentence_idx: int
    label: VerdictLabel
    quotes: list[dict[str, Any]] = Field(default_factory=list)
    reason: str | None = None
    confidence: float = 0.0
    verification_method: VerificationMethod = "lexical_entailment"


class ChatSessionCreateRequest(BaseModel):
    title: str = Field(default="新对话", max_length=255)
    scope_type: Literal["paper", "collection", "custom", "library", "notes"] = "paper"
    scope_ids: list[str] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)


class ChatSessionUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    scope_type: Literal["paper", "collection", "custom", "library", "notes"] | None = None
    scope_ids: list[str] | None = None
    settings: dict[str, Any] | None = None


class ChatSessionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    title: str
    scope_type: str
    scope_ids: list[str] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    mode: Literal["auto", "fast", "agentic"] | None = None
    reasoning_mode: Literal["grounded", "exploratory"] = "grounded"
    strict: bool = False
    allow_general_knowledge: bool = False
    methodology_id: str | None = None
    provider_id: str | None = None
    model: str | None = None
    thinking_depth: Literal["off", "low", "medium", "high"] = "off"
    note_ids: list[str] | None = None
    note_draft_override: str | None = Field(default=None, max_length=24000)


class ChatMessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    role: str
    content: str
    agent_steps: list[dict[str, Any]] = Field(default_factory=list)
    sentences: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    verdicts: list[dict[str, Any]] = Field(default_factory=list)
    status: str
    usage: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class FeedbackCreateRequest(BaseModel):
    rating: Literal["up", "down", "citation_error"]
    comment: str = Field(default="", max_length=2000)
    added_to_eval: bool = False
    citation_id: int | None = None
    error_category: CitationErrorCategory | None = None


class FeedbackPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    message_id: str
    user_id: str
    rating: str
    comment: str
    added_to_eval: bool
    created_at: datetime
