# Nothing Notes

<img src="./knowledge-base/business-case/nothing-notes-logo.png" alt="Nothing Notes logo: two editing paths merge into one note" width="420">

**Git for notes. When edits collide, bring them together.**

Nothing Notes is built for small teams whose decisions get scattered across
chat threads, shared docs, and personal scratchpads. Give the team one place
for the notes that matter, and keep private thoughts private.

## Why Nothing Notes?

Say Ada and Grace open the same launch plan. Ada adds a staging check while
Grace changes the launch date. Both changes belong in the plan. But if they
both rewrite the launch date, the app shouldn't quietly decide which one wins.

That's where history earns its keep. The original note gives the team a common
starting point. Compare each person's changes against it, combine the edits
that don't overlap, and ask the team to decide only where they disagree. Save
the result as a new version so the team can see how it got there.

**History isn't the pitch. Getting your work back is.** You shouldn't have to
dig through chat to reconstruct a decision or keep a second copy before editing
a shared note.

**Available today:** A web workspace and REST API for private and team notes,
search, attributed revision history, and guided merges between saved revisions.
You can also look up a deleted note's history by ID. Run it locally with
[Docker Compose](#quick-start-docker).

**Planned:** Harden concurrent saves and add a way to restore deleted notes.

[Read the business case](./knowledge-base/business-case/README.md) ·
[View the deck (PDF)](./knowledge-base/business-case/deck/ui-plan.pdf) ·
[Explore the knowledge base](./knowledge-base/README.md)

---

## A look inside Nothing Notes

### Sign in or create an account

Open [localhost:3000](http://localhost:3000) after starting the app. Use your
email and password to sign in, or select **Create account** and enter your
name, email, and a password of at least eight characters. Both take you to
your Notes Library.

| Sign in | Create an account |
| --- | --- |
| <img src="./docs/screenshots/sign-in.png" alt="Sign-in form with email and password fields" width="300"> | <img src="./docs/screenshots/create-account.png" alt="Create account form with email, full name, and password fields" width="300"> |

### Find notes in the Library

Switch between tiles and a list, search across your notes, or filter by team.

![Nothing Notes Library in Tiles view, showing personal and team notes](./docs/screenshots/library.png)

### Edit in place

Format the note as you write. Paste an image, drop it into the note, or use the
picture icon. Add a caption below the image and save it with the revision.

![Launch plan open in the rich editor with an attached staging graphic and a centered caption](./docs/screenshots/editor.png)

### See what changed and who changed it

Open History and select an older revision to read it without changing the latest
note. Here, a screenshot and caption are saved in a new revision. The previous
revision still shows the note as it was before the image was added.

![An image is pasted and captioned, then History shows the version before the image was added](./docs/screenshots/versioned-image.gif)

[View the revision history screenshot](./docs/screenshots/history.png)

### Bring edits together

Pick two saved revisions, review the passages that differ, and keep what belongs
in the new draft. Saving the merge adds a revision without replacing either source.

![Two saved revisions are compared, a passage is chosen, and the merge is saved as a new revision](./docs/screenshots/merge-revisions.gif)

[View the merge review screenshot](./docs/screenshots/merge.png)

## Features

- **Auth** — register & log in; stateless **JWT** bearer tokens; bcrypt password
  hashing.
- **Teams** — owners can delete the team and appoint admins. Owners and admins
  can add members by email and remove anyone except the owner.
- **Notes** — create, list, read, update, delete. Each note is either:
  - **Personal** (`team_id` omitted) → visible to the creator only, or
  - **Team-shared** (`team_id` set) → visible & editable by every member of that
    team.
- **Full history / audit trail** — every update appends a new revision
  (`GET /notes/{id}/history`); deleting a note appends a `deleted` tombstone, so
  the note vanishes from live views but you can still **back-pedal through its
  entire history**.
- **List & search** — "my notes" returns your personal notes plus notes from every
  team you belong to; filter by team or full-text query.
- **Web UI** — a TypeScript demo app (Vite + Bun) that exercises the whole API,
  including a one-click **"Run the demo"** scenario that seeds two users, a team,
  shared notes, and a deleted note — then lands on the audit trail.
- **Operational** — `/healthz` liveness probe, clean JSON error handling, Docker
  images with healthchecks, and a test suite.

## Tech stack

| Layer | Choice |
| --- | --- |
| Framework | FastAPI + Uvicorn |
| Validation / contracts | Pydantic v2 (`pydantic-settings`, `email-validator`) |
| Database | ClickHouse 26.3 LTS (append-only revision log and inverted text index) via `clickhouse-connect` |
| Auth | JWT (`PyJWT`) + bcrypt (`passlib`) |
| Web UI | TypeScript + Vite (built with **Bun**), served by nginx which also proxies `/api` |
| Tooling | **uv** (Python installs) and **Bun** (UI installs/builds), all wired into the Docker builds |
| Packaging | Docker + Docker Compose |
| Tests | `pytest` + FastAPI `TestClient` (against a real ClickHouse) |

---

## Quick start (Docker)

Requires Docker with the Compose plugin.

```bash
cp api/.env.example api/.env   # optional — safe local defaults are built in
docker compose up --build
```

That starts **ClickHouse** (`clickhouse`), the **API** (`api`), the **Web UI**
(`ui`), and private **MinIO** object storage (`minio`). MinIO is only reachable
from the API's internal Docker network. Its `image_data` volume is separate
from ClickHouse and should be backed up alongside it. The API waits for
ClickHouse to be healthy, then creates its schema idempotently.

- **Web UI (the demo):** http://localhost:3000 — sign in (or create an account),
  then hit **▶ Run the demo**. nginx proxies `/api` to FastAPI, so the UI is
  same-origin (no CORS).
- **API:** http://localhost:8000
- **Swagger UI:** http://localhost:8000/docs
- **OpenAPI JSON:** http://localhost:8000/openapi.json
- **Health:** http://localhost:8000/healthz

**Private image uploads:** Edit a saved note to use the picture icon, paste an
image, or drop one onto the note body. Then save the revision. JPEG, PNG and
WebP are supported (up to 8 MiB and 16 megapixels). Do not publish the MinIO
port or make the bucket public. For a
non-local deployment, set strong `JWT_SECRET`, `MINIO_ACCESS_KEY`, and
`MINIO_SECRET_KEY` values. A separately managed S3-compatible store should use
a private bucket and an API-only service account scoped to that bucket; set
the connection variables from [`api/.env.example`](api/.env.example).

**Upgrading an existing database:** Back up the ClickHouse data and follow the
[ClickHouse upgrade guidance](https://clickhouse.com/docs/operations/update) for
your installed version before deploying the new API. The API adds `notes_text_idx`
on startup. Old notes are searchable immediately, but existing parts can fall
back to a scan until indexed. To backfill them on the Compose database, run:

```bash
docker compose exec clickhouse clickhouse-client --user notes --password notes \
  --database notes --query 'ALTER TABLE notes MATERIALIZE INDEX notes_text_idx'
```

Backfill runs in the background and can consume disk and CPU. It does not
change note history.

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

# 4) Ada creates a note shared with the team, then edits it
NID=$(curl -s -X POST $B/notes -H "Authorization: Bearer $TOK_A" \
  -H 'Content-Type: application/json' \
  -d "{\"title\":\"Launch plan\",\"content\":\"ship it\",\"team_id\":\"$TID\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
curl -s -X PUT $B/notes/$NID -H "Authorization: Bearer $TOK_A" \
  -H 'Content-Type: application/json' \
  -d '{"content":"ship it — and test it"}'

# 5) Grace logs in and reads Ada's note — she's a member, so she can
TOK_B=$(curl -s -X POST $B/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"grace@x.com","password":"password123"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s "$B/notes" -H "Authorization: Bearer $TOK_B"

# 6) Ada deletes the note, then retrieves its full audit trail
curl -s -X DELETE $B/notes/$NID -H "Authorization: Bearer $TOK_A" -o /dev/null
curl -s "$B/notes/$NID/history" -H "Authorization: Bearer $TOK_B"
```
</details>

## Quick start (no Docker)

You need a local ClickHouse server (any version ≥ 24) and [uv](https://docs.astral.sh/uv/) + [Bun](https://bun.sh).

```bash
# API (in api/)
cd api
uv venv && source .venv/bin/activate
uv pip install -r requirements-dev.txt
# Defaults target http://localhost:8123 with user `notes`/`notes`;
# adjust the CLICKHOUSE_* vars in .env if yours differs.
uvicorn main:app --reload

# UI (in ui/)
cd ../ui && bun install && bun run dev   # http://localhost:3000, proxies /api → :8000
```

## Running the tests

The suite (in `api/tests/`) runs against a **real ClickHouse** using its own
`notes_test` database (a fresh schema is rebuilt before every test), so start
the database first:

```bash
docker compose up -d clickhouse
cd api && source .venv/bin/activate     # or: uv venv && uv pip install -r requirements-dev.txt
pytest
```

```
37 passed
```

---

## Project structure

The backend lives in `api/` (organized **routes → services → models**, with
`main.py` at its top level) and the demo frontend in `ui/`:

```
├── api/                   # the FastAPI backend
│   ├── main.py            #   app entry point: lifespan, /healthz, error mapping
│   ├── config.py          #   environment-driven settings
│   ├── database.py        #   ClickHouse client + query/insert helpers + init_db
│   ├── errors.py          #   domain errors (raised by services, mapped to HTTP)
│   ├── db/
│   │   └── schema.sql     #   the append-only schema (executed idempotently)
│   ├── models/            #   domain models (dataclasses) — one file per entity
│   │   ├── user.py
│   │   ├── team.py
│   │   ├── team_member.py
│   │   └── note.py        #   NoteRevision — one row of the note revision log
│   ├── schemas/           #   Pydantic request/response schemas — per domain
│   │   ├── auth.py
│   │   ├── teams.py
│   │   └── notes.py
│   ├── services/          #   business logic (HTTP-free)
│   │   ├── auth.py        #   JWT + bcrypt, register/login, current-user dep
│   │   ├── teams.py       #   teams + membership/ownership rules (event log)
│   │   └── notes.py       #   the revision log + the sharing/access rule
│   ├── routes/            #   thin API routers (parse → call service → return)
│   │   ├── auth.py        #   /auth/register, /auth/login, /auth/me
│   │   ├── teams.py       #   /teams ...
│   │   └── notes.py       #   /notes ... incl. /notes/{id}/history
│   ├── tests/             #   pytest suite (real ClickHouse, notes_test db)
│   ├── Dockerfile         #   API image (uv-managed virtualenv)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── .env.example
├── ui/                    # TypeScript demo UI (Vite + Bun, nginx in Docker)
│   ├── src/               #   main.ts (views), api.ts (typed client), demo.ts, styles.css
│   ├── Dockerfile         #   bun build → nginx serve + /api proxy
│   └── nginx.conf
├── knowledge-base/        # the "what we're building" docs (start here)
├── CHANGELOG.md           # what changed, and when (orientation signal)
└── docker-compose.yml     # clickhouse + api + ui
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
| `DELETE` | `/api/v1/teams/{id}` | ✅ | Hide team and close access to its notes (owner only) |
| `POST` | `/api/v1/teams/{id}/members` | ✅ | Add member by email (owner or admin) |
| `PATCH` | `/api/v1/teams/{id}/members/{uid}` | ✅ | Promote or demote a member (owner only) |
| `DELETE` | `/api/v1/teams/{id}/members/{uid}` | ✅ | Remove a non-owner member (owner or admin) |
| `POST` | `/api/v1/notes` | ✅ | Create a note (personal or team) |
| `GET` | `/api/v1/notes` | ✅ | List your notes (`?team_id=`, `?q=`) |
| `GET` | `/api/v1/notes/{id}` | ✅ | Read a note's current state (404 if deleted) |
| `GET` | `/api/v1/notes/{id}/history` | ✅ | **Full revision history** (incl. after deletion) |
| `PUT` | `/api/v1/notes/{id}` | ✅ | Update title/content (appends a revision) |
| `DELETE` | `/api/v1/notes/{id}` | ✅ | Delete (appends a `deleted` tombstone) |
| `GET` | `/healthz` | — | Liveness probe |

Full request/response shapes: [knowledge-base/03-api-spec.md](./knowledge-base/03-api-spec.md).

---

## Design decisions we spent the most time on

These are the choices that were genuinely debatable. Full reasoning lives in the
[ADR](./knowledge-base/04-decisions.md).

### 1. Append-only, event-sourced data model on ClickHouse (ADR-2)
*The biggest decision.* A normal note app UPDATEs and DELETEs rows. We went the
other way: the database is **ClickHouse** (a columnar, append-only store) and
**every change is a new row**.

- **Notes are a durable revision log.** `create` / each `update` / `delete`
  appends one row to a `MergeTree`, so the *latest revision per note* is the
  current state (queried with `LIMIT 1 BY`) while **every historical revision
  stays on disk, forever**. (We deliberately avoided `ReplacingMergeTree` here:
  its background merges physically drop superseded revisions, which would eat
  the audit trail.) That's the audit trail for free:
  `GET /notes/{id}/history` shows every version — and even after a note is
  "deleted" (a `deleted` tombstone row), its entire history is still
  retrievable. People can back-pedal through what their notes used to say.
- **Membership is an event log too** (`joined` / `left` rows on a
  `ReplacingMergeTree`; latest event wins), and users/teams are immutable.
  There is no UPDATE or DELETE anywhere in the app.
- The trade-off we accepted: no transactional row-updates and a heavier data path
  for a classic OLTP workload — fine for small-team note volume, and it buys the
  full-history feature a row-store would require custom tables to fake.

### 2. The sharing & permissions model (ADR-1)
How do small teams share notes without building a full permissions system? We
compared:

- **A.** Per-note sharing with individual users (a `note_shares` table) — most
  flexible.
- **B.** Team-level sharing via a **`team_id` on the note** (empty = personal) —
  ✅ chosen.
- **C.** Full RBAC with granular capabilities — most powerful.

We went with **B**: a note is either *personal* (`team_id` empty, creator only)
or *team-shared* (visible only to current members of that active team). It matches
the scope ("small teams"), is **safe by default** (a note is private until
explicitly shared), and replaces an entire permissions table with **one column**
— which works even in an append-only world, because `team_id` is immutable for
the life of a note (it's copied into every revision). The cost: you can't share a
single note with just one teammate, or make a team note read-only for some
members — both documented as non-goals.

### 3. Stateless JWT authentication (ADR-4)
We chose **stateless JWT bearer tokens** over server-side sessions. It scales
trivially (no shared session store), is API-friendly across clients, and keeps the
infrastructure minimal. The trade-off we accepted: **pure JWTs can't be revoked**
until they expire (24h default) — there's no true "logout". See below for how we'd
address that.

---

## What we'd change / next steps

Honest reflection — what we'd do differently or add given more time:

- **Schema versioning for ClickHouse.** The app executes `api/db/schema.sql`
  idempotently at startup, which is fine for greenfield but doesn't manage schema
  *evolution*. A real project needs a versioned DDL strategy (numbered migration
  files + a schema_version tracker table), since `ALTER` on `ReplacingMergeTree`
  has real rules.
- **Current-state materialized view.** `SELECT ... FINAL` re-deduplicates at
  query time, which costs as history grows. We'd add a **materialized view** that
  maintains a hot "latest revision per note" table, so live views never touch
  `FINAL` and history queries stay the only deep scans.
- **Retention (TTL).** An endless revision log grows forever. We'd add
  `TTL`-style retention policy — e.g. keep every revision for 90 days, then the
  latest N revisions — while the audit endpoint keeps working for the retained
  window.
- **Real token revocation / logout.** Stateless JWTs can't be revoked. We'd add a
  **short-lived access token + refresh token** pair, and/or a **denylist** (e.g. in
  Redis) checked at verification, so users can actually log out.
- **Pagination on list endpoints.** `/notes` and `/teams` currently return
  everything a user can see. We'd add `?limit=`/`?offset=` (ClickHouse handles
  `LIMIT`/`OFFSET` natively) before data grows large.
- **Hardening & security.** Add **rate limiting** (especially on register/login),
  enforce **HTTPS**, and consider stricter password policy than `min_length=8`.
- **Search ranking.** The ClickHouse text index matches whole words with `?q=`;
  results are still ordered by last edit rather than relevance.
- **Per-note granularity (if required).** If the product needs read-only team
  members or sharing a note with a single person, we'd extend the model with a
  `note_shares` event table *on top of* the current team model — B is a good
  foundation for that.
- **CI & observability.** A **GitHub Actions** workflow running `pytest` (with a
  ClickHouse service) + a lint pass, plus **structured logging** and
  **Prometheus metrics** for real observability.

---

## License

MIT — use it, learn from it, improve it.
