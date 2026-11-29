# Nothing Notes — Knowledge Base

Welcome! This folder is the **shared brain** for the project — what the
note-taking app is, how it works, and where it's going. Per the AI Use Theory,
this is the **root of trust**: everything else (logs, tests, changelog) checks
against it, so keep it aligned with the code before trusting any of it. If you
(or a teammate, or a future you) pick this up cold, read this file first, then
follow the numbered docs. One topic per doc, structured Why / How / What — see
[`ai-pack/knowledge-theories/`](../ai-pack/knowledge-theories/README.md) for how
docs are organized, and
[`ai-pack/ai-use-theory/`](../ai-pack/ai-use-theory/README.md) for the working
method (orient → generate → compare → repair).

**Nothing Notes** ("git for notes") is a backend for a note-taking service aimed
at **small teams who need a place to capture, organize, and share notes** —
with a durable, attributed revision log that makes every edit and deletion
recoverable. See the
[business case](./business-case/README.md) for the "why". This repo contains
the **REST API** (FastAPI), the **demo UI** (TypeScript), and the infrastructure
to run them (Docker Compose, ClickHouse, and MinIO).

The data layer is **append-only ClickHouse**: every edit and deletion is a new
row in the note's revision log, so the full history of every note — including
deleted ones — is always available (the audit trail).

## What this service does

- **Users** can sign up and sign in.
- Users can **create teams** and add other users by email.
- Users can create **notes** and save them either **personally** or **shared
  with a team**.
- Notes shared with a team are visible and editable by every member of that
  team.
- Users can **see the full history of any note** (every revision, including the
  deletion event) — `GET /notes/{id}/history`.

## Reading order

| Doc | What it answers |
| --- | --- |
| [01-requirements.md](./01-requirements.md) | *What* do we build and *why*? Scope, user stories, and non-goals. |
| [02-architecture.md](./02-architecture.md) | *How* is it built? System design, data model, and request flow. |
| [03-api-spec.md](./03-api-spec.md) | *What are the exact endpoints*? Paths, methods, auth, request/response shapes. |
| [04-decisions.md](./04-decisions.md) | *Why did we make the choices we made*? Our architecture decision records (ADRs). |
| [05-workspace-ui.md](./05-workspace-ui.md) | How the workspace and revision browser are organized. |
| [06-clickhouse-scalability.md](./06-clickhouse-scalability.md) | Which reads use the sort key, what grows with history, and how to verify improvements. |
| [07-note-search.md](./07-note-search.md) | How the inverted index finds candidates without returning old or deleted revisions. |
| [08-local-stack.md](./08-local-stack.md) | How Docker Compose wires nginx, FastAPI, ClickHouse, and private MinIO together. |
| [09-backend-testing.md](./09-backend-testing.md) | How to run the backend suite, what it verifies, and the regressions it protects. |
| [10-deployment-next-steps.md](./10-deployment-next-steps.md) | What we'd add for a company deployment: S3, deployment settings, and workload roles. |
| [business-case/README.md](./business-case/README.md) | *Who is this for, and why do they stay?* The business case and the "git for notes" positioning. |
| [../CHANGELOG.md](../CHANGELOG.md) | *What changed, and when?* The record of notable changes (orientation signal). |

## Quick pointers to the code

The app is organized as **routes → services → models**:

| Concern | Where it lives |
| --- | --- |
| App entry point | `api/main.py` |
| Configuration | `api/config.py` |
| ClickHouse client + query/insert helpers | `api/database.py` |
| Append-only schema (DDL) | `api/db/schema.sql` |
| Domain errors (mapped to HTTP in `api/main.py`) | `api/errors.py` |
| Domain models (dataclasses) — one file per entity | `api/models/` (`user`, `team`, `team_member`, `note`) |
| Pydantic request/response schemas | `api/schemas/` (`auth`, `teams`, `notes`) |
| Business logic (rules, queries, permission checks) | `api/services/` (`auth`, `teams`, `notes`) |
| API route handlers (thin) | `api/routes/` (`auth`, `teams`, `notes`) |
| Tests | `api/tests/` |
| Web UI (TypeScript demo, Vite + Bun, nginx in Docker) | `ui/` (`src/main.ts`, `src/api.ts`, `src/demo.ts`) |

## Running it locally

```bash
docker compose up --build     # starts ClickHouse, MinIO, the API, and the UI
# API is served at http://localhost:8000  (Swagger UI at /docs)
```

See the root [README.md](../README.md) for the full developer experience and a
curl-based API walkthrough.
