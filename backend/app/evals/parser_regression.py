"""Unified Parser Regression Benchmark Suite.

Generates 5 deterministic CC0 synthetic academic PDF layout cases and scores any
`DocumentParser` implementation against them so parser upgrades cannot silently
regress classic academic layout failure modes:
  1. Two-column reading order
  2. Three-line academic table preservation
  3. Figure + caption binding
  4. Mathematical equation preservation
  5. Repeated running header & page footer denoising
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pymupdf as fitz
from pydantic import BaseModel, Field

from app.adapters.parsers.base import DocumentParser
from app.domain.document import ParsedDocument, ParseOptions


class ParserCaseResult(BaseModel):
    case_id: str
    description: str
    passed: bool
    score: float
    diagnostics: dict[str, Any] = Field(default_factory=dict)


class ParserRegressionReport(BaseModel):
    parser_name: str
    parser_version: str
    overall_score: float
    passed_cases: int
    total_cases: int
    cases: list[ParserCaseResult] = Field(default_factory=list)


def _concat_document_text(doc: ParsedDocument) -> str:
    ordered = sorted(
        doc.blocks,
        key=lambda b: (b.spans[0].page if b.spans else 0, b.order),
    )
    return "\n".join(b.text.strip() for b in ordered if b.text.strip())


def _build_two_column_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((56, 62), "Two-Column Reading Order Benchmark", fontsize=15, fontname="helv")
    left_rect = fitz.Rect(50, 95, 280, 420)
    right_rect = fitz.Rect(310, 95, 545, 420)
    page.insert_textbox(
        left_rect,
        "LEFT_MARKER_ALPHA: First we present the left column introduction describing "
        "multi-column layout segmentation and vertical reading order recovery.\n\n"
        "LEFT_MARKER_BETA: The left column continues with citation span alignment details.",
        fontsize=10.5,
        fontname="helv",
    )
    page.insert_textbox(
        right_rect,
        "RIGHT_MARKER_GAMMA: In the right column we evaluate throughput and latency "
        "across diverse academic venues.\n\n"
        "RIGHT_MARKER_DELTA: Finally we summarize the ablation study findings.",
        fontsize=10.5,
        fontname="helv",
    )
    doc.save(str(path))
    doc.close()


def _build_three_line_table_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(
        (56, 62), "Table 1: Verifiability Benchmark Results", fontsize=12, fontname="helv"
    )
    # Classic academic three-line table (top rule, mid rule, bottom rule)
    page.draw_line((56, 78), (530, 78), width=1.2)
    rows = [
        ("Method", "Recall@8", "CitationPrec", "LocateRate"),
        ("BM25-Only", "0.742", "0.681", "0.790"),
        ("Hybrid-RRF", "0.865", "0.812", "0.884"),
        ("PaperLens-Full", "0.938", "0.914", "0.952"),
    ]
    y = 95
    cols_x = [60, 210, 320, 435]
    for idx, row in enumerate(rows):
        for cx, val in zip(cols_x, row, strict=True):
            page.insert_text((cx, y), val, fontsize=10, fontname="helv")
        if idx == 0:
            page.draw_line((56, y + 6), (530, y + 6), width=0.8)
            y += 22
        else:
            y += 18
    page.draw_line((56, y - 6), (530, y - 6), width=1.2)
    doc.save(str(path))
    doc.close()


def _build_figure_caption_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((56, 62), "3. System Architecture", fontsize=13, fontname="helv")
    # Draw a simple diagram box
    page.draw_rect(fitz.Rect(70, 90, 510, 240), color=(0.2, 0.2, 0.2), width=1.0)
    page.insert_text((190, 170), "[Architecture Diagram Placeholder]", fontsize=10, fontname="helv")
    page.insert_textbox(
        fitz.Rect(65, 250, 520, 310),
        "Figure 1: End-to-end span-level citation verification pipeline showing hybrid retrieval, "
        "claim-evidence entailment checking, and bounding-box PDF projection.",
        fontsize=9.5,
        fontname="helv",
    )
    doc.save(str(path))
    doc.close()


def _build_equation_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((56, 62), "4. Optimization Objective", fontsize=13, fontname="helv")
    page.insert_textbox(
        fitz.Rect(56, 90, 535, 160),
        "We jointly optimize retrieval ranking and citation verification calibration via the "
        "composite loss function below:",
        fontsize=10.5,
        fontname="helv",
    )
    page.insert_text(
        (110, 185),
        "L_total = alpha * L_retrieval + beta * L_verify + gamma * L_locate",
        fontsize=11,
        fontname="cour",
    )
    page.insert_textbox(
        fitz.Rect(56, 215, 535, 280),
        "where alpha = 0.5, beta = 0.35, and gamma = 0.15 balance recall and strict verifiability.",
        fontsize=10.5,
        fontname="helv",
    )
    doc.save(str(path))
    doc.close()


def _build_header_footer_pdf(path: Path) -> None:
    doc = fitz.open()
    for pno in range(1, 4):
        page = doc.new_page(width=595, height=842)
        # Running header
        page.insert_text(
            (56, 28),
            "IEEE TRANSACTIONS ON VERIFIABLE READING, VOL. 12",
            fontsize=8,
            fontname="helv",
        )
        # Body content
        page.insert_textbox(
            fitz.Rect(56, 90, 535, 320),
            f"BODY_SECTION_{pno}: Empirical evaluation on page {pno} demonstrates that span-level "
            f"citation verification reduces unsupported claims by 42 percent across scientific domains.",
            fontsize=10.5,
            fontname="helv",
        )
        # Running footer
        page.insert_text((275, 818), f"Page {pno}", fontsize=8, fontname="helv")
    doc.save(str(path))
    doc.close()


def _score_two_column(doc: ParsedDocument) -> ParserCaseResult:
    full_text = _concat_document_text(doc)
    markers = [
        "LEFT_MARKER_ALPHA",
        "LEFT_MARKER_BETA",
        "RIGHT_MARKER_GAMMA",
        "RIGHT_MARKER_DELTA",
    ]
    positions = {m: full_text.find(m) for m in markers}
    present = sum(1 for pos in positions.values() if pos >= 0)
    ordered = (
        all(pos >= 0 for pos in positions.values())
        and positions["LEFT_MARKER_ALPHA"] < positions["LEFT_MARKER_BETA"]
        and positions["LEFT_MARKER_BETA"] < positions["RIGHT_MARKER_GAMMA"]
        and positions["RIGHT_MARKER_GAMMA"] < positions["RIGHT_MARKER_DELTA"]
    )
    score = 1.0 if ordered else round(0.5 * (present / len(markers)), 4)
    return ParserCaseResult(
        case_id="two_column_reading_order",
        description="双栏版面阅读顺序还原（左栏优先于右栏）",
        passed=ordered,
        score=score,
        diagnostics={"positions": positions},
    )


def _score_three_line_table(doc: ParsedDocument) -> ParserCaseResult:
    full_text = _concat_document_text(doc)
    expected_tokens = ["Table 1", "PaperLens-Full", "0.938", "0.914", "0.952", "BM25-Only"]
    hits = [tok for tok in expected_tokens if tok in full_text]
    score = round(len(hits) / len(expected_tokens), 4)
    return ParserCaseResult(
        case_id="three_line_table",
        description="学术三线表表头与核心数值完整保留",
        passed=score >= 0.85,
        score=score,
        diagnostics={
            "matched_tokens": hits,
            "missing": [t for t in expected_tokens if t not in hits],
        },
    )


def _score_figure_caption(doc: ParsedDocument) -> ParserCaseResult:
    full_text = _concat_document_text(doc)
    expected = ["Figure 1:", "span-level citation verification", "bounding-box PDF projection"]
    hits = [tok for tok in expected if tok.lower() in full_text.lower()]
    score = round(len(hits) / len(expected), 4)
    return ParserCaseResult(
        case_id="figure_caption_binding",
        description="图表区域与 Figure Caption 图注文本完整提取",
        passed=score >= 0.99,
        score=score,
        diagnostics={"matched": hits},
    )


def _score_equation(doc: ParsedDocument) -> ParserCaseResult:
    full_text = _concat_document_text(doc)
    expected = ["L_total", "L_retrieval", "L_verify", "L_locate", "alpha = 0.5"]
    hits = [tok for tok in expected if tok in full_text]
    score = round(len(hits) / len(expected), 4)
    return ParserCaseResult(
        case_id="equation_preservation",
        description="数学公式符号与参数定义完整保留",
        passed=score >= 0.8,
        score=score,
        diagnostics={"matched": hits, "missing": [t for t in expected if t not in hits]},
    )


def _score_header_footer(doc: ParsedDocument) -> ParserCaseResult:
    full_text = _concat_document_text(doc)
    body_hits = sum(1 for pno in range(1, 4) if f"BODY_SECTION_{pno}" in full_text)
    body_score = body_hits / 3.0
    # Count how many times the running header leaks into non-header body blocks
    header_leaks = sum(
        1
        for block in doc.blocks
        if str(block.type) != "BlockType.HEADER_FOOTER"
        and getattr(block.type, "value", str(block.type)) != "header_footer"
        and "IEEE TRANSACTIONS ON VERIFIABLE READING" in block.text
    )
    denoise_bonus = 1.0 if header_leaks == 0 else max(0.0, 1.0 - header_leaks / 3.0)
    score = round(0.7 * body_score + 0.3 * denoise_bonus, 4)
    return ParserCaseResult(
        case_id="header_footer_denoising",
        description="跨页页眉页脚去噪与正文完整保留",
        passed=body_hits == 3 and score >= 0.7,
        score=score,
        diagnostics={"body_hits": body_hits, "header_leaks": header_leaks},
    )


def evaluate_parser_regression(
    parser: DocumentParser,
    *,
    workdir: Path | None = None,
    options: ParseOptions | None = None,
) -> ParserRegressionReport:
    """Run all 5 synthetic layout regression cases against any DocumentParser."""
    opts = options or ParseOptions(tier="baseline", order_repair="auto")
    case_builders = [
        ("two_column_reading_order", _build_two_column_pdf, _score_two_column),
        ("three_line_table", _build_three_line_table_pdf, _score_three_line_table),
        ("figure_caption_binding", _build_figure_caption_pdf, _score_figure_caption),
        ("equation_preservation", _build_equation_pdf, _score_equation),
        ("header_footer_denoising", _build_header_footer_pdf, _score_header_footer),
    ]

    def _run_in_dir(base_dir: Path) -> ParserRegressionReport:
        results: list[ParserCaseResult] = []
        for case_id, builder, scorer in case_builders:
            pdf_path = base_dir / f"{case_id}.pdf"
            case_work = base_dir / f"work_{case_id}"
            case_work.mkdir(parents=True, exist_ok=True)
            builder(pdf_path)
            parsed = parser.parse(f"reg-{case_id}", pdf_path, case_work, opts)
            results.append(scorer(parsed))
        overall = round(sum(r.score for r in results) / max(1, len(results)), 4)
        passed = sum(1 for r in results if r.passed)
        return ParserRegressionReport(
            parser_name=getattr(parser, "name", parser.__class__.__name__),
            parser_version=getattr(parser, "version", "unknown"),
            overall_score=overall,
            passed_cases=passed,
            total_cases=len(results),
            cases=results,
        )

    if workdir is not None:
        workdir.mkdir(parents=True, exist_ok=True)
        return _run_in_dir(workdir)

    with tempfile.TemporaryDirectory(prefix="paperlens-parser-reg-") as tmp:
        return _run_in_dir(Path(tmp))
