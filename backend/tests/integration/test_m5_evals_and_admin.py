"""Integration & unit tests for M5 evaluation metrics, CLI gate, and admin/evals API."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.evals.metrics import bootstrap_ci, cohens_kappa, paired_bootstrap_pvalue


def test_eval_statistics_bootstrap_and_cohens_kappa() -> None:
    mean_v, lo, hi = bootstrap_ci([0.8, 0.9, 1.0, 0.7, 0.85])
    assert lo <= mean_v <= hi
    assert cohens_kappa([2, 2, 1, 0, 2], [2, 2, 1, 0, 2]) == 1.0
    assert cohens_kappa([2, 1, 0, 2, 1], [2, 1, 0, 1, 1]) >= 0.6
    p_same = paired_bootstrap_pvalue([1.0, 0.5, 0.8], [1.0, 0.5, 0.8])
    assert p_same == 1.0


def test_admin_evals_and_model_settings_api(client: TestClient) -> None:
    # First user is admin
    r = client.post(
        "/api/auth/register",
        json={"email": "admin5@lab.edu", "password": "password123", "display_name": "Admin5"},
    )
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    # Regular user is forbidden from admin & evals endpoints
    r2 = client.post(
        "/api/auth/register",
        json={"email": "stu5@lab.edu", "password": "password123", "display_name": "Stu5"},
    )
    u_headers = {"Authorization": f"Bearer {r2.json()['access_token']}"}
    assert client.get("/api/evals/datasets", headers=u_headers).status_code == 403
    assert client.get("/api/admin/users", headers=u_headers).status_code == 403

    # Admin lists datasets & triggers smoke20 run
    ds = client.get("/api/evals/datasets", headers=headers)
    assert ds.status_code == 200
    assert any(d["name"] == "smoke20" for d in ds.json())

    run_resp = client.post(
        "/api/evals/runs",
        headers=headers,
        json={"dataset": "smoke20", "name": "api-smoke", "config": {"chunk_strategy": "structure"}},
    )
    assert run_resp.status_code == 201
    run_id = run_resp.json()["id"]
    assert run_resp.json()["metrics"]["recall_at_8"] >= 0.5

    items = client.get(f"/api/evals/runs/{run_id}/items", headers=headers)
    assert items.status_code == 200
    assert len(items.json()) == 20

    # Admin model settings & connectivity test
    ms = client.get("/api/admin/model-settings", headers=headers)
    assert ms.status_code == 200
    upd = client.put(
        "/api/admin/model-settings",
        headers=headers,
        json={"llm": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"}},
    )
    assert upd.status_code == 200
    test_conn = client.post(
        "/api/admin/model-settings/test",
        headers=headers,
        json={"base_url": "https://api.deepseek.com/v1", "api_key": "", "model": "deepseek-chat"},
    )
    assert test_conn.status_code == 200
    assert test_conn.json()["ok"] is False
