"""Modular PDF post-processing pipeline P1–P14 (specs/03-document-parsing.md §4–§5).

Each step is an independent pure function so it can be unit-tested in isolation
and toggled on/off for ablation experiments (specs/09).
"""

from __future__ import annotations

import re
from collections import Counter
from html.parser import HTMLParser
from typing import Literal

from app.domain.document import (
    BBox,
    Block,
    BlockType,
    Page,
    PaperMetadata,
    ParsedDocument,
    ParseQuality,
    ReferenceEntry,
    Span,
)

EXCLUDED_TYPES = {BlockType.PAGE_HEADER, BlockType.PAGE_FOOTER, BlockType.PAGE_NUMBER}

# Real hyphenated compounds that must NOT be stripped at line breaks (P4)
COMPOUND_WHITELIST = {
    "state-of-the-art",
    "end-to-end",
    "self-attention",
    "multi-head",
    "pre-training",
    "pre-trained",
    "fine-tuning",
    "fine-tuned",
    "cross-lingual",
    "cross-attention",
    "open-source",
    "real-time",
    "long-range",
    "high-resolution",
    "large-scale",
    "zero-shot",
    "few-shot",
    "multi-modal",
    "two-stage",
    "well-known",
    "non-linear",
    "sub-layer",
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_GARBLED_RE = re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")
_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
_ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
_PAGE_NUM_RE = re.compile(r"^(?:[-–—\s]*\d{1,4}[-–—\s]*|[ivxlcdmIVXLCDM]{1,6}|第\s*\d+\s*页)$")

# Heading patterns (P6)
_H_CN_CHAPTER = re.compile(r"^第\s*[一二三四五六七八九十百\d]+\s*[章节部分](?:\s+\S|\s*$)")
_H_CN_L1 = re.compile(r"^[一二三四五六七八九十]+、\s*\S")
_H_CN_L2 = re.compile(r"^[（(][一二三四五六七八九十\d]+[)）]\s*[^。；，：]{2,28}$")
_H_NUM_L3 = re.compile(
    r"^(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.?\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])"
)
_H_ROMAN_L1 = re.compile(
    r"^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s+[A-Za-z\u4e00-\u9fff]"
)
_H_NUM_L2 = re.compile(
    r"^(?:(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.?|[A-Z]\.)\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])"
)
_H_NUM_L1 = re.compile(
    r"^(?:[1-9]|1\d|20)\.?\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])"
)
_STANDARD_SECTION_RE = re.compile(
    r"^(?:abstract|introduction|background|preliminar(?:y|ies)|related\s+work|method(?:ology|s)?|approach|problem\s+formulation|experiments?|evaluation|results?|discussion|limitations?|conclusions?|acknowledg(?:e)?ments?|references|bibliography|appendix(?:\s+[A-Z0-9]+)?|摘\s*要|引\s*言|绪\s*论|相关工作|研究方法|实验(?:结果|分析)?|讨\s*论|结\s*论|致\s*谢|参考文献|附\s*录)$",
    re.IGNORECASE,
)
_HEADING_NOISE_RE = re.compile(
    r"(?:^[(\[]\s*\d+[a-z]?\s*[)\]]$)|(^[a-zA-Z]\d{1,2}$)|[∂∑∫≈≠≤≥∈∀∃;{}。\uf000-\uf8ff\x00-\x1f]|=\s*[A-Za-z0-9(]|_[a-zA-Z0-9]|^(?:Algorithm|Listing)\s+\d+"
)

# Special section patterns (P7)
_ABSTRACT_HEAD_RE = re.compile(
    r"^(?:abstract|摘\s*要|中文摘要|英文摘要)\s*[:：]?\s*", re.IGNORECASE
)
_KEYWORDS_HEAD_RE = re.compile(
    r"^(?:keywords|key\s*words|index\s*terms|关键词|关键字)\s*[:：]\s*", re.IGNORECASE
)
_REFERENCES_HEAD_RE = re.compile(
    r"^(?:\d+\.?\s*)?(?:references|bibliography|参考文献)\s*$", re.IGNORECASE
)
_TOC_HEAD_RE = re.compile(r"^(?:contents|table\s+of\s+contents|目\s*录)\s*$", re.IGNORECASE)
_TOC_LINE_RE = re.compile(r"(\.{3,}|…{2,}|·{3,})\s*[ivxlcdmIVXLCDM\d]+\s*$")

# Caption patterns (P8)
_FIG_CAP_RE = re.compile(
    r"^(?:(?:Figure|Fig\.?)\s*(\d+(?:\.\d+)?)(?:\s*[a-zA-Z])?\s*[:.：\-—]|图\s*(\d+(?:[.\-]\d+)?)(?:\s|$|[:：.]))",
    re.IGNORECASE,
)
_TAB_CAP_RE = re.compile(
    r"^(?:(?:Table|Tab\.?)\s*(?:[IVXLCDM]+|\d+(?:\.\d+)?)(?:\s*[:.：\-—]|\s*$)|表\s*\d+(?:[.\-]\d+)?(?:\s|$|[:：.]))",
    re.IGNORECASE,
)


def p1_normalize_coords(blocks: list[Block], pages: list[Page]) -> list[Block]:
    """P1: Clamp all span bboxes to [0, page.width] x [0, page.height] (top-left origin, PDF pt)."""
    dims = {p.index: (p.width, p.height) for p in pages}
    out: list[Block] = []
    for blk in blocks:
        new_spans: list[Span] = []
        for sp in blk.spans:
            pw, ph = dims.get(sp.page, (595.0, 842.0))
            x0 = max(0.0, min(sp.bbox.x0, pw))
            y0 = max(0.0, min(sp.bbox.y0, ph))
            x1 = max(x0, min(sp.bbox.x1, pw))
            y1 = max(y0, min(sp.bbox.y1, ph))
            new_spans.append(Span(page=sp.page, bbox=BBox(x0=x0, y0=y0, x1=x1, y1=y1)))
        out.append(blk.model_copy(update={"spans": new_spans}))
    return out


def _normalize_header_text(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip())).lower()


