-- 005: background jobs (emails now; webhooks and clean-up later).

CREATE TABLE jobs (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,                   -- e.g. "email"
    payload       TEXT NOT NULL,                   -- JSON, as the job's handler expects it
    submission_id TEXT REFERENCES submissions (id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    attempts      INTEGER NOT NULL DEFAULT 0,
    run_at        TEXT NOT NULL,                   -- not before this time
    lease_until   TEXT,                            -- while running: when to assume the worker died
    last_error    TEXT NOT NULL DEFAULT '',
    result        TEXT NOT NULL DEFAULT '',        -- e.g. the provider's message ID
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX jobs_due ON jobs (status, run_at);
CREATE INDEX jobs_by_submission ON jobs (submission_id);
