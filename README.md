# Port of Spain Notes

A **REST API** for a note-taking service built for **small teams who need a place
to capture, organize, and share notes**. Built with **FastAPI** and **PostgreSQL**,
runs anywhere with **Docker Compose**.

> 📚 **New here?** Read the
> [knowledge base](./knowledge-base/README.md) first — it has the requirements,
> architecture, full API spec, and our decision records (ADRs).

---

## Features

- **Auth** — register & log in; stateless **JWT** bearer tokens; bcrypt password
  hashing.
- **Teams** — create teams, add/remove members by email. The creator is the
  **owner**; member management is owner-only.
- **Notes** — create, list, read, update, delete. Each note is either:
  - **Personal** (`team_id` omitted) → visible to the creator only, or
  - **Team-shared** (`team_id` set) → visible & editable by every member of that
    team.
- **List & search** — "my notes" returns your personal notes plus notes from every
  team you belong to; filter by team or full-text query.
- **Operational** — `/healthz` liveness probe, clean JSON error handling, a Docker
  image with a healthcheck, and a self-contained test suite.

## Tech stack

| Layer | Choice |
| --- | --- |
| Framework | FastAPI + Uvicorn |
| Validation / contracts | Pydantic v2 (`pydantic-settings`, `email-validator`) |
| ORM | SQLAlchemy 2.0 (typed) |
| Database | PostgreSQL 16 (via Docker); SQLite for the test suite |
| Auth | JWT (`PyJWT`) + bcrypt (`passlib`) |
| Packaging | Docker + Docker Compose |
| Tests | `pytest` + FastAPI `TestClient` |

---

## Quick start (Docker)

Requires Docker with the Compose plugin.

```bash
cp .env.example .env        # optional — safe local defaults are built in
docker compose up --build
```

That starts **Postgres** (`db`) and the **API** (`api`). The API waits for the
database to be healthy before booting.

- **API:** http://localhost:8000
- **Swagger UI:** http://localhost:8000/docs
- **OpenAPI JSON:** http://localhost:8000/openapi.json
- **Health:** http://localhost:8000/healthz

<details>
<summary><b>Try it with curl</b></summary>

```bash
B=http://localhost:8000/api/v1

# 1) Register Ada (returns a token)
TOK_A=$(curl -s -X POST $B/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"ada@x.com","password":"password123","full_name":"Ada"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

# 2) Create a team (Ada becomes owner)
TID=$(curl -s -X POST $B/teams -H "Authorization: Bearer $TOK_A" \
  -H 'Content-Type: application/json' -d '{"name":"PosCrew"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')

# 3) Register Grace, then add her to the team
curl -s -X POST $B/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"grace@x.com","password":"password123","full_name":"Grace"}' >/dev/null
curl -s -X POST $B/teams/$TID/members -H "Authorization: Bearer $TOK_A" \
  -H 'Content-Type: application/json' -d '{"email":"grace@x.com"}'

# 4) Ada creates a note shared with the team
curl -s -X POST $B/notes -H "Authorization: Bearer $TOK_A" \
  -H 'Content-Type: application/json' \
  -d "{\"title\":\"Launch plan\",\"content\":\"ship it\",\"team_id\":$TID}"

# 5) Grace logs in and reads Ada's note — she's a member, so she can
TOK_B=$(curl -s -X POST $B/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"grace@x.com","password":"password123"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s "$B/notes" -H "Authorization: Bearer $TOK_B"
```
</details>

## Quick start (no Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# Use a local SQLite database for a dependency-free run
export DATABASE_URL="sqlite:///./dev.db"
uvicorn main:app --reload
```

## Running the tests

The test suite is **self-contained** — it runs against an in-memory SQLite
database and needs **no Docker or external services**:

```bash
pip install -r requirements-dev.txt
pytest
```

```
37 passed
```

---

## Project structure

The app is organized **routes → services → models**, with `main.py` at the top
level:

```
├── main.py                # app entry point: lifespan, /healthz, error mapping
├── config.py              # environment-driven settings
├── database.py            # engine, session factory, declarative base
├── errors.py              # domain errors (raised by services, mapped to HTTP)
├── models/                # SQLAlchemy ORM models — one file per table
│   ├── user.py
│   ├── team.py
│   ├── team_member.py
│   └── note.py
├── schemas/               # Pydantic request/response schemas — per domain
│   ├── auth.py
│   ├── teams.py
│   └── notes.py
├── services/              # business logic (HTTP-free)
│   ├── auth.py            # JWT + bcrypt, register/login, current-user dep
│   ├── teams.py           # teams + membership/ownership rules
│   └── notes.py           # notes + the sharing/access rule
├── routes/                # thin API routers (parse → call service → return)
│   ├── auth.py            # /auth/register, /auth/login, /auth/me
│   ├── teams.py           # /teams ...
│   └── notes.py           # /notes ...
├── tests/                 # pytest suite (SQLite in-memory, no Docker)
├── knowledge-base/        # the "what we're building" docs (start here)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

