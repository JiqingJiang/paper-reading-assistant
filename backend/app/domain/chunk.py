"""Chunk and retrieval domain models (specs/04-indexing-and-retrieval.md §1 & §3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.document import Span

ChunkKind = Literal["text", "abstract", "table", "figure", "equation_context"]
RerankSource = Literal["api", "none", "lexical_fallback"]


class Chunk(BaseModel):
    id: str  # f"{paper_id}:c{seq}"
    paper_id: str
    seq: int
    kind: ChunkKind = "text"
    block_ids: list[str] = Field(default_factory=list)
    spans: list[Span] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    text: str
    embed_text: str
    token_count: int = 0
    lang: Literal["zh", "en", "mixed", "other"] = "en"
    page_start: int = 0
    page_end: int = 0
    index_version: str = "v1"


class RetrievedChunk(BaseModel):
    evidence_id: int  # 1-based [n]
    chunk: Chunk
    paper_short: str
    paper_title: str = ""
    dense_score: float = 0.0
    sparse_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0


class RetrievalResult(BaseModel):
    queries: list[str] = Field(default_factory=list)
    evidences: list[RetrievedChunk] = Field(default_factory=list)
    max_score: float = 0.0
    rerank_source: RerankSource = "none"
    route: Literal["metadata", "table_numeric", "general"] = "general"
    timings_ms: dict[str, int] = Field(default_factory=dict)
