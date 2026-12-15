"""Research workflows domain models: PaperCard, ComparisonTable, ReviewDraft, Notes, QuickAsk."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PaperCardPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    paper_id: str
    content: dict[str, Any] = Field(default_factory=dict)
    status: str = "ready"
    prompt_version: str = "v1"
    updated_at: datetime


class CompareCreateRequest(BaseModel):
    title: str = Field(default="多篇论文对比表", max_length=255)
    paper_ids: list[str] = Field(min_length=2, max_length=10)
    dimensions: list[str] = Field(
        default_factory=lambda: ["研究问题", "方法", "数据集", "评价指标", "主要结果", "局限"]
    )


class CompareCellUpdateRequest(BaseModel):
    paper_id: str
    dimension: str
    value: str


class CompareCellRegenerateRequest(BaseModel):
    paper_id: str
    dimension: str


class CompareTablePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    title: str
    paper_ids: list[str]
    dimensions: list[str]
    cells: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""
    status: str = "ready"
    created_at: datetime
    updated_at: datetime


class ReviewCreateRequest(BaseModel):
    collection_id: str | None = None
    paper_ids: list[str] = Field(default_factory=list)
    topic: str = Field(min_length=2, max_length=500)
    citation_style: Literal["gbt7714", "apa"] = "gbt7714"


class ReviewOutlineUpdateRequest(BaseModel):
    outline: list[dict[str, Any]]
    citation_style: Literal["gbt7714", "apa"] | None = None


class ReviewDraftPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    collection_id: str | None = None
    topic: str
    outline: list[dict[str, Any]] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    citation_style: str = "gbt7714"
    status: str = "outline_pending"
    created_at: datetime
    updated_at: datetime


class NoteCreateRequest(BaseModel):
    paper_id: str | None = None
    collection_id: str | None = None
    source_type: Literal["manual", "qa", "compare", "card", "selection"] = "manual"
    source_ref: dict[str, Any] = Field(default_factory=dict)
    content_md: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)


class NoteUpdateRequest(BaseModel):
    content_md: str | None = None
    tags: list[str] | None = None
    paper_id: str | None = None
    collection_id: str | None = None
    source_ref: dict[str, Any] | None = None


class NotePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    paper_id: str | None = None
    collection_id: str | None = None
    source_type: str
    source_ref: dict[str, Any] = Field(default_factory=dict)
    content_md: str
    tags: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class QuickAskRequest(BaseModel):
    paper_id: str
    text: str = Field(min_length=1, max_length=2000)
    action: Literal["explain", "translate", "related"] = "explain"
    collection_id: str | None = None


class QuickAskResponse(BaseModel):
    action: str
    answer: str
    evidences: list[dict[str, Any]] = Field(default_factory=list)


class PaperImportRequest(BaseModel):
    arxiv_id: str | None = None
    doi: str | None = None
