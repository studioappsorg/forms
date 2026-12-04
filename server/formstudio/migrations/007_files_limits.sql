-- 007: files attached to answers.

CREATE TABLE files (
    id            TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES submissions (id) ON DELETE CASCADE,
    form_id       TEXT NOT NULL,
    field_key     TEXT NOT NULL,
    name          TEXT NOT NULL,           -- made safe; the original isn't kept
    content_type  TEXT NOT NULL,
    size          INTEGER NOT NULL,
    path          TEXT NOT NULL,           -- under the data folder's uploads/
    sha256        TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX files_by_submission ON files (submission_id);
