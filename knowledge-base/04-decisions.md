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

## ADR-3 — App layering (no separate service layer)

**Status:** Accepted

### Context
How much separation do we put between the HTTP layer and the data layer?

### Options considered
- **A. Router → Service → Repository** (three layers, full separation).
- **B. Router → ORM + small helper functions** (what we built).

### Decision
**B.** Routers validate input and call the ORM directly, using small,
single-responsibility helpers (e.g., permission checks, query builders).

### Rationale
- At this scale (4 entities, ~12 endpoints) a formal service/repository layer
  would add indirection without a real payoff — it would mostly *move* code,
  not *clarify* it.
- Keeping the logic close to the route makes each endpoint self-contained and
  easy to read top-to-bottom.
- We **did** centralize the non-trivial bit (access control) into one helper so
  it's defined once and tested in one place.

### Consequences
- ✅ Fewer files, faster to navigate, nothing hidden.
- ⚠️ If the domain grows (business rules reused across many endpoints), we'd
  introduce a service layer so that logic isn't duplicated across routers.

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