def p2_filter_headers_footers(blocks: list[Block], pages: list[Page]) -> list[Block]:
    """P2: Detect headers, footers, and page numbers via top/bottom 8% band + >=30% page repeat."""
    dims = {p.index: (p.width, p.height) for p in pages}
    total_pages = max(1, len(pages))

    top_counts: Counter[str] = Counter()
    bot_counts: Counter[str] = Counter()
    seen_top_per_page: dict[str, set[int]] = {}
    seen_bot_per_page: dict[str, set[int]] = {}

    for blk in blocks:
        if not blk.spans or not blk.text.strip():
            continue
        sp = blk.spans[0]
        _, ph = dims.get(sp.page, (595.0, 842.0))
        norm = _normalize_header_text(blk.text)
        if not norm or len(norm) > 120:
            continue
        if sp.bbox.y1 <= ph * 0.08:
            seen_top_per_page.setdefault(norm, set()).add(sp.page)
        elif sp.bbox.y0 >= ph * 0.92:
            seen_bot_per_page.setdefault(norm, set()).add(sp.page)

    for k, ps in seen_top_per_page.items():
        top_counts[k] = len(ps)
    for k, ps in seen_bot_per_page.items():
        bot_counts[k] = len(ps)

    repeat_threshold = max(2, int(total_pages * 0.30 + 0.9999)) if total_pages >= 2 else 999
    repeated_headers = {k for k, c in top_counts.items() if c >= repeat_threshold}
    repeated_footers = {k for k, c in bot_counts.items() if c >= repeat_threshold}

    out: list[Block] = []
    for blk in blocks:
        if blk.type in EXCLUDED_TYPES:
            out.append(blk.model_copy(update={"order": -1}))
            continue
        sp = blk.spans[0]
        _, ph = dims.get(sp.page, (595.0, 842.0))
        stripped = blk.text.strip()
        norm = _normalize_header_text(stripped)
        if (sp.bbox.y1 <= ph * 0.08 or sp.bbox.y0 >= ph * 0.92) and _PAGE_NUM_RE.match(stripped):
            out.append(blk.model_copy(update={"type": BlockType.PAGE_NUMBER, "order": -1}))
        elif sp.bbox.y1 <= ph * 0.08 and norm in repeated_headers:
            out.append(blk.model_copy(update={"type": BlockType.PAGE_HEADER, "order": -1}))
        elif sp.bbox.y0 >= ph * 0.92 and norm in repeated_footers:
            out.append(blk.model_copy(update={"type": BlockType.PAGE_FOOTER, "order": -1}))
        else:
            out.append(blk)
    return out


def _kendall_tau_distance(order_a: list[str], order_b: list[str]) -> float:
    n = len(order_a)
    if n <= 1:
        return 0.0
    pos_b = {bid: i for i, bid in enumerate(order_b)}
    ranks = [pos_b[bid] for bid in order_a if bid in pos_b]
    m = len(ranks)
    if m <= 1:
        return 0.0
    inversions = 0
    for i in range(m):
        for j in range(i + 1, m):
            if ranks[i] > ranks[j]:
                inversions += 1
    return inversions / (m * (m - 1) / 2)


def _heuristic_sort_page(page_blocks: list[Block], page_width: float) -> tuple[list[Block], int]:
    """Band-splitting + 1D column clustering heuristic (specs/03 §5)."""
    if len(page_blocks) <= 1:
        return page_blocks, 1

    min_x = min(b.spans[0].bbox.x0 for b in page_blocks)
    max_x = max(b.spans[0].bbox.x1 for b in page_blocks)
    content_w = max(max_x - min_x, page_width * 0.5, 1.0)
    mid_x = (min_x + max_x) / 2.0

    def is_full_width(b: Block) -> bool:
        bb = b.spans[0].bbox
        return bb.width >= 0.6 * content_w and bb.x0 < mid_x < bb.x1

    sorted_by_y = sorted(page_blocks, key=lambda b: (b.spans[0].bbox.y0, b.spans[0].bbox.x0))

    # Split into vertical bands separated by full-width blocks
    bands: list[tuple[bool, list[Block]]] = []
    current_band: list[Block] = []
    for blk in sorted_by_y:
        if is_full_width(blk):
            if current_band:
                bands.append((False, current_band))
                current_band = []
            bands.append((True, [blk]))
        else:
            current_band.append(blk)
    if current_band:
        bands.append((False, current_band))

    max_cols = 1
    ordered: list[Block] = []
    gap_threshold = 0.05 * content_w

    for full, band_blocks in bands:
        if full or len(band_blocks) <= 1:
            ordered.extend(band_blocks)
            continue

        # 1D clustering by block center x (or x0 for narrow left-aligned blocks)
        by_cx = sorted(band_blocks, key=lambda b: b.spans[0].bbox.cx)
        clusters: list[list[Block]] = [[by_cx[0]]]
        for blk in by_cx[1:]:
            prev_max_x1 = max(b.spans[0].bbox.x1 for b in clusters[-1])
            curr_x0 = blk.spans[0].bbox.x0
            # Separate column if x gap >= threshold OR center-x jumps past midpoint with no x overlap
            if (curr_x0 - prev_max_x1) >= gap_threshold or (
                blk.spans[0].bbox.cx - clusters[-1][-1].spans[0].bbox.cx > content_w * 0.35
                and curr_x0 >= prev_max_x1 - 5.0
            ):
                clusters.append([blk])
            else:
                clusters[-1].append(blk)

        col_count = min(3, len(clusters))
        max_cols = max(max_cols, col_count)
        for col in clusters:
            col.sort(key=lambda b: (b.spans[0].bbox.y0, b.spans[0].bbox.x0))
            ordered.extend(col)

    return ordered, max_cols


