"""Unit tests for verifiability-first evaluation metrics and Agent budget snapshots."""

from __future__ import annotations

from app.domain.agent import AgentBudgetSnapshot, AgentRunResult
from app.evals.metrics import (
    answer_citation_gap,
    citation_locate_rate,
    citation_precision_score,
    citation_recall_score,
)


def test_verifiability_metrics_decouple_answer_and_citation_quality() -> None:
    # Citation precision: 2 of 3 cited IDs supported
    assert citation_precision_score([1, 2, 3, 1], {1, 2}) == round(2 / 3, 4)
    assert citation_precision_score([], {1}) == 0.0

    # Citation recall: 1 of 2 gold evidences covered in cited texts
    assert (
        citation_recall_score(
            ["Hybrid RRF achieved 0.938 Recall@8 on the benchmark."],
            ["0.938 Recall@8", "latency was 120ms"],
        )
        == 0.5
    )

    # Citation locate rate: located + fallback count as located, unlocated does not
    assert citation_locate_rate(["located", "fallback", "unlocated"]) == round(2 / 3, 4)
    assert citation_locate_rate([]) == 0.0

    # Answer-citation gap detects "right answer, wrong citation"
    assert answer_citation_gap(0.92, 0.40) == 0.52
    assert answer_citation_gap(0.60, 0.85) == 0.0


def test_agent_run_result_carries_budget_snapshot() -> None:
    snap = AgentBudgetSnapshot(
        steps_used=3,
        max_steps=6,
        tokens_used=3600,
        token_budget=16000,
        elapsed_ms=420,
        timeout_s=30,
        termination_reason="sufficient",
    )
    res = AgentRunResult(
        mode="agentic",
        sub_questions=["q1", "q2"],
        tokens_used=3600,
        elapsed_ms=420,
        budget_snapshot=snap,
    )
    assert res.budget_snapshot is not None
    assert res.budget_snapshot.steps_used == 3
    assert res.budget_snapshot.termination_reason == "sufficient"
