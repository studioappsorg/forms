"""Files people attach to their answers.

Saved under the data folder (`uploads/<form>/<submission>/`), never served publicly: only
logged-in people and API keys can download them, always as attachments. An install-wide
limit stops uploads filling the disk. Files of deleted answers are removed by `sweep()`.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from .config import Settings
from .db import now
from .ids import new_id

CHUNK = 1024 * 1024
DEFAULT_LIMIT_MB = 2048


class TooBig(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Saved:
    id: str
    name: str
    size: int
    content_type: str


def safe_name(name: str) -> str:
    """A file name that's safe on any disk: no folders, no odd characters, not too long."""
    base = Path(name.replace("\\", "/")).name
    base = unicodedata.normalize("NFKC", base)
    base = re.sub(r"[^\w.\- ]+", "_", base).strip(" .") or "file"
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    return (stem[:80] + (f".{ext[:10]}" if ext else "")) or "file"


def used_bytes(conn: sqlite3.Connection) -> int:
    used: int = conn.execute("SELECT COALESCE(SUM(size), 0) FROM files").fetchone()[0]
    return used


def save(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    form_id: str,
    submission_id: str,
    field_key: str,
    name: str,
    content_type: str,
    stream: BinaryIO,
    max_bytes: int,
) -> Saved:
    """Copy an upload to disk and record it. Raises TooBig past `max_bytes`."""
    file_id = new_id("file")
    folder = settings.uploads_dir / form_id / submission_id
    folder.mkdir(parents=True, exist_ok=True)
    clean = safe_name(name)
    target = folder / f"{file_id}-{clean}"
    digest = hashlib.sha256()
    size = 0
    with target.open("wb") as out:
        while chunk := stream.read(CHUNK):
            size += len(chunk)
            if size > max_bytes:
                out.close()
                target.unlink(missing_ok=True)
                raise TooBig(name)
            digest.update(chunk)
            out.write(chunk)
    conn.execute(
        "INSERT INTO files (id, submission_id, form_id, field_key, name, content_type, size, path, sha256,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            file_id,
            submission_id,
            form_id,
            field_key,
            clean,
            (content_type or "application/octet-stream")[:100],
            size,
            str(target.relative_to(settings.uploads_dir)),
            digest.hexdigest(),
            now(),
        ),
    )
    return Saved(file_id, clean, size, content_type)


def sweep(conn: sqlite3.Connection, settings: Settings) -> int:
    """Remove folders of answers (and forms) that no longer exist. Returns how many."""
    root = settings.uploads_dir
    if not root.is_dir():
        return 0
    forms = {r[0] for r in conn.execute("SELECT id FROM forms")}
    answers = {r[0] for r in conn.execute("SELECT DISTINCT submission_id FROM files")}
    removed = 0
    for form_dir in root.iterdir():
        if not form_dir.is_dir():
            continue
        if form_dir.name not in forms:
            shutil.rmtree(form_dir, ignore_errors=True)
            removed += 1
            continue
        for answer_dir in form_dir.iterdir():
            if answer_dir.is_dir() and answer_dir.name not in answers:
                shutil.rmtree(answer_dir, ignore_errors=True)
                removed += 1
    return removed


def path_of(settings: Settings, row: sqlite3.Row) -> Path:
    path = (settings.uploads_dir / str(row["path"])).resolve()
    if not path.is_relative_to(settings.uploads_dir.resolve()):
        raise ValueError("file outside the uploads folder")
    return path
