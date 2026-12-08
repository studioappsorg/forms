"""Prefixed, time-sortable identifiers such as `frm_01JD0Q5V8Z3K2M4N6P7R8S9T0V` (studioapps.common.ids)."""

from __future__ import annotations

from typing import Final

from studioapps.common import ids

PREFIXES: Final = {
    "form": "frm",
    "submission": "sub",
    "note": "nte",
    "consent": "cns",
    "file": "fil",
    "job": "job",
    "webhook": "whk",
    "delivery": "dlv",
    "api_key": "key",
    "user": "usr",
}


def new_id(kind: str) -> str:
    return ids.new_id(PREFIXES[kind])


def has_prefix(value: str, kind: str) -> bool:
    return ids.has_prefix(value, PREFIXES[kind])
