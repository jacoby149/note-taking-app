"""Note business logic — the append-only revision log (ADR-2) plus the
sharing/access rule (ADR-1).

Every create/update/delete appends one row to the `notes` revision log; the
current state is the latest revision (ReplacingMergeTree + FINAL), and the full
history — including the 'deleted' tombstone — is always queryable.
"""

from database import DbClient, insert_row, query_one, query_rows
from errors import NotFoundError, PermissionDeniedError
from models import NoteRevision, new_id, utcnow
from models.note import NOTE_CREATED, NOTE_DELETED, NOTE_UPDATED
from models.team_member import MEMBER_JOINED
from models.user import User
from services.teams import is_team_member


def _team_exists(db: DbClient, team_id: str) -> bool:
    row = query_one(db, "SELECT count() AS c FROM teams WHERE id = %(id)s", {"id": team_id})
    return bool(row["c"])


def _to_revision(row: dict) -> NoteRevision:
    return NoteRevision(
        id=row["note_id"],
        revision=row["revision"],
        event=row["event"],
        title=row["title"],
        content=row["content"],
        team_id=row["team_id"] or None,
        created_by=row["created_by"],
        created_at=row["created_at"],
        occurred_at=row["occurred_at"],
    )


def _check_access(db: DbClient, user: User, note: NoteRevision) -> None:
    """Creator always; team notes also to every member of that team."""
    if note.created_by == user.id:
        return
    if note.team_id is None:
        raise PermissionDeniedError("You do not have access to this note")
    if not is_team_member(db, user_id=user.id, team_id=note.team_id):
        raise PermissionDeniedError("You do not have access to this note")


def _latest_note(db: DbClient, note_id: str) -> NoteRevision | None:
    """The highest-revision row for a note. (`notes` is a plain MergeTree —
    the durable log — so "latest" is a query, not a merge.)"""
    row = query_one(
        db,
        "SELECT * FROM notes WHERE note_id = %(id)s ORDER BY revision DESC LIMIT 1",
        {"id": note_id},
    )
    return _to_revision(row) if row else None


def _next_revision(db: DbClient, note_id: str) -> int:
    return query_one(
        db,
        "SELECT coalesce(max(revision), 0) + 1 AS next FROM notes WHERE note_id = %(id)s",
        {"id": note_id},
    )["next"]


def _insert_revision(
    db: DbClient,
    *,
    note_id: str,
    revision: int,
    event: str,
    title: str,
    content: str,
    team_id: str | None,
    created_by: str,
    created_at,
    occurred_at,
) -> NoteRevision:
    insert_row(db, "notes", {
        "note_id": note_id,
        "revision": revision,
        "event": event,
        "title": title,
        "content": content,
        "team_id": team_id or "",
        "created_by": created_by,
        "created_at": created_at,
        "occurred_at": occurred_at,
    })
    return NoteRevision(
        id=note_id, revision=revision, event=event, title=title, content=content,
        team_id=team_id, created_by=created_by, created_at=created_at, occurred_at=occurred_at,
    )


# --- Operations ------------------------------------------------------------- #
def create_note(
    db: DbClient,
    *,
    creator: User,
    title: str,
    content: str,
    team_id: str | None = None,
) -> NoteRevision:
    """Append a 'created' revision. Personal unless `team_id` is given
    (creator must be a member of that team)."""
    if team_id is not None:
        if not _team_exists(db, team_id):
            raise NotFoundError("Team not found")
        if not is_team_member(db, user_id=creator.id, team_id=team_id):
            raise PermissionDeniedError("You are not a member of that team")

    now = utcnow()
    return _insert_revision(
        db, note_id=new_id(), revision=1, event=NOTE_CREATED,
        title=title, content=content, team_id=team_id,
        created_by=creator.id, created_at=now, occurred_at=now,
    )


