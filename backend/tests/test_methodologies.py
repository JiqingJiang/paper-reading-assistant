"""Tests for built-in and custom research methodology playbooks."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.methodology_service import BUILTIN_METHODOLOGIES, build_methodology_instruction


def _auth_headers(client: TestClient) -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "playbook@example.com",
            "password": "Password123!",
            "display_name": "Playbook Tester",
        },
    )
    assert reg.status_code in (200, 201), reg.text
    token = reg.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_list_builtin_and_crud_custom_methodologies(client: TestClient) -> None:
    headers = _auth_headers(client)

    res = client.get("/api/methodologies?scope=all", headers=headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= len(BUILTIN_METHODOLOGIES)
    assert any(m["id"] == "builtin:paper_deep_read" for m in items)
    assert any(m["id"] == "builtin:multi_innovation_gap" for m in items)

    paper_res = client.get("/api/methodologies?scope=paper", headers=headers)
    assert paper_res.status_code == 200
    assert all(m["scope"] in ("paper", "both") for m in paper_res.json())

    # Create custom methodology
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
    assert created.json()["is_builtin"] is False

    # Update custom methodology
    updated = client.patch(
        f"/api/methodologies/{mid}",
        headers=headers,
        json={"name": "组会 5 分钟汇报法"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "组会 5 分钟汇报法"

    # Built-in cannot be deleted
    del_builtin = client.delete("/api/methodologies/builtin:paper_deep_read", headers=headers)
    assert del_builtin.status_code == 400

    # Delete custom methodology
    deleted = client.delete(f"/api/methodologies/{mid}", headers=headers)
    assert deleted.status_code == 204


def test_build_methodology_instruction_contains_steps_and_citation_rules() -> None:
    inst = build_methodology_instruction(BUILTIN_METHODOLOGIES[0])
    assert "精读拆解 7 步法" in inst
    assert "论文未提及" in inst
    assert "[n]" in inst