def p3_repair_reading_order(
    blocks: list[Block],
    pages: list[Page],
    *,
    order_repair: Literal["auto", "off"] = "auto",
    is_vlm_parser: bool = False,
) -> tuple[list[Block], list[Page], float, list[str]]:
    """P3: Verify and optionally repair reading order per page via Kendall-tau distance."""
    dims = {p.index: p.width for p in pages}
    excluded = [b.model_copy(update={"order": -1}) for b in blocks if b.type in EXCLUDED_TYPES]
    active = [b for b in blocks if b.type not in EXCLUDED_TYPES]

    by_page: dict[int, list[Block]] = {}
    for b in active:
        by_page.setdefault(b.spans[0].page, []).append(b)

    page_cols: dict[int, int] = {}
    distances: list[float] = []
    warnings: list[str] = []
    final_active: list[Block] = []

    for p in sorted(pages, key=lambda pg: pg.index):
        p_blocks = by_page.get(p.index, [])
        if not p_blocks:
            page_cols[p.index] = 1
            continue
        p_blocks_orig = sorted(p_blocks, key=lambda b: b.order)
        heur_blocks, cols = _heuristic_sort_page(p_blocks_orig, dims.get(p.index, 595.0))
        page_cols[p.index] = cols

        dist = _kendall_tau_distance([b.id for b in p_blocks_orig], [b.id for b in heur_blocks])
        distances.append(dist)

        if order_repair == "auto" and not is_vlm_parser and dist > 0.3:
            final_active.extend(heur_blocks)
            warnings.append(f"第 {p.index + 1} 页已自动修正阅读顺序（差异度 {dist:.2f}）。")
        else:
            final_active.extend(p_blocks_orig)
            if dist > 0.3:
                warnings.append(f"第 {p.index + 1} 页阅读顺序可能存在异常（差异度 {dist:.2f}）。")

    reindexed = [b.model_copy(update={"order": idx}) for idx, b in enumerate(final_active)]
    updated_pages = [
        p.model_copy(update={"columns_detected": page_cols.get(p.index, 1)}) for p in pages
    ]
    avg_disagreement = sum(distances) / len(distances) if distances else 0.0
    return reindexed + excluded, updated_pages, round(avg_disagreement, 4), warnings


def _fix_text_linebreaks(text: str) -> str:
    if not text or "\n" not in text:
        return text
    lines = text.splitlines()
    if len(lines) <= 1:
        return text

    merged = lines[0].rstrip()
    for raw_next in lines[1:]:
        nxt = raw_next.lstrip()
        if not nxt:
            continue
        if merged.endswith("-") and len(merged) >= 2 and merged[-2].isalpha() and nxt[0].isalpha():
            # Check if hyphenated compound is in whitelist
            prev_word = re.findall(r"[A-Za-z-]+$", merged)
            next_word = re.findall(r"^[A-Za-z-]+", nxt)
            candidate = (prev_word[0] + next_word[0]).lower() if prev_word and next_word else ""
            if candidate in COMPOUND_WHITELIST or any(
                candidate.startswith(w) for w in COMPOUND_WHITELIST
            ):
                merged = merged + nxt
            else:
                merged = merged[:-1] + nxt
        elif _CJK_RE.search(merged[-1:]) and _CJK_RE.search(nxt[:1]):
            # Chinese-to-Chinese: no space
            merged = merged + nxt
        elif (_CJK_RE.search(merged[-1:]) and _LATIN_RE.search(nxt[:1])) or (
            _LATIN_RE.search(merged[-1:]) and _CJK_RE.search(nxt[:1])
        ):
            # Mixed CJK-Latin boundary: single space
            merged = merged + " " + nxt
        else:
            merged = merged + " " + nxt
    return merged


def p4_fix_linebreaks_hyphens(blocks: list[Block]) -> list[Block]:
    """P4: Repair broken hyphenated English words and CJK line breaks."""
    skip_types = {
        BlockType.TABLE,
        BlockType.CODE,
        BlockType.ALGORITHM,
        BlockType.EQUATION,
        BlockType.TOC,
    }
    out: list[Block] = []
    for blk in blocks:
        if blk.type in skip_types or blk.type in EXCLUDED_TYPES:
            out.append(blk)
        else:
            out.append(blk.model_copy(update={"text": _fix_text_linebreaks(blk.text)}))
    return out


_TERMINAL_PUNCT = tuple(".?!。？！；:：\"'”’)]")


def p5_merge_cross_blocks(blocks: list[Block]) -> list[Block]:
    """P5: Merge paragraphs split across columns or pages, preserving all source spans."""
    active = sorted([b for b in blocks if b.type not in EXCLUDED_TYPES], key=lambda b: b.order)
    excluded = [b for b in blocks if b.type in EXCLUDED_TYPES]

    merged: list[Block] = []
    for blk in active:
        if (
            merged
            and merged[-1].type == BlockType.PARAGRAPH
            and blk.type == BlockType.PARAGRAPH
            and merged[-1].text.strip()
            and blk.text.strip()
        ):
            prev = merged[-1]
            prev_text = prev.text.rstrip()
            next_text = blk.text.lstrip()
            no_terminal = not prev_text.endswith(_TERMINAL_PUNCT)
            starts_continuation = bool(
                next_text
                and (
                    next_text[0].islower()
                    or (_CJK_RE.match(next_text[0]) and not _H_CN_CHAPTER.match(next_text))
                )
            )
            prev_span = prev.spans[-1]
            curr_span = blk.spans[0]
            cross_col_or_page = (curr_span.page == prev_span.page + 1) or (
                curr_span.page == prev_span.page and curr_span.bbox.x0 > prev_span.bbox.x1 - 10
            )
            if no_terminal and starts_continuation and cross_col_or_page:
                sep = (
                    ""
                    if (_CJK_RE.search(prev_text[-1:]) and _CJK_RE.search(next_text[:1]))
                    else " "
                )
                combined_text = prev_text + sep + next_text
                merged[-1] = prev.model_copy(
                    update={"text": combined_text, "spans": [*prev.spans, *blk.spans]}
                )
                continue
        merged.append(blk)

    reindexed = [b.model_copy(update={"order": idx}) for idx, b in enumerate(merged)]
    return reindexed + excluded


def _is_valid_heading_text(text: str) -> bool:
    s = text.strip()
    if len(s) < 3 or len(s) > 100 or "\n" in s:
        return False
    if _HEADING_NOISE_RE.search(s):
        return False
    if _FIG_CAP_RE.match(s) or _TAB_CAP_RE.match(s):
        return False
    if s.endswith((".", "。", ",", "，", ";", "；")):
        return False
    return True


