"""Sentence-level citation highlight locator using PyMuPDF search_for (specs/04 §4)."""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from app.domain.citation import MatchLevel
from app.domain.document import BBox, Span


def locate_quote_in_pdf(
    pdf_path: Path | None,
    quote: str,
    chunk_spans: list[Span],
) -> tuple[list[Span], MatchLevel]:
    """Locate `quote` inside `chunk_spans` of the PDF.

    Returns `(highlights, match_level)` where `match_level` is `exact`, `fuzzy`, or `block`.
    """
    if not chunk_spans:
        return [], "block"
    cleaned_quote = re.sub(r"\s+", " ", (quote or "").strip())
    if not pdf_path or not pdf_path.exists() or len(cleaned_quote) < 4:
        return chunk_spans, "block"

    try:
        doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    except Exception:
        return chunk_spans, "block"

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
            return exact_hits, "exact"

        # 2) Fuzzy search using leading/trailing 16-char substrings (handles hyphen/linewrap)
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
            return fuzzy_hits, "fuzzy"
    finally:
        doc.close()  # type: ignore[no-untyped-call]

    # 3) Fallback to block-level bbox
    return chunk_spans, "block"
