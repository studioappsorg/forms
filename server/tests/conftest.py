"""Shared fixtures: a fresh install in a temporary folder for every test."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms.app import create_app
from studioapps.forms.auth import create_key
from studioapps.forms.config import Settings
from studioapps.forms.db import connect, migrate, transaction

OWNER = {"name": "Olive Owner", "email": "olive@example.com", "password": "correct horse battery"}


@pytest.fixture(autouse=True)
def instant_forms(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests send forms the moment they load them; people can't."""
    monkeypatch.setattr("studioapps.forms.spam.MIN_SECONDS", 0)


def post_form(client: TestClient, slug: str, data: dict[str, Any], **kw: Any) -> Any:
    """Load the hosted page and send it, as a browser would (with its timing token)."""
    page = client.get(f"/f/{slug}")
    token = re.search(r'name="fs_t" value="([^"]+)"', page.text)
    fields = {**data, "fs_t": token.group(1) if token else ""}
    return client.post(f"/f/{slug}", data=fields, **kw)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", base_url="https://forms.example.com", run_worker=False)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url="https://forms.example.com") as test_client:
        yield test_client


class Browser:
    """A logged-in person: the session cookie plus the CSRF header on every change."""

    def __init__(self, client: TestClient, csrf: str) -> None:
        self.client = client
        self.csrf = csrf

    def _headers(self, extra: dict[str, str] | None) -> dict[str, str]:
        return {"X-CSRF-Token": self.csrf, **(extra or {})}

    def get(self, path: str, **kw: Any) -> Any:
        return self.client.get(f"/api/v1{path}", **kw)

    def post(self, path: str, json: Any = None, headers: dict[str, str] | None = None, **kw: Any) -> Any:
        return self.client.post(f"/api/v1{path}", json=json, headers=self._headers(headers), **kw)

    def patch(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.client.patch(f"/api/v1{path}", json=json, headers=self._headers(None), **kw)

    def put(self, path: str, json: Any = None, **kw: Any) -> Any:
        return self.client.put(f"/api/v1{path}", json=json, headers=self._headers(None), **kw)

    def delete(self, path: str, **kw: Any) -> Any:
        return self.client.request("DELETE", f"/api/v1{path}", headers=self._headers(None), **kw)


@pytest.fixture
def owner(client: TestClient) -> Browser:
    response = client.post("/api/v1/auth/setup", json=OWNER)
    assert response.status_code == 200, response.text
    return Browser(client, response.json()["csrf_token"])


@pytest.fixture
def api_key(settings: Settings) -> str:
    migrate(settings)
    conn = connect(settings.database_path)
    with transaction(conn):
        key = create_key(conn, "tests", frozenset({"read", "write"}))
    conn.close()
    return key.token


@pytest.fixture
def api(client: TestClient, api_key: str) -> Iterator[TestClient]:
    client.headers["Authorization"] = f"Bearer {api_key}"
    yield client
    del client.headers["Authorization"]
