# 02 — Architecture

## High-level view

```
                 ┌─────────────────────────────────────────────┐
   client ─────▶ │  FastAPI app  (stateless, horizontally      │
   (curl, UI)    │   scalable)                                  │
                 │                                              │
                 │  routers ─▶ services/permissions ─▶ models   │
                 │        │                  │                  │
                 │      auth (JWT)      SQLAlchemy ORM          │
                 └────────┼──────────────────┼──────────────────┘
                          │                  │
                          ▼                  ▼
                    ┌──────────┐      ┌──────────────┐
                    │  JWT     │      │  PostgreSQL  │
                    │  verify  │      │  (source of  │
                    │  (state- │      │   truth)     │
                    │  less)   │      └──────────────┘
                    └──────────┘
```

- **Stateless API:** The only state lives in the database. Each request is
  authenticated independently via a JWT, so any number of app containers can sit
  behind a load balancer.
- **Postgres as source of truth:** All reads/writes go through SQLAlchemy ORM
  models.

## Layering

We keep a thin but meaningful separation so handlers stay readable:

1. **Routers** (`app/routers/`) — HTTP concerns: path/query/body params, status
   codes, calling into the logic. No business rules here.
2. **Domain logic** (`app/models.py` relationships, permission helpers in
   `app/auth.py` / routers) — ownership checks, query building.
3. **Schemas** (`app/schemas.py`) — Pydantic v2 models that define the public
   contract (validation + serialization). These are the API's *types*.
4. **Persistence** (`app/database.py` + `app/models.py`) — SQLAlchemy 2.0 typed
   models and the engine/session factory.

> For a service this size we deliberately did **not** introduce a separate
> "service layer" package. Handlers call the ORM directly and use small
> permission helpers. We document this trade-off in [04-decisions.md](./04-decisions.md) (ADR-3).

## Data model

```
┌────────────┐       ┌──────────────────────┐       ┌────────────┐
│    User    │ 1   * │      TeamMember      │ *   1 │    Team    │
│            │───────│  (join, has role)    │───────│            │
│  id (PK)   │       │  team_id  (FK)       │       │  id (PK)   │
│  email(UQ) │       │  user_id  (FK)       │       │  name      │
│  pw_hash   │       │  role (owner|member) │       │  owner_id  │
│  full_name │       └──────────────────────┘       │  (FK user) │
└─────┬──────┘                                       └─────┬──────┘
      │ 1                                                 1 │ *
      │ *                                                 │ │
┌─────┴──────┐                                         ┌───┴───────┐
│    Note    │ *                                       │  TeamNote │
│            │  (note.team_id ──FK──▶ Team)            │ (implicit │
│  id (PK)   │                                         │  via FK)  │
│  title     │                                         └───────────┘
│  content   │
│  created_by│──FK──▶ User
│  team_id   │──FK──▶ Team  (NULL = personal note)
│  created_at│
│  updated_at│
└────────────┘
```

### Tables

- **`users`** — `id`, `email` (unique, indexed), `password_hash`, `full_name`,
  `created_at`.
- **`teams`** — `id`, `name`, `description`, `owner_id` (FK→users), `created_at`.
- **`team_members`** — join table `team_id` + `user_id` + `role`
  (`owner` | `member`). The *creating* user is always added as `owner`.
- **`notes`** — `id`, `title`, `content`, `created_by` (FK→users),
  `team_id` (FK→teams, **nullable**), `created_at`, `updated_at`.

### The key idea: `notes.team_id` is nullable

- `team_id = NULL` → **personal note**. Only the creator can see it.
- `team_id = X`   → **team note**. Visible/editable to the creator *and* every
  member of team X.

This single nullable foreign key gives us the entire "private vs. shared" model
without a separate permissions table — ideal for the small-team scope. See
[ADR-1](./04-decisions.md).

## Request flow (example: create a team note)

1. Client sends `POST /api/v1/notes` with a `Bearer` token and a body
   `{ "title": ..., "content": ..., "team_id": 7 }`.
2. The `get_current_user` dependency verifies the JWT and loads the `User`.
3. The handler checks the user is a **member of team 7** (403 if not).
4. A `Note` row is created with `created_by = user.id`, `team_id = 7`.
5. The new note is serialized through `NoteOut` and returned as `201`.

## Authentication

- **Register** (`POST /api/v1/auth/register`) validates + hashes the password
  (bcrypt) and returns a JWT.
- **Login** (`POST /api/v1/auth/login`) verifies the password and returns a JWT.
- Every other endpoint depends on `get_current_user`, which:
  1. Reads the `Authorization: Bearer <token>` header (FastAPI's
     `HTTPBearer` security scheme).
  2. Decodes + verifies the JWT signature and expiry.
  3. Loads the referenced user. Returns `401` on any failure.

Tokens are short-lived by default (24h) and are **stateless** — nothing about a
login is stored server-side, so there is no session store to scale.

## Error handling

- FastAPI's built-in `HTTPException` is used for all expected failures
  (`400/401/403/404/409`).
- Pydantic validation failures automatically return `422` with details.
- A global exception handler formats unexpected errors as a clean `500` JSON
  body so clients never see raw stack traces.

## Scaling & operations

- **Horizontal scale:** stateless app + shared Postgres ⇒ add app replicas.
- **Migrations:** we use a startup `create_all` for simplicity (see ADR-2). For
  production you'd adopt **Alembic** (see [What we'd change](../README.md)).
- **Config:** all runtime knobs come from environment variables (12-factor).
- **Health:** `GET /healthz` returns `200` when the app is up.
