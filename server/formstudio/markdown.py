"""Markdown for the text people write in FormStudio: form intros, paragraphs, consent
wording, thank-you messages and email templates.

One interface for every Studio app's text, so the shared Studio renderer can replace this
module without changing its callers. Raw HTML is never allowed through: everything typed
is escaped, and links may only be http(s), mailto or tel.
"""

from __future__ import annotations

import html
import re
from functools import lru_cache

from markdown_it import MarkdownIt

_SAFE_LINK = re.compile(r"^(https?:|mailto:|tel:|#|/)", re.IGNORECASE)


@lru_cache(maxsize=1)
def _md() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False})
    md.enable(["strikethrough", "table"])
    md.validateLink = lambda url: bool(_SAFE_LINK.match(url.strip()))  # type: ignore[method-assign]

    def link_open(self, tokens, idx, options, env):  # type: ignore[no-untyped-def]
        # Links open in a new tab, so a form inside a page doesn't lose what's been typed.
        tokens[idx].attrSet("target", "_blank")
        tokens[idx].attrSet("rel", "noopener noreferrer")
        return self.renderToken(tokens, idx, options, env)

    md.add_render_rule("link_open", link_open)
    return md


def to_html(text: str) -> str:
    """Block Markdown (paragraphs, lists, headings) as HTML."""
    return _md().render(text) if text.strip() else ""


def to_inline_html(text: str) -> str:
    """One line of Markdown (bold, italic, links) as HTML, for labels."""
    return _md().renderInline(text) if text.strip() else ""


def to_text(text: str) -> str:
    """Markdown as plain text, for the text part of emails: links become "label (url)"."""
    plain = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r"\1 (\2)", text)
    plain = re.sub(r"(\*\*|__)(.+?)\1", r"\2", plain)
    plain = re.sub(r"(?<!\w)([*_])(.+?)\1(?!\w)", r"\2", plain)
    plain = re.sub(r"^#{1,6}\s*", "", plain, flags=re.MULTILINE)
    return html.unescape(plain).strip()
