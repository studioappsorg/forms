-- 004: notes on submissions, for recording follow-ups.

CREATE TABLE submission_notes (
    id            TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES submissions (id) ON DELETE CASCADE,
    author        TEXT NOT NULL DEFAULT '',  -- who wrote it (a person's or API key's name)
    body          TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX submission_notes_by_submission ON submission_notes (submission_id, id);
CREATE INDEX submissions_by_age ON submissions (form_id, created_at);
