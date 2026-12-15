"""Tests for editable default/custom methodologies and session scope isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.methodology_service import BUILTIN_METHODOLOGIES, build_methodology_instruction


def _auth_headers(client: TestClient, email: str = "playbook@example.com") -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "display_name": "Playbook Tester",
        },
    )
    assert reg.status_code in (200, 201), reg.text
    token = reg.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_default_methodologies_are_editable_deletable_and_restorable(client: TestClient) -> None:
    headers = _auth_headers(client, "editable-methods@example.com")

    res = client.get("/api/methodologies?scope=all", headers=headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) == len(BUILTIN_METHODOLOGIES)
    deep_read = next(m for m in items if m["name"] == "精读拆解 7 步法")
    innovation = next(m for m in items if m["name"] == "找论文创新点（Research Gap）")

    paper_res = client.get("/api/methodologies?scope=paper", headers=headers)
    assert paper_res.status_code == 200
    assert all(m["scope"] in ("paper", "both") for m in paper_res.json())

    # Edit a seeded default methodology directly
    edited = client.patch(
        f"/api/methodologies/{deep_read['id']}",
        headers=headers,
        json={"name": "精读拆解 7 步法（课题组定制）"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "精读拆解 7 步法（课题组定制）"

    # Delete a seeded default methodology directly
    del_default = client.delete(f"/api/methodologies/{innovation['id']}", headers=headers)
    assert del_default.status_code == 204
    after_del = client.get("/api/methodologies?scope=all", headers=headers).json()
    assert len(after_del) == len(BUILTIN_METHODOLOGIES) - 1
    assert all(m["id"] != innovation["id"] for m in after_del)

    # Restore defaults brings back deleted template without duplicating existing ones
    restored = client.post("/api/methodologies/restore-defaults", headers=headers)
    assert restored.status_code == 200
    restored_names = [m["name"] for m in restored.json()]
    assert "找论文创新点（Research Gap）" in restored_names
    assert "精读拆解 7 步法（课题组定制）" in restored_names

    # Create & delete custom methodology
    created = client.post(
        "/api/methodologies",
        headers=headers,
        json={
            "name": "组会 3 分钟快讲法",
            "scope": "paper",
            "description": "面向组会汇报的 3 步压缩框架",
            "steps": [
                {"title": "一句话定位", "question": "这篇论文解决什么痛点？"},
                {"title": "核心方法", "question": "最关键的技术创新是什么？"},
                {"title": "能怎么借用", "question": "对我们课题组当前实验有什么启发？"},
            ],
        },
    )
    assert created.status_code == 201, created.text
    mid = created.json()["id"]
    deleted = client.delete(f"/api/methodologies/{mid}", headers=headers)
    assert deleted.status_code == 204


def test_chat_sessions_are_isolated_and_support_mid_session_scope_updates(
    client: TestClient,
) -> None:
    headers = _auth_headers(client, "session-scope@example.com")

    # Seed a demo paper so we have a real user-owned paper ID
    demo = client.post("/api/papers/demo-sample", headers=headers)
    assert demo.status_code in (200, 201), demo.text
    paper_id = demo.json()["paper"]["id"]

    # Create two isolated sessions with distinct paper scopes
    s1 = client.post(
        "/api/chat/sessions",
        headers=headers,
        json={"title": "会话 A", "scope_type": "custom", "scope_ids": [paper_id]},
    )
    assert s1.status_code == 201, s1.text
    s2 = client.post(
        "/api/chat/sessions",
        headers=headers,
        json={"title": "会话 B", "scope_type": "custom", "scope_ids": []},
    )
    assert s2.status_code == 201, s2.text

    # Add paper to session B mid-conversation and verify session A is unaffected
    patched_b = client.patch(
        f"/api/chat/sessions/{s2.json()['id']}",
        headers=headers,
        json={"scope_type": "custom", "scope_ids": [paper_id, "non-existent-paper-id"]},
    )
    assert patched_b.status_code == 200, patched_b.text
    assert patched_b.json()["scope_ids"] == [paper_id]

    # Remove paper from session A mid-conversation
    patched_a = client.patch(
        f"/api/chat/sessions/{s1.json()['id']}",
        headers=headers,
        json={"scope_type": "custom", "scope_ids": []},
    )
    assert patched_a.status_code == 200, patched_a.text
    assert patched_a.json()["scope_ids"] == []

    # Verify list reflects isolated scopes for each session
    sessions = {s["id"]: s for s in client.get("/api/chat/sessions", headers=headers).json()}
    assert sessions[s1.json()["id"]]["scope_ids"] == []
    assert sessions[s2.json()["id"]]["scope_ids"] == [paper_id]


def test_build_methodology_instruction_contains_steps_and_citation_rules() -> None:
    inst = build_methodology_instruction(BUILTIN_METHODOLOGIES[0])
    assert "精读拆解 7 步法" in inst
    assert "论文未提及" in inst
    assert "[n]" in inst
