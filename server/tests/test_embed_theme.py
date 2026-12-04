"""0.7: themes, prefilling from the address, the embed and accessibility."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms import render
from studioapps.forms.config import Settings
from studioapps.forms.definition import Definition

from .conftest import Browser
from .test_publish_submit import GOOD, QUOTE, published, stored


def test_theme_validation(owner: Browser) -> None:
    form = owner.post("/forms", json={"name": "x"}).json()
    bad = owner.patch(
        f"/forms/{form['id']}", json={"definition": {**form["definition"], "theme": {"accent": "red"}}}
    )
    assert bad.status_code == 422
    good = owner.patch(
        f"/forms/{form['id']}",
        json={
            "definition": {
                **form["definition"],
                "theme": {"preset": "dark", "accent": "#F5B700", "radius": 4},
            }
        },
    )
    assert good.json()["definition"]["theme"]["accent"] == "#f5b700"


def test_theme_css() -> None:
    light = render.theme_css(Definition.model_validate({"title": "t"}).theme)
    assert (
        "--fs-accent:#4768da" in light
        and "--fs-accent-text:#ffffff" in light
        and "color-scheme:light}" in light
    )
    dark = render.theme_css(
        Definition.model_validate(
            {"title": "t", "theme": {"preset": "dark", "accent": "#f5b700", "font": "serif"}}
        ).theme
    )
    assert "--fs-card:#171f2c" in dark and "color-scheme:dark}" in dark
    assert "--fs-accent-text:#111827" in dark  # dark text on a light accent
    assert "Georgia" in dark


def test_prefill_from_the_address(client: TestClient, owner: Browser) -> None:
    published(owner)
    page = client.get("/f/quotes?name=Ann%20Lee&source=newsletter&news=yes&admin=1").text
    assert 'value="Ann Lee"' in page
    assert '<input type="hidden" name="source" value="newsletter">' in page
    assert 'name="news" value="yes" checked' not in page  # consent can't be pre-ticked
    assert "admin" not in page


def test_embed_page(client: TestClient, owner: Browser) -> None:
    published(owner)
    page = client.get("/f/quotes?embed=1")
    assert 'class="fs-page fs-embed"' in page.text
    assert 'action="/f/quotes?embed=1"' in page.text
    nonce = re.search(r"script-src 'nonce-([^']+)'", page.headers["content-security-policy"])
    assert nonce and f'<script nonce="{nonce.group(1)}">' in page.text
    assert "forms: 'height'" in page.text
    assert 'name="robots" content="noindex"' in page.text


def test_embed_submit_stays_embedded(client: TestClient, owner: Browser, settings: Settings) -> None:
    published(owner)
    page = client.get("/f/quotes?embed=1").text
    token = re.search(r'name="fs_t" value="([^"]+)"', page)
    assert token
    bad = client.post("/f/quotes?embed=1", data={"fs_t": token.group(1)})
    assert bad.status_code == 422 and 'class="fs-page fs-embed"' in bad.text
    sent = client.post("/f/quotes?embed=1", data={**GOOD, "fs_t": token.group(1)}, follow_redirects=False)
    assert sent.headers["location"] == "/f/quotes/thanks?embed=1"
    thanks = client.get("/f/quotes/thanks?embed=1")
    assert "fs-embed" in thanks.text and "Thank you" in thanks.text
    assert len(stored(settings)) == 1


def test_embedded_redirect_leaves_the_frame(client: TestClient, owner: Browser) -> None:
    published(owner, {**QUOTE, "success": {"kind": "redirect", "redirect_url": "https://example.com/thanks"}})
    assert 'target="_top"' in client.get("/f/quotes?embed=1").text
    assert 'target="_top"' not in client.get("/f/quotes").text


def test_embed_script(client: TestClient, owner: Browser) -> None:
    published(owner)
    script = client.get("/embed/quotes.js")
    assert script.status_code == 200
    assert script.headers["content-type"].startswith("text/javascript")
    assert 'var base = "https://forms.example.com", slug = "quotes", title = "Quote request";' in script.text
    assert client.get("/embed/nope.js").status_code == 404


class Labels(HTMLParser):
    """Collects every input's id and every label's `for`, to check each input is labelled."""

    def __init__(self) -> None:
        super().__init__()
        self.inputs: list[str] = []
        self.labelled: set[str] = set()
        self.in_legend = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a: dict[str, Any] = dict(attrs)
        if tag in ("input", "textarea", "select") and a.get("type") != "hidden" and a.get("tabindex") != "-1":
            self.inputs.append(a.get("id") or "")
        if tag == "label" and a.get("for"):
            self.labelled.add(a["for"])


def test_every_input_has_a_label(client: TestClient, owner: Browser) -> None:
    published(owner)
    parser = Labels()
    parser.feed(client.get("/f/quotes").text)
    assert parser.inputs and all(i and i in parser.labelled for i in parser.inputs)


@pytest.mark.parametrize("path", ["/f/quotes", "/f/quotes?embed=1"])
def test_no_framework_on_public_pages(client: TestClient, owner: Browser, path: str) -> None:
    published(owner)
    page = client.get(path).text
    assert "app.js" not in page and len(page.encode()) < 40_000
