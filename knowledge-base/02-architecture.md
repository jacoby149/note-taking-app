# 02 — Architecture

## High-level view

```
                 ┌─────────────────────────────────────────────┐
   client ─────▶ │  FastAPI app  (stateless, horizontally      │
   (curl, UI)    │   scalable)                                  │
                 │                                              │
                 │  routes/ ─▶ services/ ─▶ models/             │
                 │        │            │          │             │
                 │      auth(JWT)   domain     ClickHouse SQL   │
                 │                  errors                      │
                 └────────┼──────────────────┼──────────────────┘
                          │                  │
                          ▼                  ▼
                    ┌──────────┐      ┌──────────────────┐
                    │  JWT     │      │   ClickHouse     │
                    │  verify  │      │ (append-only,    │
                    │  (state- │      │  revision log +  │
                    │  less)   │      │  current state)  │
                    └──────────┘      └──────────────────┘
```

- **Stateless API:** The only state lives in the database. Each request is
  authenticated independently via a JWT, so any number of app containers can sit
  behind a load balancer.
- **ClickHouse as the store:** The API talks to ClickHouse through the official
  `clickhouse-connect` client. The database is **append-only**: the app only ever
  INSERTs (one row per event / note revision); current state is derived at query
  time (see [Data model](#data-model)). No ORM is used — see
  [ADR-5](./04-decisions.md).
- **One client per worker thread:** clickhouse-connect clients are
  session-scoped and reject concurrent queries on the same instance. Since
  FastAPI serves requests from a thread pool, `database.py` keeps a
  thread-local client (lazily created, reused per thread) — a single shared
  client 500s the moment the UI fires two requests at once (e.g. the note
  detail loading history + team list in one burst).

## Layering

The backend lives in `api/` and is organized as **routes → services → models**,
with `main.py` at its top level. Each layer has one job:

1. **Routes** (`api/routes/`) — the HTTP layer. Parse path/query/body params,
   call a service, serialize the result into a schema. Handlers are thin and
   contain no business rules.
2. **Services** (`api/services/`) — the business logic: queries, ownership and
   permission checks, the sharing rule. Services are **HTTP-free** — they raise
   domain errors (`api/errors.py`) instead of HTTP exceptions, and
   `api/main.py` maps those to status codes via an exception handler.
3. **Schemas** (`api/schemas/`) — Pydantic v2 models that define the public
   contract (validation + serialization). These are the API's *types*.
4. **Models** (`api/models/`) — domain dataclasses, **one file per entity**
   (`user`, `team`, `team_member`, `note`). In an append-only column store the
   "model" of a note is a *revision* (one log row), not a mutable row. The
   ClickHouse client + query/insert helpers live in `api/database.py`, and the
   DDL in `api/db/schema.sql`.

```
routes/notes.py ──▶ services/notes.py ──▶ models/note.py
  (HTTP)              (business logic)      (storage)
   │                      │
   │                 errors.py  ──▶ main.py (maps domain errors → status codes)
   └──▶ schemas/notes.py (request/response types)
```

This trade-off is documented in [04-decisions.md](./04-decisions.md) (ADR-3).

## Data model

ClickHouse is **append-only**, so the schema is an **event/revision model**: the
app only ever INSERTs rows, and "current state" is derived at query time — with
`ReplacingMergeTree` + `FINAL` for membership, and `LIMIT 1 BY` over the durable
revision log for notes (full DDL in [`api/db/schema.sql`](../api/db/schema.sql)).

### The tables

- **`users`** (`MergeTree`, `ORDER BY id`) — `id` (UUID string), `email`,
  `password_hash`, `full_name`, `created_at`. Immutable: one row per user.
- **`teams`** (`MergeTree`, `ORDER BY id`) — `id`, `name`, `description`,
  `owner_id`, `created_at`. Immutable: one row per team.
- **`team_members`** (`ReplacingMergeTree(seq)`, `ORDER BY (team_id, user_id)`) —
  a **membership event log**: `team_id`, `user_id`, `event` (`joined`|`left`),
  `seq` (monotonic per pair), `occurred_at`. The latest event per pair (max `seq`)
  is the current membership. "Is X a member of team T?" =
  `SELECT event FROM team_members FINAL WHERE team_id=T AND user_id=X`.
- **`team_member_roles`** (`ReplacingMergeTree(version)`,
  `ORDER BY (team_id, user_id, membership_seq)`) — owner-assigned roles apply
  only to the current join. An existing or newly rejoined member defaults to
  `member`; the owner role comes from `teams.owner_id`.
- **`deleted_teams`** (`MergeTree`, `ORDER BY team_id`) — append-only team
  tombstones. Team and note access paths exclude tombstoned teams. No note
  revisions are removed by deleting a team.
- **`notes`** (plain `MergeTree`, `ORDER BY (note_id, revision)`) — the
  **note revision log**: `note_id`, `revision` (1 on create, +1 per change),
  `event` (`created`|`updated`|`deleted`), `title`, `content`, `team_id`
   (`''` = personal), `created_by`, `created_at` (immutable), `occurred_at`,
   `actor_id` (the member who made the revision), `base_revision` (the
   snapshot an edit started from), and `merge_revision` (the optional second
   source for a merged edit). Neither source has to be the preceding revision.
  Deliberately **not** `ReplacingMergeTree`: ReplacingMergeTree's background
  merges *physically drop* superseded revisions, which would eat the audit
  trail. A plain log keeps every row, forever; "current state" is a query, not
  a merge.

### How "current state" and "history" are derived

| View | Query shape |
| --- | --- |
| Current state of a note | `SELECT * FROM notes WHERE note_id = ? ORDER BY revision DESC LIMIT 1`; if `event = 'deleted'` the note is treated as gone (404) |
| Full audit trail | `SELECT * FROM notes WHERE note_id = ? ORDER BY revision` — the whole log, including the deletion tombstone |
| "My notes" live list | latest revision per note via `… ORDER BY note_id, revision DESC LIMIT 1 BY note_id`, then filter `event != 'deleted'` (tombstones are excluded *after* picking the latest, so a deleted note can't resurrect its previous revision) |

A **delete** therefore appends a `deleted` revision: the note disappears from
live views immediately, but `GET /notes/{id}/history` still returns its entire
life to authorized readers. Deleting a team closes that access for everyone.

### The sharing model (ADR-1), in this world

- `team_id = ''` → **personal note**. Only the creator can see it.
- `team_id = X` → **team note**. Only current members of active team X can
  access it, including its history. The creator loses that access on removal
  just like any other member.

`team_id` (and `created_by`) are **immutable for the life of the note** — each
revision copies them from the previous one — so the access check never has to
look beyond a single revision, and sharing can't drift between revisions.

## Request flow (example: create a team note)

1. Client sends `POST /api/v1/notes` with a `Bearer` token and a body
   `{ "title": ..., "content": ..., "team_id": "<uuid>" }`.
2. The `get_current_user` dependency (in `services/auth.py`) verifies the JWT
   and loads the `User` — or raises `AuthenticationError` (→ 401).
3. The route calls `note_service.create_note`, which checks the user is a
   **member of that team** (a `FINAL` query over the membership event log) — or
   raises `PermissionDeniedError` (→ 403).
4. A new revision row (`event='created'`, `revision=1`) is **appended** to the
   `notes` table — with `created_by = user.id`, `team_id = "<uuid>"`.
5. The route returns the `NoteRevision`; FastAPI serializes it through `NoteOut`
   as `201`.

## Authentication

- **Register** (`POST /api/v1/auth/register`) validates + hashes the password
  (bcrypt) and returns a JWT.
- **Login** (`POST /api/v1/auth/login`) verifies the password and returns a JWT.
- Every other endpoint depends on `get_current_user`, which:
  1. Reads the `Authorization: Bearer <token>` header (FastAPI's
     `HTTPBearer` security scheme).
  2. Decodes + verifies the JWT signature and expiry.
  3. Loads the referenced user. Returns `401` on any failure.

Tokens are short-lived by default (24h) and are **stateless** — nothing about a
login is stored server-side, so there is no session store to scale.

## Error handling

- **Domain errors** (`errors.py`): services raise `BadRequestError`,
  `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, or
  `ConflictError`. A handler in `main.py` maps each to its status code
  (`400/401/403/404/409`) — so services never import HTTP concepts.
- **Validation errors** (Pydantic) automatically return `422` with details.
- A catch-all handler formats any unexpected error as a clean `500` JSON body so
  clients never see raw stack traces.

## Scaling & operations

- **Horizontal scale:** API replicas can share ClickHouse, but adding API
  replicas doesn't reduce the database work per request. See
  [ClickHouse scalability](./06-clickhouse-scalability.md) for query plans and
  what needs measuring.
- **Append-only by design:** revisions are retained without rewriting old rows,
  but append-only writes do not prevent concurrent version conflicts. (See
  [ADR-2](./04-decisions.md).)
- **Schema:** `api/db/schema.sql` is executed idempotently at startup. Schema
  *evolution* needs a versioned DDL strategy — see
  [What we'd change](../README.md).
- **Config:** all runtime knobs come from environment variables (12-factor).
- **Health:** `GET /healthz` returns `200` when the app is up.
