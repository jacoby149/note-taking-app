"""Note business logic — the append-only revision log (ADR-2) plus the
sharing/access rule (ADR-1).

Every create/update/delete appends one row to the `notes` revision log; the
current state is the latest revision, and the full
history — including the 'deleted' tombstone — is always queryable.
"""

from datetime import datetime, timezone

from database import DbClient, insert_row, query_one, query_rows
from errors import BadRequestError, NotFoundError, PermissionDeniedError
from models import NoteRevision, new_id, utcnow
from models.note import NOTE_CREATED, NOTE_DELETED, NOTE_UPDATED
from models.team_member import MEMBER_JOINED
from models.user import User
from services.image_storage import validate_references
from services.teams import get_active_team, is_team_member


# Use the same Unicode word boundaries for the document and the query.
# The document expression must match the index definition in db/schema.sql.
_WORD_PATTERN = r"'[\\p{L}\\p{M}\\p{N}]+'"
_SEARCH_WORDS = f"extractAll(lowerUTF8(concat(title, ' ', content)), {_WORD_PATTERN})"
_QUERY_WORDS = f"extractAll(lowerUTF8(%(q)s), {_WORD_PATTERN})"
_SEARCH_MATCH = f"hasAllTokens({_SEARCH_WORDS}, {_QUERY_WORDS})"


def _as_utc(value: datetime) -> datetime:
    # These columns are UTC, but the driver can return naive UTC datetimes.
    # Reinserting a naive one would interpret it in the API host's timezone.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _to_revision(row: dict) -> NoteRevision:
    return NoteRevision(
        id=row["note_id"],
        revision=row["revision"],
        event=row["event"],
        title=row["title"],
        content=row["content"],
        team_id=row["team_id"] or None,
        created_by=row["created_by"],
        created_at=_as_utc(row["created_at"]),
        occurred_at=_as_utc(row["occurred_at"]),
        actor_id=row["actor_id"],
        base_revision=row["base_revision"],
        merge_revision=row["merge_revision"],
    )


def _check_access(db: DbClient, user: User, note: NoteRevision) -> None:
    """Personal notes belong to their creator; team notes require current membership."""
    if note.team_id is None:
        if note.created_by == user.id:
            return
    elif is_team_member(db, user_id=user.id, team_id=note.team_id):
        return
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
    actor_id: str,
    base_revision: int | None = None,
    merge_revision: int | None = None,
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
        "actor_id": actor_id,
        "base_revision": base_revision,
        "merge_revision": merge_revision,
    })
    return NoteRevision(
        id=note_id, revision=revision, event=event, title=title, content=content,
        team_id=team_id, created_by=created_by, created_at=created_at, occurred_at=occurred_at,
        actor_id=actor_id, base_revision=base_revision, merge_revision=merge_revision,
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
        get_active_team(db, team_id)
        if not is_team_member(db, user_id=creator.id, team_id=team_id):
            raise PermissionDeniedError("You are not a member of that team")

    validate_references(content, None)

    now = utcnow()
    return _insert_revision(
        db, note_id=new_id(), revision=1, event=NOTE_CREATED,
        title=title, content=content, team_id=team_id,
        created_by=creator.id, created_at=now, occurred_at=now,
        actor_id=creator.id,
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
    team filter and case-insensitive whole-word search over title + content."""
    if team_id is not None:
        get_active_team(db, team_id)
        if not is_team_member(db, user_id=user.id, team_id=team_id):
            raise PermissionDeniedError("You are not a member of that team")
        scope = "team_id = %(t)s"
        params: dict = {"t": team_id}
    else:
        scope = (
            "((created_by = %(u)s AND team_id = '')"
            " OR team_id IN ("
            "     SELECT team_id FROM team_members FINAL"
            "     WHERE user_id = %(u)s AND event = %(joined)s"
            "       AND team_id NOT IN (SELECT team_id FROM deleted_teams)"
            " ))"
        )
        params = {"u": user.id, "joined": MEMBER_JOINED}

    q = q.strip() if q else ""
    latest_scope = scope
    if q:
        # The index finds candidate IDs, not current revisions. Fetch the latest
        # revision for each candidate even if that revision doesn't match, then
        # recheck the text after LIMIT BY so old matches cannot leak through.
        # A note's owner and team never change, so scope only needs to be checked
        # when selecting candidates.
        latest_scope = f"note_id IN (SELECT note_id FROM notes WHERE {scope} AND {_SEARCH_MATCH})"
        params["q"] = q

    sql = (
        "SELECT * FROM ("
        f"   SELECT * FROM notes WHERE {latest_scope}"
        "   ORDER BY note_id, revision DESC LIMIT 1 BY note_id"
        ") WHERE event != %(deleted)s"
    )
    params["deleted"] = NOTE_DELETED

    if q:
        sql += f" AND {_SEARCH_MATCH}"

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


def check_history_access(db: DbClient, *, user: User, note_id: str) -> None:
    """Authorize historical assets without loading the full revision log."""
    note = _latest_note(db, note_id)
    if note is None:
        raise NotFoundError("Note not found")
    _check_access(db, user, note)


def update_note(
    db: DbClient,
    *,
    user: User,
    note_id: str,
    title: str | None = None,
    content: str | None = None,
    base_revision: int | None = None,
    merge_revision: int | None = None,
) -> NoteRevision:
    """Append an 'updated' revision. `team_id` is immutable by design."""
    note = get_note(db, user=user, note_id=note_id)
    if content is not None:
        validate_references(content, note_id)

    def source(revision: int, label: str) -> NoteRevision:
        if revision == note.revision:
            return note
        row = query_one(
            db,
            "SELECT * FROM notes WHERE note_id = %(id)s AND revision = %(revision)s LIMIT 1",
            {"id": note_id, "revision": revision},
        )
        if not row or row["event"] == NOTE_DELETED:
            raise BadRequestError(f"{label} revision must be a saved version of this note")
        return _to_revision(row)

    if merge_revision is not None:
        if base_revision is None or base_revision == merge_revision:
            raise BadRequestError("A merge requires two distinct source revisions")
        if content is None:
            raise BadRequestError("A merge requires the resulting content")
        source(merge_revision, "Merge")
    base = note if base_revision is None else source(base_revision, "Base")
    return _insert_revision(
        db,
        note_id=note_id,
        revision=_next_revision(db, note_id),
        event=NOTE_UPDATED,
        title=title if title is not None else base.title,
        content=content if content is not None else base.content,
        team_id=note.team_id,
        created_by=note.created_by,
        created_at=note.created_at,
        occurred_at=utcnow(),
        actor_id=user.id,
        base_revision=base.revision,
        merge_revision=merge_revision,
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
        actor_id=user.id,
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
    first = revisions[0]
    _check_access(db, user, first)
    # Look up identities from the log, not the current team roster. Former
    # members keep their credit, and only authorized note readers see names.
    ids = {first.created_by}
    ids.update(rev.actor_id for rev in revisions if rev.actor_id)
    names = {
        row["id"]: row["full_name"] for row in query_rows(
            db, "SELECT id, full_name FROM users WHERE id IN %(ids)s", {"ids": tuple(ids)}
        )
    }
    for rev in revisions:
        if rev.event == NOTE_CREATED and rev.actor_id is None:
            rev.actor_id = rev.created_by
        rev.created_at = first.created_at
        rev.created_by_name = names.get(first.created_by)
        rev.actor_name = names.get(rev.actor_id) if rev.actor_id else None
    return revisions
