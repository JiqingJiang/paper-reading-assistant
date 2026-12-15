"""Paper domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PaperStatus = Literal["queued", "parsing", "indexing", "ready", "failed"]


class PaperSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    file_sha256: str
    filename: str
    size_bytes: int
    page_count: int
    status: PaperStatus
    status_detail: str = ""
    progress: int = Field(default=0, ge=0, le=100)
    parser: str | None = None
    parser_version: str | None = None
    parse_tier: str = "standard"
    quality_score: float | None = None
    title: str | None = None
    title_alt: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    abstract: str | None = None
    keywords: list[str] = Field(default_factory=list)
    lang: str | None = None
    short_name: str | None = None
    tags: list[str] = Field(default_factory=list)
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class PaperUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    title_alt: str | None = Field(default=None, max_length=500)
    authors: list[str] | None = None
    year: int | None = Field(default=None, ge=1800, le=2100)
    venue: str | None = Field(default=None, max_length=300)
    doi: str | None = Field(default=None, max_length=200)
    arxiv_id: str | None = Field(default=None, max_length=64)
    abstract: str | None = None
    keywords: list[str] | None = None
    lang: str | None = Field(default=None, max_length=16)
    short_name: str | None = Field(default=None, max_length=64)
    tags: list[str] | None = None


class PaperUploadItemResult(BaseModel):
    filename: str
    status: Literal["created", "duplicate", "rejected"]
    paper: PaperSummary | None = None
    error_code: str | None = None
    error_message: str | None = None


class PaperUploadBatchResponse(BaseModel):
    results: list[PaperUploadItemResult]


class PaperStatusResponse(BaseModel):
    id: str
    status: PaperStatus
    status_detail: str = ""
    progress: int = Field(default=0, ge=0, le=100)
    quality_score: float | None = None
    error_message: str | None = None


class ReparseRequest(BaseModel):
    tier: Literal["fast", "standard", "high"] = "high"


class DemoSampleResponse(BaseModel):
    paper: PaperSummary
    created: bool
    sample_questions: list[str] = Field(default_factory=list)
    highlight_hint: str = ""
