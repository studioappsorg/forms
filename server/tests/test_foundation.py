"""0.1: health, first-run setup, login, sessions, roles, API keys and settings."""

from __future__ import annotations

from fastapi.testclient import TestClient

from studioapps.forms.config import Settings
from studioapps.forms.db import connect

from .conftest import OWNER, Browser


def test_health_and_problem_format(client: TestClient) -> None:
    assert client.get("/api/v1/health").json()["status"] == "ok"
    missing = client.get("/api/v1/nothing-here")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")


def test_database_settings(client: TestClient, settings: Settings) -> None:
    conn = connect(settings.database_path)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"users", "sessions", "api_keys", "settings", "schema_migrations"} <= tables


def test_setup_only_once(client: TestClient) -> None:
    assert client.get("/api/v1/auth/status").json()["setup_required"] is True
    first = client.post("/api/v1/auth/setup", json=OWNER)
    assert first.status_code == 200
    assert first.json()["user"]["role"] == "owner"
    again = client.post("/api/v1/auth/setup", json={**OWNER, "email": "x@example.com"})
    assert again.status_code == 409


def test_weak_password_refused(client: TestClient) -> None:
    response = client.post("/api/v1/auth/setup", json={**OWNER, "password": "short"})
    assert response.status_code == 422
    assert response.json()["type"].endswith("/weak-password")


def test_login_logout_and_csrf(client: TestClient, owner: Browser) -> None:
    assert owner.get("/auth/me").status_code == 200
    # Changes without the CSRF token are refused.
    refused = client.patch("/api/v1/settings/business", json={"name": "Bakery"})
    assert refused.status_code == 403
    assert owner.patch("/settings/business", json={"name": "Bakery"}).status_code == 200
    assert owner.post("/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    bad = client.post("/api/v1/auth/login", json={"email": OWNER["email"], "password": "wrong password!"})
    assert bad.status_code == 401
    good = client.post("/api/v1/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    assert good.status_code == 200


def test_members_cannot_manage_logins(client: TestClient, owner: Browser) -> None:
    added = owner.post(
        "/users", json={"name": "Mo", "email": "mo@example.com", "password": "another good one"}
    )
    assert added.status_code == 201
    assert added.json()["role"] == "member"
    owner.post("/auth/logout")
    login = client.post(
        "/api/v1/auth/login", json={"email": "mo@example.com", "password": "another good one"}
    )
    member = Browser(client, login.json()["csrf_token"])
    assert member.get("/users").status_code == 200
    assert member.post("/keys", json={"name": "x"}).status_code == 403
    assert (
        member.post(
            "/users", json={"name": "Z", "email": "z@example.com", "password": "zzzzzzzzzzzz"}
        ).status_code
        == 403
    )


def test_last_owner_is_kept(owner: Browser) -> None:
    me = owner.get("/auth/me").json()["user"]
    response = owner.patch(f"/users/{me['id']}", json={"role": "member"})
    assert response.status_code == 409
    assert owner.delete(f"/users/{me['id']}").status_code == 409


def test_api_keys(client: TestClient, owner: Browser) -> None:
    created = owner.post("/keys", json={"name": "Ledger", "scopes": ["read"]})
    assert created.status_code == 201
    token = created.json()["token"]
    assert token.startswith("fs_")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/me", headers=headers).json()["scopes"] == ["read"]
    assert client.patch("/api/v1/settings/business", json={"name": "X"}, headers=headers).status_code == 403
    listed = owner.get("/keys").json()["data"]
    assert "token" not in listed[0]
    assert owner.delete(f"/keys/{created.json()['id']}").status_code == 204
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_settings_validation(owner: Browser) -> None:
    assert owner.get("/settings").json()["business"]["time_zone"] == "Australia/Perth"
    bad = owner.patch("/settings/business", json={"time_zone": "Mars/Olympus"})
    assert bad.status_code == 422
    unknown = owner.patch("/settings/business", json={"colour": "red"})
    assert unknown.status_code == 422
    assert owner.patch("/settings/nope", json={}).status_code == 404
    ok = owner.patch("/settings/business", json={"name": "Hilltop Bakery", "time_zone": "Pacific/Auckland"})
    assert ok.json()["business"] == {"name": "Hilltop Bakery", "time_zone": "Pacific/Auckland"}
    assert ok.json()["base_url"] == "https://forms.example.com"


def test_web_app_fallback(client: TestClient) -> None:
    page = client.get("/forms/anything")
    assert page.status_code == 200
    assert "Forms" in page.text
