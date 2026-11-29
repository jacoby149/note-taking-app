# 04 — Decisions (ADR)

Architecture Decision Records. Each entry captures a choice, the options we
weighed, and *why*. These are the same decisions summarized in the root
[README](../README.md) under "Design decisions we spent the most time on".

---

## ADR-1 — Sharing & permissions model

**Status:** Accepted

### Context
The core product question: *how do small teams share notes without building a
full permissions system?* We needed a model that is simple to implement, easy
to reason about, and safe by default (a note is private unless explicitly
shared).

### Options considered

- **A. Per-note sharing with individual users** (`note_shares` table:
  `note_id, user_id, role`). Most flexible — you can share one note with Alice
  but not Bob.
- **B. Team-level sharing via a `team_id` on the note** (what we built). A note is either personal or belongs to a team; sharing is
  all-or-nothing at the team boundary.

### Decision
**B.** A note carries a `team_id`. Empty ⇒ personal (creator only).
Set ⇒ visible/editable by current members of that active team. In the
ClickHouse model (ADR-2) `team_id` is immutable and copied into every revision,
so the rule can never drift between versions of a note.

### Rationale
- Matches the stated scope: *"small teams to share notes."* Teams are the unit
  of sharing, not individual people.
- **One column** replaces a whole joins-table for permissions — dramatically
  simpler to query and to keep consistent.
- Safe by default: creating a note with no `team_id` is private, so there is no
  accidental data leak.
- Option A would be the "right" model if a user needed to share *a single note*
  with a subset of a team; that wasn't a requirement, so we didn't pay for it.

### Consequences
- Personal notes are creator-only; team notes require current membership, even
  for the creator. Deleting the team closes access without purging stored notes.
- ✅ Fast list queries — no permission-table joins for the common case.
- ⚠️ You **cannot** share a note with a single teammate without creating a team.
- ⚠️ You cannot make a team note read-only for some members. (Both are documented
  as non-goals; if they become requirements, we'd add a `note_shares` table on
  top — B is a good foundation for that.)

---

## ADR-2 — Append-only, event-sourced data model on ClickHouse

**Status:** Accepted (revised — replaced the earlier PostgreSQL design)

### Context
The product want: an **audit trail of every note** — every edit, and even the
deleted state — so users can "back-pedal through the history". A conventional
row-store (Postgres/SQLite) models a note as one mutable row; history would have
to be faked with extra tables. We asked: what if the database itself *were* the
log?

### Options considered
- **A. Postgres + history tables** — a `notes` row plus a `note_revisions` log
  (dual writes, sync problems, two sources of truth).
- **B. Append-only ClickHouse, event-sourced** — the note *is* a revision log.
  No UPDATE/DELETE anywhere; current state is derived from the log.

### Decision
**B.** ClickHouse as the only database, with an append-only schema:

- `notes` — a **durable revision log** on plain `MergeTree ORDER BY
  (note_id, revision)`: one row per revision (`created`/`updated`/`deleted`).
  Latest revision = current state (`ORDER BY revision DESC LIMIT 1`, or
  `LIMIT 1 BY note_id` for lists); the whole table = history (the audit trail).
  It is deliberately *not* `ReplacingMergeTree` — whose background merges
  physically drop superseded revisions, which would destroy the audit trail
  (we verified this failure mode empirically).
- `team_members` — `ReplacingMergeTree(seq)`: a `joined`/`left` event log; the
  latest event per (team, user) is the membership.
- `users` / `teams` — immutable rows (one each; the API never edits them).
- Deletes are **tombstones**: `DELETE /notes/{id}` appends a `deleted` revision,
  so live views drop the note but `GET /notes/{id}/history` still returns its
  entire life.

### Rationale
- **The audit trail isn't bolted on.** History reads the saved revisions; the
  current note reads the latest one. No dual writes or separate log to sync.
- **Append-only fits the domain**: notes only accumulate; an immutable log is
  exactly right for "what did this note say when?".
- **ClickHouse is built for this**: columnar, INSERT-optimized. Membership
  state uses the idiomatic `ReplacingMergeTree` + `FINAL` "state over history"
  pattern; notes use a plain durable log because their history *is* the
  product.
- **Deletion preserves history**: deleting a note appends a record instead of
  erasing saved versions. History remains readable to authorized users; putting
  the note back into the Library isn't implemented yet.

### Consequences
- ✅ Full, durable history of every note, including after deletion.
- ✅ Pure INSERT workload — matches ClickHouse's strengths, no write amplification
  from updates.
- ✅ Simple mental model: "state = latest event; history = the table".
- ⚠️ The log groups revisions by note ID, not by workspace. Browse still has to
  resolve the latest revision per note, and reading the next revision number
  before inserting doesn't serialize concurrent saves. See the
  [scalability notes](./06-clickhouse-scalability.md) for measured behavior and
  proposed read layouts.
