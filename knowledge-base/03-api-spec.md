# 03 — API Specification

Base URL: `/api/v1`  ·  Auth: `Authorization: Bearer <JWT>`  ·  Content type: `application/json`

> **Interactive:** when the API is running, the full OpenAPI docs are at
> `http://localhost:8000/docs`. This document mirrors them and adds intent.

## Conventions

| Aspect | Convention |
| --- | --- |
| Errors | JSON `{ "detail": "..." }` with an appropriate HTTP status. |
| Validation errors | `422` with FastAPI/Pydantic `detail` list. |
| Timestamps | ISO-8601 UTC (`...Z`). |
| IDs | Integer database primary keys. |
| Auth required | Every endpoint **except** `register` and `login`. |

---

## Auth

### `POST /api/v1/auth/register` — create an account

**Body**
```json
{ "email": "ada@example.com", "password": "s3cret!", "full_name": "Ada Lovelace" }
```
**Response `201`** — the created user + a token.
```json
{
  "id": 1,
  "email": "ada@example.com",
  "full_name": "Ada Lovelace",
  "created_at": "2026-11-29T00:00:00Z",
  "access_token": "eyJ...",
  "token_type": "bearer"
}
```
**Errors:** `409` email already registered · `422` weak/missing password.

### `POST /api/v1/auth/login` — get a token

**Body**
```json
{ "email": "ada@example.com", "password": "s3cret!" }
```
**Response `200`**
```json
{ "access_token": "eyJ...", "token_type": "bearer" }
```
**Errors:** `401` invalid credentials.

### `GET /api/v1/auth/me` — who am I? 🔒

**Response `200`** — the authenticated user (no token field).

---

## Teams

### `POST /api/v1/teams` 🔒 — create a team

**Body**
```json
{ "name": "Port of Spain Squad", "description": "We make things in the city." }
```
The creator is added as the team **owner**.
**Response `201`** — the created team (see `TeamOut` below).
**Errors:** `409` name already exists for you.

`TeamOut`
```json
{
  "id": 1,
  "name": "Port of Spain Squad",
  "description": "We make things in the city.",
  "owner_id": 1,
  "created_at": "2026-11-29T00:00:00Z",
  "member_count": 1
}
```

### `GET /api/v1/teams` 🔒 — list my teams

**Response `200`** — `TeamOut[]` for every team the user belongs to.

### `GET /api/v1/teams/{team_id}` 🔒 — team detail

**Response `200`** — `TeamOut` **plus** `members: MemberOut[]`.
**Errors:** `404` not found · `403` not a member.

`MemberOut`
```json
{ "id": 1, "email": "ada@example.com", "full_name": "Ada Lovelace", "role": "owner" }
```

### `POST /api/v1/teams/{team_id}/members` 🔒 — add a member (owner only)

**Body**
```json
{ "email": "grace@example.com" }
```
**Response `201`** — the added `MemberOut`.
**Errors:** `403` not the owner · `404` user with that email doesn't exist ·
`409` already a member.

### `DELETE /api/v1/teams/{team_id}/members/{user_id}` 🔒 — remove a member (owner only)

**Response `204`** — no content.
**Errors:** `403` not the owner · `404` user not a member · `400` cannot remove the owner.

---

## Notes

### `POST /api/v1/notes` 🔒 — create a note

**Body** — `team_id` is **optional**; omit it (or pass `null`) for a personal note.
```json
{ "title": "Sprint planning", "content": "…notes…", "team_id": 1 }
```
**Response `201`** — `NoteOut`.
**Errors:** `404` team not found · `403` not a member of that team.

`NoteOut`
```json
{
  "id": 10,
  "title": "Sprint planning",
  "content": "…notes…",
  "team_id": 1,
  "created_by": 1,
  "created_at": "2026-11-29T00:00:00Z",
  "updated_at": "2026-11-29T00:00:00Z"
}
```

### `GET /api/v1/notes` 🔒 — list my notes

Returns the user's **personal notes** plus notes from **every team they belong
to**. Supports optional filters:

| Query | Meaning |
| --- | --- |
| `?team_id=1` | Only notes of team 1 (you must be a member). |
| `?q=planning` | Case-insensitive search in title + content. |

**Response `200`** — `NoteOut[]`.

### `GET /api/v1/notes/{note_id}` 🔒 — read a note

**Response `200`** — `NoteOut`.
**Errors:** `404` not found · `403` no access (not creator and not on the team).

### `PUT /api/v1/notes/{note_id}` 🔒 — update a note

**Body** — any subset of `{ "title": ..., "content": ... }`. `team_id` cannot be
changed after creation (moving a note between contexts is a bigger decision).
**Response `200`** — the updated `NoteOut`.
**Errors:** `404` · `403`.

### `DELETE /api/v1/notes/{note_id}` 🔒 — delete a note

**Response `204`** — no content.
**Errors:** `404` · `403`.

---

## Operational

### `GET /healthz` — liveness probe (no auth)

**Response `200`** — `{ "status": "ok" }`.
