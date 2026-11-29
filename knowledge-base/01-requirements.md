# 01 — Requirements

## The problem

Small teams (2–10 people) keep notes scattered across chat threads, docs, and
personal scratchpads. They want **one shared home** to capture quick thoughts,
meeting notes, and team knowledge — with a simple model for *what's private vs.
what's shared*.

## Goals

- **Capture fast.** A user should be able to create a note in a single request.
- **Share intentionally.** Notes are shared *with a team*, not with individual
  people. This keeps the permission model simple for small teams.
- **Clear ownership.** Every note has a creator, and every team has an owner.
- **Stateless, scalable API.** The service is a stateless REST API in front of a
  relational database, so it can scale horizontally and be deployed anywhere
  containers run.

## User stories

- **As a user**, I can **register** with an email and password so that I can use
  the service.
- **As a user**, I can **log in** to get a token that proves who I am.
- **As a user**, I can **create a team** so that I can organize shared notes.
- **As a team owner**, I can **add members** by email so that teammates can
  collaborate.
- **As a user**, I can **create a personal note** that only I can see.
- **As a user**, I can **create a team note** so that every member of that team
  can see and edit it.
- **As a team member**, I can **list, read, and update** the team's notes.
- **As a user**, I can **list my notes** (my personal notes + notes from teams I
  belong to).

## Non-goals (deliberately out of scope)

To keep this assessment focused, we explicitly do **not** build:

- **Real-time collaboration / live editing** (CRDTs, websockets). Notes are
  read-modify-write, like a classic API.
- **Rich text / file attachments.** Notes are stored as plain text (title + body).
- **Fine-grained permissions per note** (e.g., per-note read-only). Sharing is
  all-or-nothing at the *team* level.
- **A frontend.** This is backend-only; the API is the deliverable.
- **Email verification, password reset, MFA.** Auth is JWT-based and minimal.

## Functional requirements

| # | Requirement |
| --- | --- |
| FR1 | Users can register (unique email) and log in, receiving a JWT. |
| FR2 | Authenticated users can create teams and become their owner. |
| FR3 | Team owners can add/remove members by email/user id. |
| FR4 | Authenticated users can create, list, read, update, and delete notes. |
| FR5 | A note can be **personal** (no team) or **team-shared** (linked to a team). |
| FR6 | Access to a note is granted to its creator and, if team-shared, to all members of that team. |
| FR7 | All mutating/read endpoints (except register/login) require a valid JWT. |

## Non-functional requirements

| # | Requirement | Target |
| --- | --- | --- |
| NFR1 | **Security.** Passwords stored only as bcrypt hashes; tokens signed with a secret. | No plaintext secrets. |
| NFR2 | **Portability.** Runs with `docker compose up`. | One command. |
| NFR3 | **Testability.** Core logic covered by automated tests that don't need Docker. | CI-friendly. |
| NFR4 | **Observability.** Standard structured logs + a health endpoint. | `/healthz` returns 200. |
| NFR5 | **Documentation.** A README and this knowledge base. | A new dev can run + extend it. |

## Acceptance (how "done" looks)

1. `docker compose up --build` brings up Postgres + the API on `:8000`.
2. Swagger UI at `/docs` lets you: register → create team → add member → create a
   team note → list it.
3. `pytest` passes locally without Docker (tests use SQLite in-memory).
4. The README explains setup, the API, and the design decisions.
