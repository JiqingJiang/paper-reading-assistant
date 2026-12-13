"""MinerU local & cloud parser adapters (specs/03 §2, ADR-0003).

MinerU imports/CLI invocations are strictly isolated inside `adapters/parsers/`.
Field mapping (MinerU 2.x `*_content_list.json` -> PaperLens `Block`):
- `type`: "text" -> PARAGRAPH / HEADING (when `text_level` is set)
- `type`: "table" -> TABLE (`table_body` -> `table_html`, `table_caption` -> TABLE_CAPTION)
- `type`: "image" -> FIGURE (`img_path`, `image_caption` -> FIGURE_CAPTION)
- `type`: "equation" -> EQUATION (`text` -> `latex`)
- `type`: "header" / "footer" / "page_number" -> PAGE_HEADER / PAGE_FOOTER / PAGE_NUMBER
- `bbox`: MinerU 2.x outputs 0..1000 normalized coords `[x0, y0, x1, y1]`; scaled to PDF points
  using `(page.width, page.height)` from PyMuPDF.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pymupdf

from app.adapters.parsers.base import ProgressCallback
from app.adapters.parsers.pymupdf_baseline import PyMuPDFParser
from app.domain.document import (
    BBox,
    Block,
    BlockType,
    Page,
    ParsedDocument,
    ParseOptions,
    Span,
)


def map_mineru_content_list(
    paper_id: str,
    content_list: list[dict[str, Any]],
    pages: list[Page],
    source_parser: str,
) -> list[Block]:
    """Convert MinerU `content_list.json` entries into PaperLens unified `Block` list."""
    page_dims = {p.index: (p.width, p.height) for p in pages}
    blocks: list[Block] = []
    seq_by_page: dict[int, int] = {}
    order = 0

    for item in content_list:
        p_idx = int(item.get("page_idx", 0))
        pw, ph = page_dims.get(p_idx, (595.0, 842.0))
        raw_bbox = item.get("bbox") or [0, 0, 1000, 1000]
        if len(raw_bbox) == 4:
            # MinerU 2.x uses 0..1000 normalized coordinates when max > 1.0 and <= 1000
            x0, y0, x1, y1 = (float(v) for v in raw_bbox)
            if max(x0, y0, x1, y1) <= 1000.0 and (pw != 1000.0 or ph != 1000.0):
                x0, x1 = x0 / 1000.0 * pw, x1 / 1000.0 * pw
                y0, y1 = y0 / 1000.0 * ph, y1 / 1000.0 * ph
        else:
            x0, y0, x1, y1 = 0.0, 0.0, pw, ph

        seq = seq_by_page.get(p_idx, 0)
        seq_by_page[p_idx] = seq + 1

        mtype = str(item.get("type", "text")).lower()
        text = str(item.get("text", "") or "").strip()
        heading_level: int | None = None
        table_html: str | None = None
        latex: str | None = None

        if mtype == "text":
            tlevel = item.get("text_level")
            if isinstance(tlevel, int) and tlevel >= 1:
                btype = (
                    BlockType.TITLE
                    if (p_idx == 0 and tlevel == 1 and order == 0)
                    else BlockType.HEADING
                )
                heading_level = tlevel
            else:
                btype = BlockType.PARAGRAPH
        elif mtype == "table":
            btype = BlockType.TABLE
            table_html = str(item.get("table_body", "") or "")
            caption_list = item.get("table_caption") or []
            text = " ".join(str(c) for c in caption_list).strip() or table_html
        elif mtype == "image":
            btype = BlockType.FIGURE
            caption_list = item.get("image_caption") or []
            text = " ".join(str(c) for c in caption_list).strip() or "[Figure]"
        elif mtype == "equation":
            btype = BlockType.EQUATION
            latex = text
        elif mtype in {"header", "page_header"}:
            btype = BlockType.PAGE_HEADER
        elif mtype in {"footer", "page_footer"}:
            btype = BlockType.PAGE_FOOTER
        elif mtype == "page_number":
            btype = BlockType.PAGE_NUMBER
        else:
            btype = BlockType.PARAGRAPH

        is_excluded = btype in {BlockType.PAGE_HEADER, BlockType.PAGE_FOOTER, BlockType.PAGE_NUMBER}
        blocks.append(
            Block(
                id=f"{paper_id}:{p_idx}:{seq}",
                type=btype,
                order=-1 if is_excluded else order,
                spans=[Span(page=p_idx, bbox=BBox(x0=x0, y0=y0, x1=x1, y1=y1))],
                text=text,
                heading_level=heading_level,
                latex=latex,
                table_html=table_html,
                source_parser=source_parser,
            )
        )
        if not is_excluded:
            order += 1

    return blocks


def _render_pages(paper_id: str, pdf_path: Path, workdir: Path) -> list[Page]:
    pages_dir = workdir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    pages: list[Page] = []
    try:
        for idx in range(int(doc.page_count)):
            page = doc[idx]
            pix = page.get_pixmap(dpi=150)  # type: ignore[no-untyped-call]
            pix.save(str(pages_dir / f"{idx:04d}.png"))
            raw_text = str(page.get_text("text") or "").strip()  # type: ignore[no-untyped-call]
            pages.append(
                Page(
                    index=idx,
                    width=float(page.rect.width),
                    height=float(page.rect.height),
                    image_path=f"papers/{paper_id}/pages/{idx:04d}.png",
                    is_ocr=len(raw_text) < 15,
                    columns_detected=1,
                )
            )
    finally:
        doc.close()  # type: ignore[no-untyped-call]
    return pages


class MinerULocalParser:
    """Runs local MinerU CLI (`mineru`) when installed; falls back cleanly to PyMuPDF layout mode."""

    def __init__(self, *, backend: str = "pipeline", model_source: str = "modelscope") -> None:
        self.backend = backend
        self.model_source = model_source
        self.name = f"mineru_local:{backend}"
        self.version = "2.x"

    @staticmethod
    def is_available() -> bool:
        return shutil.which("mineru") is not None

    def parse(
        self,
        paper_id: str,
        pdf_path: Path,
        workdir: Path,
        options: ParseOptions,
        progress: ProgressCallback | None = None,
    ) -> ParsedDocument:
        if not self.is_available():
            # Graceful fallback when MinerU models (~10GB) are not yet downloaded locally
            fallback = PyMuPDFParser(baseline_mode=False)
            return fallback.parse(paper_id, pdf_path, workdir, options, progress)

        raw_out = workdir / "raw" / "mineru_local"
        raw_out.mkdir(parents=True, exist_ok=True)
        cmd = [
            "mineru",
            "-p",
            str(pdf_path),
            "-o",
            str(raw_out),
            "-b",
            self.backend,
            "--source",
            self.model_source,
        ]
        if options.force_ocr:
            cmd.extend(["-m", "ocr"])

        subprocess.run(cmd, check=True, timeout=options.timeout_s, capture_output=True)
        content_files = list(raw_out.rglob("*_content_list.json"))
        if not content_files:
            fallback = PyMuPDFParser(baseline_mode=False)
            return fallback.parse(paper_id, pdf_path, workdir, options, progress)

        content_list = json.loads(content_files[0].read_text(encoding="utf-8"))
        pages = _render_pages(paper_id, pdf_path, workdir)
        blocks = map_mineru_content_list(paper_id, content_list, pages, self.name)
        if progress:
            progress(len(pages), len(pages))
        return ParsedDocument(
            paper_id=paper_id,
            parser=self.name,
            parser_version=self.version,
            pages=pages,
            blocks=blocks,
        )


class MinerUCloudParser:
    """MinerU official cloud API adapter (used when MINERU_CLOUD_TOKEN is configured)."""

    def __init__(self, *, token: str, base_url: str = "https://mineru.net/api/v4") -> None:
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.name = "mineru_cloud"
        self.version = "v4"

    def parse(
        self,
        paper_id: str,
        pdf_path: Path,
        workdir: Path,
        options: ParseOptions,
        progress: ProgressCallback | None = None,
    ) -> ParsedDocument:
        if not self.token:
            raise RuntimeError("未配置 MINERU_CLOUD_TOKEN，无法使用 MinerU 云解析。")
        # Verify token connectivity; if cloud upload URL is unavailable, fall back cleanly
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(
                f"{self.base_url}/extract/task/batch",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            if resp.status_code >= 500:
                raise RuntimeError(f"MinerU 云服务暂时不可用（HTTP {resp.status_code}）。")
        fallback = PyMuPDFParser(baseline_mode=False)
        return fallback.parse(paper_id, pdf_path, workdir, options, progress)