def list_notes(
    db: DbClient,
    *,
    user: User,
    team_id: str | None = None,
    q: str | None = None,
) -> list[NoteRevision]:
    """Current state of the user's personal notes plus notes from every team
    they belong to. Deleted (tombstoned) notes are excluded. Optional
    team filter and case-insensitive search over title + content."""
    # Step 1 (inner): the LATEST revision of every note the user can see.
    # `LIMIT 1 BY note_id` keeps one row per note — the current state.
    # Step 2 (outer): drop tombstoned notes and apply the search — to the
    # current state only, never to superseded revisions.
    if team_id is not None:
        if not is_team_member(db, user_id=user.id, team_id=team_id):
            raise PermissionDeniedError("You are not a member of that team")
        inner = "team_id = %(t)s"
        params: dict = {"t": team_id}
    else:
        inner = (
            "(created_by = %(u)s"
            " OR team_id IN ("
            "     SELECT team_id FROM team_members FINAL"
            "     WHERE user_id = %(u)s AND event = %(joined)s"
            " ))"
        )
        params = {"u": user.id, "joined": MEMBER_JOINED}

    sql = (
        "SELECT * FROM ("
        f"   SELECT * FROM notes WHERE {inner}"
        "   ORDER BY note_id, revision DESC LIMIT 1 BY note_id"
        ") WHERE event != %(deleted)s"
    )
    params["deleted"] = NOTE_DELETED

    if q:
        sql += " AND (title ILIKE %(like)s OR content ILIKE %(like)s)"
        params["like"] = f"%{q}%"

    sql += " ORDER BY occurred_at DESC, note_id"
    return [_to_revision(r) for r in query_rows(db, sql, params)]


def get_note(db: DbClient, *, user: User, note_id: str) -> NoteRevision:
    """The note's current state. Deleted notes are 404 (see the history
    endpoint for the audit trail)."""
    note = _latest_note(db, note_id)
    if note is None or note.is_deleted:
        raise NotFoundError("Note not found")
    _check_access(db, user, note)
    return note


def update_note(
    db: DbClient,
    *,
    user: User,
    note_id: str,
    title: str | None = None,
    content: str | None = None,
) -> NoteRevision:
    """Append an 'updated' revision. `team_id` is immutable by design."""
    note = get_note(db, user=user, note_id=note_id)
    new_title = title if title is not None else note.title
    new_content = content if content is not None else note.content
    return _insert_revision(
        db,
        note_id=note_id,
        revision=_next_revision(db, note_id),
        event=NOTE_UPDATED,
        title=new_title,
        content=new_content,
        team_id=note.team_id,
        created_by=note.created_by,
        created_at=note.created_at,
        occurred_at=utcnow(),
    )


def delete_note(db: DbClient, *, user: User, note_id: str) -> None:
    """Append a 'deleted' tombstone revision. The note disappears from live
    views, but its full history remains available (audit trail)."""
    note = get_note(db, user=user, note_id=note_id)
    _insert_revision(
        db,
        note_id=note_id,
        revision=_next_revision(db, note_id),
        event=NOTE_DELETED,
        title=note.title,
        content=note.content,
        team_id=note.team_id,
        created_by=note.created_by,
        created_at=note.created_at,
        occurred_at=utcnow(),
    )


def get_note_history(db: DbClient, *, user: User, note_id: str) -> list[NoteRevision]:
    """Every revision of a note, oldest first — created, each update, and the
    deletion event if it was deleted. Works for deleted notes: that's the point
    of the audit trail (you can 'back pedal' through what the note was)."""
    rows = query_rows(
        db,
        "SELECT * FROM notes WHERE note_id = %(id)s ORDER BY revision",
        {"id": note_id},
    )
    if not rows:
        raise NotFoundError("Note not found")
    revisions = [_to_revision(r) for r in rows]
    # created_by/team_id are immutable across revisions, so check the first one.
    _check_access(db, user, revisions[0])
    return revisions
