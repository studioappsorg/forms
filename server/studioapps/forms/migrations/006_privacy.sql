-- 006: a record of each consent given, and why an answer was put in the Spam folder.

-- Exactly what someone agreed to, and when: the wording shown, from the form version
-- they saw. Deleted with the answer (including when someone asks to be forgotten).
CREATE TABLE consent_records (
    id            TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES submissions (id) ON DELETE CASCADE,
    form_id       TEXT NOT NULL,
    version       INTEGER NOT NULL,
    field_key     TEXT NOT NULL,
    wording       TEXT NOT NULL,
    email         TEXT NOT NULL DEFAULT '',
    ip            TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX consent_records_by_submission ON consent_records (submission_id);
CREATE INDEX consent_records_by_email ON consent_records (email);

ALTER TABLE submissions ADD COLUMN spam_reason TEXT NOT NULL DEFAULT '';