## API at a glance

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/register` | — | Create account, get a JWT |
| `POST` | `/api/v1/auth/login` | — | Get a JWT |
| `GET` | `/api/v1/auth/me` | ✅ | Current user |
| `POST` | `/api/v1/teams` | ✅ | Create a team (creator = owner) |
| `GET` | `/api/v1/teams` | ✅ | List your teams |
| `GET` | `/api/v1/teams/{id}` | ✅ | Team detail + members (members only) |
| `POST` | `/api/v1/teams/{id}/members` | ✅ | Add member by email (owner only) |
| `DELETE` | `/api/v1/teams/{id}/members/{uid}` | ✅ | Remove member (owner only) |
| `POST` | `/api/v1/notes` | ✅ | Create a note (personal or team) |
| `GET` | `/api/v1/notes` | ✅ | List your notes (`?team_id=`, `?q=`) |
| `GET` | `/api/v1/notes/{id}` | ✅ | Read a note |
| `PUT` | `/api/v1/notes/{id}` | ✅ | Update title/content |
| `DELETE` | `/api/v1/notes/{id}` | ✅ | Delete a note |
| `GET` | `/healthz` | — | Liveness probe |

Full request/response shapes: [knowledge-base/03-api-spec.md](./knowledge-base/03-api-spec.md).

---

## Design decisions we spent the most time on

These are the choices that were genuinely debatable. Full reasoning lives in the
[ADR](./knowledge-base/04-decisions.md).

### 1. The sharing & permissions model (ADR-1)
*The biggest decision.* How do small teams share notes without building a full
permissions system? We compared:

- **A.** Per-note sharing with individual users (a `note_shares` table) — most
  flexible.
- **B.** Team-level sharing via a **nullable `team_id` on the note** — ✅ chosen.
- **C.** Full RBAC with granular capabilities — most powerful.

We went with **B**: a note is either *personal* (`team_id = NULL`, creator only)
or *team-shared* (visible to the creator + all members of that team). It matches
the scope ("small teams"), is **safe by default** (a note is private until
explicitly shared), and replaces an entire permissions table with **one nullable
foreign key**. The cost: you can't share a single note with just one teammate,
or make a team note read-only for some members — both documented as non-goals.

### 2. Database & migration strategy (ADR-2)
We run **PostgreSQL** under Docker as the real, durable, multi-user database, but
the test suite uses **SQLite in-memory**. Because the app talks to the database
purely through the SQLAlchemy engine, that dialect swap is nearly free — so tests
run anywhere (no Docker, fast CI) while production uses a realistic DB. For schema
management we used `Base.metadata.create_all()` at startup: zero-config for a
greenfield project, but it can't evolve an existing schema, so **Alembic is the
explicit next step**.

### 3. Stateless JWT authentication (ADR-4)
We chose **stateless JWT bearer tokens** over server-side sessions. It scales
trivially (no shared session store), is API-friendly across clients, and keeps the
infrastructure minimal. The trade-off we accepted: **pure JWTs can't be revoked**
until they expire (24h default) — there's no true "logout". See below for how we'd
address that.

---

## What we'd change / next steps

Honest reflection — what we'd do differently or add given more time:

- **Adopt Alembic for migrations.** `create_all` is fine for a first version but
  can't manage schema *changes* (adding a column, renaming a table). A real
  project needs versioned, reversible migrations from day one.
- **Real token revocation / logout.** Stateless JWTs can't be revoked. We'd add a
  **short-lived access token + refresh token** pair, and/or a **denylist** (e.g. in
  Redis) checked at verification, so users can actually log out.
- **Pagination on list endpoints.** `/notes` and `/teams` currently return
  everything a user can see. We'd add `?limit=`/`?cursor=` (keyset pagination)
  before data grows large.
- **Hardening & security.** Add **rate limiting** (especially on register/login),
  enforce **HTTPS**, set secure cookie/header policies, and consider a
  **CSP**. Password policy could be stricter than `min_length=8`.
- **Better search.** We use SQL `LIKE`/`ILIKE` for `?q=`. For real full-text
  search we'd use **Postgres FTS** (or an external search service) with
  ranking.
- **Per-note granularity (if required).** If the product needs read-only team
  members or sharing a note with a single person, we'd extend the model with a
  `note_shares` table *on top of* the current team model — B is a good foundation
  for that.
- **CI & observability.** A **GitHub Actions** workflow running `pytest` + a lint
  pass, plus **structured logging** and **Prometheus metrics** for real
  observability.

---

## License

MIT — use it, learn from it, improve it.