def _detect_heading_level(
    text: str, current_level: int | None, *, roman_paper: bool = False
) -> int | None:
    s = text.strip()
    if not _is_valid_heading_text(s):
        return None
    if _H_CN_CHAPTER.match(s) or _H_CN_L1.match(s):
        return 1
    if _H_CN_L2.match(s):
        return 2
    if _H_ROMAN_L1.match(s) or _STANDARD_SECTION_RE.match(s):
        return 1
    if not roman_paper:
        if _H_NUM_L3.match(s):
            return 3
        if _H_NUM_L2.match(s):
            return 2
        if _H_NUM_L1.match(s):
            return 1
    elif re.match(r"^[A-Z]\.\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])", s):
        return 2
    return current_level


def _bbox_overlaps_any(sp: Span, rects: list[BBox], pad: float = 4.0) -> bool:
    b = sp.bbox
    for r in rects:
        if not (
            b.x1 + pad < r.x0 or r.x1 + pad < b.x0 or b.y1 + pad < r.y0 or r.y1 + pad < b.y0
        ):
            return True
    return False


def _in_figure_caption_band(sp: Span, fig_caps: list[BBox]) -> bool:
    """Detect narrow chart/diagram text sitting directly above a figure caption."""
    b = sp.bbox
    if b.width > 180.0:
        return False
    for c in fig_caps:
        if 0.0 < (c.y0 - b.y1) <= 200.0 and min(b.x1, c.x1) - max(b.x0, c.x0) > 0.0:
            return True
    return False


def p6_build_section_hierarchy(blocks: list[Block]) -> list[Block]:
    """P6: Identify heading levels, exclude figure/table text, and populate `section_path`."""
    active = sorted([b for b in blocks if b.type not in EXCLUDED_TYPES], key=lambda b: b.order)
    excluded = [b for b in blocks if b.type in EXCLUDED_TYPES]

    # Build per-page figure/table bboxes and figure-caption bboxes to exclude chart text
    media_boxes_by_page: dict[int, list[BBox]] = {}
    fig_caps_by_page: dict[int, list[BBox]] = {}
    for b in active:
        if not b.spans:
            continue
        pg = b.spans[0].page
        if b.type in {BlockType.FIGURE, BlockType.TABLE}:
            media_boxes_by_page.setdefault(pg, []).append(b.spans[0].bbox)
        elif b.type == BlockType.FIGURE_CAPTION or _FIG_CAP_RE.match(b.text.strip()):
            fig_caps_by_page.setdefault(pg, []).append(b.spans[0].bbox)

    roman_count = sum(
        1
        for b in active
        if b.type in {BlockType.HEADING, BlockType.PARAGRAPH}
        and _is_valid_heading_text(b.text)
        and _H_ROMAN_L1.match(b.text.strip())
    )
    roman_paper = roman_count >= 2

    numbered_count = sum(
        1
        for b in active
        if b.type in {BlockType.HEADING, BlockType.PARAGRAPH}
        and _is_valid_heading_text(b.text)
        and (
            _H_ROMAN_L1.match(b.text.strip())
            or _H_NUM_L1.match(b.text.strip())
            or _H_NUM_L2.match(b.text.strip())
            or _H_CN_CHAPTER.match(b.text.strip())
        )
    )
    prefer_structured = numbered_count >= 3

    stack: list[tuple[int, str]] = []
    out: list[Block] = []

    for blk in active:
        stripped = blk.text.strip()
        sp = blk.spans[0] if blk.spans else None
        inside_media = bool(
            sp and _bbox_overlaps_any(sp, media_boxes_by_page.get(sp.page, []), pad=2.0)
        )
        valid_text = (not inside_media) and _is_valid_heading_text(stripped)
        explicit_level = (
            _detect_heading_level(stripped, None, roman_paper=roman_paper) if valid_text else None
        )
        level = _detect_heading_level(
            stripped,
            blk.heading_level if (blk.type == BlockType.HEADING and valid_text) else None,
            roman_paper=roman_paper,
        )
        keep_parser_heading = (
            blk.type == BlockType.HEADING
            and valid_text
            and (explicit_level is not None or not prefer_structured)
        )
        is_heading = keep_parser_heading or (
            blk.type == BlockType.PARAGRAPH
            and explicit_level is not None
            and len(stripped) < 90
        )
        if is_heading and blk.type not in {
            BlockType.TITLE,
            BlockType.TABLE_CAPTION,
            BlockType.FIGURE_CAPTION,
            BlockType.TOC,
        }:
            lvl = explicit_level or level or 1
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            stack.append((lvl, stripped))
            out.append(
                blk.model_copy(
                    update={
                        "type": BlockType.HEADING,
                        "heading_level": lvl,
                        "section_path": [t for _, t in stack],
                    }
                )
            )
        else:
            new_type = BlockType.PARAGRAPH if blk.type == BlockType.HEADING else blk.type
            out.append(
                blk.model_copy(
                    update={
                        "type": new_type,
                        "heading_level": None if new_type != BlockType.HEADING else blk.heading_level,
                        "section_path": [t for _, t in stack],
                    }
                )
            )

    return out + excluded


