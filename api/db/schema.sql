-- Port of Spain Notes — ClickHouse schema (append-only, event-sourced).
--
-- The whole design: we NEVER update or delete rows. Every change is a new row:
--   * notes        — a revision log. ReplacingMergeTree(revision) means the
--                    latest revision per note is the current state (FINAL),
--                    while every historical revision stays queryable, which
--                    is the audit trail (including the 'deleted' tombstone).
--   * team_members — a joined/left event log. The latest event per
--                    (team, user) is the current membership.
--   * users/teams  — immutable in this API, one row each.
--
-- Executed idempotently by database.init_db() at app startup.

CREATE TABLE IF NOT EXISTS users (
    id String,
    email String,
    password_hash String,
    full_name String,
    created_at DateTime64(3, 'UTC')
) ENGINE = MergeTree()
ORDER BY id;

CREATE TABLE IF NOT EXISTS teams (
    id String,
    name String,
    description String,
    owner_id String,
    created_at DateTime64(3, 'UTC')
) ENGINE = MergeTree()
ORDER BY id;

CREATE TABLE IF NOT EXISTS team_members (
    team_id String,
    user_id String,
    event String,            -- 'joined' | 'left'
    seq Int64,               -- monotonic per (team_id, user_id); picks the latest event
    occurred_at DateTime64(3, 'UTC')
) ENGINE = ReplacingMergeTree(seq)
ORDER BY (team_id, user_id);

-- Plain MergeTree, NOT ReplacingMergeTree: ReplacingMergeTree's background
-- merges physically DROP superseded revisions, which would eat the audit
-- trail. A durable log must keep every row. "Current state" is derived with
-- `ORDER BY ... LIMIT 1 BY note_id` / `ORDER BY revision DESC LIMIT 1` instead.
CREATE TABLE IF NOT EXISTS notes (
    note_id String,
    revision Int64,          -- 1 on create, +1 on each update/delete
    event String,            -- 'created' | 'updated' | 'deleted'
    title String,
    content String,
    team_id String,          -- '' = personal note
    created_by String,
    created_at DateTime64(3, 'UTC'),   -- immutable: when the note first existed
    occurred_at DateTime64(3, 'UTC')   -- when this revision happened
) ENGINE = MergeTree()
ORDER BY (note_id, revision);
