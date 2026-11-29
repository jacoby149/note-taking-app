# Changelog

All notable changes to Nothing Notes are recorded in this file.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). This file is one
of the repo's orientation signals (knowledge base ↔ code ↔ changelog, per the AI
Use Theory in [`ai-pack/`](ai-pack/README.md)) — keep it aligned with the code.

## [Unreleased] · Nothing Notes branding

### Added
- **Merge revisions** in a live note’s History: select two timeline cards,
  review their differences in the document, and save a new revision that
  records both sources without changing prior versions.
- The Library groups the team filter and sort controls under **Filter & sort**
  and shows the active team as a chip you can clear.
  **View team notes** on a team's page opens `/notes` with that team selected.
  The URL preserves the team, search, and sort when shared or refreshed.
- Note bodies and revision snapshots render Markdown, fenced Mermaid diagrams,
  and linked images. The editor shows formatting as you type and includes a
  formatting toolbar instead of a preview toggle; external images
  load on request.
- **Compare notes** — read two notes as one document, with source-labeled
  alternatives you can keep or remove inline. Edit the draft and save it as
  a new personal note without changing the originals.
- **Tiles view in Your notes** — switch from the list to a responsive grid of
  notebook-style previews. Search and team filters stay in place when switching,
  and the browser remembers the selected layout.
- Team owners can delete their team and promote or demote teammates. Admins
  can add regular members or remove anyone except the owner. Delete team
  hides the team and revokes note/history access without erasing revisions.
- A dark workspace with the merged Nothing Notes logo in the header, a
  navigation rail, and a revision inspector beside the note. Select a revision
  to read its snapshot without changing the note. The demo opens either the
  live or deleted note's history.

### Fixed
- Note edits no longer shift creation timestamps when the API host is outside
  UTC. The history view reads the original creation date from the first revision.
- The UI healthcheck now checks for a successful HTTP response instead of the
  retired product name.
