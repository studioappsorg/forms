-- 009: behind StudioHub. Each person signed in by the hub is known by the hub's id for them,
-- so a change of email in the hub follows them here. Someone the hub takes away is switched
-- off rather than deleted, so their notes still say who wrote them.

ALTER TABLE users ADD COLUMN hub_user_id TEXT;
ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1;
CREATE UNIQUE INDEX users_by_hub_id ON users (hub_user_id) WHERE hub_user_id IS NOT NULL;
