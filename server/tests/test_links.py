"""Forms' own Campaign link per form, and StudioHub's recipe that can do it instead (hub F7)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from .test_hub import BASE, app, behind, make_form, person, signed  # noqa: F401  (fixtures)

LINKS = "/_studio/accounts/acme/links"


def campaign_on(app: TestClient, form_id: str) -> None:  # noqa: F811
    route = {"enabled": True, "list_id": "lst_news", "list_name": "News", "consent_field": "news"}
    changed = app.patch(
        f"{BASE}/forms/{form_id}/settings", json={"routing": {"campaign": route}}, headers=person()
    )
    assert changed.status_code == 200, changed.text


def test_the_hub_lists_and_switches_off_a_forms_campaign_link(app: TestClient) -> None:  # noqa: F811
    first, second = make_form(app), make_form(app)
    assert app.get(LINKS, headers=signed()).json() == {"links": []}  # none switched on yet
    campaign_on(app, first["id"])
    links = app.get(LINKS, headers=signed()).json()["links"]
    assert [link["id"] for link in links] == [f"campaign:{first['id']}"]
    assert links[0]["recipe"] == "form_answer_to_contact"
    assert links[0]["match"] == {"form_id": first["id"]} and links[0]["on"] is True
    assert "News" in links[0]["name"]

    off = app.post(
        f"{LINKS}/campaign:{first['id']}",
        json={"on": False, "covered_by": "Form answer to contact"},
        headers=signed(),
    )
    assert off.status_code == 200, off.text
    route = app.get(f"{BASE}/forms/{first['id']}/settings", headers=person()).json()["routing"]["campaign"]
    assert route["enabled"] is False and route["covered_by"] == "Form answer to contact"
    assert route["list_id"] == "lst_news"  # the owner's choices are kept, to switch back on
    listed = app.get(LINKS, headers=signed()).json()["links"]
    assert listed[0]["on"] is False and listed[0]["covered_by"] == "Form answer to contact"

    told = app.post(f"{LINKS}/campaign:{first['id']}", json={"on": True, "covered_by": "X"}, headers=signed())
    assert told.json()["on"] is True and told.json()["covered_by"] == "X"
    assert (
        app.post(f"{LINKS}/campaign:{second['id']}x", json={"on": False}, headers=signed()).status_code == 404
    )
    assert app.post(f"{LINKS}/ledger:{first['id']}", json={"on": False}, headers=signed()).status_code == 404


def test_only_the_hub_can_ask(app: TestClient) -> None:  # noqa: F811
    assert app.get(LINKS).status_code == 401
    assert app.post(f"{LINKS}/campaign:x", json={"on": False}).status_code == 401


def test_the_manifest_says_forms_has_links(app: TestClient) -> None:  # noqa: F811
    assert app.get("/_studio/manifest").json()["links"] is True
