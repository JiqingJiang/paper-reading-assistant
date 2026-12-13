"""Integration tests for M4 Agentic Engine, PaperCard, CompareTable, ReviewDraft, Notes & QuickAsk."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.session import get_session_factory
from app.workers.main import WorkerRunner

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "pdfs"


def _parse_sse(raw: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line[7:].strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line[6:])))
    return events


def test_m4_agentic_routing_and_all_research_workflows(
    client: TestClient, test_settings: Settings
) -> None:
    r = client.post(
        "/api/auth/register",
        json={"email": "m4@lab.edu", "password": "password123", "display_name": "M4"},
    )
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # Upload D1 and D6, parse + index both
    up = client.post(
        "/api/papers",
        headers=headers,
        files=[
            (
                "files",
                (
                    "D1_en_two_column.pdf",
                    (FIXTURES_DIR / "D1_en_two_column.pdf").read_bytes(),
                    "application/pdf",
                ),
            ),
            (
                "files",
                (
                    "D6_table_heavy.pdf",
                    (FIXTURES_DIR / "D6_table_heavy.pdf").read_bytes(),
                    "application/pdf",
                ),
            ),
        ],
    )
    pids = [item["paper"]["id"] for item in up.json()["results"]]
    p1, p6 = pids[0], pids[1]

    runner = WorkerRunner(get_session_factory(), test_settings)
    assert runner.process_one() is True
    assert runner.process_one() is True

    # 1) Agentic Research mode triggers agent_plan & agent_step (search_papers + table_query)
    sess = client.post(
        "/api/chat/sessions",
        headers=headers,
        json={"title": "跨篇深度研究", "scope_type": "custom", "scope_ids": [p1, p6]},
    )
    sid = sess.json()["id"]
    sse_resp = client.post(
        f"/api/chat/sessions/{sid}/messages",
        headers=headers,
        json={
            "content": "请对比表格中不同检索方法的 Recall 和 F1 数值，并计算 0.89 和 0.62 的差值",
            "mode": "auto",
        },
    )
    assert sse_resp.status_code == 200
    events = _parse_sse(sse_resp.text)
    ev_names = [e for e, _ in events]
    assert "agent_plan" in ev_names
    assert "agent_step" in ev_names
    assert ev_names[-1] == "done"

    # 2) Paper Speed-Reading Card (FR-23): missing limitations -> "论文未明确说明"
    card = client.get(f"/api/papers/{p1}/card", headers=headers)
    assert card.status_code == 200
    assert card.json()["content"]["limitations"]["text"] == "论文未明确说明"

    # 3) Multi-paper Comparison Table (FR-20): create, edit, regenerate, export MD/CSV/XLSX
    cmp_resp = client.post(
        "/api/compare",
        headers=headers,
        json={"title": "检索方法对比", "paper_ids": [p1, p6]},
    )
    assert cmp_resp.status_code == 201
    cmp_id = cmp_resp.json()["id"]

    edited = client.patch(
        f"/api/compare/{cmp_id}/cells",
        headers=headers,
        json={"paper_id": p1, "dimension": "方法", "value": "分带排序 + 1D 聚类"},
    )
    assert edited.status_code == 200
    assert edited.json()["cells"][f"{p1}::方法"]["status"] == "edited"

    regen = client.post(
        f"/api/compare/{cmp_id}/cells/regenerate",
        headers=headers,
        json={"paper_id": p1, "dimension": "方法"},
    )
    assert regen.status_code == 200

    for fmt in ("md", "csv", "xlsx"):
        exp = client.get(f"/api/compare/{cmp_id}/export?format={fmt}", headers=headers)
        assert exp.status_code == 200
        assert len(exp.content) > 20

    # 4) Literature Review Draft (FR-21): create -> confirm outline -> draft -> export MD & DOCX
    rev = client.post(
        "/api/reviews",
        headers=headers,
        json={
            "topic": "复杂版面学术文献检索综述",
            "paper_ids": [p1, p6],
            "citation_style": "gbt7714",
        },
    )
    assert rev.status_code == 201
    rev_id = rev.json()["id"]
    assert rev.json()["status"] == "outline_pending"

    confirm = client.put(
        f"/api/reviews/{rev_id}/outline",
        headers=headers,
        json={
            "outline": [
                {"title": "1. 版面解析方法", "paper_ids": [p1]},
                {"title": "2. 混合检索评测", "paper_ids": [p6]},
            ]
        },
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "outline_confirmed"

    drafted = client.post(f"/api/reviews/{rev_id}/draft", headers=headers)
    assert drafted.status_code == 200
    assert len(drafted.json()["sections"]) == 2

    exp_md = client.get(f"/api/reviews/{rev_id}/export?format=md&style=gbt7714", headers=headers)
    assert exp_md.status_code == 200
    assert "合规提示" in exp_md.text

    exp_docx = client.get(f"/api/reviews/{rev_id}/export?format=docx&style=apa", headers=headers)
    assert exp_docx.status_code == 200
    assert exp_docx.content[:2] == b"PK"  # valid docx zip archive

    # 5) Notes CRUD & Export + Quick Ask (FR-17, FR-22)
    note = client.post(
        "/api/notes",
        headers=headers,
        json={
            "paper_id": p1,
            "source_type": "selection",
            "content_md": "关键发现：分带排序提升双栏精度。",
            "tags": ["解析"],
        },
    )
    assert note.status_code == 201
    note_id = note.json()["id"]
    assert len(client.get(f"/api/notes?paper_id={p1}", headers=headers).json()) == 1
    assert client.get("/api/notes/export", headers=headers).status_code == 200
    assert client.delete(f"/api/notes/{note_id}", headers=headers).status_code == 204

    qa_quick = client.post(
        "/api/chat/quick",
        headers=headers,
        json={"paper_id": p1, "text": "horizontal bands", "action": "explain"},
    )
    assert qa_quick.status_code == 200
    assert qa_quick.json()["answer"]