- ⚠️ **Tests now need a real ClickHouse** (there's no in-memory column store):
  `docker compose up -d clickhouse`, then `pytest` from `api/`, against an
   isolated `notes_test` database. See the [test setup](./09-backend-testing.md).
- ⚠️ Schema evolution isn't managed by a tool — `api/db/schema.sql` is applied
  idempotently at startup; a versioned DDL strategy is the next step.

---

## ADR-3 — App layering: routes → services → models

**Status:** Accepted (revised)

### Context
How do we separate the HTTP layer from business logic and storage? The project
is expected to grow (more entities, more rules), so the structure should scale
and stay easy to navigate.

### Options considered
- **A. Routes call the ORM directly** — handlers contain queries and permission
  checks inline (fewer files, logic close to the endpoint).
- **B. routes/ → services/ → models/** — a dedicated business-logic layer, with
  folders per concern and `main.py` at the top level of the app package.

### Decision
**B.** (Everything below sits in the `api/` subfolder, symmetric with `ui/`.)
- `routes/` — thin HTTP handlers: parse input, call a service, serialize out.
- `services/` — all business logic (queries, the sharing rule, ownership
  checks). Services are **HTTP-free**: they raise domain errors
  (`errors.py`), which `main.py` maps to status codes.
- `models/` — one file per table. `schemas/` — one file per resource (the API
  contract). `main.py`, `config.py`, `database.py`, `errors.py` sit at the top
  of `api/`.

### Rationale
- Business rules (especially the sharing/permission model from ADR-1) are
  defined **once**, in `services/`, and are testable without any HTTP.
- Routes stay trivially readable: each handler is "parse → call → return".
- Folders-per-domain scale cleanly: adding a new entity means a new file in each
  of `models/`, `schemas/`, `services/`, `routes/` — no giant files to grow.
- Keeping `main.py` at the top of `api/` makes the entry point obvious.

### Consequences
- ✅ Clear ownership per layer; services unit-testable; fast to navigate.
- ⚠️ Slightly more indirection for very small endpoints — an acceptable price
  for a codebase that is meant to grow.
- ⚠️ More files; the folder structure is a convention the team should keep.

---

## ADR-4 — Stateless JWT authentication

**Status:** Accepted

### Context
How do we authenticate requests?

### Options considered
- **A. Server-side sessions** (cookie + server session store / Redis).
- **B. Stateless JWT bearer tokens** (chosen).

### Decision
**B.** Issue a signed JWT at register/login; verify it on each request. No
server-side session store.

### Rationale
- **Scales trivially:** no shared session store to run or scale; any app
  replica can verify a token with just the secret.
- **API-friendly:** works cleanly across clients/devices without cookie
  plumbing.
- **Simplicity for the assessment:** one dependency (JWT) and no extra infra.

### Consequences
- ✅ Stateless, easy to scale, simple to implement.
- ⚠️ **Token revocation is hard** with pure JWTs — once issued, a token is valid
  until it expires (24h default). If revocation/logout becomes a requirement,
  we'd add a short-lived access token + refresh token pair and/or a denylist.

---

## ADR-5 — No ORM: official clickhouse-connect client + domain dataclasses

**Status:** Accepted

### Context
The app is organized with a `models/` folder, which conventionally implies an ORM.
Does an ORM fit ClickHouse?

### Options considered
- **A. SQLAlchemy + the ClickHouse dialect** — familiar `models/` as ORM models,
  `session.add()` etc.
- **B. Official `clickhouse-connect` client** (pure-Python, HTTP) issuing
  explicit SQL; `models/` holds **domain dataclasses** the services shape rows
  into.

### Decision
**B.** `database.py` wraps `clickhouse-connect` (`query_rows` /
`query_one` / `insert_row` helpers, schema bootstrap); services write explicit
SQL (the `FINAL`/`ReplacingMergeTree` queries don't map cleanly onto ORM
expressions) and construct `models/` dataclasses.

### Rationale
- **The workload is INSERT + custom SELECT.** There are zero UPDATE/DELETE
  statements — the core of what an ORM helps with — so the ORM would be mostly
  friction.
- **`FINAL`, `argMax`, correlated joins** are ClickHouse-specific SQL features
  that read better as literal SQL than as dialect ORM gymnastics.
- **The official client** is pure Python (no native build step in the image),
  HTTP-based, and the ClickHouse-team-recommended Python interface.
- `models/` still earns its keep: it holds the domain types (including
  `NoteRevision`, which *is* the domain concept) and `new_id()`/`utcnow()`
  helpers, so the routes → services → models structure the team wants is
  preserved.

### Consequences
- ✅ Simple, reliable client; no dialect/version lock between SQLAlchemy and the
  ClickHouse server.
- ✅ Explicit SQL — the append-only pattern is visible at a glance.
- ⚠️ Less "magic" (no lazy relationships, no unit-of-work) — an honest trade for
  a columnar store.
