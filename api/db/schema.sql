-- Nothing Notes — ClickHouse schema (append-only, event-sourced).
--
-- The whole design: we NEVER update or delete rows. Every change is a new row:
--   * notes        — a MergeTree revision log, including deletion tombstones.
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

-- Roles are scoped to one join, so a role change cannot revive membership
-- and a former admin rejoins as a regular member.
CREATE TABLE IF NOT EXISTS team_member_roles (
    team_id String,
    user_id String,
    membership_seq Int64,
    role String,
    version UInt64
) ENGINE = ReplacingMergeTree(version)
ORDER BY (team_id, user_id, membership_seq);

CREATE TABLE IF NOT EXISTS deleted_teams (
    team_id String,
    deleted_at DateTime64(3, 'UTC')
) ENGINE = MergeTree()
ORDER BY team_id;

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

-- Old revisions did not record an editor or base. Don't backfill guesses.
ALTER TABLE notes ADD COLUMN IF NOT EXISTS actor_id Nullable(String);
ALTER TABLE notes ADD COLUMN IF NOT EXISTS base_revision Nullable(Int64);
ALTER TABLE notes ADD COLUMN IF NOT EXISTS merge_revision Nullable(Int64);

-- Add the index at startup on both new and existing databases. Old parts can
-- still be searched before operators run MATERIALIZE INDEX (see README.md).
ALTER TABLE notes ADD INDEX IF NOT EXISTS notes_text_idx
    extractAll(lowerUTF8(concat(title, ' ', content)), '[\\p{L}\\p{M}\\p{N}]+')
    TYPE text(tokenizer = array);

-- Alternate layout for one team's Library. Each part stores an aggregate
-- snapshot per note. Keep deletion events in the state so older parts cannot
-- bring a deleted note back. Old parts remain readable without the projection.
ALTER TABLE notes ADD PROJECTION IF NOT EXISTS team_current_notes (
    SELECT team_id, note_id,
        argMax(tuple(revision, event, title, content, created_by, created_at,
                     occurred_at, actor_id, base_revision, merge_revision),
               tuple(revision, event = 'deleted', occurred_at))
    GROUP BY team_id, note_id
);
