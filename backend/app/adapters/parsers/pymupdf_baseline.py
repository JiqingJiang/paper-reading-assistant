"""PyMuPDF parser adapter: supports raw `baseline` (for ablation) and v3.0 first-principles layout mode."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.adapters.parsers.base import ProgressCallback
from app.adapters.parsers.layout_engine import (
    _ROMAN_L1_RE,
    _extract_drawings_and_images,
    assemble_text_blocks,
    build_doc_profile,
    build_page_column_model,
    detect_figures_visual_components,
    detect_tables_column_safe,
    match_bookmarks_to_lines,
    reconstruct_visual_lines,
)
from app.domain.document import (
    BBox,
    Block,
    BlockType,
    Page,
    ParsedDocument,
    ParseOptions,
    Span,
)

_KIND_TO_BLOCK_TYPE = {
    "title": BlockType.TITLE,
    "heading": BlockType.HEADING,
    "figure_caption": BlockType.FIGURE_CAPTION,
    "table_caption": BlockType.TABLE_CAPTION,
    "equation": BlockType.EQUATION,
    "paragraph": BlockType.PARAGRAPH,
}


class PyMuPDFParser:
    """PyMuPDF-based parser.

    - `baseline_mode=True`: pure raw text stream extraction with NO layout analysis (ablation baseline).
    - `baseline_mode=False`: v3.0 first-principles layout engine (doc-wide typography & 1D X-projection
      column geometry, visual-line re-assembly, native PDF TOC matching, column-safe tables, and
      caption-anchored connected visual component figures).
    """

    def __init__(self, *, baseline_mode: bool = False) -> None:
        self.baseline_mode = baseline_mode
        self.name = "pymupdf_baseline" if baseline_mode else "pymupdf_layout"
        self.version = "2.2" if baseline_mode else "3.0"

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

            if self.baseline_mode:
                for p_idx in range(start_page, end_page):
                    page = doc[p_idx]
                    width, height = float(page.rect.width), float(page.rect.height)
                    img_rel = f"papers/{paper_id}/pages/{p_idx:04d}.png"
                    pix = page.get_pixmap(dpi=150)  # type: ignore[no-untyped-call]
                    pix.save(str(pages_dir / f"{p_idx:04d}.png"))

                    raw_text = str(page.get_text("text") or "").strip()  # type: ignore[no-untyped-call]
                    images_on_page = page.get_images(full=True)  # type: ignore[no-untyped-call]
                    is_ocr = bool(
                        options.force_ocr or (len(raw_text) < 15 and len(images_on_page) > 0)
                    )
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
                    if raw_text:
                        blocks.append(
                            Block(
                                id=f"{paper_id}:{p_idx}:0",
                                type=BlockType.PARAGRAPH,
                                order=global_order,
                                spans=[
                                    Span(page=p_idx, bbox=BBox(x0=0.0, y0=0.0, x1=width, y1=height))
                                ],
                                text=raw_text,
                                source_parser=self.name,
                            )
                        )
                        global_order += 1
                    if progress:
                        progress(p_idx + 1, end_page)
                return ParsedDocument(
                    paper_id=paper_id,
                    parser=self.name,
                    parser_version=self.version,
                    pages=pages,
                    blocks=blocks,
                )

            # Pass 1: Document-wide typography, 1D X-projection gutter, and native PDF bookmarks
            profile, atoms_by_page = build_doc_profile(doc, start_page, end_page)

            # Detect whether this paper uses Roman-numeral top-level sections (e.g. IEEE)
            roman_hits = 0
            for p_idx in range(start_page, min(end_page, start_page + 8)):
                for a in atoms_by_page.get(p_idx, []):
                    if (a.is_bold or a.size >= profile.body_size * 1.05) and _ROMAN_L1_RE.match(
                        a.text.strip()
                    ):
                        roman_hits += 1
            roman_paper = roman_hits >= 2

            for p_idx in range(start_page, end_page):
                page = doc[p_idx]
                width, height = float(page.rect.width), float(page.rect.height)

                # Render 150 DPI page image for frontend & VLM
                img_rel = f"papers/{paper_id}/pages/{p_idx:04d}.png"
                pix = page.get_pixmap(dpi=150)  # type: ignore[no-untyped-call]
                pix.save(str(pages_dir / f"{p_idx:04d}.png"))

                raw_text = str(page.get_text("text") or "").strip()  # type: ignore[no-untyped-call]
                images_on_page = page.get_images(full=True)  # type: ignore[no-untyped-call]
                is_ocr = bool(options.force_ocr or (len(raw_text) < 15 and len(images_on_page) > 0))

                atoms = atoms_by_page.get(p_idx, [])
                col_model = build_page_column_model(atoms, width, height, profile)

                pages.append(
                    Page(
                        index=p_idx,
                        width=width,
                        height=height,
                        image_path=img_rel,
                        is_ocr=is_ocr,
                        columns_detected=2 if col_model.is_two_col else 1,
                    )
                )

                seq = 0
                if is_ocr and not raw_text:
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

                # Pass 2: Re-assemble atomic spans into column-aware VisualLines
                lines = reconstruct_visual_lines(atoms, col_model, profile.body_size)

                # Extract raw vector drawings, horizontal rules, and raster images
                drawing_rects, h_rules, image_rects = _extract_drawings_and_images(
                    page, width, height
                )

                # Pass 3: Column-safe Table detection (find_tables + booktabs horizontal rules)
                detected_tables = (
                    detect_tables_column_safe(
                        page=page,
                        lines=lines,
                        h_rules=h_rules,
                        col_model=col_model,
                        body_size=profile.body_size,
                        roman_paper=roman_paper,
                    )
                    if options.enable_table
                    else []
                )
                table_bboxes = [t.bbox for t in detected_tables]

                # Pass 4: Caption-anchored connected visual component Figure detection
                fig_rects = detect_figures_visual_components(
                    lines=lines,
                    drawing_rects=drawing_rects,
                    image_rects=image_rects,
                    table_bboxes=table_bboxes,
                    col_model=col_model,
                    body_size=profile.body_size,
                    roman_paper=roman_paper,
                )

                media_bboxes = [*table_bboxes, *fig_rects]

                # Pass 5a: Match native PDF TOC bookmarks to non-media VisualLines
                page_toc = profile.toc_by_page.get(p_idx, [])
                if page_toc:
                    match_bookmarks_to_lines(lines, page_toc, media_bboxes)

                # Pass 5b: Assemble remaining non-media VisualLines into clean semantic blocks
                text_blocks = assemble_text_blocks(
                    lines=lines,
                    media_bboxes=media_bboxes,
                    col_model=col_model,
                    body_size=profile.body_size,
                    page_index=p_idx,
                    has_toc=profile.has_toc,
                    roman_paper=roman_paper,
                )

                # Emit TABLE blocks
                for dt in detected_tables:
                    tb = dt.bbox
                    blocks.append(
                        Block(
                            id=f"{paper_id}:{p_idx}:{seq}",
                            type=BlockType.TABLE,
                            order=global_order,
                            spans=[
                                Span(page=p_idx, bbox=BBox(x0=tb[0], y0=tb[1], x1=tb[2], y1=tb[3]))
                            ],
                            text=dt.text,
                            table_html=dt.table_html,
                            table_cells=dt.table_cells,
                            source_parser=self.name,
                        )
                    )
                    seq += 1
                    global_order += 1

                # Emit FIGURE blocks (rendering cropped figure image at 150 DPI)
                for fx0, fy0, fx1, fy1 in fig_rects:
                    block_id = f"{paper_id}:{p_idx}:{seq}"
                    fig_rel = f"papers/{paper_id}/figures/{p_idx}_{seq}.png"
                    try:
                        clip = pymupdf.Rect(fx0, fy0, fx1, fy1)  # type: ignore[no-untyped-call]
                        fpix = page.get_pixmap(dpi=150, clip=clip)  # type: ignore[no-untyped-call]
                        fpix.save(str(figures_dir / f"{p_idx}_{seq}.png"))
                    except Exception:
                        fig_rel = ""
                    blocks.append(
                        Block(
                            id=block_id,
                            type=BlockType.FIGURE,
                            order=global_order,
                            spans=[Span(page=p_idx, bbox=BBox(x0=fx0, y0=fy0, x1=fx1, y1=fy1))],
                            text="[Figure]",
                            image_path=fig_rel or None,
                            source_parser=self.name,
                        )
                    )
                    seq += 1
                    global_order += 1

                # Emit assembled text blocks (TITLE, HEADING, CAPTIONS, EQUATION, PARAGRAPH)
                for ab in text_blocks:
                    btype = _KIND_TO_BLOCK_TYPE[ab.kind]
                    bx0, by0, bx1, by1 = ab.bbox
                    blocks.append(
                        Block(
                            id=f"{paper_id}:{p_idx}:{seq}",
                            type=btype,
                            order=global_order,
                            spans=[Span(page=p_idx, bbox=BBox(x0=bx0, y0=by0, x1=bx1, y1=by1))],
                            text=ab.text,
                            heading_level=ab.heading_level,
                            latex=ab.text if btype == BlockType.EQUATION else None,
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
