"""1.0: security headers, upgrades from every earlier version, and the getting-started checks."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from studioapps.common import db as common

from studioapps.forms import db
from studioapps.forms.config import Settings
from studioapps.forms.db import connect, migrate

from .conftest import Browser
from .test_publish_submit import published


def test_app_cannot_be_framed_but_forms_can(client: TestClient, owner: Browser) -> None:
    published(owner)
    for path in ("/", "/forms", "/api/v1/health"):
        response = client.get(path)
        assert response.headers["x-frame-options"] == "DENY", path
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    form_page = client.get("/f/quotes?embed=1")
    assert "x-frame-options" not in form_page.headers
    assert "frame-ancestors" not in form_page.headers["content-security-policy"]


@pytest.mark.parametrize("applied", range(1, len(db.migrations(db.MIGRATIONS))))
def test_upgrade_from_every_version(tmp_path: Path, applied: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """A database left at any earlier migration upgrades cleanly, with a backup first."""
    settings = Settings(data_dir=tmp_path / "data")
    every = db.migrations(db.MIGRATIONS)
    monkeypatch.setattr(common, "migrations", lambda package: every[:applied])
    migrate(settings)
    conn = connect(settings.database_path)
    conn.execute(
        "INSERT INTO users (id, email, name, password_hash, created_at)"
        " VALUES ('usr_1', 'a@b.c', 'A', 'x', 'now')"
    )
    conn.close()
    monkeypatch.setattr(common, "migrations", lambda package: every)
    done = migrate(settings)
    assert len(done) == len(every) - applied
    assert list((settings.backup_dir).glob("before-forms-migration-*.db"))
    conn = connect(settings.database_path)
    assert conn.execute("SELECT email FROM users").fetchone()[0] == "a@b.c"
    conn.close()


def test_getting_started(client: TestClient, owner: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = {s["key"]: s["done"] for s in owner.get("/setup").json()["steps"]}
    assert steps == {"business": False, "sending": False, "form": False, "publish": False, "answer": False}
    owner.patch("/settings/business", json={"name": "Hilltop Bakery"})
    published(owner)
    client.post(
        "/f/quotes",
        json={"name": "A", "email": "a@example.com", "kind": "Wedding"},
        headers={"Accept": "application/json"},
    )
    status = owner.get("/setup").json()
    steps = {s["key"]: s["done"] for s in status["steps"]}
    assert steps == {"business": True, "sending": False, "form": True, "publish": True, "answer": True}
    assert status["published_form"]["slug"] == "quotes" and status["complete"] is False
