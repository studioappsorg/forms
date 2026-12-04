-- 002: forms. The definition being edited is `draft` (JSON, see definition.py).

CREATE TABLE forms (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,                           -- the owner's name for it; visitors see the title
    slug       TEXT NOT NULL UNIQUE COLLATE NOCASE,     -- the hosted page's address: /f/<slug>
    status     TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'open', 'closed')),
    draft      TEXT NOT NULL,
    revision   INTEGER NOT NULL DEFAULT 1,              -- goes up on every save, to catch clashing edits
    settings   TEXT NOT NULL DEFAULT '{}',              -- notifications, spam, routing (see later migrations)
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX forms_by_status ON forms (status, id);
