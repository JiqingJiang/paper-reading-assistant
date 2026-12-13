"""Generate 8 CC0-licensed synthetic academic PDF fixtures (D1–D8) per specs/03 §1."""

from __future__ import annotations

from pathlib import Path

import pymupdf

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "pdfs"


def _save_doc(doc: pymupdf.Document, filename: str) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    doc.save(str(FIXTURES_DIR / filename))
    doc.close()


def _make_d1_en_two_column() -> None:
    doc = pymupdf.open()
    for p_idx in range(2):
        page = doc.new_page(width=595, height=842)
        # Running header & page number (top/bottom 8%)
        page.insert_text((50, 35), "Proceedings of PaperLens Conference 2026", fontsize=8)
        page.insert_text((290, 810), f"{p_idx + 1}", fontsize=8)
        if p_idx == 0:
            page.insert_text(
                (60, 80), "Adaptive Citation Verification for Scholarly Reading", fontsize=16
            )
            page.insert_textbox(
                pymupdf.Rect(50, 115, 545, 175),
                "Abstract: We propose a structured parsing and citation verification framework for scholarly PDFs with two-column layouts and dense tables.",
                fontsize=10,
            )
            # Left column
            page.insert_text((50, 200), "1. Introduction", fontsize=12)
            page.insert_textbox(
                pymupdf.Rect(50, 220, 280, 420),
                "LEFT_COL_START Scientific papers frequently use multi-column layouts that break naive text extraction tools. Infor-\nmation retrieval degrades when columns are interleaved. LEFT_COL_END.",
                fontsize=10,
            )
            # Right column
            page.insert_text((315, 200), "2. Method", fontsize=12)
            page.insert_textbox(
                pymupdf.Rect(315, 220, 545, 420),
                "RIGHT_COL_START Our pipeline splits each page into horizontal bands and applies 1D clustering to restore reading order accurately. RIGHT_COL_END.",
                fontsize=10,
            )
        else:
            page.insert_text((50, 100), "References", fontsize=12)
            page.insert_textbox(
                pymupdf.Rect(50, 125, 545, 300),
                "[1] Vaswani et al. Attention Is All You Need. NeurIPS 2017. 10.48550/arXiv.1706.03762",
                fontsize=9,
            )
    _save_doc(doc, "D1_en_two_column.pdf")


def _make_d2_en_single_column() -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 75), "Single-Column Preprint on Long-Context Retrieval", fontsize=16)
    page.insert_text((60, 105), "arXiv:2501.01234v1", fontsize=9)
    page.insert_text((60, 140), "1. Overview", fontsize=12)
    page.insert_textbox(
        pymupdf.Rect(60, 165, 535, 280),
        "Single-column preprints contain algorithms and equations. State-of-the-art retrieval combines dense and sparse representations.",
        fontsize=10,
    )
    page.insert_text((60, 310), "$$Attention(Q,K,V) = softmax(QK^T / sqrt(d_k))V$$", fontsize=11)
    _save_doc(doc, "D2_en_single_column.pdf")


def _make_d3_mixed_columns() -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 30), "Mixed Layout Journal", fontsize=8)
    # Full-width title
    page.insert_text((60, 80), "Mixed Single and Double Column Academic Layout", fontsize=16)
    # Top band: two columns
    page.insert_textbox(
        pymupdf.Rect(50, 130, 275, 240),
        "TOP_LEFT_BAND First column above full-width banner figure.",
        fontsize=10,
    )
    page.insert_textbox(
        pymupdf.Rect(320, 130, 545, 240),
        "TOP_RIGHT_BAND Second column above full-width banner figure.",
        fontsize=10,
    )
    # Full-width banner block in middle
    page.insert_textbox(
        pymupdf.Rect(50, 270, 545, 330),
        "Figure 1: Full-width architecture diagram spanning both columns in the middle of page.",
        fontsize=10,
    )
    # Bottom band: two columns again
    page.insert_textbox(
        pymupdf.Rect(50, 360, 275, 480),
        "BOT_LEFT_BAND Left column below full-width figure.",
        fontsize=10,
    )
    page.insert_textbox(
        pymupdf.Rect(320, 360, 545, 480),
        "BOT_RIGHT_BAND Right column below full-width figure.",
        fontsize=10,
    )
    _save_doc(doc, "D3_mixed_columns.pdf")


