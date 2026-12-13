"""Unified ParsedDocument domain model (specs/03-document-parsing.md §3).

Zero external framework dependencies. All downstream layers (parsing, indexing,
retrieval, answering, workflows) depend ONLY on these models.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class BBox(BaseModel):
    """PDF coordinate system: unit = point (1/72 inch), origin = top-left."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0


class Span(BaseModel):
    """Source location of a block (supports multi-column/cross-page merged blocks)."""

    page: int = Field(ge=0)  # 0-based page index
    bbox: BBox


class BlockType(StrEnum):
    TITLE = "title"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    ABSTRACT = "abstract"
    KEYWORDS = "keywords"
    AUTHOR_INFO = "author_info"
    TABLE = "table"
    TABLE_CAPTION = "table_caption"
    TABLE_FOOTNOTE = "table_footnote"
    FIGURE = "figure"
    FIGURE_CAPTION = "figure_caption"
    EQUATION = "equation"
    CODE = "code"
    ALGORITHM = "algorithm"
    FOOTNOTE = "footnote"
    REFERENCE_ITEM = "reference_item"
    TOC = "toc"
    PAGE_HEADER = "page_header"
    PAGE_FOOTER = "page_footer"
    PAGE_NUMBER = "page_number"


class Block(BaseModel):
    id: str
    type: BlockType
    order: int  # 0..N reading order; -1 for excluded header/footer/page_number
    spans: list[Span] = Field(min_length=1)
    text: str = ""
    heading_level: int | None = None
    section_path: list[str] = Field(default_factory=list)
    lang: Literal["zh", "en", "mixed", "other"] = "en"
    latex: str | None = None
    table_html: str | None = None
    table_cells: list[list[str]] | None = None
    image_path: str | None = None
    caption_block_id: str | None = None
    description: str | None = None
    confidence: float | None = None
    source_parser: str = "pymupdf"


class Page(BaseModel):
    index: int = Field(ge=0)
    width: float
    height: float
    image_path: str = ""
    is_ocr: bool = False
    columns_detected: int = 1


class PaperMetadata(BaseModel):
    title: str | None = None
    title_alt: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    abstract: str | None = None
    abstract_alt: str | None = None
    keywords: list[str] = Field(default_factory=list)
    lang: Literal["zh", "en", "mixed"] = "en"


class ReferenceEntry(BaseModel):
    seq: int
    raw_text: str
    authors: list[str] = Field(default_factory=list)
    title: str | None = None
    year: int | None = None
    venue: str | None = None
    doi: str | None = None


class ParseQuality(BaseModel):
    pages: int = 0
    ocr_pages: int = 0
    blocks_by_type: dict[str, int] = Field(default_factory=dict)
    garbled_ratio: float = 0.0
    order_disagreement: float = 0.0
    empty_pages: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    score: float = 100.0


class ParseOptions(BaseModel):
    lang_hint: Literal["auto", "ch", "en"] = "auto"
    force_ocr: bool = False
    enable_formula: bool = True
    enable_table: bool = True
    page_range: tuple[int, int] | None = None
    timeout_s: int = 1200
    tier: Literal["fast", "standard", "high", "accurate", "baseline"] = "standard"
    order_repair: Literal["auto", "off"] = "auto"


class ParsedDocument(BaseModel):
    schema_version: str = "1.0"
    paper_id: str
    parser: str
    parser_version: str
    pages: list[Page] = Field(default_factory=list)
    blocks: list[Block] = Field(default_factory=list)
    metadata: PaperMetadata = Field(default_factory=PaperMetadata)
    references: list[ReferenceEntry] = Field(default_factory=list)
    quality: ParseQuality = Field(default_factory=ParseQuality)
