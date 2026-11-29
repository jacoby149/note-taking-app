# Nothing Notes

<img src="./knowledge-base/business-case/nothing-notes-logo.png" alt="Nothing Notes logo: two editing paths merge into one note" width="420">

**Team notes with a history you can use.**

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

That's where history earns its keep. Compare two saved drafts and choose which
passages to keep. Saving adds a new revision and records both sources without
overwriting either one.

**History isn't the pitch. Getting your work back is.** You shouldn't have to
dig through chat to reconstruct a decision or keep a second copy before editing
a shared note.

**Available today:** A web workspace and REST API for private and team notes,
search, attributed revision history, and guided merges between saved revisions.
You can also look up a deleted note's history by ID. Run it locally with
[Docker Compose](#quick-start-docker).

**Not implemented yet:** Safe concurrent saves and restoring deleted notes
to the Library.

[Read the business case and design rationale](./knowledge-base/business-case/README.md) ·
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
lets ClickHouse skip unrelated groups of rows. A single-team browse can use a
team-first projection to find the latest revision for each note. Other lists
derive the latest row from the log. Both paths remove deletion rows **after**
choosing the latest revision so an older version cannot reappear. History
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
- **Single-team browsing can skip unrelated teams.** ClickHouse uses a
  projection grouped by team and note to avoid revisiting old revisions in the
  same data part. On a 500,000-revision fixture, the same team query went from
  **62 of 62 granules to 1 of 62**. A granule is a group of rows ClickHouse
  reads together. The team-first index let it skip **61 groups** that couldn't
  contain the requested team. The query returned the same 500 notes while
  reading **8,192 rows instead of 500,000**—about **98% fewer rows**. That's
  less data to process, not a claim about response time. Existing data stays
  readable before the optional backfill. Combined browsing and text search
  still use the log, and lists are not paged.
- **API replicas don't solve database work or write races.** Stateless requests
  can go to any replica. The current `max(revision) + 1` read and subsequent
  insert do not serialize concurrent saves. Before claiming higher capacity,
  we'd validate a current-state read model and measure rows read, p95 latency,
  and correctness under concurrent saves.

[Measurements and follow-up experiments](./knowledge-base/06-clickhouse-scalability.md).

---

For details that aren't needed to start the app, see the [local stack](./knowledge-base/08-local-stack.md) and [backend test guide](./knowledge-base/09-backend-testing.md).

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
We chose team sharing instead of setting access person by person. A note is
private to its creator unless they save it to a team. Current team members can
read and edit it. Keeping the same team on every revision means older versions
follow the same access rule.

### 3. Stateless JWT authentication (ADR-4)
Signed tokens let API replicas authenticate requests without sharing session
state. We accepted that simpler infrastructure in exchange for not being able
to revoke individual tokens early. See the
[authentication flow above](#authentication-hashed-passwords-and-signed-tokens).

### 4. Keep business rules in services and queries explicit (ADR-3, ADR-5)
Routes translate HTTP requests and responses; services own rules such as note
visibility so endpoints don't implement them independently. We use the official
ClickHouse client and explicit SQL instead of an ORM so readers can see how each
query selects current state and preserves history.

### 5. Keep the editor, history, and merge in the same workspace
Reading an older revision doesn't change the current note. Comparing two saved
drafts opens a draft in the document editor, and saving records both sources.
The editor shows formatting as you type, but stores Markdown and saves private
image references and captions in the revision. See the
[workspace guide](./knowledge-base/05-workspace-ui.md).

---

## What I would do with more time

I’d focus on making Nothing Notes easy to run securely inside a company:

- **Add employee single sign-on** through AWS IAM Identity Center (AWS SSO).
  The app’s existing team memberships would still control who can open a note.
- **Run the containers on Amazon ECS.** I’d serve the web app over HTTPS, keep
  the database and image storage private, and put ordinary settings such as
  service addresses in the ECS task definition.
- **Keep secrets out of the task definition.** I’d store database credentials
  and signing keys as encrypted values in AWS Systems Manager Parameter Store
  and reference them from the task definition.

The [deployment notes](./knowledge-base/10-deployment-next-steps.md) go into
more detail. None of this is needed to run the app locally with Docker Compose.

---

## License

MIT — use it, learn from it, improve it.