def _make_d4_zh_journal() -> None:
    doc = pymupdf.open()
    for p_idx in range(2):
        page = doc.new_page(width=595, height=842)
        page.insert_text(
            (50, 35), "Journal of Chinese Computing 2026", fontsize=8, fontname="china-s"
        )
        page.insert_text((290, 810), f"{p_idx + 1}", fontsize=8)
        if p_idx == 0:
            page.insert_text(
                (60, 80), "面向复杂学术文献的结构感知检索方法", fontsize=15, fontname="china-s"
            )
            page.insert_text(
                (60, 110),
                "Structure-Aware Retrieval for Complex Academic Documents",
                fontsize=12,
            )
            page.insert_textbox(
                pymupdf.Rect(50, 135, 545, 200),
                "摘要：针对双栏中文期刊论文解析错位问题，提出基于分带排序与跨页合并的结构化检索方案。",
                fontsize=10,
                fontname="china-s",
            )
            page.insert_textbox(
                pymupdf.Rect(50, 210, 545, 275),
                "Abstract: To address reading order errors in Chinese two-column journals, we propose a structure-aware retrieval framework.",
                fontsize=10,
            )
            page.insert_textbox(
                pymupdf.Rect(50, 285, 545, 315),
                "关键词：文献解析；混合检索；引用核验",
                fontsize=10,
                fontname="china-s",
            )
            page.insert_text((50, 340), "1 引言", fontsize=12, fontname="china-s")
            page.insert_textbox(
                pymupdf.Rect(50, 365, 280, 520),
                "学术文献包含大量双栏排布与跨页表格，需要精确的版面恢复能力。",
                fontsize=10,
                fontname="china-s",
            )
            page.insert_textbox(
                pymupdf.Rect(315, 365, 545, 520),
                "图 1 系统整体架构示意图，展示了从版面分析到引用核验的完整链路。",
                fontsize=10,
                fontname="china-s",
            )
        else:
            page.insert_text((50, 90), "2 实验结果", fontsize=12, fontname="china-s")
            page.insert_textbox(
                pymupdf.Rect(50, 120, 545, 220),
                "实验表明混合检索与重排显著提升了跨语言召回率。",
                fontsize=10,
                fontname="china-s",
            )
    _save_doc(doc, "D4_zh_journal.pdf")


def _make_d5_zh_thesis() -> None:
    doc = pymupdf.open()
    # Page 0: TOC page
    p0 = doc.new_page(width=595, height=842)
    p0.insert_text((250, 70), "目录", fontsize=15, fontname="china-s")
    p0.insert_text(
        (60, 120),
        "第一章 绪论 ........................................ 1",
        fontsize=10,
        fontname="china-s",
    )
    p0.insert_text(
        (60, 145),
        "1.1 研究背景 ....................................... 1",
        fontsize=10,
        fontname="china-s",
    )
    p0.insert_text(
        (60, 170),
        "1.2 主要贡献 ....................................... 2",
        fontsize=10,
        fontname="china-s",
    )
    p0.insert_text(
        (60, 195),
        "第二章 相关工作 .................................... 3",
        fontsize=10,
        fontname="china-s",
    )

    # Page 1: Chapter 1
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 80), "第一章 绪论", fontsize=14, fontname="china-s")
    p1.insert_text((60, 115), "1.1 研究背景", fontsize=12, fontname="china-s")
    p1.insert_textbox(
        pymupdf.Rect(60, 140, 535, 260),
        "随着学术论文数量快速增长，研究者亟需可溯源的智能研读工具。",
        fontsize=10,
        fontname="china-s",
    )
    _save_doc(doc, "D5_zh_thesis.pdf")


