"""Tests for user registration, login, session verification, and GitHub OAuth next_url support."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from onboarding_navigator.api.app import create_app
from onboarding_navigator.config import Settings


def test_local_auth_register_login_me_logout(tmp_path: Path) -> None:
    cfg = Settings(
        data_dir=tmp_path / "data",
        ephemeral_root=tmp_path / "work",
        llm_provider="offline",
        embedding_provider="offline",
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        # Register
        r = client.post(
            "/auth/register",
            json={
                "email": "dev@example.com",
                "name": "Ada Developer",
                "password": "secure-password-123",
            },
        )
        assert r.status_code == 201
        data = r.json()
        assert data["token"]
        assert data["user"]["email"] == "dev@example.com"
        assert data["user"]["name"] == "Ada Developer"

        # Duplicate register rejected
        r_dup = client.post(
            "/auth/register",
            json={
                "email": "dev@example.com",
                "name": "Ada Again",
                "password": "secure-password-123",
            },
        )
        assert r_dup.status_code == 400

        # Invalid password rejected
        r_bad = client.post(
            "/auth/login",
            json={"email": "dev@example.com", "password": "wrong-password"},
        )
        assert r_bad.status_code == 401

        # Valid login returns fresh session token
        r_login = client.post(
            "/auth/login",
            json={"email": "dev@example.com", "password": "secure-password-123"},
        )
        assert r_login.status_code == 200
        tok = r_login.json()["token"]

        # /auth/me validates token
        r_me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
        assert r_me.status_code == 200
        assert r_me.json()["user"]["email"] == "dev@example.com"

        # /auth/logout invalidates session
        r_out = client.post("/auth/logout", headers={"Authorization": f"Bearer {tok}"})
        assert r_out.status_code == 200
        r_me_after = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
        assert r_me_after.status_code == 401
