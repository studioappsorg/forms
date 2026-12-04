-- 003: published versions, and the answers sent with them.

-- Publishing freezes the draft as the next version. Visitors only ever see a version.
CREATE TABLE form_versions (
    form_id      TEXT NOT NULL REFERENCES forms (id) ON DELETE CASCADE,
    version      INTEGER NOT NULL,
    definition   TEXT NOT NULL,
    published_at TEXT NOT NULL,
    published_by TEXT NOT NULL DEFAULT '',  -- who published it (a person's or API key's name)
    PRIMARY KEY (form_id, version)
);

ALTER TABLE forms ADD COLUMN published_version INTEGER;   -- NULL until first published
ALTER TABLE forms ADD COLUMN published_revision INTEGER;  -- the draft revision that was published

CREATE TABLE submissions (
    id         TEXT PRIMARY KEY,
    form_id    TEXT NOT NULL REFERENCES forms (id) ON DELETE CASCADE,
    version    INTEGER NOT NULL,                -- the form version it was sent against
    status     TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'read', 'done', 'spam')),
    starred    INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0, 1)),
    answers    TEXT NOT NULL,                   -- JSON: field key -> answer
    name       TEXT NOT NULL DEFAULT '',        -- from the field marked as the contact's name
    email      TEXT NOT NULL DEFAULT '',        -- from the field marked as the contact's email
    search     TEXT NOT NULL DEFAULT '',        -- every answer, lower-cased, for search
    ip         TEXT,
    user_agent TEXT NOT NULL DEFAULT '',
    referrer   TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX submissions_by_form ON submissions (form_id, id);
CREATE INDEX submissions_by_status ON submissions (form_id, status, id);
CREATE INDEX submissions_by_email ON submissions (email);
