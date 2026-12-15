"""First-principles PDF layout, structure, figure, and table segmentation engine (v3.0).

Built directly on PDF primitives rather than brittle post-hoc regex patches:
1. Document-wide typography profile (character-weighted body font size) & 1D X-projection
   column/gutter model across pages.
2. Atomic span -> column-aware VisualLine reconstruction (re-assembling split number/title
   headings like '2.3' + 'Neural ODE' while never merging distinct heading rows).
3. Two-layer TOC / Heading engine: native PDF bookmarks (`doc.get_toc()`) matched to exact
   visual lines + typographic/structural line classifier when bookmarks are absent.
4. Column-safe Table detector: validates `find_tables()` against the 2-column gutter (re-running
   per-column when a false cross-column merge occurs) + booktabs horizontal-rule detector.
5. Caption-anchored Connected Visual Component Figure detector: determines exact column domain
   (left / right / full) from caption geometry + column model, stops at the nearest body-prose
   line above, and computes a tight bounding box around actual vector drawings + raster images.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Literal

import pymupdf

Rect = tuple[float, float, float, float]
ColKind = Literal["left", "right", "full"]

_FIG_CAP_RE = re.compile(
    r"^(?:(?:Figure|Fig\.?)\s*\d+(?:\.\d+)?(?:\s*[a-zA-Z])?\s*[:.：\-—]|图\s*\d+(?:[.\-]\d+)?(?:\s|$|[:：.]))",
    re.IGNORECASE,
)
_TAB_CAP_RE = re.compile(
    r"^(?:(?:Table|Tab\.?)\s*(?:[IVXLCDM]+|\d+(?:\.\d+)?)(?:\s*[:.：\-—]|\s*$)|表\s*\d+(?:[.\-]\d+)?(?:\s|$|[:：.]))",
    re.IGNORECASE,
)
_ROMAN_L1_RE = re.compile(r"^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s+[A-Za-z\u4e00-\u9fff]")
_CN_CHAPTER_RE = re.compile(r"^第\s*[一二三四五六七八九十百\d]+\s*[章节部分](?:\s+\S|\s*$)")
_CN_L1_RE = re.compile(r"^[一二三四五六七八九十]+、\s*\S")
_CN_L2_RE = re.compile(r"^[（(][一二三四五六七八九十\d]+[)）]\s*[^。；，：]{2,32}$")
_NUM_L3_RE = re.compile(
    r"^(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.?\s+(?:[A-Za-z\u4e00-\u9fff])"
)
_NUM_L2_RE = re.compile(
    r"^(?:(?:[1-9]|1\d|20)\.(?:[1-9]|1\d|20)\.?|[A-Z]\.)\s+(?:[A-Za-z\u4e00-\u9fff])"
)
_NUM_L1_RE = re.compile(r"^(?:[1-9]|1\d|20)\.?\s+(?:[A-Z][A-Za-z0-9\-/()&]*|[\u4e00-\u9fff])")
_STD_SEC_RE = re.compile(
    r"^(?:abstract|keywords|introduction|background|preliminar(?:y|ies)|related\s+work|"
    r"method(?:ology|s)?|approach|problem\s+formulation|experiments?(?:\s+and\s+results)?|"
    r"evaluation|results?|discussion|limitations?|conclusions?|acknowledg(?:e)?ments?|"
    r"references|bibliography|appendix(?:\s+[A-Z0-9]+)?|"
    r"摘\s*要|引\s*言|绪\s*论|目\s*录|相关工作|研究方法|实验(?:结果|分析)?|讨\s*论|结\s*论|致\s*谢|参考文献|附\s*录)$",
    re.IGNORECASE,
)
_HEADING_NOISE_RE = re.compile(
    r"(?:^[(\[]\s*\d+[a-z]?\s*[)\]]$)|(^[a-zA-Z]\d{1,2}$)|"
    r"[∂∑∫≈≠≤≥∈∀∃;{}。\uf000-\uf8ff\x00-\x1f]|=\s*[A-Za-z0-9(]|_[a-zA-Z0-9]|"
    r"^(?:Algorithm|Listing)\s+\d+"
)
_EQUATION_HINT_RE = re.compile(
    r"(\$\$.+\$\$|\\frac|\\sum|\\int|[∑∫√≈≠≤≥∞∂∇]|[=<>]\s*[a-zA-Z0-9\\(\[])"
)
_TOC_DOTS_RE = re.compile(r"(\.{3,}|…{2,}|·{3,})\s*[ivxlcdmIVXLCDM\d]+\s*$")


@dataclass
class SpanAtom:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float
    is_bold: bool
    is_italic: bool


@dataclass
class VisualLine:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float
    is_bold: bool
    is_italic: bool
    col: ColKind = "full"
    is_body_prose: bool = False
    matched_toc_level: int | None = None
    matched_toc_title: str | None = None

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

    @property
    def rect(self) -> Rect:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass
class ColumnModel:
    is_two_col: bool
    page_width: float
    page_height: float
    left_col: tuple[float, float]
    right_col: tuple[float, float]
    full_col: tuple[float, float]
    gutter: tuple[float, float]

    @property
    def mid(self) -> float:
        return (self.gutter[0] + self.gutter[1]) / 2.0

    def classify_span(self, x0: float, x1: float) -> ColKind:
        if not self.is_two_col:
            return "full"
        g_l, g_r = self.gutter
        if x1 <= g_r + 4.0:
            return "left"
        if x0 >= g_l - 4.0:
            return "right"
        return "full"

    def col_bounds(self, col: ColKind) -> tuple[float, float]:
        if col == "left":
            return self.left_col
        if col == "right":
            return self.right_col
        return self.full_col


@dataclass
class TocEntry:
    level: int
    title: str
    page: int  # 0-based
    y: float | None = None


@dataclass
class DocProfile:
    body_size: float
    is_two_col_doc: bool
    canonical_gutter: tuple[float, float] | None
    canonical_margins: tuple[float, float]
    toc_by_page: dict[int, list[TocEntry]] = field(default_factory=dict)
    has_toc: bool = False


def table_to_html(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    lines = ["<table>"]
    for idx, row in enumerate(rows):
        tag = "th" if idx == 0 else "td"
        cells = "".join(f"<{tag}>{html.escape((c or '').strip())}</{tag}>" for c in row)
        lines.append(f"<tr>{cells}</tr>")
    lines.append("</table>")
    return "".join(lines)


def _norm_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def _strip_sec_prefix(text: str) -> str:
    s = re.sub(
        r"^(?:(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s*|"
        r"[A-Z]\.\s*|"
        r"(?:\d+(?:\.\d+){0,3})\.?\s*|"
        r"第\s*[一二三四五六七八九十百\d]+\s*[章节部分]\s*)",
        "",
        text.strip(),
    )
    return _norm_alnum(s)


def _rect_overlap_ratio(a: Rect, b: Rect) -> float:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    return inter / area_a


def _rects_near(a: Rect, b: Rect, dx: float = 20.0, dy: float = 16.0) -> bool:
    return not (a[2] + dx < b[0] or b[2] + dx < a[0] or a[3] + dy < b[1] or b[3] + dy < a[1])


def _extract_raw_spans(page: pymupdf.Page) -> list[SpanAtom]:
    """Extract deduplicated atomic text spans from a PDF page."""
    page_dict = page.get_text("dict")  # type: ignore[no-untyped-call]
    if not isinstance(page_dict, dict):
        return []
    atoms: list[SpanAtom] = []
    seen: set[tuple[int, int, str]] = set()
    for blk in page_dict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for line in blk.get("lines", []):
            for sp in line.get("spans", []):
                txt = str(sp.get("text", ""))
                if not txt or not txt.strip():
                    continue
                bb = sp.get("bbox")
                if not bb or len(bb) < 4:
                    continue
                x0, y0, x1, y1 = (float(v) for v in bb[:4])
                if x1 <= x0 or y1 <= y0:
                    continue
                # Deduplicate identical overlaid chart text emitted multiple times in vector PDFs
                key = (int(round(x0)), int(round(y0)), txt.strip())
                if key in seen:
                    continue
                seen.add(key)
                flags = int(sp.get("flags", 0))
                font_name = str(sp.get("font", "")).lower()
                is_bold = bool(
                    (flags & 16) or "bold" in font_name or "medi" in font_name or "hei" in font_name
                )
                is_italic = bool((flags & 2) or "ital" in font_name or "obli" in font_name)
                atoms.append(
                    SpanAtom(
                        x0=x0,
                        y0=y0,
                        x1=x1,
                        y1=y1,
                        text=txt,
                        size=float(sp.get("size", 10.0)),
                        is_bold=is_bold,
                        is_italic=is_italic,
                    )
                )
    return atoms


def _detect_page_gutter(
    atoms: list[SpanAtom],
    width: float,
    height: float,
    body_size: float,
) -> tuple[float, float] | None:
    """1D X-projection whitespace gutter detector for a single page."""
    w_int = max(100, int(round(width)))
    hist = [0] * (w_int + 1)
    left_chars = 0
    right_chars = 0
    mid = width / 2.0

    for a in atoms:
        if a.y1 < height * 0.06 or a.y0 > height * 0.94:
            continue
        if not (body_size * 0.78 <= a.size <= body_size * 1.25):
            continue
        # Ignore very wide spans that are full-width titles/captions
        if (a.x1 - a.x0) > width * 0.58:
            continue
        cx = (a.x0 + a.x1) / 2.0
        n_ch = len(a.text.strip())
        if cx < mid:
            left_chars += n_ch
        else:
            right_chars += n_ch
        ix0 = max(0, int(a.x0))
        ix1 = min(w_int, int(a.x1))
        for x in range(ix0, ix1 + 1):
            hist[x] += 1

    if left_chars < 80 or right_chars < 80:
        return None

    # Search for contiguous low-occupancy gutter in the central band [0.42*W, 0.58*W]
    band_l = int(width * 0.42)
    band_r = int(width * 0.58)
    peak = max(hist[int(width * 0.12) : int(width * 0.88)] or [1])
    if peak < 3:
        return None
    low_thresh = max(1, int(peak * 0.06))

    best_start = -1
    best_end = -1
    cur_start = -1
    for x in range(band_l, band_r + 1):
        if hist[x] <= low_thresh:
            if cur_start == -1:
                cur_start = x
        else:
            if cur_start != -1:
                if (x - cur_start) > (best_end - best_start):
                    best_start, best_end = cur_start, x - 1
                cur_start = -1
    if cur_start != -1 and (band_r + 1 - cur_start) > (best_end - best_start):
        best_start, best_end = cur_start, band_r

    if best_start == -1 or (best_end - best_start) < 6:
        return None
    return (float(best_start), float(best_end))


def build_doc_profile(
    doc: pymupdf.Document,
    start_page: int,
    end_page: int,
) -> tuple[DocProfile, dict[int, list[SpanAtom]]]:
    """Pass 1: Compute document-wide body font size, canonical 2-col gutter, and native PDF TOC."""
    atoms_by_page: dict[int, list[SpanAtom]] = {}
    size_weights: dict[float, int] = {}
    x0_samples: list[float] = []
    x1_samples: list[float] = []

    for p_idx in range(start_page, end_page):
        page = doc[p_idx]
        h = float(page.rect.height)
        atoms = _extract_raw_spans(page)
        atoms_by_page[p_idx] = atoms
        for a in atoms:
            if a.y1 < h * 0.06 or a.y0 > h * 0.94:
                continue
            if a.size < 5.0:
                continue
            bucket = round(a.size * 2.0) / 2.0
            n = len(a.text.strip())
            size_weights[bucket] = size_weights.get(bucket, 0) + n
            if n >= 8:
                x0_samples.append(a.x0)
                x1_samples.append(a.x1)

    # Character-weighted median font size -> robust body_size
    body_size = 10.0
    if size_weights:
        total_w = sum(size_weights.values())
        acc = 0
        for sz in sorted(size_weights.keys()):
            acc += size_weights[sz]
            if acc >= total_w * 0.5:
                body_size = sz
                break

    # Detect per-page gutters
    gutters: list[tuple[float, float]] = []
    for p_idx in range(start_page, end_page):
        page = doc[p_idx]
        g = _detect_page_gutter(
            atoms_by_page[p_idx], float(page.rect.width), float(page.rect.height), body_size
        )
        if g is not None:
            gutters.append(g)

    total_checked = max(1, end_page - start_page)
    is_two_col_doc = len(gutters) >= max(1, int(total_checked * 0.35))
    canonical_gutter: tuple[float, float] | None = None
    if is_two_col_doc and gutters:
        g_ls = sorted(g[0] for g in gutters)
        g_rs = sorted(g[1] for g in gutters)
        canonical_gutter = (g_ls[len(g_ls) // 2], g_rs[len(g_rs) // 2])

    x0_samples.sort()
    x1_samples.sort()
    left_margin = x0_samples[max(0, int(len(x0_samples) * 0.05))] if x0_samples else 40.0
    right_margin = (
        x1_samples[min(len(x1_samples) - 1, int(len(x1_samples) * 0.95))] if x1_samples else 555.0
    )

    # Native PDF TOC bookmarks
    toc_by_page: dict[int, list[TocEntry]] = {}
    has_toc = False
    try:
        raw_toc = doc.get_toc(simple=False)  # type: ignore[no-untyped-call]
        for item in raw_toc or []:
            if len(item) < 3:
                continue
            lvl = max(1, min(3, int(item[0])))
            title = re.sub(r"\s+", " ", str(item[1] or "")).strip()
            p_num = int(item[2]) - 1  # PyMuPDF TOC pages are 1-based
            if not title or p_num < start_page or p_num >= end_page:
                continue
            dest_y: float | None = None
            if len(item) >= 4 and isinstance(item[3], dict):
                to_pt = item[3].get("to")
                if to_pt is not None and hasattr(to_pt, "y"):
                    dest_y = float(to_pt.y)
            toc_by_page.setdefault(p_num, []).append(
                TocEntry(level=lvl, title=title, page=p_num, y=dest_y)
            )
            has_toc = True
    except Exception:
        pass

    return (
        DocProfile(
            body_size=body_size,
            is_two_col_doc=is_two_col_doc,
            canonical_gutter=canonical_gutter,
            canonical_margins=(left_margin, right_margin),
            toc_by_page=toc_by_page,
            has_toc=has_toc,
        ),
        atoms_by_page,
    )


def build_page_column_model(
    atoms: list[SpanAtom],
    width: float,
    height: float,
    profile: DocProfile,
) -> ColumnModel:
    """Build exact column geometry for a page."""
    gutter = _detect_page_gutter(atoms, width, height, profile.body_size)
    if gutter is None and profile.is_two_col_doc and profile.canonical_gutter is not None:
        # Check if this page is genuinely single-column (e.g. cover/abstract/full-width prose)
        g_l, g_r = profile.canonical_gutter
        wide_prose = sum(
            1
            for a in atoms
            if (a.y1 >= height * 0.08 and a.y0 <= height * 0.92)
            and (profile.body_size * 0.85 <= a.size <= profile.body_size * 1.15)
            and a.x0 < g_l - 25.0
            and a.x1 > g_r + 25.0
            and len(a.text.strip()) >= 35
        )
        if wide_prose < 4:
            gutter = profile.canonical_gutter

    m_l = max(18.0, min(profile.canonical_margins[0], width * 0.15))
    m_r = min(width - 18.0, max(profile.canonical_margins[1], width * 0.85))
    if gutter is not None:
        g_l, g_r = gutter
        return ColumnModel(
            is_two_col=True,
            page_width=width,
            page_height=height,
            left_col=(m_l, g_l),
            right_col=(g_r, m_r),
            full_col=(m_l, m_r),
            gutter=(g_l, g_r),
        )
    return ColumnModel(
        is_two_col=False,
        page_width=width,
        page_height=height,
        left_col=(m_l, m_r),
        right_col=(m_l, m_r),
        full_col=(m_l, m_r),
        gutter=(width / 2.0, width / 2.0),
    )


def _join_spans_to_line(
    spans: list[SpanAtom], col_model: ColumnModel, body_size: float
) -> VisualLine:
    spans_sorted = sorted(spans, key=lambda s: (s.x0, s.y0))
    parts: list[str] = []
    for idx, sp in enumerate(spans_sorted):
        t = sp.text
        if idx > 0:
            prev = spans_sorted[idx - 1]
            gap = sp.x0 - prev.x1
            if gap > max(1.2, 0.16 * min(prev.size, sp.size)) and not (
                parts[-1].endswith(" ") or t.startswith(" ")
            ):
                parts.append(" ")
        parts.append(t)
    text = re.sub(r"\s+", " ", "".join(parts)).strip()
    x0 = min(s.x0 for s in spans_sorted)
    y0 = min(s.y0 for s in spans_sorted)
    x1 = max(s.x1 for s in spans_sorted)
    y1 = max(s.y1 for s in spans_sorted)

    # Character-weighted dominant font size & bold status
    total_ch = sum(max(1, len(s.text.strip())) for s in spans_sorted)
    bold_ch = sum(max(1, len(s.text.strip())) for s in spans_sorted if s.is_bold)
    ital_ch = sum(max(1, len(s.text.strip())) for s in spans_sorted if s.is_italic)
    max_sz = max(s.size for s in spans_sorted)
    avg_sz = sum(s.size * max(1, len(s.text.strip())) for s in spans_sorted) / max(1, total_ch)
    size = max_sz if (max_sz - avg_sz) < 1.5 else avg_sz
    is_bold = (bold_ch / max(1, total_ch)) >= 0.55
    is_italic = (ital_ch / max(1, total_ch)) >= 0.60

    col = col_model.classify_span(x0, x1)
    c_x0, c_x1 = col_model.col_bounds(col)
    col_w = max(1.0, c_x1 - c_x0)
    w = x1 - x0

    letters = len(re.findall(r"[A-Za-z\u4e00-\u9fff]", text))
    digits = len(re.findall(r"\d", text))
    is_subfig_label = bool(
        re.match(r"^\([a-z]\)\s+", text) or len(re.findall(r"\([a-z]\)\s+", text)) >= 2
    )
    max_internal_gap = max(
        ((spans_sorted[k].x0 - spans_sorted[k - 1].x1) for k in range(1, len(spans_sorted))),
        default=0.0,
    )
    is_body_prose = (
        len(text) >= 28
        and x0 <= c_x0 + 22.0
        and w >= col_w * 0.65
        and max_internal_gap < col_w * 0.16
        and (body_size * 0.84 <= size <= body_size * 1.15)
        and not is_bold
        and not is_subfig_label
        and not _FIG_CAP_RE.match(text)
        and not _TAB_CAP_RE.match(text)
        and (letters / max(1, len(text))) >= 0.52
        and (digits / max(1, len(text))) < 0.20
    )

    return VisualLine(
        x0=x0,
        y0=y0,
        x1=x1,
        y1=y1,
        text=text,
        size=size,
        is_bold=is_bold,
        is_italic=is_italic,
        col=col,
        is_body_prose=is_body_prose,
    )


def reconstruct_visual_lines(
    atoms: list[SpanAtom],
    col_model: ColumnModel,
    body_size: float,
) -> list[VisualLine]:
    """Pass 2: Re-assemble atomic spans into column-respecting VisualLines."""
    if not atoms:
        return []

    # Group spans by vertical center first, then split by column gutter if separated
    sorted_atoms = sorted(atoms, key=lambda a: ((a.y0 + a.y1) / 2.0, a.x0))
    y_rows: list[list[SpanAtom]] = []
    for a in sorted_atoms:
        acy = (a.y0 + a.y1) / 2.0
        ah = max(1.0, a.y1 - a.y0)
        if y_rows:
            last_row = y_rows[-1]
            rcy = sum((s.y0 + s.y1) / 2.0 for s in last_row) / len(last_row)
            rh = max(1.0, min(s.y1 - s.y0 for s in last_row))
            if abs(acy - rcy) <= max(2.2, 0.48 * min(ah, rh)):
                last_row.append(a)
                continue
        y_rows.append([a])

    lines: list[VisualLine] = []
    g_l, g_r = col_model.gutter
    for row in y_rows:
        row_sorted = sorted(row, key=lambda s: s.x0)
        if not col_model.is_two_col:
            line = _join_spans_to_line(row_sorted, col_model, body_size)
            if line.text:
                lines.append(line)
            continue

        # Check if spans in this row actually bridge the gutter or belong to separate columns
        bridges_gutter = any(s.x0 < g_l - 4.0 and s.x1 > g_r + 4.0 for s in row_sorted)
        if not bridges_gutter:
            # Only bridge across gutter if gap is tiny AND font style is compatible
            for i in range(len(row_sorted) - 1):
                s_l, s_r = row_sorted[i], row_sorted[i + 1]
                if (
                    s_l.x1 <= g_r + 4.0
                    and s_r.x0 >= g_l - 4.0
                    and (s_r.x0 - s_l.x1) <= 5.0
                    and abs(s_l.size - s_r.size) <= 1.2
                    and s_l.is_bold == s_r.is_bold
                ):
                    bridges_gutter = True
                    break

        if bridges_gutter:
            line = _join_spans_to_line(row_sorted, col_model, body_size)
            if line.text:
                lines.append(line)
        else:
            left_s = [s for s in row_sorted if (s.x0 + s.x1) / 2.0 < col_model.mid]
            right_s = [s for s in row_sorted if (s.x0 + s.x1) / 2.0 >= col_model.mid]
            if left_s:
                ll = _join_spans_to_line(left_s, col_model, body_size)
                if ll.text:
                    lines.append(ll)
            if right_s:
                rl = _join_spans_to_line(right_s, col_model, body_size)
                if rl.text:
                    lines.append(rl)

    return lines


def _extract_drawings_and_images(
    page: pymupdf.Page, width: float, height: float
) -> tuple[list[Rect], list[Rect], list[Rect]]:
    """Return (drawing_rects, horizontal_rules, image_rects)."""
    drawing_rects: list[Rect] = []
    h_rules: list[Rect] = []
    try:
        for drw in page.get_drawings() or []:  # type: ignore[no-untyped-call]
            dr = drw.get("rect")
            if dr is None:
                continue
            dx0, dy0, dx1, dy1 = float(dr.x0), float(dr.y0), float(dr.x1), float(dr.y1)
            dw, dh = dx1 - dx0, dy1 - dy0
            if dw < 1.0 and dh < 1.0:
                continue
            if dw > width * 0.96 and dh > height * 0.90:
                continue
            if dy1 < height * 0.055 or dy0 > height * 0.945:
                continue
            drawing_rects.append((dx0, dy0, dx1, dy1))
            if dh <= 3.5 and dw >= 30.0:
                h_rules.append((dx0, dy0, dx1, dy1))
    except Exception:
        pass

    image_rects: list[Rect] = []
    try:
        for info in page.get_image_info(xrefs=True) or []:  # type: ignore[no-untyped-call]
            bb = info.get("bbox")
            if not bb or len(bb) < 4:
                continue
            ix0, iy0, ix1, iy1 = (float(v) for v in bb[:4])
            iw, ih = ix1 - ix0, iy1 - iy0
            if iw < 6.0 or ih < 6.0:
                continue
            if iw > width * 0.96 and ih > height * 0.90:
                continue
            image_rects.append((ix0, iy0, ix1, iy1))
    except Exception:
        pass

    return drawing_rects, h_rules, image_rects


def _group_caption_blocks(
    lines: list[VisualLine], cap_re: re.Pattern[str], col_model: ColumnModel
) -> list[tuple[Rect, str, ColKind]]:
    """Find caption lead lines and merge their immediate multi-line continuations."""
    caps: list[tuple[Rect, str, ColKind]] = []
    by_col: dict[ColKind, list[VisualLine]] = {"full": [], "left": [], "right": []}
    for ln in lines:
        by_col[ln.col].append(ln)
    for c_lines in by_col.values():
        c_lines.sort(key=lambda x: (x.y0, x.x0))

    for c_lines in by_col.values():
        i = 0
        while i < len(c_lines):
            ln = c_lines[i]
            if cap_re.match(ln.text):
                grp = [ln]
                j = i + 1
                while j < len(c_lines):
                    nxt = c_lines[j]
                    dy = nxt.y0 - grp[-1].y1
                    if (
                        0.0 <= dy <= max(4.5, grp[-1].height * 0.55)
                        and abs(nxt.size - ln.size) <= 1.2
                        and not _FIG_CAP_RE.match(nxt.text)
                        and not _TAB_CAP_RE.match(nxt.text)
                        and not _is_structural_heading_line(nxt, col_model, ln.size, False)
                        and min(nxt.x1, ln.x1) - max(nxt.x0, ln.x0) > 20.0
                    ):
                        grp.append(nxt)
                        j += 1
                        continue
                    break
                rx0 = min(g.x0 for g in grp)
                ry0 = min(g.y0 for g in grp)
                rx1 = max(g.x1 for g in grp)
                ry1 = max(g.y1 for g in grp)
                txt = " ".join(g.text for g in grp)
                # Final column determination from combined caption bbox
                final_col = col_model.classify_span(rx0, rx1)
                caps.append(((rx0, ry0, rx1, ry1), txt, final_col))
                i = j
            else:
                i += 1
    return caps


def _is_structural_heading_line(
    ln: VisualLine,
    col_model: ColumnModel,
    body_size: float,
    roman_paper: bool,
) -> bool:
    s = ln.text.strip()
    if len(s) < 3 or len(s) > 110:
        return False
    if _HEADING_NOISE_RE.search(s) or _FIG_CAP_RE.match(s) or _TAB_CAP_RE.match(s):
        return False
    if s.endswith((".", "。", ",", "，", ";", "；")):
        return False
    if _TOC_DOTS_RE.search(s):
        return False
    if not (
        ln.size >= body_size * 1.05 or ln.is_bold or _STD_SEC_RE.match(s) or _ROMAN_L1_RE.match(s)
    ):
        return False
    # Must be left-aligned to column margin (or centered for Roman/Standard headings)
    c_x0, _c_x1 = col_model.col_bounds(ln.col)
    left_aligned = ln.x0 <= c_x0 + 30.0
    if (
        _ROMAN_L1_RE.match(s)
        or _STD_SEC_RE.match(s)
        or _CN_CHAPTER_RE.match(s)
        or _CN_L1_RE.match(s)
    ):
        return True
    if not left_aligned:
        return False
    if _CN_L2_RE.match(s):
        return True
    if roman_paper:
        return bool(re.match(r"^[A-Z]\.\s+[A-Z]", s))
    return bool(_NUM_L3_RE.match(s) or _NUM_L2_RE.match(s) or _NUM_L1_RE.match(s))


@dataclass
class DetectedTable:
    bbox: Rect
    text: str
    table_html: str | None = None
    table_cells: list[list[str]] | None = None
    caption_text: str | None = None


def detect_tables_column_safe(
    page: pymupdf.Page,
    lines: list[VisualLine],
    h_rules: list[Rect],
    col_model: ColumnModel,
    body_size: float,
    roman_paper: bool,
) -> list[DetectedTable]:
    """Pass 3: Column-safe `find_tables()` + caption-anchored booktabs detector."""
    results: list[DetectedTable] = []
    tab_caps = _group_caption_blocks(lines, _TAB_CAP_RE, col_model)
    g_l, g_r = col_model.gutter

    def _run_find_tables(clip: pymupdf.Rect | None = None) -> list[DetectedTable]:
        found: list[DetectedTable] = []
        try:
            finder = page.find_tables(clip=clip) if clip is not None else page.find_tables()  # type: ignore[no-untyped-call]
            for tbl in getattr(finder, "tables", []):
                tb: Rect = tuple(float(v) for v in tbl.bbox)  # type: ignore[assignment]
                extracted = tbl.extract() or []
                clean_rows = [
                    [(cell or "").strip() for cell in row]
                    for row in extracted
                    if any((c or "").strip() for c in row)
                ]
                if len(clean_rows) >= 2 and len(clean_rows[0]) >= 2:
                    found.append(
                        DetectedTable(
                            bbox=tb,
                            text="\n".join("| " + " | ".join(r) + " |" for r in clean_rows),
                            table_html=table_to_html(clean_rows),
                            table_cells=clean_rows,
                        )
                    )
        except Exception:
            pass
        return found

    raw_tables = _run_find_tables()
    for dt in raw_tables:
        tb = dt.bbox
        if col_model.is_two_col and tb[0] < g_l - 8.0 and tb[2] > g_r + 8.0:
            # Reject cross-gutter table if a single-column Table caption sits directly above it
            has_single_col_cap = any(
                c_col != "full" and -8.0 <= (tb[1] - cb[3]) <= 35.0 for cb, _ctxt, c_col in tab_caps
            )
            # Require at least 2 gutter-crossing horizontal rules inside the table body or a full-width caption
            wide_rule_count = sum(
                1
                for r in h_rules
                if r[0] < g_l - 8.0 and r[2] > g_r + 8.0 and (tb[1] - 2.0 <= r[1] <= tb[3] + 4.0)
            )
            has_wide_cap = any(
                c_col == "full" and -8.0 <= (tb[1] - cb[3]) <= 40.0 for cb, _ctxt, c_col in tab_caps
            )
            if has_single_col_cap or not (wide_rule_count >= 2 or has_wide_cap):
                # False cross-column merge! Discard and let column-strict booktabs detector handle it
                continue
        # Deduplicate overlapping tables
        if any(_rect_overlap_ratio(tb, ex.bbox) > 0.45 for ex in results):
            continue
        results.append(dt)

    # Booktabs / horizontal-rule tables anchored below Table captions missed by find_tables()
    for cb, ctxt, c_col in tab_caps:
        col_x0, col_x1 = col_model.col_bounds(c_col)
        col_w = max(1.0, col_x1 - col_x0)
        # Skip if already covered by an existing detected table in this column
        if any(
            -20.0 <= (t.bbox[1] - cb[3]) <= 50.0
            and min(t.bbox[2], col_x1) - max(t.bbox[0], col_x0) >= 30.0
            for t in results
        ):
            continue

        y_top = cb[3] + 1.0
        y_bot = col_model.page_height * 0.93
        for ln in lines:
            if ln.y0 <= cb[3] + 1.0:
                continue
            if min(ln.x1, col_x1) - max(ln.x0, col_x0) < 16.0:
                continue
            is_stop = (
                bool(_FIG_CAP_RE.match(ln.text))
                or bool(_TAB_CAP_RE.match(ln.text))
                or _is_structural_heading_line(ln, col_model, body_size, roman_paper)
                or ln.is_body_prose
            )
            if is_stop and ln.y0 - 4.0 < y_bot:
                y_bot = ln.y0 - 4.0
        for t in results:
            if (
                t.bbox[1] > cb[3] + 1.0
                and min(t.bbox[2], col_x1) - max(t.bbox[0], col_x0) >= 20.0
                and t.bbox[1] - 4.0 < y_bot
            ):
                y_bot = t.bbox[1] - 4.0

        if y_bot - y_top < 28.0:
            continue

        band_rules = [
            r
            for r in h_rules
            if r[1] >= y_top - 4.0
            and r[3] <= y_bot + 4.0
            and r[0] >= col_x0 - 12.0
            and r[2] <= col_x1 + 12.0
            and (r[2] - r[0]) >= col_w * 0.35
        ]
        band_lines = [
            ln
            for ln in lines
            if ln.y0 >= y_top - 2.0
            and ln.y1 <= y_bot + 2.0
            and ln.x0 >= col_x0 - 10.0
            and ln.x1 <= col_x1 + 10.0
        ]
        if len(band_rules) >= 2:
            rule_y0 = min(r[1] for r in band_rules)
            rule_y1 = max(r[3] for r in band_rules)
            enclosed = [
                ln for ln in band_lines if ln.y0 >= rule_y0 - 4.0 and ln.y1 <= rule_y1 + 4.0
            ]
            all_r = band_rules + [ln.rect for ln in enclosed]
            tx0 = max(col_x0 - 4.0, min(r[0] for r in all_r) - 2.0)
            ty0 = max(y_top, min(r[1] for r in all_r) - 2.0)
            tx1 = min(col_x1 + 4.0, max(r[2] for r in all_r) + 2.0)
            ty1 = min(y_bot, max(r[3] for r in all_r) + 2.0)
            if (tx1 - tx0) >= 50.0 and (ty1 - ty0) >= 26.0:
                summary = "\n".join(ln.text for ln in sorted(enclosed, key=lambda x: (x.y0, x.x0)))
                results.append(DetectedTable(bbox=(tx0, ty0, tx1, ty1), text=summary or ctxt))
        elif len(band_lines) >= 3:
            all_r = [ln.rect for ln in band_lines]
            tx0 = max(col_x0 - 4.0, min(r[0] for r in all_r) - 2.0)
            ty0 = max(y_top, min(r[1] for r in all_r) - 2.0)
            tx1 = min(col_x1 + 4.0, max(r[2] for r in all_r) + 2.0)
            ty1 = min(y_bot, max(r[3] for r in all_r) + 2.0)
            if (tx1 - tx0) >= 60.0 and (ty1 - ty0) >= 28.0:
                summary = "\n".join(
                    ln.text for ln in sorted(band_lines, key=lambda x: (x.y0, x.x0))
                )
                results.append(DetectedTable(bbox=(tx0, ty0, tx1, ty1), text=summary or ctxt))

    return results


def detect_figures_visual_components(
    lines: list[VisualLine],
    drawing_rects: list[Rect],
    image_rects: list[Rect],
    table_bboxes: list[Rect],
    col_model: ColumnModel,
    body_size: float,
    roman_paper: bool,
) -> list[Rect]:
    """Pass 4: Caption-anchored connected visual component figure detector."""
    fig_caps = _group_caption_blocks(lines, _FIG_CAP_RE, col_model)
    fig_rects: list[Rect] = []
    consumed_img_idx: set[int] = set()

    for cb, _ctxt, c_col in fig_caps:
        col_x0, col_x1 = col_model.col_bounds(c_col)
        cy0 = cb[1]

        # Find tight vertical ceiling y_top above this caption in its column domain
        y_top = col_model.page_height * 0.06
        for ln in lines:
            if ln.y1 >= cy0 - 2.0:
                continue
            if min(ln.x1, col_x1) - max(ln.x0, col_x0) < 16.0:
                continue
            is_stop = (
                bool(_FIG_CAP_RE.match(ln.text))
                or bool(_TAB_CAP_RE.match(ln.text))
                or _is_structural_heading_line(ln, col_model, body_size, roman_paper)
                or ln.is_body_prose
            )
            if is_stop and ln.y1 + 4.0 > y_top:
                y_top = ln.y1 + 4.0
        for tb in table_bboxes:
            if (
                tb[3] < cy0 - 2.0
                and min(tb[2], col_x1) - max(tb[0], col_x0) >= 16.0
                and tb[3] + 4.0 > y_top
            ):
                y_top = tb[3] + 4.0

        if (cy0 - 2.0) - y_top < 30.0:
            continue

        # Collect vector drawings & raster images strictly inside [col_x0, col_x1] x [y_top, cy0]
        band_graphics: list[tuple[Rect, int | None]] = []
        for dr in drawing_rects:
            if (
                dr[1] >= y_top - 6.0
                and dr[3] <= cy0 + 2.0
                and dr[0] >= col_x0 - 12.0
                and dr[2] <= col_x1 + 12.0
            ):
                band_graphics.append((dr, None))
        for idx, ir in enumerate(image_rects):
            if (
                ir[1] >= y_top - 6.0
                and ir[3] <= cy0 + 2.0
                and ir[0] >= col_x0 - 12.0
                and ir[2] <= col_x1 + 12.0
            ):
                band_graphics.append((ir, idx))

        if band_graphics:
            # Seed connected components from graphics near the caption (within 65pt vertically)
            seeds = [i for i, (r, _) in enumerate(band_graphics) if (cy0 - r[3]) <= 65.0]
            if not seeds:
                # Fallback: pick lowest graphic in band
                lowest_i = max(range(len(band_graphics)), key=lambda i: band_graphics[i][0][3])
                seeds = [lowest_i]

            kept = set(seeds)
            queue = list(seeds)
            while queue:
                cur_i = queue.pop()
                cur_r = band_graphics[cur_i][0]
                for nxt_i, (nxt_r, _) in enumerate(band_graphics):
                    if nxt_i in kept:
                        continue
                    if _rects_near(cur_r, nxt_r, dx=44.0, dy=26.0):
                        kept.add(nxt_i)
                        queue.append(nxt_i)

            kept_rects = [band_graphics[i][0] for i in kept]
            for i in kept:
                img_id = band_graphics[i][1]
                if img_id is not None:
                    consumed_img_idx.add(img_id)

            gx0 = min(r[0] for r in kept_rects)
            gy0 = min(r[1] for r in kept_rects)
            gx1 = max(r[2] for r in kept_rects)
            gy1 = max(r[3] for r in kept_rects)

            # Expand gently to include nearby chart axis labels / legends / subfigure labels
            for ln in lines:
                if (
                    ln.y0 >= y_top - 4.0
                    and ln.y1 <= cy0 - 1.0
                    and ln.x0 >= col_x0 - 10.0
                    and ln.x1 <= col_x1 + 10.0
                    and not ln.is_body_prose
                    and not _FIG_CAP_RE.match(ln.text)
                    and not _TAB_CAP_RE.match(ln.text)
                    and _rects_near((gx0, gy0, gx1, gy1), ln.rect, dx=18.0, dy=14.0)
                ):
                    gx0 = min(gx0, ln.x0)
                    gy0 = min(gy0, ln.y0)
                    gx1 = max(gx1, ln.x1)
                    gy1 = max(gy1, ln.y1)

            fx0 = max(col_x0 - 4.0 if c_col != "full" else 12.0, gx0 - 3.0)
            fy0 = max(y_top - 2.0, gy0 - 3.0)
            fx1 = min(col_x1 + 4.0 if c_col != "full" else col_model.page_width - 12.0, gx1 + 3.0)
            fy1 = min(cy0 - 2.0, gy1 + 3.0)
        else:
            # Pure raster/XObject figure without vector primitives: tight band fallback
            fx0, fy0, fx1, fy1 = col_x0, y_top, col_x1, cy0 - 3.0

        if (fx1 - fx0) >= 36.0 and (fy1 - fy0) >= 28.0:
            fig_rects.append((fx0, fy0, fx1, fy1))

    # Standalone large raster images not covered by any caption-anchored figure
    remaining: list[Rect] = []
    for idx, ir in enumerate(image_rects):
        if idx in consumed_img_idx:
            continue
        if (ir[2] - ir[0]) < 48.0 or (ir[3] - ir[1]) < 48.0:
            continue
        if any(_rect_overlap_ratio(ir, fr) > 0.35 for fr in fig_rects):
            continue
        if any(_rect_overlap_ratio(ir, tb) > 0.35 for tb in table_bboxes):
            continue
        remaining.append(ir)

    # Merge adjacent remaining raster fragments within the same column
    while remaining:
        cur = remaining.pop(0)
        cur_col = col_model.classify_span(cur[0], cur[2])
        merged = True
        while merged:
            merged = False
            rest: list[Rect] = []
            for r in remaining:
                r_col = col_model.classify_span(r[0], r[2])
                same_col = (cur_col == r_col) or (cur_col == "full") or (r_col == "full")
                if same_col and _rects_near(cur, r, dx=28.0, dy=20.0):
                    cur = (
                        min(cur[0], r[0]),
                        min(cur[1], r[1]),
                        max(cur[2], r[2]),
                        max(cur[3], r[3]),
                    )
                    merged = True
                else:
                    rest.append(r)
            remaining = rest
        fig_rects.append(cur)

    return fig_rects


def match_bookmarks_to_lines(
    lines: list[VisualLine],
    page_toc: list[TocEntry],
    media_bboxes: list[Rect],
) -> None:
    """Annotate VisualLines with exact native PDF bookmark level/title when matched."""
    if not page_toc or not lines:
        return

    eligible: list[VisualLine] = []
    for ln in lines:
        if any(_rect_overlap_ratio(ln.rect, mb) > 0.35 for mb in media_bboxes):
            continue
        if _FIG_CAP_RE.match(ln.text) or _TAB_CAP_RE.match(ln.text):
            continue
        eligible.append(ln)

    used_line_ids: set[int] = set()
    for entry in page_toc:
        t_full = _norm_alnum(entry.title)
        t_core = _strip_sec_prefix(entry.title)
        if not t_full:
            continue

        best_idx = -1
        best_score = 0.0
        for idx, ln in enumerate(eligible):
            if idx in used_line_ids:
                continue
            l_full = _norm_alnum(ln.text)
            l_core = _strip_sec_prefix(ln.text)
            if not l_full:
                continue

            score = 0.0
            if l_full == t_full:
                score = 100.0
            elif t_core and l_core and (l_core == t_core):
                score = 92.0
            elif len(t_core) >= 5 and l_core and (t_core in l_core or l_core in t_core):
                ratio = min(len(t_core), len(l_core)) / max(len(t_core), len(l_core))
                if ratio >= 0.60:
                    score = 75.0 * ratio
            elif len(t_full) >= 5 and (t_full in l_full or l_full in t_full):
                ratio = min(len(t_full), len(l_full)) / max(len(t_full), len(l_full))
                if ratio >= 0.60:
                    score = 70.0 * ratio

            if score > 0.0:
                # Prefer lines close to bookmark destination Y if available
                if entry.y is not None:
                    dy = abs(ln.y0 - entry.y)
                    if dy <= 28.0:
                        score += 12.0
                    elif dy <= 80.0:
                        score += 5.0
                if ln.is_bold:
                    score += 4.0
                if score > best_score:
                    best_score = score
                    best_idx = idx

        if best_idx >= 0 and best_score >= 45.0:
            used_line_ids.add(best_idx)
            eligible[best_idx].matched_toc_level = entry.level
            eligible[best_idx].matched_toc_title = entry.title


@dataclass
class AssembledBlock:
    kind: Literal["title", "heading", "figure_caption", "table_caption", "equation", "paragraph"]
    bbox: Rect
    text: str
    heading_level: int | None = None


def assemble_text_blocks(
    lines: list[VisualLine],
    media_bboxes: list[Rect],
    col_model: ColumnModel,
    body_size: float,
    page_index: int,
    has_toc: bool,
    roman_paper: bool,
) -> list[AssembledBlock]:
    """Pass 5: Assemble non-media VisualLines into clean, column-ordered semantic blocks."""
    # Filter out lines sitting inside figure or table bounding boxes, and running page headers
    kept_lines: list[VisualLine] = []
    for ln in lines:
        if any(_rect_overlap_ratio(ln.rect, mb) > 0.30 for mb in media_bboxes):
            continue
        if (
            page_index > 0
            and ln.y1 <= col_model.page_height * 0.088
            and ln.size <= body_size * 0.96
            and not _FIG_CAP_RE.match(ln.text)
            and not _TAB_CAP_RE.match(ln.text)
        ):
            continue
        kept_lines.append(ln)

    if not kept_lines:
        return []

    # Sort in true reading order: split vertically only by genuine full-width structural bands
    # (top-of-page title/banner or full-width figure/table captions), never by accidental mid-page prose merges.
    sorted_y = sorted(kept_lines, key=lambda x: (x.y0, x.x0))
    ordered_lines: list[VisualLine] = []
    band_buf: list[VisualLine] = []

    def _flush_band() -> None:
        if not band_buf:
            return
        lefts = sorted(
            [x for x in band_buf if x.col == "left" or (x.col == "full" and x.cx < col_model.mid)],
            key=lambda x: (x.y0, x.x0),
        )
        rights = sorted(
            [
                x
                for x in band_buf
                if x.col == "right" or (x.col == "full" and x.cx >= col_model.mid)
            ],
            key=lambda x: (x.y0, x.x0),
        )
        ordered_lines.extend(lefts)
        ordered_lines.extend(rights)
        band_buf.clear()

    for ln in sorted_y:
        is_full_caption = ln.col == "full" and bool(
            _FIG_CAP_RE.match(ln.text) or _TAB_CAP_RE.match(ln.text)
        )
        is_top_banner = (
            ln.col == "full"
            and ln.width >= col_model.page_width * 0.48
            and (
                (page_index == 0 and ln.y0 < col_model.page_height * 0.36)
                or ln.y1 < col_model.page_height * 0.16
            )
        )
        is_true_full_band = (not col_model.is_two_col) or is_full_caption or is_top_banner
        if is_true_full_band:
            _flush_band()
            ordered_lines.append(ln)
        else:
            band_buf.append(ln)
    _flush_band()

    # Classify each line's semantic role before grouping paragraphs
    def _line_role(ln: VisualLine) -> tuple[str, int | None]:
        s = ln.text.strip()
        if _FIG_CAP_RE.match(s):
            return ("figure_caption", None)
        if _TAB_CAP_RE.match(s):
            return ("table_caption", None)
        if (
            page_index == 0
            and ln.y0 < col_model.page_height * 0.28
            and ln.size >= body_size * 1.32
            and len(s) < 220
            and ln.matched_toc_level is None
        ):
            return ("title", None)
        in_running_header = ln.y1 <= col_model.page_height * 0.085 and ln.size <= body_size * 0.96
        if not in_running_header:
            if ln.matched_toc_level is not None:
                return ("heading", ln.matched_toc_level)
            if not has_toc and _is_structural_heading_line(ln, col_model, body_size, roman_paper):
                lvl = 1
                if _CN_L2_RE.match(s) or _NUM_L2_RE.match(s):
                    lvl = 2
                elif _NUM_L3_RE.match(s):
                    lvl = 3
                return ("heading", lvl)
            # Even when has_toc=True, keep explicit top-level standard/numbered headings missed by bookmarks
            if (
                has_toc
                and _is_structural_heading_line(ln, col_model, body_size, roman_paper)
                and (
                    _STD_SEC_RE.match(s)
                    or _ROMAN_L1_RE.match(s)
                    or _NUM_L1_RE.match(s)
                    or _NUM_L2_RE.match(s)
                    or _CN_CHAPTER_RE.match(s)
                )
            ):
                lvl = 2 if _NUM_L2_RE.match(s) else 1
                return ("heading", lvl)
        if (
            not ln.is_body_prose
            and len(s) < 160
            and _EQUATION_HINT_RE.search(s)
            and (s.startswith("$$") or "=" in s or "\\" in s or "∂" in s)
            and len(s.split()) < 22
        ):
            return ("equation", None)
        return ("paragraph", None)

    blocks: list[AssembledBlock] = []
    i = 0
    while i < len(ordered_lines):
        ln = ordered_lines[i]
        role, h_lvl = _line_role(ln)

        if role == "heading":
            # Never merge headings with paragraphs or with another numbered heading!
            # Only merge a wrapped continuation line of the SAME heading (same size, bold, small dy, no new prefix)
            grp = [ln]
            j = i + 1
            while j < len(ordered_lines):
                nxt = ordered_lines[j]
                dy = nxt.y0 - grp[-1].y1
                nxt_role, _ = _line_role(nxt)
                starts_new_sec = bool(
                    re.match(
                        r"^(?:\d+(?:\.\d+)*\.?\s+|[A-Z]\.\s+|[IVX]+\.\s+|第\s*[一二三四五六七八九十\d]+)",
                        nxt.text,
                    )
                )
                if (
                    nxt.col == ln.col
                    and nxt_role == "paragraph"
                    and not starts_new_sec
                    and 0.0 <= dy <= max(4.0, ln.height * 0.45)
                    and abs(nxt.size - ln.size) <= 0.8
                    and nxt.is_bold == ln.is_bold
                    and len(nxt.text) < 70
                    and not nxt.is_body_prose
                    and not nxt.text.endswith((".", "。"))
                ):
                    grp.append(nxt)
                    j += 1
                else:
                    break
            blocks.append(
                AssembledBlock(
                    kind="heading",
                    bbox=(
                        min(g.x0 for g in grp),
                        min(g.y0 for g in grp),
                        max(g.x1 for g in grp),
                        max(g.y1 for g in grp),
                    ),
                    text=" ".join(g.text for g in grp),
                    heading_level=h_lvl or 1,
                )
            )
            i = j
            continue

        if role in ("figure_caption", "table_caption"):
            grp = [ln]
            j = i + 1
            while j < len(ordered_lines):
                nxt = ordered_lines[j]
                dy = nxt.y0 - grp[-1].y1
                nxt_role, _ = _line_role(nxt)
                if (
                    nxt.col == ln.col
                    and nxt_role == "paragraph"
                    and 0.0 <= dy <= max(4.5, grp[-1].height * 0.55)
                    and abs(nxt.size - ln.size) <= 1.2
                    and min(nxt.x1, ln.x1) - max(nxt.x0, ln.x0) > 20.0
                ):
                    grp.append(nxt)
                    j += 1
                else:
                    break
            blocks.append(
                AssembledBlock(
                    kind=role,  # type: ignore[arg-type]
                    bbox=(
                        min(g.x0 for g in grp),
                        min(g.y0 for g in grp),
                        max(g.x1 for g in grp),
                        max(g.y1 for g in grp),
                    ),
                    text="\n".join(g.text for g in grp),
                )
            )
            i = j
            continue

        if role in ("title", "equation"):
            grp = [ln]
            j = i + 1
            if role == "title":
                while j < len(ordered_lines):
                    nxt = ordered_lines[j]
                    nxt_role, _ = _line_role(nxt)
                    dy = nxt.y0 - grp[-1].y1
                    if nxt_role == "title" and 0.0 <= dy <= ln.height * 0.8:
                        grp.append(nxt)
                        j += 1
                    else:
                        break
            blocks.append(
                AssembledBlock(
                    kind=role,  # type: ignore[arg-type]
                    bbox=(
                        min(g.x0 for g in grp),
                        min(g.y0 for g in grp),
                        max(g.x1 for g in grp),
                        max(g.y1 for g in grp),
                    ),
                    text="\n".join(g.text for g in grp),
                )
            )
            i = j
            continue

        # Paragraph grouping: consecutive lines in same column, small vertical gap, no paragraph indent jump
        grp = [ln]
        j = i + 1
        c_x0, _ = col_model.col_bounds(ln.col)
        while j < len(ordered_lines):
            nxt = ordered_lines[j]
            nxt_role, _ = _line_role(nxt)
            dy = nxt.y0 - grp[-1].y1
            prev_indented_break = (
                (nxt.x0 - c_x0) >= 8.0
                and (grp[-1].x0 - c_x0) < 5.0
                and grp[-1].text.endswith((".", "。", "?", "!", "？", "！"))
            )
            if (
                nxt.col == ln.col
                and nxt_role == "paragraph"
                and -1.0 <= dy <= max(5.5, grp[-1].height * 0.65)
                and abs(nxt.size - ln.size) <= 1.8
                and not prev_indented_break
            ):
                grp.append(nxt)
                j += 1
            else:
                break
        blocks.append(
            AssembledBlock(
                kind="paragraph",
                bbox=(
                    min(g.x0 for g in grp),
                    min(g.y0 for g in grp),
                    max(g.x1 for g in grp),
                    max(g.y1 for g in grp),
                ),
                text="\n".join(g.text for g in grp),
            )
        )
        i = j

    return blocks
