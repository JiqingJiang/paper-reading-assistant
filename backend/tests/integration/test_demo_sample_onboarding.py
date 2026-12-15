"""Integration tests for the 3-minute onboarding built-in demo sample endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_load_demo_sample_is_instant_ready_and_idempotent(client: TestClient) -> None:
    r = client.post(
        "/api/auth/register",
        json={
            "email": "onboard@example.com",
            "password": "StrongPassword123!",
            "display_name": "New Researcher",
        },
    )
    assert r.status_code == 201
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # First load creates, parses, and indexes synchronously
    res1 = client.post("/api/papers/demo-sample", headers=headers)
    assert res1.status_code == 201
    body1 = res1.json()
    assert body1["created"] is True
    assert body1["paper"]["status"] == "ready"
    assert len(body1["sample_questions"]) == 3
    assert body1["highlight_hint"]

    # Second load is idempotent and returns the same ready paper
    res2 = client.post("/api/papers/demo-sample", headers=headers)
    assert res2.status_code == 201
    body2 = res2.json()
    assert body2["created"] is False
    assert body2["paper"]["id"] == body1["paper"]["id"]
