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
- **B. Team-level sharing via a nullable `team_id` on the note** (what we
  built). A note is either personal or belongs to a team; sharing is
  all-or-nothing at the team boundary.
- **C. Full RBAC** (roles, granular capabilities per note/team). Most powerful,
  most complex.

### Decision
**B.** A note has a nullable `team_id`. `NULL` ⇒ personal (creator only).
Set ⇒ visible/editable by the creator + all members of that team.

### Rationale
- Matches the stated scope: *"small teams to share notes."* Teams are the unit
  of sharing, not individual people.
- **One nullable foreign key** replaces a whole joins-table for permissions —
  dramatically simpler to query and to keep consistent.
- Safe by default: creating a note with no `team_id` is private, so there is no
  accidental data leak.
- Option A would be the "right" model if a user needed to share *a single note*
  with a subset of a team; that wasn't a requirement, so we didn't pay for it.
- Option C is over-engineered for 2–10 person teams.

### Consequences
- ✅ Very simple access check: `note.created_by == me OR (note.team_id AND I'm a member)`.
- ✅ Fast list queries — no permission-table joins for the common case.
- ⚠️ You **cannot** share a note with a single teammate without creating a team.
- ⚠️ You cannot make a team note read-only for some members. (Both are documented
  as non-goals; if they become requirements, we'd add a `note_shares` table on
  top — B is a good foundation for that.)

---

## ADR-2 — Database & migration strategy

**Status:** Accepted

### Context
We had to pick a database to run under Docker, and a way to evolve the schema.

### Options considered
- **PostgreSQL** (chosen) vs **SQLite** vs **MySQL**.
- **`Base.metadata.create_all()` at startup** (chosen for now) vs **Alembic**
  (full migration tooling).

### Decision
- **PostgreSQL** as the primary database (via Docker Compose).
- **SQLite in-memory** for the test suite.
- **`create_all` at startup** for schema creation, with Alembic as the explicit
  next step.

### Rationale
- **Postgres** is the realistic target for a shared, multi-user service
  (concurrency, transactions, robust types). SQLite is a single-file,
  limited-concurrency store — fine for tests, wrong for a shared team API.
- **SQLite for tests** keeps the test suite **fast and dependency-free** (no
  Docker needed in CI) while exercising the same ORM/SQL against a real engine.
  Because the app talks to the DB purely through the SQLAlchemy engine, the
  dialect swap is nearly free.
- **`create_all`** is zero-config and perfect for a greenfield assessment. It
  does **not** manage schema *changes* — that's exactly what Alembic is for.

### Consequences
- ✅ `docker compose up` gives a realistic, durable database.
- ✅ `pytest` runs anywhere with no external services.
- ⚠️ `create_all` can't migrate an existing DB. **Next step: adopt Alembic**
  (see README → What we'd change).
- ⚠️ Some Postgres-specific features (e.g., array types, JSONB, `ILIKE`) are not
  used so the model stays portable to SQLite for tests.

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
  folders per concern and `main.py` at the top level.

### Decision
**B.**
- `routes/` — thin HTTP handlers: parse input, call a service, serialize out.
- `services/` — all business logic (queries, the sharing rule, ownership
  checks). Services are **HTTP-free**: they raise domain errors
  (`errors.py`), which `main.py` maps to status codes.
- `models/` — one file per table. `schemas/` — one file per resource (the API
  contract). `main.py`, `config.py`, `database.py`, `errors.py` sit at the top
  level.

### Rationale
- Business rules (especially the sharing/permission model from ADR-1) are
  defined **once**, in `services/`, and are testable without any HTTP.
- Routes stay trivially readable: each handler is "parse → call → return".
- Folders-per-domain scale cleanly: adding a new entity means a new file in each
  of `models/`, `schemas/`, `services/`, `routes/` — no giant files to grow.
- Keeping `main.py` at the top level makes the entry point obvious.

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
  we'd add a short-lived access token + refresh token pair and/or a denylist
  (see README → What we'd change).
