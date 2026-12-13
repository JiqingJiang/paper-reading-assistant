"""Integration tests for authentication, first-user admin, lockout, refresh & invites (FR-01)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api.deps import get_app_settings
from app.config import Settings
from app.db.session import init_db_engine, reset_db_engine
from app.main import create_app
from tests.conftest import run_alembic_upgrade


def test_first_user_admin_and_auth_lifecycle(client: TestClient) -> None:
    # Health & version
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/version").status_code == 200

    # First user becomes admin automatically
    r1 = client.post(
        "/api/auth/register",
        json={
            "email": "admin@lab.edu",
            "password": "password123",
            "display_name": "张老师",
        },
    )
    assert r1.status_code == 201
    data1 = r1.json()
    assert data1["user"]["role"] == "admin"
    access_token = data1["access_token"]

    # /auth/me works
    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "admin@lab.edu"

    # Refresh rotates access token via httpOnly cookie
    ref_resp = client.post("/api/auth/refresh")
    assert ref_resp.status_code == 200
    new_token = ref_resp.json()["access_token"]
    assert new_token

    # Logout revokes refresh & access tokens
    out_resp = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {new_token}"})
    assert out_resp.status_code == 204
    assert client.post("/api/auth/refresh").status_code == 401
    me_after = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert me_after.status_code == 401

    # Second user is regular user
    r2 = client.post(
        "/api/auth/register",
        json={
            "email": "student@lab.edu",
            "password": "password123",
            "display_name": "李同学",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["user"]["role"] == "user"


def test_login_lockout_after_5_failures(client: TestClient) -> None:
    client.post(
        "/api/auth/register",
        json={"email": "lock@lab.edu", "password": "correct-password", "display_name": "测试"},
    )
    for _ in range(5):
        resp = client.post(
            "/api/auth/login",
            json={"email": "lock@lab.edu", "password": "wrong-password"},
        )
        assert resp.status_code == 401

    # 6th attempt returns 429 ACCOUNT_LOCKED even with correct password
    locked = client.post(
        "/api/auth/login",
        json={"email": "lock@lab.edu", "password": "correct-password"},
    )
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "ACCOUNT_LOCKED"


def test_invite_mode_registration(tmp_path: Path) -> None:
    settings = Settings(
        app_env="test",
        app_embedded_worker=False,
        secret_key="invite-test-secret-key-32-bytes-long",
        database_url=f"sqlite:///{tmp_path / 'invite.db'}",
        data_dir=tmp_path / "data",
        registration_mode="invite",
    )
    run_alembic_upgrade(settings.database_url)
    init_db_engine(settings)
    app = create_app(settings)
    app.dependency_overrides[get_app_settings] = lambda: settings

    try:
        with TestClient(app) as tc:
            assert tc.get("/api/auth/config").json()["registration_mode"] == "invite"

            # First user succeeds without invite code and becomes admin
            r_admin = tc.post(
                "/api/auth/register",
                json={"email": "root@lab.edu", "password": "password123", "display_name": "Admin"},
            )
            assert r_admin.status_code == 201
            admin_token = r_admin.json()["access_token"]

            # Second user rejected without invite code
            r_fail = tc.post(
                "/api/auth/register",
                json={"email": "u2@lab.edu", "password": "password123", "display_name": "U2"},
            )
            assert r_fail.status_code == 400
            assert r_fail.json()["error"]["code"] == "INVITE_CODE_REQUIRED"

            # Admin creates invite code
            inv = tc.post(
                "/api/admin/invites",
                json={"expires_in_days": 7},
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert inv.status_code == 201
            code = inv.json()["code"]

            # Second user succeeds with invite code
            r_ok = tc.post(
                "/api/auth/register",
                json={
                    "email": "u2@lab.edu",
                    "password": "password123",
                    "display_name": "U2",
                    "invite_code": code,
                },
            )
            assert r_ok.status_code == 201

            # Reusing same invite code fails
            r_reuse = tc.post(
                "/api/auth/register",
                json={
                    "email": "u3@lab.edu",
                    "password": "password123",
                    "display_name": "U3",
                    "invite_code": code,
                },
            )
            assert r_reuse.status_code == 400
            assert r_reuse.json()["error"]["code"] == "INVALID_INVITE_CODE"
    finally:
        reset_db_engine()
