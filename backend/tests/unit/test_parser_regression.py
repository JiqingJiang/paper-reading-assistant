"""Regression gate for the unified DocumentParser benchmark suite."""

from __future__ import annotations

from app.adapters.parsers.pymupdf_baseline import PyMuPDFParser
from app.evals.parser_regression import evaluate_parser_regression


def test_pymupdf_parser_passes_layout_regression_suite() -> None:
    parser = PyMuPDFParser(baseline_mode=True)
    report = evaluate_parser_regression(parser)

    assert report.total_cases == 5
    case_map = {c.case_id: c for c in report.cases}

    assert case_map["two_column_reading_order"].passed, case_map["two_column_reading_order"]
    assert case_map["three_line_table"].passed, case_map["three_line_table"]
    assert case_map["figure_caption_binding"].passed, case_map["figure_caption_binding"]
    assert case_map["equation_preservation"].passed, case_map["equation_preservation"]
    assert case_map["header_footer_denoising"].passed, case_map["header_footer_denoising"]
    assert report.passed_cases == 5
    assert report.overall_score >= 0.85