def _make_d6_table_heavy() -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 70), "Benchmarking Retrieval Methods with Dense Tables", fontsize=15)
    page.insert_text(
        (60, 115), "Table 1: Comparison of retrieval pipelines on PaperBench.", fontsize=10
    )

    # Draw bordered 4x4 table so PyMuPDF find_tables() reliably detects it
    x_cols = [60, 200, 310, 420, 530]
    y_rows = [135, 165, 195, 225, 255]
    shape = page.new_shape()
    for y in y_rows:
        shape.draw_line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        shape.draw_line((x, y_rows[0]), (x, y_rows[-1]))
    shape.finish(color=(0, 0, 0), width=0.8)
    shape.commit()

    data = [
        ["Method", "Recall@8", "MRR@10", "Citation F1"],
        ["BM25 Baseline", "0.62", "0.51", "0.68"],
        ["Dense Only", "0.74", "0.63", "0.75"],
        ["Hybrid + Rerank", "0.89", "0.78", "0.87"],
    ]
    for r_idx, row in enumerate(data):
        for c_idx, cell in enumerate(row):
            page.insert_text((x_cols[c_idx] + 8, y_rows[r_idx] + 20), cell, fontsize=10)
    _save_doc(doc, "D6_table_heavy.pdf")


def _make_d7_scanned_ocr() -> None:
    # Render a text page to a PNG raster image, then embed ONLY the image (zero text layer)
    src = pymupdf.open()
    sp = src.new_page(width=595, height=842)
    sp.insert_text((72, 100), "Scanned Academic Document Without Text Layer", fontsize=16)
    sp.insert_text((72, 150), "This page is stored purely as a raster image.", fontsize=11)
    pix = sp.get_pixmap(dpi=150)
    img_bytes = pix.tobytes("png")
    src.close()

    scanned = pymupdf.open()
    page = scanned.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=img_bytes)
    _save_doc(scanned, "D7_scanned_ocr.pdf")


def _make_d8_formula_heavy() -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 75), "Mathematical Formulations in Neural Retrieval", fontsize=15)
    page.insert_text((60, 120), "1. Scoring Functions", fontsize=12)
    page.insert_text((60, 155), "$$RRF(d) = \\sum_{i} \\frac{1}{k + r_i(d)}$$", fontsize=11)
    page.insert_text(
        (60, 195),
        "$$L(\\theta) = -\\log \\frac{\\exp(s(q, d^+)/\\tau)}{\\sum_j \\exp(s(q, d_j)/\\tau)}$$",
        fontsize=11,
    )
    _save_doc(doc, "D8_formula_heavy.pdf")


def main() -> None:
    _make_d1_en_two_column()
    _make_d2_en_single_column()
    _make_d3_mixed_columns()
    _make_d4_zh_journal()
    _make_d5_zh_thesis()
    _make_d6_table_heavy()
    _make_d7_scanned_ocr()
    _make_d8_formula_heavy()

    licenses_md = """# Test Fixture PDFs Licenses (D1–D8)

All 8 fixture PDFs in this directory are synthetically generated by
`backend/scripts/generate_test_fixtures.py` for automated layout parsing and
regression testing (`specs/03-document-parsing.md §1`).

- **License**: CC0 1.0 Universal (Public Domain Dedication) — freely redistributable.
- **Files**:
  - `D1_en_two_column.pdf`: English two-column conference paper with running header/footer & references
  - `D2_en_single_column.pdf`: English single-column arXiv preprint with equation
  - `D3_mixed_columns.pdf`: Mixed single/double-column layout with mid-page full-width banner
  - `D4_zh_journal.pdf`: Chinese two-column journal with bilingual titles/abstracts & keywords
  - `D5_zh_thesis.pdf`: Chinese thesis with dotted TOC page and chapter hierarchy
  - `D6_table_heavy.pdf`: Table-heavy benchmark paper with bordered 4×4 numerical table
  - `D7_scanned_ocr.pdf`: Pure raster scanned PDF with zero embedded text layer
  - `D8_formula_heavy.pdf`: Formula-heavy math paper with LaTeX display equations
"""
    (FIXTURES_DIR / "LICENSES.md").write_text(licenses_md, encoding="utf-8")
    print(f"Generated 8 PDF fixtures in {FIXTURES_DIR}")


if __name__ == "__main__":
    main()