def p7_detect_special_sections(blocks: list[Block]) -> list[Block]:
    """P7: Tag ABSTRACT, KEYWORDS, REFERENCE_ITEM, and TOC blocks."""
    active = sorted([b for b in blocks if b.type not in EXCLUDED_TYPES], key=lambda b: b.order)
    excluded = [b for b in blocks if b.type in EXCLUDED_TYPES]

    # Detect TOC pages (>= 3 lines matching dotted leader + page number)
    toc_pages: set[int] = set()
    page_toc_lines: Counter[int] = Counter()
    for blk in active:
        p = blk.spans[0].page
        for line in blk.text.splitlines():
            if _TOC_LINE_RE.search(line.strip()):
                page_toc_lines[p] += 1
        if _TOC_HEAD_RE.match(blk.text.strip()):
            toc_pages.add(p)
    for p, cnt in page_toc_lines.items():
        if cnt >= 3:
            toc_pages.add(p)

    in_references = False
    expect_abstract = False
    out: list[Block] = []

    for blk in active:
        stripped = blk.text.strip()
        page_idx = blk.spans[0].page

        if page_idx in toc_pages and (
            _TOC_HEAD_RE.match(stripped)
            or _TOC_LINE_RE.search(stripped)
            or blk.type in {BlockType.PARAGRAPH, BlockType.HEADING, BlockType.LIST_ITEM}
        ):
            out.append(blk.model_copy(update={"type": BlockType.TOC}))
            continue

        if _REFERENCES_HEAD_RE.match(stripped):
            in_references = True
            expect_abstract = False
            out.append(blk.model_copy(update={"type": BlockType.HEADING, "heading_level": 1}))
            continue

        if in_references and blk.type in {BlockType.PARAGRAPH, BlockType.LIST_ITEM}:
            out.append(blk.model_copy(update={"type": BlockType.REFERENCE_ITEM}))
            continue

        if _KEYWORDS_HEAD_RE.match(stripped):
            expect_abstract = False
            out.append(blk.model_copy(update={"type": BlockType.KEYWORDS}))
            continue

        if _ABSTRACT_HEAD_RE.match(stripped):
            remainder = _ABSTRACT_HEAD_RE.sub("", stripped).strip()
            if len(remainder) >= 20:
                out.append(blk.model_copy(update={"type": BlockType.ABSTRACT}))
                expect_abstract = False
            else:
                out.append(blk.model_copy(update={"type": BlockType.HEADING, "heading_level": 1}))
                expect_abstract = True
            continue

        if expect_abstract and blk.type == BlockType.PARAGRAPH:
            out.append(blk.model_copy(update={"type": BlockType.ABSTRACT}))
            expect_abstract = False
            continue

        expect_abstract = False
        out.append(blk)

    return out + excluded


def _bboxes_near(a: BBox, b: BBox, dx: float = 48.0, dy: float = 32.0) -> bool:
    return not (a.x1 + dx < b.x0 or b.x1 + dx < a.x0 or a.y1 + dy < b.y0 or b.y1 + dy < a.y0)


def _same_column_bbox(a: BBox, b: BBox, mid: float) -> bool:
    a_left = a.x1 <= mid + 4.0
    a_right = a.x0 >= mid - 4.0
    b_left = b.x1 <= mid + 4.0
    b_right = b.x0 >= mid - 4.0
    return not ((a_left and b_right) or (a_right and b_left))


def p8_bind_captions(blocks: list[Block], pages: list[Page] | None = None) -> list[Block]:
    """P8: Bind captions with 2D column-aware distance and consolidate fragmented FIGURE sub-blocks."""
    out = list(blocks)
    page_widths = {p.index: p.width for p in (pages or [])}
    # First ensure caption types are tagged by strict caption regex
    for i, blk in enumerate(out):
        s = blk.text.strip()
        if blk.type in {BlockType.PARAGRAPH, BlockType.HEADING}:
            if _FIG_CAP_RE.match(s):
                out[i] = blk.model_copy(update={"type": BlockType.FIGURE_CAPTION})
            elif _TAB_CAP_RE.match(s):
                out[i] = blk.model_copy(update={"type": BlockType.TABLE_CAPTION})

    # Bind captions to nearest same-column target block on the same page
    for target_type, cap_type in (
        (BlockType.FIGURE, BlockType.FIGURE_CAPTION),
        (BlockType.TABLE, BlockType.TABLE_CAPTION),
    ):
        caps = [b for b in out if b.type == cap_type]
        for i, blk in enumerate(out):
            if blk.type != target_type or not blk.spans:
                continue
            p = blk.spans[0].page
            bb = blk.spans[0].bbox
            mid = page_widths.get(p, 595.0) / 2.0
            same_page_caps = [c for c in caps if c.spans and c.spans[0].page == p]
            if not same_page_caps:
                continue

            def _cap_dist(c: Block) -> float:
                cb = c.spans[0].bbox
                x_overlap = min(bb.x1, cb.x1) - max(bb.x0, cb.x0)
                col_penalty = 0.0 if (x_overlap > 10.0 or _same_column_bbox(bb, cb, mid)) else 1000.0
                if target_type == BlockType.FIGURE:
                    dy = max(0.0, cb.y0 - bb.y1) if cb.y0 >= bb.y0 else (bb.y0 - cb.y1) + 200.0
                else:
                    dy = max(0.0, bb.y0 - cb.y1) if cb.y1 <= bb.y1 else (cb.y0 - bb.y1) + 200.0
                return col_penalty + dy + abs(cb.cx - bb.cx) * 0.25

            nearest = min(same_page_caps, key=_cap_dist)
            if _cap_dist(nearest) < 500.0:
                out[i] = blk.model_copy(update={"caption_block_id": nearest.id})

    # Consolidate multiple FIGURE sub-blocks on the same page that share a caption or sit adjacent in the same column
    fig_indices = [i for i, b in enumerate(out) if b.type == BlockType.FIGURE and b.spans]
    if len(fig_indices) <= 1:
        return out

    drop_indices: set[int] = set()
    by_page: dict[int, list[int]] = {}
    for idx in fig_indices:
        by_page.setdefault(out[idx].spans[0].page, []).append(idx)

    for pg, idxs in by_page.items():
        if len(idxs) <= 1:
            continue
        mid = page_widths.get(pg, 595.0) / 2.0
        groups: list[list[int]] = []
        for idx in idxs:
            blk = out[idx]
            bb = blk.spans[0].bbox
            placed = False
            for grp in groups:
                rep = out[grp[0]]
                if (
                    blk.caption_block_id
                    and rep.caption_block_id
                    and blk.caption_block_id != rep.caption_block_id
                ):
                    continue
                same_cap = bool(blk.caption_block_id and blk.caption_block_id == rep.caption_block_id)
                near_any = any(
                    _same_column_bbox(bb, out[g].spans[0].bbox, mid)
                    and _bboxes_near(bb, out[g].spans[0].bbox, dx=32.0, dy=28.0)
                    for g in grp
                )
                if same_cap or near_any:
                    grp.append(idx)
                    placed = True
                    break
            if not placed:
                groups.append([idx])

        for grp in groups:
            if len(grp) <= 1:
                continue
            primary = grp[0]
            bboxes = [out[g].spans[0].bbox for g in grp]
            union_bb = BBox(
                x0=min(b.x0 for b in bboxes),
                y0=min(b.y0 for b in bboxes),
                x1=max(b.x1 for b in bboxes),
                y1=max(b.y1 for b in bboxes),
            )
            p_blk = out[primary]
            out[primary] = p_blk.model_copy(
                update={"spans": [Span(page=p_blk.spans[0].page, bbox=union_bb)]}
            )
            for dup in grp[1:]:
                drop_indices.add(dup)

    if not drop_indices:
        return out
    return [b for i, b in enumerate(out) if i not in drop_indices]


