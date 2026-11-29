# Nothing Notes

<img src="./knowledge-base/business-case/nothing-notes-logo.png" alt="Nothing Notes logo: two editing paths merge into one note" width="420">

**Git for notes. When edits collide, bring them together.**

Nothing Notes is built for small teams whose decisions get scattered across
chat threads, shared docs, and personal scratchpads. Give the team one place
for the notes that matter, and keep private thoughts private.

## Quick start (Docker)

1. With Docker running and the Compose plugin installed, run `docker compose up --build` from the repository root.
2. Open [localhost:3000](http://localhost:3000), create an account, and click **Run the demo**. For the API, open [Swagger UI](http://localhost:8000/docs).

No `.env` file, local Python or Node install, or separate database setup required.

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

**Still to do:** Safe concurrent saves, restoring deleted notes, and a
[company deployment profile](./knowledge-base/10-deployment-next-steps.md).

[Read the business case](./knowledge-base/business-case/README.md) ·
[View the deck (PDF)](./knowledge-base/business-case/deck/ui-plan.pdf) ·
[Backend architecture](#backend-architecture) ·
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
| Object storage | Private MinIO (S3-compatible) for note images |
| Auth | JWT (`PyJWT`) + bcrypt (`passlib`) |
| Web UI | TypeScript + Vite (built with **Bun**), served by nginx which also proxies `/api` |
| Tooling | **uv** (Python installs) and **Bun** (UI installs/builds), all wired into the Docker builds |
| Packaging | Docker + Docker Compose |
| Tests | `pytest` + FastAPI `TestClient` (against a real ClickHouse) |

## Backend architecture

FastAPI routes validate requests and call services. Services enforce note and
team permissions, then use `clickhouse-connect` for SQL or the MinIO client
for image bytes. There is no server-side login session. In Compose, nginx
keeps browser requests on one origin, and only the API joins the internal
network that reaches MinIO.

```mermaid
flowchart LR
    Browser["Browser"] --> UI["nginx · UI on :3000"]
    UI -->|"/api"| API["FastAPI · :8000"]
    API -->|"SQL"| DB[("ClickHouse · notes and permissions")]
    API -->|"Internal media network"| Media[("MinIO · private image bytes")]
```

### Authentication: hashed passwords and signed tokens

- **Register:** Pydantic validates the email format and required fields. The
  service checks for an existing account and stores a salted **bcrypt** hash,
  never the plaintext password. Neither the password nor its hash appears in
  the API response.
- **Log in:** The service verifies the submitted password against the stored
  hash. An unknown email and a wrong password both return the same `401`
  message. A successful login or registration returns a signed **HS256 JWT**
  with the user's ID (`sub`) and an expiration (`exp`, 24 hours by default).
- **Use the API:** Protected routes read `Authorization: Bearer <token>`,
  verify the signature and expiration, and load the user from ClickHouse.
  A valid token identifies the caller; note and team services still check
  ownership or current membership on each request.

There is no shared session store, but there is also no server-side token
revocation. Signing out of the demo clears its local token; a copy of that
token remains usable until expiry. Before an internet-facing deployment, we'd
enforce HTTPS, use a secret-managed signing key, and rate-limit login and
registration. See [authentication in the architecture notes](./knowledge-base/02-architecture.md#authentication).

### ClickHouse: keep history, derive current state

Every create, edit, merge, or delete adds a full snapshot to a plain
`MergeTree` table sorted by `(note_id, revision)`. Looking up one note by ID
lets ClickHouse skip unrelated groups of rows. Listing notes keeps the newest
row for each ID (`LIMIT 1 BY note_id`) and **then** removes deletion rows. That
order is what keeps an older version from reappearing after a delete. History
reads the same log without dropping old rows. Membership uses a different
engine, `ReplacingMergeTree`: it only needs the latest join or leave per
user and team, which `FINAL` resolves without waiting for background merges.

**Deletion is soft, not erasure.** A delete hides the note from live views and
search immediately, but authorized readers can still open its history. The
revision rows remain in ClickHouse, and image objects remain in MinIO. There
is no automatic cleanup today. Keeping that history makes past work auditable,
but storage grows over time, and **Delete** is not a privacy purge.

### Search: index the words, verify the latest revision

`GET /api/v1/notes?q=café+planning` matches both whole words across title and
body, ignoring case. The inverted text index (`notes_text_idx`) maps words to
revision rows. Search uses it to find candidate note IDs within the viewer's
personal and active-team scope (or within the requested team). It then picks
each candidate's newest revision and checks the words again. If `café planning`
appears only in an older version, that note stays out of the results. Results
are sorted by last activity, not relevance. Old parts can still be searched
before backfill, but may scan instead of using the index.
[Search flow and backfill](./knowledge-base/07-note-search.md).

### Images: store bytes separately, keep permissions in the API

The API validates and re-encodes supported uploads, writes the bytes to a
private MinIO bucket, and stores a note-scoped reference in ClickHouse. To read
an image, the browser gets a **60-second API URL** bound to the viewer, note,
and image. It still sends its Bearer token, and the API rechecks access before
fetching bytes. A teammate who loses access cannot reuse an unexpired link.
MinIO has no published port in Compose. ClickHouse and MinIO use separate
volumes; both are needed to restore notes with their images.
[Compose topology and image sequence](./knowledge-base/08-local-stack.md).

### What scales today, and what doesn't

- **Point reads fit the sort key.** In a synthetic test on ClickHouse 24.8
  before the text index, a single note lookup selected **1 of 123 granules**
  (groups of rows), while listing one team selected **123 of 123**. That's a
  pruning measurement, not a latency or throughput claim.
- **Browse and search still pay for history.** Team and owner aren't in the
  sort key. Search narrows the candidate set when terms are selective, but
  common terms or matches in old revisions can still mean a lot of work.
- **API replicas don't solve database work or write races.** Stateless requests
  can go to any replica. The current `max(revision) + 1` read and subsequent
  insert do not serialize concurrent saves. Before claiming higher capacity,
  we'd validate a current-state read model and measure rows read, p95 latency,
  and correctness under concurrent saves.

[Measurements and follow-up experiments](./knowledge-base/06-clickhouse-scalability.md).

---

## Local services

The [quick start](#quick-start-docker) starts **ClickHouse** (`clickhouse`), the **API** (`api`), the **Web UI**
(`ui`), and private **MinIO** object storage (`minio`). MinIO is only reachable
from the API's internal Docker network. Its `image_data` volume is separate
from ClickHouse and should be backed up alongside it. The API waits for
ClickHouse to be healthy, then creates its schema idempotently.
See [how the local stack is wired](./knowledge-base/08-local-stack.md) for the
network diagram, image request flow, and where settings are loaded from.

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
port or make the bucket public. To override Compose's development credentials,
set `JWT_SECRET`,
`MINIO_ACCESS_KEY`, and `MINIO_SECRET_KEY` in the shell or project-root env
file. See the [deployment plan](./knowledge-base/10-deployment-next-steps.md)
for how we'd configure a managed private bucket and workload credentials.

**Upgrading an existing database:** See the
[ClickHouse index backfill instructions](./knowledge-base/07-note-search.md#upgrading-and-checking-the-index).
Old notes remain searchable before backfill; unindexed parts may be scanned.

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

Use a local ClickHouse 26.3 LTS server, [uv](https://docs.astral.sh/uv/), and
[Bun](https://bun.sh). For API overrides, copy `api/.env.example` to `api/.env`.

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

The backend suite runs mainly HTTP integration tests against **real ClickHouse**
using a disposable `notes_test` database. Run from the repository root:

```bash
docker compose up -d --wait clickhouse
uv run --no-project --with-requirements api/requirements-dev.txt pytest api/tests
```

See [what the backend tests prove](./knowledge-base/09-backend-testing.md) for
regressions covered and how to run image tests against real MinIO.

**Verified:** 53 backend tests passed with real ClickHouse; the suite also
passed with real MinIO instead of the default in-memory storage substitute.
The tests pin down the parallel-request 500 caused by shared ClickHouse
sessions, check that search never returns a stale or deleted revision, and
confirm that a revoked teammate can't use a previously issued image link.
The search test also checks ClickHouse's query log for actual index use.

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
└── docker-compose.yml     # clickhouse + minio + api + ui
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
We chose one revision log over a mutable notes table plus a separate audit
table. Saving the new state and preserving history are the same write. In
return, browse queries do more work to derive current state, and ClickHouse
doesn't give us transactional saves across revisions. See the
[architecture above](#backend-architecture) for the read paths.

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
Signed tokens let API replicas authenticate requests without sharing session
state. We accepted that simpler infrastructure in exchange for not being able
to revoke individual tokens early. See the
[authentication flow above](#authentication-hashed-passwords-and-signed-tokens).

---

## What we'd change / next steps

Honest reflection — what we'd do differently or add given more time:

- **Company deployment with private S3.** Keep MinIO for local development and
  add explicit backend, bucket, and region settings for production. A checked-in
  env template would list deploy inputs; a secret manager would supply JWT and
  database secrets. An ECS task role or EKS pod identity would give the API
  temporary credentials scoped to its bucket and note prefix. Engineers would
  use AWS IAM Identity Center (AWS SSO) to deploy, not to pass their credentials
  to the container. [Read the deployment plan](./knowledge-base/10-deployment-next-steps.md).
- **Safe concurrent saves.** Enforce a unique, ordered revision per note and
  define what happens when an edit races with another edit or a delete. Test
  those cases separately from the parallel-read regressions already covered.
- **Schema versioning for ClickHouse.** The app executes `api/db/schema.sql`
  idempotently at startup, which is fine for greenfield but doesn't manage schema
  *evolution*. A real project needs a versioned DDL strategy (numbered migration
  files + a schema_version tracker table), since `ALTER` on `ReplacingMergeTree`
  has real rules.
- **Current-state read model.** Today, note listings select the latest
  revision per note from the log. We'd test a separate current-state table fed
  by a materialized view, so browsing needn't revisit every stored revision.
  [ClickHouse scalability](./knowledge-base/06-clickhouse-scalability.md) explains
  what to measure before switching reads.
- **Retention and permanent purge.** Define how long history should stay
  available, then implement cleanup for old ClickHouse revisions and MinIO
  objects no retained revision references. Preserve the latest state or
  deletion marker so cleanup can't resurrect a note, and document when
  purged data also ages out of backups.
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
