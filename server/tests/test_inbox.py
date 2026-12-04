"""0.4: the submissions inbox, notes, export and deleting."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi.testclient import TestClient

from studioapps.forms.config import Settings
from studioapps.forms.db import connect, transaction

from .conftest import Browser
from .test_publish_submit import GOOD, QUOTE, published


def send(client: TestClient, **changes: Any) -> str:
    response = client.post("/f/quotes", json={**GOOD, **changes}, headers={"Accept": "application/json"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_list_filter_and_counts(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    a = send(client, name="Ann Lee")
    b = send(client, name="Bob Ray", kind="Birthday")
    c = send(client, name="Cat Moss", email="cat@example.com")
    base = f"/forms/{form['id']}/submissions"
    listed = owner.get(base).json()
    assert [s["id"] for s in listed["data"]] == [c, b, a]
    assert listed["counts"]["inbox"] == 3 and listed["counts"]["new"] == 3
    assert [s["id"] for s in owner.get(f"{base}?q=birthday").json()["data"]] == [b]
    assert [s["id"] for s in owner.get(f"{base}?q=cat%20moss").json()["data"]] == [c]
    owner.patch(f"{base}/{a}", json={"status": "done", "starred": True})
    owner.patch(f"{base}/{b}", json={"status": "spam"})
    counts = owner.get(base).json()["counts"]
    assert counts == {"inbox": 2, "new": 1, "read": 0, "done": 1, "spam": 1, "starred": 1}
    assert [s["id"] for s in owner.get(f"{base}?view=starred").json()["data"]] == [a]
    assert [s["id"] for s in owner.get(f"{base}?view=spam").json()["data"]] == [b]
    assert len(owner.get(f"{base}?view=all").json()["data"]) == 3
    assert owner.get("/forms").json()["data"][0]["submissions"] == 2
    paged = owner.get(f"{base}?limit=1").json()
    assert len(paged["data"]) == 1 and paged["next_cursor"]


def test_date_filter_uses_local_time(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    sid = send(client)
    conn = connect(settings.database_path)
    with transaction(conn):  # 2026-03-01 23:30 UTC is 2 March in Perth
        conn.execute("UPDATE submissions SET created_at = '2026-03-01T23:30:00.000Z' WHERE id = ?", (sid,))
    conn.close()
    base = f"/forms/{form['id']}/submissions"
    assert owner.get(f"{base}?from=2026-03-02&to=2026-03-02").json()["data"][0]["id"] == sid
    assert owner.get(f"{base}?to=2026-03-01").json()["data"] == []


def test_detail_notes_and_delete(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    sid = send(client)
    base = f"/forms/{form['id']}/submissions/{sid}"
    detail = owner.get(base).json()
    assert detail["status"] == "new"  # reading doesn't mark it
    assert [f["key"] for f in detail["fields"]][:3] == ["name", "email", "guests"]
    assert detail["answers"]["email"] == "ann@example.com"
    note = owner.post(f"{base}/notes", json={"body": "Called back, quoting Friday."})
    assert note.status_code == 201 and note.json()["author"] == "Olive Owner"
    assert owner.get(base).json()["notes"][0]["body"] == "Called back, quoting Friday."
    assert owner.delete(f"{base}/notes/{note.json()['id']}").status_code == 204
    assert owner.delete(base).status_code == 204
    assert owner.get(base).status_code == 404


def test_wrong_form_is_not_found(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    other = owner.post("/forms", json={"name": "Other"}).json()
    sid = send(client)
    assert owner.get(f"/forms/{other['id']}/submissions/{sid}").status_code == 404
    assert owner.get(f"/forms/{form['id']}/submissions/{sid}").status_code == 200


def test_bulk_and_delete_older(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    ids = [send(client) for _ in range(3)]
    base = f"/forms/{form['id']}/submissions"
    assert owner.post(f"{base}/bulk", json={"ids": ids[:2], "action": "done"}).json() == {"changed": 2}
    assert owner.post(f"{base}/bulk", json={"ids": ids, "action": "star"}).json() == {"changed": 3}
    assert owner.get(base).json()["counts"]["done"] == 2
    conn = connect(settings.database_path)
    with transaction(conn):
        conn.execute("UPDATE submissions SET created_at = '2020-01-01T00:00:00.000Z' WHERE id = ?", (ids[0],))
    conn.close()
    assert owner.post(f"{base}/delete-older", json={"days": 30}).json() == {"deleted": 1}
    assert owner.post(f"{base}/bulk", json={"ids": ids[1:], "action": "delete"}).json() == {"changed": 2}
    assert owner.get(base).json()["data"] == []


def test_csv_export(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    send(client, name="=HYPERLINK(1)")
    # A field removed in version 2 still gets its column for older answers.
    fields = [f for f in QUOTE["fields"] if f["key"] != "guests"]  # type: ignore[union-attr]
    fields.append({"key": "budget", "type": "short_text", "label": "Budget"})
    owner.patch(f"/forms/{form['id']}", json={"definition": {**QUOTE, "fields": fields}})
    owner.post(f"/forms/{form['id']}/publish")
    send(client, budget="$2,000")
    response = owner.get(f"/forms/{form['id']}/submissions.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="quotes-' in response.headers["content-disposition"]
    text = response.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]
    assert header[:3] == ["Sent", "Status", "Starred"]
    assert "Budget" in header and "Guests" in header
    first = dict(zip(header, rows[1], strict=True))
    assert first["Name"] == "'=HYPERLINK(1)"
    assert first["Extras"] == "Delivery, Setup"
    assert first["news"] == "Yes"
    second = dict(zip(header, rows[2], strict=True))
    assert second["Budget"] == "$2,000" and second["Guests"] == ""
    filtered = owner.get(f"/forms/{form['id']}/submissions.csv?q=hyperlink").content.decode("utf-8-sig")
    assert len(list(csv.reader(io.StringIO(filtered)))) == 2