def p9_parse_references(blocks: list[Block]) -> list[ReferenceEntry]:
    """P9: Extract structured ReferenceEntry items from REFERENCE_ITEM blocks."""
    ref_blocks = [b for b in blocks if b.type == BlockType.REFERENCE_ITEM]
    entries: list[ReferenceEntry] = []
    seq = 1
    for blk in ref_blocks:
        raw = blk.text.strip()
        if not raw:
            continue
        # Split numbered items like [1] ... [2] ...
        parts = re.split(r"(?=\[\d+\]\s+)", raw)
        for part in parts:
            item = part.strip()
            if len(item) < 10:
                continue
            year_m = _YEAR_RE.search(item)
            doi_m = _DOI_RE.search(item)
            entries.append(
                ReferenceEntry(
                    seq=seq,
                    raw_text=item,
                    year=int(year_m.group(1)) if year_m else None,
                    doi=doi_m.group(1) if doi_m else None,
                )
            )
            seq += 1
    return entries


def detect_text_lang(text: str) -> Literal["zh", "en", "mixed", "other"]:
    zh_cnt = len(_CJK_RE.findall(text))
    en_cnt = len(_LATIN_RE.findall(text))
    total = zh_cnt + en_cnt
    if total == 0:
        return "other"
    zh_ratio = zh_cnt / total
    if zh_ratio >= 0.45:
        return "zh" if zh_ratio >= 0.75 else "mixed"
    if zh_cnt >= 5 and en_cnt >= 10:
        return "mixed"
    return "en"


def p10_detect_language(blocks: list[Block]) -> list[Block]:
    """P10: Annotate every block with zh / en / mixed / other language tag."""
    return [blk.model_copy(update={"lang": detect_text_lang(blk.text)}) for blk in blocks]


class _SimpleHTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[str, int, int]]] = []
        self._in_cell = False
        self._buf: list[str] = []
        self._colspan = 1
        self._rowspan = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self.rows.append([])
        elif t in ("td", "th"):
            self._in_cell = True
            self._buf = []
            attr_map = dict(attrs)
            self._colspan = max(1, int(attr_map.get("colspan") or 1))
            self._rowspan = max(1, int(attr_map.get("rowspan") or 1))

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("td", "th") and self._in_cell:
            if not self.rows:
                self.rows.append([])
            self.rows[-1].append(("".join(self._buf).strip(), self._rowspan, self._colspan))
            self._in_cell = False


def expand_html_table(table_html: str) -> list[list[str]]:
    """Expand an HTML table with rowspan/colspan into a clean 2D string grid."""
    parser = _SimpleHTMLTableParser()
    parser.feed(table_html)
    grid: list[list[str | None]] = []

    for r_idx, row in enumerate(parser.rows):
        while len(grid) <= r_idx:
            grid.append([])
        c_idx = 0
        for text, rowspan, colspan in row:
            while c_idx < len(grid[r_idx]) and grid[r_idx][c_idx] is not None:
                c_idx += 1
            for dr in range(rowspan):
                while len(grid) <= r_idx + dr:
                    grid.append([])
                while len(grid[r_idx + dr]) < c_idx + colspan:
                    grid[r_idx + dr].append(None)
                for dc in range(colspan):
                    grid[r_idx + dr][c_idx + dc] = text
            c_idx += colspan

    max_cols = max((len(r) for r in grid), default=0)
    return [[(cell or "") for cell in (row + [None] * (max_cols - len(row)))] for row in grid]


def p11_expand_table_grid(blocks: list[Block]) -> list[Block]:
    """P11: Populate `table_cells` from `table_html` for all TABLE blocks."""
    out: list[Block] = []
    for blk in blocks:
        if blk.type == BlockType.TABLE and blk.table_html and not blk.table_cells:
            cells = expand_html_table(blk.table_html)
            out.append(blk.model_copy(update={"table_cells": cells}))
        else:
            out.append(blk)
    return out


_COVER_NOISE_RE = re.compile(
    r"^(?:中图分类号|单位代码|学校代码|分类号|密\s*级|UDC|学\s*号|硕\s*士\s*(?:专业)?学位论文|博\s*士\s*学位论文|学位论文)\b",
    re.IGNORECASE,
)
_CN_TITLE_LABEL_RE = re.compile(r"^(?:论文)?题\s*目\s*[:：]?\s*(.+)")
_CN_COVER_STOP_RE = re.compile(
    r"^(?:学科专业|专业或领域|工程领域|研究方向|专业硕士生|硕士生|博士生|研究生|作\s*者|指导教师|现场导师|导师|学院|日期|二[〇○零一二三四五六七八九]{3}年)"
)
_CN_AUTHOR_RE = re.compile(
    r"^(?:专业)?(?:硕士|博士)?(?:研究)?生\s*[:：]?\s*([\u4e00-\u9fff]{2,5})$|^作\s*者(?:姓名)?\s*[:：]?\s*([\u4e00-\u9fff]{2,5})$"
)
_CN_YEAR_RE = re.compile(r"([二一][〇○零O0-9一二三四五六七八九]{3})\s*年")
_CN_DIGIT_MAP = str.maketrans("〇○零O一二三四五六七八九", "0000123456789")
_ACM_REF_RE = re.compile(
    r"ACM\s+Reference\s+Format:\s*([^.\n]+)\.\s*((?:19|20)\d{2})\.", re.IGNORECASE
)
_VENUE_PATTERNS = (
    re.compile(r"(博士学位论文|硕士专业学位论文|硕士学位论文)"),
    re.compile(
        r"\b((?:ICCAD|DAC|DATE|ASP-?DAC|NeurIPS|ICML|ICLR|CVPR|ICCV|ECCV|ACL|EMNLP|NAACL|AAAI|IJCAI|SIGMOD|VLDB|KDD|WWW|OSDI|SOSP|ISCA|MICRO|HPCA|ISSCC)\s*['’]?\d{2,4})\b"
    ),
    re.compile(r"\b((?:IEEE|ACM)\s+Transactions\s+on\s+[A-Za-z][A-Za-z\s&-]{3,55})\b"),
    re.compile(r"\bProceedings\s+of\s+(?:the\s+)?([A-Za-z0-9][A-Za-z0-9\s&'-]{5,65})"),
)
_EN_AFFIL_STOP_RE = re.compile(
    r"\b(?:University|Dept\.?|Department|School|Institute|College|Laboratory|Lab|SSSLab|SoMaS|Center|Centre|Academy|Corp\.?|Inc\.?|Co\.?|Ltd\.?|China|USA|UK|Germany|Japan)\b|@",
    re.IGNORECASE,
)
_EN_PERSON_RE = re.compile(r"^([A-Z][a-zA-Z'-]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-zA-Z'-]+)")


