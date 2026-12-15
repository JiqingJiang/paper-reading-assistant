"""Unit tests for span-level citation verdict aggregation and locator diagnostics."""

from __future__ import annotations

from app.answering.verifier import aggregate_citation_verdicts
from app.domain.citation import AnswerSentence, SentenceVerdict
from app.domain.document import BBox, Span
from app.retrieval.locator import locate_quote_with_diagnostics


def test_aggregate_citation_verdicts_uses_strictest_severity_per_badge() -> None:
    sentences = [
        AnswerSentence(idx=0, text="Transformer uses self-attention [1].", citation_ids=[1]),
        AnswerSentence(idx=1, text="It eliminates all memory usage [1][2].", citation_ids=[1, 2]),
        AnswerSentence(idx=2, text="BLEU reaches 28.4 on WMT14 [3].", citation_ids=[3]),
    ]
    verdicts = [
        SentenceVerdict(
            sentence_idx=0,
            label="supported",
            quotes=[{"evidence": 1, "quote": "solely on attention mechanisms"}],
            confidence=0.91,
            verification_method="lexical_entailment",
        ),
        SentenceVerdict(
            sentence_idx=1,
            label="unsupported",
            quotes=[{"evidence": 2, "quote": "memory complexity is O(n^2)"}],
            reason="原文未支持该断言",
            confidence=0.12,
            verification_method="lexical_entailment",
        ),
        SentenceVerdict(
            sentence_idx=2,
            label="supported",
            quotes=[{"evidence": 3, "quote": "achieves 28.4 BLEU"}],
            confidence=0.88,
            verification_method="lexical_entailment",
        ),
    ]

    agg = aggregate_citation_verdicts(sentences, verdicts)
    # Citation [1] is used in both a supported and an unsupported sentence -> strictest wins
    assert agg[1]["verdict_label"] == "unsupported"
    assert agg[1]["aligned_quote"] == "solely on attention mechanisms"
    assert agg[1]["failure_reason"] == "原文未支持该断言"
    assert agg[2]["verdict_label"] == "unsupported"
    assert agg[3]["verdict_label"] == "supported"
    assert agg[3]["confidence"] == 0.88


def test_locator_diagnostics_reports_unlocated_and_fallback_reasons() -> None:
    highlights, match_level, status, reason = locate_quote_with_diagnostics(None, "quote", [])
    assert highlights == []
    assert match_level == "none"
    assert status == "unlocated"
    assert reason == "chunk_missing_bbox"

    span = Span(page=0, bbox=BBox(x0=10, y0=10, x1=200, y1=60))
    highlights2, match_level2, status2, reason2 = locate_quote_with_diagnostics(
        None, "long enough quote", [span]
    )
    assert len(highlights2) == 1
    assert match_level2 == "block"
    assert status2 == "fallback_block"
    assert reason2 == "pdf_file_unavailable"
