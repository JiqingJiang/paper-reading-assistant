"""Integration tests for zero-friction telemetry and data flywheel endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.models import TelemetryEventORM
from app.db.session import get_session_factory


def _register_admin(client: TestClient) -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={
            "email": "flywheel@example.com",
            "password": "StrongPassword123!",
            "display_name": "Flywheel Admin",
        },
    )
    assert r.status_code == 201
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_telemetry_ingest_sanitizes_pii_and_feeds_flywheel_overview(client: TestClient) -> None:
    headers = _register_admin(client)

    resp = client.post(
        "/api/telemetry/events",
        headers=headers,
        json={
            "events": [
                {
                    "event_type": "onboarding_sample_loaded",
                    "paper_id": "p-demo-1",
                    "meta": {"source": "library_empty", "raw_text": "SHOULD_BE_STRIPPED"},
                },
                {
                    "event_type": "onboarding_first_citation_jump",
                    "paper_id": "p-demo-1",
                    "citation_id": 1,
                    "meta": {
                        "verdict_label": "supported",
                        "match_level": "exact",
                        "locate_status": "located",
                        "user_secret": "NEVER_STORE",
                    },
                },
                {
                    "event_type": "citation_click",
                    "paper_id": "p-demo-1",
                    "message_id": "m-1",
                    "citation_id": 1,
                    "meta": {"verdict_label": "supported", "match_level": "exact"},
                },
            ]
        },
    )
    assert resp.status_code == 202
    assert resp.json()["accepted"] == 3

    # Verify strict privacy metadata allow-list
    with get_session_factory()() as db:
        rows = db.query(TelemetryEventORM).all()
        assert len(rows) == 3
        for row in rows:
            assert "raw_text" not in row.meta
            assert "user_secret" not in row.meta

    overview = client.get("/api/admin/flywheel/overview?days=30", headers=headers)
    assert overview.status_code == 200
    body = overview.json()
    assert body["total_telemetry_events"] == 3
    assert body["event_counts"]["citation_click"] == 1
    assert body["onboarding_completion_rate"] == 1.0