def _parse_cn_year(text: str) -> int | None:
    m = _CN_YEAR_RE.search(text)
    if not m:
        return None
    digits = m.group(1).translate(_CN_DIGIT_MAP)
    if digits.isdigit():
        val = int(digits)
        if 1950 <= val <= 2039:
            return val
    return None


def _extract_authors(first_two_pages: list[Block]) -> list[str]:
    authors: list[str] = []

    # 1) Chinese thesis cover lines
    for b in first_two_pages[:20]:
        t = re.sub(r"\s+", " ", b.text.strip())
        m = _CN_AUTHOR_RE.match(t)
        if m:
            name = (m.group(1) or m.group(2) or "").strip()
            if name and name not in authors:
                authors.append(name)
    if authors:
        return authors

    # 2) ACM Reference Format block
    head_text = "\n".join(b.text for b in first_two_pages[:25])
    acm_m = _ACM_REF_RE.search(head_text)
    if acm_m:
        raw_names = re.sub(r"\band\b", ",", acm_m.group(1))
        for part in raw_names.split(","):
            name = part.strip()
            if 3 <= len(name) <= 40 and re.search(r"[A-Za-z]", name) and name not in authors:
                authors.append(name)
        if authors:
            return authors

    # 3) English author blocks on page 0 between TITLE and Abstract
    p0_blocks = [b for b in first_two_pages if b.spans[0].page == 0]
    seen_title = False
    for b in p0_blocks[:20]:
        if b.type == BlockType.TITLE:
            seen_title = True
            continue
        if not seen_title:
            continue
        t = b.text.strip()
        if b.type in {BlockType.ABSTRACT, BlockType.KEYWORDS} or _ABSTRACT_HEAD_RE.match(t):
            break
        if len(t) > 160:
            continue
        affil_m = _EN_AFFIL_STOP_RE.search(t)
        prefix = t[: affil_m.start()].strip(" ,;·•*") if affil_m else t
        if not prefix:
            continue
        for cand in re.split(r"[,;]|\band\b", prefix):
            pm = _EN_PERSON_RE.match(cand.strip())
            if pm:
                name = pm.group(1).strip()
                if not _EN_AFFIL_STOP_RE.search(name) and name not in authors:
                    authors.append(name)
    return authors[:12]


def _extract_venue(all_first_two_pages: list[Block]) -> str | None:
    text = "\n".join(b.text for b in all_first_two_pages)
    for pat in _VENUE_PATTERNS:
        m = pat.search(text)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip(" ,.;:")
    return None