- **Concurrent requests returning 500.** The app shared one
  `clickhouse-connect` client across all request threads, but that client is
  session-scoped and rejects concurrent queries ("Attempt to execute
  concurrent queries within the same session"). Any burst from the UI — e.g.
  the note detail view loading history + team list in one round — 500'd. The
  database layer now keeps a **thread-local client**; two regression tests pin
  the behavior (suite is now 39 tests).

### Changed
- Creating a note, editing its latest or older revision, and finishing a
  comparison draft now use the central document editor instead of a dialog.
- New notes put **Share with** below the body, beside the create action.
- Individual notes now show one title and the original author's byline, with
  quieter actions and on-demand history. New revisions credit the teammate
  who made them. Edits can start from any saved version of a live note, and
  history shows the starting revision without changing earlier snapshots.
- **Notes search** uses ClickHouse's inverted text index to match all query
  words across the current title and body, ignoring case. Results still respect
  team membership and exclude deleted notes. Compose now uses ClickHouse 26.3 LTS.
- Team notes now require current membership, including for the note author.
- **Rebranded to Nothing Notes** (the product name introduced in the merged
  business case): UI now uses the logo lockup (auth screen, boot screen,
  favicon), the brand palette (cream paper, charcoal ink, indigo merge path),
  and the tagline "Git for notes. When edits collide, bring them together."
- API `title`/`description` (Swagger) now read "Nothing Notes"; log and file
  headers updated. Docs (knowledge base, CHANGELOG, deck title) aligned.

## [Unreleased] · Web UI demo + toolchain

### Added
- **TypeScript demo UI** (`ui/`) — Vite + TypeScript (strict), no framework:
  auth (sign in / create account), notes list with search + team filter, note
  editor, note detail with the **full revision-history timeline**, teams with
  member management, toasts, and a modal for the demo scenario.
- **"▶ Run the demo" scenario** — one click signs two demo users in (Ada &
  Grace), creates the "Demo Crew" team, adds you + Grace to it, writes a shared
  note, edits it across both accounts, then writes and **deletes** a second
  note — and lands you on the audit trail.
- **Deleted-note view** — opening a deleted note shows a "nothing was lost"
  banner plus its entire history (the back-pedaling experience).
- **`ui` service in docker-compose** — nginx on **:3000** serving the built UI
  and proxying `/api/` to FastAPI (same-origin, no CORS).

### Changed
- **API moved into an `api/` subfolder**, symmetric with `ui/` (code, tests,
  `db/`, requirements, Dockerfile, `.env.example` all live under `api/` now).
  Compose build context updated; run commands are `cd api && uvicorn main:app`
  and `cd ui && bun run dev`.
- `notes` table is now a **plain `MergeTree` durable log** instead of
  `ReplacingMergeTree` (whose background merges physically drop superseded
  revisions — which would have eaten the audit trail; verified empirically).
  Current state is derived with `ORDER BY revision DESC LIMIT 1` /
  `LIMIT 1 BY note_id` instead of `FINAL`.
- Toolchain: **Bun** for the UI (`bun install` / `bun run build`, `oven/bun` in
  Docker) and **uv** for Python (`uv venv` / `uv pip install`, pinned
  `ghcr.io/astral-sh/uv` in the API image).
- README quick starts updated (uv + bun), docs updated for the UI and the
  notes-engine change (ADR-2 revised).

## [Unreleased] — PR #1 · backend for the team note-taking service

### Added
- **FastAPI REST API** (`/api/v1`) for a note-taking service for small teams:
  - **Auth** — register, login, `me`; stateless JWT bearer tokens, bcrypt
    password hashing.
  - **Teams** — create, list, detail (with members); owner-only add/remove
    member by email.
  - **Notes** — create, list (`?team_id=`, `?q=` search), read, update, delete.
- **Full note history / audit trail** — `GET /notes/{id}/history` returns every
  revision (`created`, each `updated`, and the `deleted` event), oldest first.
  Works for deleted notes: that's the "back-pedal through the history" feature.
- **Append-only ClickHouse data model** (ADR-2) — no UPDATE or DELETE anywhere:
  - `notes`: a revision log on `ReplacingMergeTree`; latest revision = current
    state (`FINAL`), the whole table = history; delete is a tombstone event.
  - `team_members`: a `joined`/`left` event log (latest event per pair wins).
  - `users`/`teams`: immutable rows.
- **routes → services → models layout** (ADR-3) with `main.py` at the top level:
  thin HTTP routes, HTTP-free business logic in `services/`, domain dataclasses
  in `models/`, Pydantic contract in `schemas/`, DDL in `db/schema.sql`.
- **Domain-error → HTTP mapping** — services raise `errors.py` domain errors
  (`400/401/403/404/409`); unexpected errors become clean JSON 500s.
- **Knowledge base** (`knowledge-base/`) — requirements, architecture, API spec,
  ADRs; the repo's root of trust.
- **Docker Compose** — ClickHouse 24.8 + API with healthchecks, non-root image,
  idempotent schema bootstrap at startup; plus `Dockerfile`, `.env.example`.
- **Test suite** — 37 tests covering auth, teams, notes, the sharing/access
  model, and the history endpoint; run against a real ClickHouse in an isolated
  `notes_test` database (fresh schema per test).
- **README** — quick starts, a curl walkthrough (including the delete → history
  flow), the design decisions we spent the most time on, and what we'd change.

### Changed
(Within this PR, for transparency with the review:)
- Data store moved from PostgreSQL to **append-only ClickHouse** to make the
  full note history a first-class feature.
- App restructured from single-file modules to the **routes / services / models /
  schemas** folder layout with `main.py` at the top level.
- ORM (SQLAlchemy) replaced with the official **clickhouse-connect** client plus
  domain dataclasses (ADR-5) — the workload is pure INSERT + `FINAL` queries,
  where an ORM is friction, not help.
- Entity ids are now **UUID strings** generated by the app (append-only stores
  don't hand out auto-increment keys the way row stores do).

### Notable omissions (deliberate — see `knowledge-base/01-requirements.md`)
- No real-time collab, rich text, attachments, email verification, or
  per-note read-only sharing. All documented non-goals.
