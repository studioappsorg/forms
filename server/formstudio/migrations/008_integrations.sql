-- 008: daily view counts per form, for completion rates. Counts only: nothing about
-- who looked.

CREATE TABLE form_views (
    form_id TEXT NOT NULL REFERENCES forms (id) ON DELETE CASCADE,
    day     TEXT NOT NULL,                  -- YYYY-MM-DD in the business's time zone
    views   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (form_id, day)
);