def p13_extract_metadata(blocks: list[Block], fallback_title: str | None = None) -> PaperMetadata:
    """P13: Extract title, title_alt (bilingual), authors, year, venue, abstract, keywords, DOI."""
    active = sorted([b for b in blocks if b.type not in EXCLUDED_TYPES], key=lambda b: b.order)
    first_two_pages = [b for b in active if b.spans[0].page <= 1]
    all_first_two_pages = [b for b in blocks if b.spans and b.spans[0].page <= 1]

    p0_titles = [
        b for b in first_two_pages if b.type == BlockType.TITLE and b.text.strip()
    ]
    title: str | None = None
    title_alt: str | None = None

    if p0_titles:
        groups: list[list[Block]] = [[p0_titles[0]]]
        for tb in p0_titles[1:]:
            prev = groups[-1][-1]
            same_page = tb.spans[0].page == prev.spans[0].page
            consecutive = (tb.order - prev.order) <= 1
            same_lang = detect_text_lang(tb.text) == detect_text_lang(prev.text)
            if same_page and consecutive and same_lang:
                groups[-1].append(tb)
            else:
                groups.append([tb])

        def _join_title_group(grp: list[Block]) -> str:
            joined = grp[0].text.strip()
            for nxt in grp[1:]:
                nt = nxt.text.strip()
                sep = "" if (_CJK_RE.search(joined[-1:]) and _CJK_RE.search(nt[:1])) else " "
                joined = joined + sep + nt
            return joined

        title = _join_title_group(groups[0])
        if len(groups) > 1:
            title_alt = _join_title_group(groups[1])

    if title is None and first_two_pages:
        for idx, b in enumerate(first_two_pages[:15]):
            t = b.text.strip()
            m = _CN_TITLE_LABEL_RE.match(t)
            if m:
                parts = [m.group(1).strip()]
                for nxt in first_two_pages[idx + 1 : idx + 3]:
                    nt = nxt.text.strip()
                    if (
                        not nt
                        or _CN_COVER_STOP_RE.match(nt)
                        or _COVER_NOISE_RE.match(nt)
                        or len(nt) > 60
                    ):
                        break
                    parts.append(nt)
                title = "".join(parts)
                break

    if title is None and first_two_pages:
        for b in first_two_pages[:10]:
            t = b.text.strip()
            if (
                b.type in {BlockType.HEADING, BlockType.PARAGRAPH}
                and 5 <= len(t) <= 200
                and not _COVER_NOISE_RE.match(t)
                and not _CN_COVER_STOP_RE.match(t)
            ):
                title = t
                break
    if title is None:
        title = fallback_title

    # Detect secondary English title in Chinese journals (D4)
    if title and title_alt is None and detect_text_lang(title) in ("zh", "mixed"):
        for b in first_two_pages[:15]:
            t = b.text.strip()
            if (
                t != title
                and 12 <= len(t) <= 220
                and b.type in {BlockType.TITLE, BlockType.HEADING, BlockType.PARAGRAPH}
                and detect_text_lang(t) == "en"
                and not _ABSTRACT_HEAD_RE.match(t)
                and not _KEYWORDS_HEAD_RE.match(t)
            ):
                title_alt = t
                break

    abstracts = [b.text.strip() for b in active if b.type == BlockType.ABSTRACT and b.text.strip()]
    abstract = abstracts[0] if abstracts else None
    abstract_alt = abstracts[1] if len(abstracts) > 1 else None

    keywords: list[str] = []
    for b in first_two_pages:
        if b.type == BlockType.KEYWORDS:
            raw_kw = _KEYWORDS_HEAD_RE.sub("", b.text.strip())
            keywords.extend([k.strip() for k in re.split(r"[;,；，、]", raw_kw) if k.strip()])

    full_head_text = "\n".join(b.text for b in all_first_two_pages[:30])
    doi_m = _DOI_RE.search(full_head_text)
    arxiv_m = _ARXIV_RE.search(full_head_text)
    year_val = _parse_cn_year(full_head_text)
    if year_val is None:
        year_m = _YEAR_RE.search(full_head_text)
        if year_m:
            year_val = int(year_m.group(1))

    authors = _extract_authors(first_two_pages)
    venue = _extract_venue(all_first_two_pages[:40])

    doc_lang_raw = detect_text_lang(" ".join(b.text for b in active[:30]))
    doc_lang: Literal["zh", "en", "mixed"] = "en" if doc_lang_raw == "other" else doc_lang_raw

    return PaperMetadata(
        title=title,
        title_alt=title_alt,
        authors=authors,
        year=year_val,
        venue=venue,
        doi=doi_m.group(1) if doi_m else None,
        arxiv_id=arxiv_m.group(1) if arxiv_m else None,
        abstract=abstract,
        abstract_alt=abstract_alt,
        keywords=list(dict.fromkeys(keywords)),
        lang=doc_lang,
    )


def p14_compute_quality(
    pages: list[Page],
    blocks: list[Block],
    order_disagreement: float,
    extra_warnings: list[str] | None = None,
) -> ParseQuality:
    """P14: Compute ParseQuality metrics, human-readable warnings, and 0-100 score."""
    active = [b for b in blocks if b.type not in EXCLUDED_TYPES]
    blocks_by_type = dict(Counter(b.type.value for b in active))

    all_text = "".join(b.text for b in active)
    total_chars = max(1, len(all_text))
    garbled_chars = len(_GARBLED_RE.findall(all_text))
    garbled_ratio = round(garbled_chars / total_chars, 5)

    pages_with_blocks = {b.spans[0].page for b in active}
    empty_pages = [p.index for p in pages if p.index not in pages_with_blocks]
    ocr_pages = sum(1 for p in pages if p.is_ocr)

    warnings = list(extra_warnings or [])
    if empty_pages:
        human_pages = ", ".join(str(p + 1) for p in empty_pages[:5])
        warnings.append(f"第 {human_pages} 页未提取到正文内容。")
    if garbled_ratio > 0.02:
        warnings.append(
            f"检测到较高比例疑似乱码（{garbled_ratio:.1%}），建议尝试高精度模式重新解析。"
        )
    if ocr_pages > 0 and ocr_pages == len(pages):
        warnings.append("该文档为扫描版 PDF，已自动启用 OCR 识别。")

    score = 100.0
    score -= min(40.0, garbled_ratio * 800.0)
    score -= min(25.0, (len(empty_pages) / max(1, len(pages))) * 50.0)
    score -= min(20.0, order_disagreement * 30.0)
    if ocr_pages > 0:
        score -= 5.0
    score = round(max(0.0, min(100.0, score)), 1)

    return ParseQuality(
        pages=len(pages),
        ocr_pages=ocr_pages,
        blocks_by_type=blocks_by_type,
        garbled_ratio=garbled_ratio,
        order_disagreement=order_disagreement,
        empty_pages=empty_pages,
        warnings=warnings,
        score=score,
    )


def run_postprocess(
    doc: ParsedDocument,
    *,
    order_repair: Literal["auto", "off"] = "auto",
    fallback_title: str | None = None,
) -> ParsedDocument:
    """Execute the full P1–P14 post-processing pipeline on a ParsedDocument."""
    blocks = p1_normalize_coords(doc.blocks, doc.pages)
    blocks = p2_filter_headers_footers(blocks, doc.pages)
    is_vlm = (
        "vlm" in doc.parser.lower()
        or "hybrid" in doc.parser.lower()
        or str(doc.parser_version).startswith("3.")
    )
    blocks, pages, disagreement, p3_warnings = p3_repair_reading_order(
        blocks, doc.pages, order_repair=order_repair, is_vlm_parser=is_vlm
    )
    blocks = p4_fix_linebreaks_hyphens(blocks)
    blocks = p5_merge_cross_blocks(blocks)
    blocks = p6_build_section_hierarchy(blocks)
    blocks = p7_detect_special_sections(blocks)
    blocks = p8_bind_captions(blocks, pages)
    references = p9_parse_references(blocks)
    blocks = p10_detect_language(blocks)
    blocks = p11_expand_table_grid(blocks)
    metadata = p13_extract_metadata(blocks, fallback_title=fallback_title)
    quality = p14_compute_quality(pages, blocks, disagreement, p3_warnings)

    return doc.model_copy(
        update={
            "pages": pages,
            "blocks": blocks,
            "metadata": metadata,
            "references": references,
            "quality": quality,
        }
    )
