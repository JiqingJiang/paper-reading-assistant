"""PyMuPDF parser adapter: supports both raw `baseline` (for ablation) and structured layout mode."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pymupdf

from app.adapters.parsers.base import ProgressCallback
from app.domain.document import (
    BBox,
    Block,
    BlockType,
    Page,
    ParsedDocument,
    ParseOptions,
    Span,
)

_EQUATION_HINT_RE = re.compile(r"(\$\$.+\$\$|\\frac|\\sum|\\int|[∑∫√≈≠≤≥∞]|[=<>]\s*[a-zA-Z0-9\\]+)")
_CAPTION_FIG_RE = re.compile(r"^(Figure|Fig\.?|图)\s*\d+", re.IGNORECASE)
_CAPTION_TAB_RE = re.compile(r"^(Table|Tab\.?|表)\s*\d+", re.IGNORECASE)


def _table_to_html(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    lines = ["<table>"]
    for idx, row in enumerate(rows):
        tag = "th" if idx == 0 else "td"
        cells = "".join(f"<{tag}>{html.escape((c or '').strip())}</{tag}>" for c in row)
        lines.append(f"<tr>{cells}</tr>")
    lines.append("</table>")
    return "".join(lines)


def _rect_overlaps(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> bool:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1.0, (a[2] - a[0]) * (a[3] - a[1]))
    return (inter / area_a) > 0.5


class PyMuPDFParser:
    """PyMuPDF-based parser.

    - `baseline_mode=True`: pure raw text stream extraction with NO layout analysis (ablation baseline).
    - `baseline_mode=False`: structured block + table + figure + font-size heading extraction.
    """

    def __init__(self, *, baseline_mode: bool = False) -> None:
        self.baseline_mode = baseline_mode
        self.name = "pymupdf_baseline" if baseline_mode else "pymupdf_layout"
        self.version = str(getattr(pymupdf, "__version__", "2.2"))

    def parse(
        self,
        paper_id: str,
        pdf_path: Path,
        workdir: Path,
        options: ParseOptions,
        progress: ProgressCallback | None = None,
    ) -> ParsedDocument:
        pages_dir = workdir / "pages"
        figures_dir = workdir / "figures"
        pages_dir.mkdir(parents=True, exist_ok=True)
        figures_dir.mkdir(parents=True, exist_ok=True)

        doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
        pages: list[Page] = []
        blocks: list[Block] = []
        global_order = 0

        try:
            total_pages = int(doc.page_count)
            start_page, end_page = (0, total_pages)
            if options.page_range is not None:
                start_page = max(0, options.page_range[0])
                end_page = min(total_pages, options.page_range[1])

            for p_idx in range(start_page, end_page):
                page = doc[p_idx]
                rect = page.rect
                width = float(rect.width)
                height = float(rect.height)

                # Render 150 DPI page image for frontend & VLM
                img_rel = f"papers/{paper_id}/pages/{p_idx:04d}.png"
                pix = page.get_pixmap(dpi=150)  # type: ignore[no-untyped-call]
                pix.save(str(pages_dir / f"{p_idx:04d}.png"))

                raw_text = str(page.get_text("text") or "").strip()  # type: ignore[no-untyped-call]
                images_on_page = page.get_images(full=True)  # type: ignore[no-untyped-call]
                is_ocr = bool(options.force_ocr or (len(raw_text) < 15 and len(images_on_page) > 0))

                pages.append(
                    Page(
                        index=p_idx,
                        width=width,
                        height=height,
                        image_path=img_rel,
                        is_ocr=is_ocr,
                        columns_detected=1,
                    )
                )

                seq = 0
                if self.baseline_mode:
                    if raw_text:
                        blocks.append(
                            Block(
                                id=f"{paper_id}:{p_idx}:{seq}",
                                type=BlockType.PARAGRAPH,
                                order=global_order,
                                spans=[
                                    Span(
                                        page=p_idx,
                                        bbox=BBox(x0=0.0, y0=0.0, x1=width, y1=height),
                                    )
                                ],
                                text=raw_text,
                                source_parser=self.name,
                            )
                        )
                        global_order += 1
                    if progress:
                        progress(p_idx + 1, end_page)
                    continue

                if is_ocr and not raw_text:
                    # Scanned page without text layer: emit OCR placeholder block
                    ocr_text = self._try_ocr_page(page)
                    blocks.append(
                        Block(
                            id=f"{paper_id}:{p_idx}:{seq}",
                            type=BlockType.PARAGRAPH,
                            order=global_order,
                            spans=[
                                Span(
                                    page=p_idx,
                                    bbox=BBox(
                                        x0=width * 0.08,
                                        y0=height * 0.08,
                                        x1=width * 0.92,
                                        y1=height * 0.92,
                                    ),
                                )
                            ],
                            text=ocr_text or f"[OCR Page {p_idx + 1}]",
                            confidence=0.75 if ocr_text else 0.4,
                            source_parser=self.name,
                        )
                    )
                    global_order += 1
                    if progress:
                        progress(p_idx + 1, end_page)
                    continue

                # 1) Detect tables via PyMuPDF find_tables()
                table_bboxes: list[tuple[float, float, float, float]] = []
                if options.enable_table:
                    try:
                        finder = page.find_tables()  # type: ignore[no-untyped-call]
                        for tbl in getattr(finder, "tables", []):
                            tb = tuple(float(v) for v in tbl.bbox)
                            extracted = tbl.extract() or []
                            clean_rows = [
                                [(cell or "").strip() for cell in row]
                                for row in extracted
                                if any((c or "").strip() for c in row)
                            ]
                            if len(clean_rows) >= 2 and len(clean_rows[0]) >= 2:
                                table_bboxes.append(tb)  # type: ignore[arg-type]
                                tbl_html = _table_to_html(clean_rows)
                                md_lines = ["| " + " | ".join(r) + " |" for r in clean_rows]
                                blocks.append(
                                    Block(
                                        id=f"{paper_id}:{p_idx}:{seq}",
                                        type=BlockType.TABLE,
                                        order=global_order,
                                        spans=[
                                            Span(
                                                page=p_idx,
                                                bbox=BBox(x0=tb[0], y0=tb[1], x1=tb[2], y1=tb[3]),
                                            )
                                        ],
                                        text="\n".join(md_lines),
                                        table_html=tbl_html,
                                        table_cells=clean_rows,
                                        source_parser=self.name,
                                    )
                                )
                                seq += 1
                                global_order += 1
                    except Exception:
                        pass

                # 2) Extract text and image blocks via get_text("dict")
                page_dict = page.get_text("dict")  # type: ignore[no-untyped-call]
                raw_blocks = page_dict.get("blocks", []) if isinstance(page_dict, dict) else []

                # Estimate median body font size on page
                font_sizes: list[float] = []
                for rb in raw_blocks:
                    if rb.get("type") == 0:
                        for line in rb.get("lines", []):
                            for sp in line.get("spans", []):
                                sz = float(sp.get("size", 0.0))
                                if sz > 4:
                                    font_sizes.append(sz)
                font_sizes.sort()
                median_size = font_sizes[len(font_sizes) // 2] if font_sizes else 10.0

                for rb in raw_blocks:
                    bx0, by0, bx1, by1 = (float(v) for v in rb.get("bbox", (0, 0, 0, 0)))
                    if any(_rect_overlaps((bx0, by0, bx1, by1), tb) for tb in table_bboxes):
                        continue

                    if rb.get("type") == 1:
                        # Image block
                        if (bx1 - bx0) < 24 or (by1 - by0) < 24:
                            continue
                        block_id = f"{paper_id}:{p_idx}:{seq}"
                        fig_rel = f"papers/{paper_id}/figures/{p_idx}_{seq}.png"
                        try:
                            clip = pymupdf.Rect(bx0, by0, bx1, by1)  # type: ignore[no-untyped-call]
                            fpix = page.get_pixmap(dpi=150, clip=clip)  # type: ignore[no-untyped-call]
                            fpix.save(str(figures_dir / f"{p_idx}_{seq}.png"))
                        except Exception:
                            fig_rel = ""
                        blocks.append(
                            Block(
                                id=block_id,
                                type=BlockType.FIGURE,
                                order=global_order,
                                spans=[Span(page=p_idx, bbox=BBox(x0=bx0, y0=by0, x1=bx1, y1=by1))],
                                text="[Figure]",
                                image_path=fig_rel or None,
                                source_parser=self.name,
                            )
                        )
                        seq += 1
                        global_order += 1
                        continue

                    if rb.get("type") != 0:
                        continue

                    line_texts: list[str] = []
                    max_size = 0.0
                    is_bold = False
                    for line in rb.get("lines", []):
                        spans_text: list[str] = []
                        for sp in line.get("spans", []):
                            t = str(sp.get("text", ""))
                            if t:
                                spans_text.append(t)
                                sz = float(sp.get("size", 0.0))
                                if sz > max_size:
                                    max_size = sz
                                flags = int(sp.get("flags", 0))
                                if flags & 16:  # bold flag
                                    is_bold = True
                        joined = "".join(spans_text).strip()
                        if joined:
                            line_texts.append(joined)

                    text = "\n".join(line_texts).strip()
                    if not text:
                        continue

                    btype = self._classify_block(
                        text=text,
                        page_index=p_idx,
                        y0=by0,
                        height=height,
                        max_size=max_size,
                        median_size=median_size,
                        is_bold=is_bold,
                    )
                    latex = text if btype == BlockType.EQUATION else None
                    blocks.append(
                        Block(
                            id=f"{paper_id}:{p_idx}:{seq}",
                            type=btype,
                            order=global_order,
                            spans=[Span(page=p_idx, bbox=BBox(x0=bx0, y0=by0, x1=bx1, y1=by1))],
                            text=text,
                            latex=latex,
                            source_parser=self.name,
                        )
                    )
                    seq += 1
                    global_order += 1

                if progress:
                    progress(p_idx + 1, end_page)
        finally:
            doc.close()  # type: ignore[no-untyped-call]

        return ParsedDocument(
            paper_id=paper_id,
            parser=self.name,
            parser_version=self.version,
            pages=pages,
            blocks=blocks,
        )

    @staticmethod
    def _try_ocr_page(page: object) -> str:
        """Attempt built-in PyMuPDF Tesseract OCR if available; degrade gracefully."""
        try:
            tp = page.get_textpage_ocr(flags=0, full=True)  # type: ignore[attr-defined]
            return str(page.get_text("text", textpage=tp) or "").strip()  # type: ignore[attr-defined]
        except Exception:
            return ""

    @staticmethod
    def _classify_block(
        *,
        text: str,
        page_index: int,
        y0: float,
        height: float,
        max_size: float,
        median_size: float,
        is_bold: bool,
    ) -> BlockType:
        first_line = text.splitlines()[0].strip()
        if _CAPTION_FIG_RE.match(first_line):
            return BlockType.FIGURE_CAPTION
        if _CAPTION_TAB_RE.match(first_line):
            return BlockType.TABLE_CAPTION
        if (
            page_index == 0
            and y0 < height * 0.25
            and max_size >= median_size * 1.35
            and len(text) < 240
        ):
            return BlockType.TITLE
        if (
            len(text) < 120
            and "\n" not in text
            and (max_size >= median_size * 1.15 or (is_bold and len(text) < 80))
        ):
            return BlockType.HEADING
        if (
            len(text) < 220
            and _EQUATION_HINT_RE.search(text)
            and (text.startswith("$$") or "=" in text or "\\" in text)
            and len(text.split()) < 25
        ):
            return BlockType.EQUATION
        return BlockType.PARAGRAPH
