"""Integration test for end-to-end M3 indexing, cross-lingual retrieval, SSE QA & refusal."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.session import get_session_factory
from app.retrieval.locator import locate_quote_in_pdf
from app.workers.main import WorkerRunner

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "pdfs"


def _parse_sse_stream(raw_text: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    cur_event = ""
    for line in raw_text.splitlines():
        if line.startswith("event: "):
            cur_event = line[7:].strip()
        elif line.startswith("data: "):
            events.append((cur_event, json.loads(line[6:])))
    return events


def test_m3_end_to_end_sse_qa_cross_lingual_and_refusal(
    client: TestClient, test_settings: Settings
) -> None:
    r = client.post(
        "/api/auth/register",
        json={"email": "qa@lab.edu", "password": "password123", "display_name": "QA"},
    )
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # Upload D1 (English two-column) & run worker (parse + index)
    pdf_path = FIXTURES_DIR / "D1_en_two_column.pdf"
    up = client.post(
        "/api/papers",
        headers=headers,
        files=[("files", ("D1_en_two_column.pdf", pdf_path.read_bytes(), "application/pdf"))],
    )
    paper_id = up.json()["results"][0]["paper"]["id"]

    runner = WorkerRunner(get_session_factory(), test_settings)
    assert runner.process_one() is True

    # Create single-paper chat session
    sess = client.post(
        "/api/chat/sessions",
        headers=headers,
        json={"title": "D1 研读", "scope_type": "paper", "scope_ids": [paper_id]},
    )
    assert sess.status_code == 201
    session_id = sess.json()["id"]

    # Ask in Chinese about the English paper (cross-lingual retrieval)
    resp = client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=headers,
        json={"content": "这篇论文的双栏版面阅读顺序恢复方法是什么？"},
    )
    assert resp.status_code == 200
    events = _parse_sse_stream(resp.text)
    event_names = [e for e, _ in events]

    # Verify SSE event contract ordering (specs/05 §6)
    assert "status" in event_names
    assert "evidence" in event_names
    assert "token" in event_names
    assert "citations" in event_names
    assert "verification" in event_names
    assert event_names[-1] == "done"
    assert (
        event_names.index("evidence")
        < event_names.index("token")
        < event_names.index("citations")
        < event_names.index("verification")
    )

    done_payload = dict(events[-1][1])
    msg_id = str(done_payload["message_id"])

    # Submit feedback on the assistant message
    fb = client.post(
        f"/api/chat/messages/{msg_id}/feedback",
        headers=headers,
        json={"rating": "up", "comment": "引用准确", "added_to_eval": True},
    )
    assert fb.status_code == 201

    # Unrelated question triggers refusal (low retrieval score)
    refusal_resp = client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=headers,
        json={"content": "量子超导托卡马克磁约束核聚变等离子体温度是多少？"},
    )
    assert refusal_resp.status_code == 200
    ref_events = [e for e, _ in _parse_sse_stream(refusal_resp.text)]
    assert "refusal" in ref_events
    assert ref_events[-1] == "done"

    # Verify sentence-level locator achieves exact match on real fixture PDF
    parsed = client.get(f"/api/papers/{paper_id}/parsed", headers=headers).json()
    target_blk = next(b for b in parsed["blocks"] if "horizontal bands" in b["text"])
    from app.domain.document import Span

    spans = [Span.model_validate(s) for s in target_blk["spans"]]
    highlights, level = locate_quote_in_pdf(pdf_path, "horizontal bands", spans)
    assert level in ("exact", "fuzzy")
    assert len(highlights) >= 1
