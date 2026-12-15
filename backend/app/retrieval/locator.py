"""Sentence-level citation highlight locator using PyMuPDF search_for (specs/04 §4)."""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from app.domain.citation import LocateStatus, MatchLevel
from app.domain.document import BBox, Span


def locate_quote_with_diagnostics(
    pdf_path: Path | None,
    quote: str,
    chunk_spans: list[Span],
) -> tuple[list[Span], MatchLevel, LocateStatus, str | None]:
    """Locate `quote` inside `chunk_spans` of the PDF with structured diagnostics.

    Returns `(highlights, match_level, locate_status, failure_reason)`.
    """
    if not chunk_spans:
        return [], "none", "unlocated", "chunk_missing_bbox"
    cleaned_quote = re.sub(r"\s+", " ", (quote or "").strip())
    if not pdf_path or not pdf_path.exists():
        return chunk_spans, "block", "fallback_block", "pdf_file_unavailable"
    if len(cleaned_quote) < 4:
        return chunk_spans, "block", "fallback_block", "quote_too_short_for_span_search"

    try:
        doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    except Exception:
        return chunk_spans, "block", "fallback_block", "pdf_open_failed"

    try:
        # 1) Exact search clipped to chunk spans
        exact_hits: list[Span] = []
        for sp in chunk_spans:
            if sp.page < 0 or sp.page >= doc.page_count:
                continue
            page = doc[sp.page]
            clip = pymupdf.Rect(sp.bbox.x0 - 4, sp.bbox.y0 - 4, sp.bbox.x1 + 4, sp.bbox.y1 + 4)  # type: ignore[no-untyped-call]
            rects = page.search_for(cleaned_quote, clip=clip)  # type: ignore[no-untyped-call]
            for r in rects:
                exact_hits.append(Span(page=sp.page, bbox=BBox(x0=r.x0, y0=r.y0, x1=r.x1, y1=r.y1)))
        if exact_hits:
            return exact_hits, "exact", "located", None

        # 2) Fuzzy search using leading/trailing 20-char substrings (handles hyphen/linewrap)
        fragments: list[str] = []
        if len(cleaned_quote) > 16:
            fragments.append(cleaned_quote[:20].strip())
            fragments.append(cleaned_quote[-20:].strip())
        else:
            words = cleaned_quote.split()
            if len(words) >= 2:
                fragments.append(" ".join(words[:2]))

        fuzzy_hits: list[Span] = []
        for frag in fragments:
            if len(frag) < 4:
                continue
            for sp in chunk_spans:
                if sp.page < 0 or sp.page >= doc.page_count:
                    continue
                page = doc[sp.page]
                clip = pymupdf.Rect(sp.bbox.x0 - 4, sp.bbox.y0 - 4, sp.bbox.x1 + 4, sp.bbox.y1 + 4)  # type: ignore[no-untyped-call]
                rects = page.search_for(frag, clip=clip)  # type: ignore[no-untyped-call]
                for r in rects:
                    fuzzy_hits.append(
                        Span(page=sp.page, bbox=BBox(x0=r.x0, y0=r.y0, x1=r.x1, y1=r.y1))
                    )
        if fuzzy_hits:
            return fuzzy_hits, "fuzzy", "located", None
    finally:
        doc.close()  # type: ignore[no-untyped-call]

    # 3) Fallback to block-level bbox
    return chunk_spans, "block", "fallback_block", "quote_not_found_in_chunk_bbox"


def locate_quote_in_pdf(
    pdf_path: Path | None,
    quote: str,
    chunk_spans: list[Span],
) -> tuple[list[Span], MatchLevel]:
    """Backward-compatible wrapper returning `(highlights, match_level)`."""
    highlights, match_level, _status, _reason = locate_quote_with_diagnostics(
        pdf_path, quote, chunk_spans
    )
    return highlights, match_level
