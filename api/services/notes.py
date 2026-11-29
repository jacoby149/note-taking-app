"""Note access and revision history. Changes add new rows instead of rewriting old ones."""

from datetime import datetime, timezone

from database import DbClient, insert_row, query_one, query_rows
from errors import BadRequestError, NotFoundError, PermissionDeniedError
from models import NoteRevision, new_id, utcnow
from models.note import NOTE_CREATED, NOTE_DELETED, NOTE_UPDATED
from models.team_member import MEMBER_JOINED
from models.user import User
from services.image_storage import validate_image_references
from services.teams import get_active_team, is_team_member


# Split notes and queries into words the same way. The index in db/schema.sql
# must use the same expression as _NOTE_WORDS.
_WORD_PATTERN = r"'[\\p{L}\\p{M}\\p{N}]+'"
_NOTE_WORDS = f"extractAll(lowerUTF8(concat(title, ' ', content)), {_WORD_PATTERN})"
_QUERY_WORDS = f"extractAll(lowerUTF8(%(search_query)s), {_WORD_PATTERN})"
_MATCHES_SEARCH = f"hasAllTokens({_NOTE_WORDS}, {_QUERY_WORDS})"

# Keep this aggregate identical to the team_current_notes projection in db/schema.sql.
# ClickHouse can merge projected state and raw rows from older parts in one query.
_TEAM_LIBRARY_SQL = """
    SELECT note_id, team_id,
        snapshot.1 AS revision, snapshot.2 AS event, snapshot.3 AS title,
        snapshot.4 AS content, snapshot.5 AS created_by, snapshot.6 AS created_at,
        snapshot.7 AS occurred_at, snapshot.8 AS actor_id, snapshot.9 AS base_revision,
        snapshot.10 AS merge_revision
    FROM (
        SELECT team_id, note_id,
            argMax(tuple(revision, event, title, content, created_by, created_at,
                         occurred_at, actor_id, base_revision, merge_revision),
                   tuple(revision, event = 'deleted', occurred_at)) AS snapshot
        FROM notes
        WHERE team_id = %(team_id)s
        GROUP BY team_id, note_id
    )
    WHERE snapshot.2 != %(deleted_event)s
    ORDER BY occurred_at DESC, note_id
"""


def _as_utc(value: datetime) -> datetime:
    """Make the stored time explicitly UTC so it doesn't shift when saved again."""
    # These columns are UTC, but the driver can return naive UTC datetimes.
    # Reinserting a naive one would interpret it in the API host's timezone.
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def _revision_from_row(row: dict) -> NoteRevision:
    """Convert a stored snapshot to a note revision the service can use."""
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


def _require_note_access(db: DbClient, user: User, note: NoteRevision) -> None:
    """Personal notes belong to their creator; team notes require current membership."""
    if note.team_id is None:
        if note.created_by == user.id:
            return
    elif is_team_member(db, user_id=user.id, team_id=note.team_id):
        return
    raise PermissionDeniedError("You do not have access to this note")


def _find_latest_revision(db: DbClient, note_id: str) -> NoteRevision | None:
    """Find the newest revision, including a deletion if there is one."""
    row = query_one(
        db,
        "SELECT * FROM notes WHERE note_id = %(note_id)s ORDER BY revision DESC LIMIT 1",
        {"note_id": note_id},
    )
    return _revision_from_row(row) if row else None


def _next_revision_number(db: DbClient, note_id: str) -> int:
    """Use the highest saved revision to number the next snapshot."""
    return query_one(
        db,
        "SELECT coalesce(max(revision), 0) + 1 AS next_revision FROM notes WHERE note_id = %(note_id)s",
        {"note_id": note_id},
    )["next_revision"]


def _append_revision(
    db: DbClient,
    *,
    note_id: str,
    revision: int,
    event: str,
    title: str,
    content: str,
    team_id: str | None,
    created_by: str,
    created_at: datetime,
    occurred_at: datetime,
    actor_id: str,
    base_revision: int | None = None,
    merge_revision: int | None = None,
) -> NoteRevision:
    """Save a new version without changing any older versions."""
    insert_row(
        db,
        "notes",
        {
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
        },
    )
    return NoteRevision(
        id=note_id,
        revision=revision,
        event=event,
        title=title,
        content=content,
        team_id=team_id,
        created_by=created_by,
        created_at=created_at,
        occurred_at=occurred_at,
        actor_id=actor_id,
        base_revision=base_revision,
        merge_revision=merge_revision,
    )


def _require_active_team_membership(db: DbClient, *, user_id: str, team_id: str) -> None:
    """Require a live team and a caller who currently belongs to it."""
    # A missing team is a 404; an active team the user hasn't joined is a 403.
    get_active_team(db, team_id)
    if not is_team_member(db, user_id=user_id, team_id=team_id):
        raise PermissionDeniedError("You are not a member of that team")


def create_note(
    db: DbClient,
    *,
    creator: User,
    title: str,
    content: str,
    team_id: str | None = None,
) -> NoteRevision:
    """Save the first revision as personal or share it with an active team."""
    if team_id is not None:
        _require_active_team_membership(db, user_id=creator.id, team_id=team_id)

    # A new note has no ID to upload images under yet.
    validate_image_references(content, None)

    now = utcnow()
    return _append_revision(
        db,
        note_id=new_id(),
        revision=1,
        event=NOTE_CREATED,
        title=title,
        content=content,
        team_id=team_id,
        created_by=creator.id,
        created_at=now,
        occurred_at=now,
        actor_id=creator.id,
    )


def list_notes(
    db: DbClient,
    *,
    user: User,
    team_id: str | None = None,
    search_query: str | None = None,
) -> list[NoteRevision]:
    """List current notes the user can see, optionally filtered by team or text."""
    search_query = (search_query or "").strip()
    parameters = {"deleted_event": NOTE_DELETED}
    if team_id is not None:
        _require_active_team_membership(db, user_id=user.id, team_id=team_id)
        parameters["team_id"] = team_id
        if not search_query:
            return [_revision_from_row(row) for row in query_rows(db, _TEAM_LIBRARY_SQL, parameters)]
        access_filter = "team_id = %(team_id)s"
    else:
        access_filter = """
            (
                (created_by = %(user_id)s AND team_id = '')
                OR team_id IN (
                    SELECT team_id FROM team_members FINAL
                    WHERE user_id = %(user_id)s AND event = %(joined_event)s
                      AND team_id NOT IN (SELECT team_id FROM deleted_teams)
                )
            )
        """
        parameters.update(user_id=user.id, joined_event=MEMBER_JOINED)

    candidate_filter = access_filter
    current_revision_filter = "event != %(deleted_event)s"
    if search_query:
        # The index finds notes with a match in any revision, not just the latest.
        # Owner and team never change, so checking access here is enough.
        candidate_filter = f"""
            note_id IN (
                SELECT note_id FROM notes
                WHERE {access_filter} AND {_MATCHES_SEARCH}
            )
        """
        current_revision_filter += f" AND {_MATCHES_SEARCH}"
        parameters["search_query"] = search_query

    # Pick the latest revision first. Filtering earlier could show an old
    # match or bring back a deleted note.
    sql = f"""
        SELECT * FROM (
            SELECT * FROM notes
            WHERE {candidate_filter}
            ORDER BY note_id, revision DESC
            LIMIT 1 BY note_id
        )
        WHERE {current_revision_filter}
        ORDER BY occurred_at DESC, note_id
    """
    return [_revision_from_row(row) for row in query_rows(db, sql, parameters)]


def get_note(db: DbClient, *, user: User, note_id: str) -> NoteRevision:
    """Read the latest revision. Deleted notes are only available in history."""
    note = _find_latest_revision(db, note_id)
    if note is None or note.is_deleted:
        raise NotFoundError("Note not found")
    _require_note_access(db, user, note)
    return note


def check_history_access(db: DbClient, *, user: User, note_id: str) -> None:
    """Authorize historical assets without loading the full revision log."""
    note = _find_latest_revision(db, note_id)
    if note is None:
        raise NotFoundError("Note not found")
    _require_note_access(db, user, note)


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
    """Save a new revision without changing the note's owner or team."""
    current_revision = get_note(db, user=user, note_id=note_id)
    if content is not None:
        validate_image_references(content, note_id)

    def require_saved_revision(revision_number: int, source_label: str) -> NoteRevision:
        """Load an edit source only if it is an existing, non-deletion snapshot."""
        if revision_number == current_revision.revision:
            return current_revision
        row = query_one(
            db,
            "SELECT * FROM notes WHERE note_id = %(note_id)s AND revision = %(revision)s LIMIT 1",
            {"note_id": note_id, "revision": revision_number},
        )
        if not row or row["event"] == NOTE_DELETED:
            raise BadRequestError(f"{source_label} revision must be a saved version of this note")
        return _revision_from_row(row)

    if merge_revision is not None:
        if base_revision is None or base_revision == merge_revision:
            raise BadRequestError("A merge requires two distinct source revisions")
        if content is None:
            raise BadRequestError("A merge requires the resulting content")
        # The caller supplies the merged text. We only verify the second source.
        require_saved_revision(merge_revision, "Merge")

    # Fields left out of the edit come from the chosen starting version.
    base_snapshot = current_revision
    if base_revision is not None:
        base_snapshot = require_saved_revision(base_revision, "Base")

    return _append_revision(
        db,
        note_id=note_id,
        revision=_next_revision_number(db, note_id),
        event=NOTE_UPDATED,
        title=title if title is not None else base_snapshot.title,
        content=content if content is not None else base_snapshot.content,
        team_id=current_revision.team_id,
        created_by=current_revision.created_by,
        created_at=current_revision.created_at,
        occurred_at=utcnow(),
        actor_id=user.id,
        base_revision=base_snapshot.revision,
        merge_revision=merge_revision,
    )


def delete_note(db: DbClient, *, user: User, note_id: str) -> None:
    """Record the deletion so the note is hidden without erasing its history."""
    note = get_note(db, user=user, note_id=note_id)
    _append_revision(
        db,
        note_id=note_id,
        revision=_next_revision_number(db, note_id),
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
    """Read every revision, oldest first, even if the note was deleted."""
    rows = query_rows(
        db,
        "SELECT * FROM notes WHERE note_id = %(note_id)s ORDER BY revision",
        {"note_id": note_id},
    )
    if not rows:
        raise NotFoundError("Note not found")
    revisions = [_revision_from_row(row) for row in rows]
    first_revision = revisions[0]
    # The owner and team are the same on every revision. One check covers them all.
    _require_note_access(db, user, first_revision)

    # Credit past editors even if they no longer belong to the team.
    contributor_ids = {first_revision.created_by}
    contributor_ids.update(revision.actor_id for revision in revisions if revision.actor_id)
    contributor_rows = query_rows(
        db,
        "SELECT id, full_name FROM users WHERE id IN %(contributor_ids)s",
        {"contributor_ids": tuple(contributor_ids)},
    )
    names_by_user_id = {row["id"]: row["full_name"] for row in contributor_rows}
    for revision in revisions:
        # Older rows may omit the actor. Only the creation actor can be inferred.
        if revision.event == NOTE_CREATED and revision.actor_id is None:
            revision.actor_id = revision.created_by
        revision.created_at = first_revision.created_at
        revision.created_by_name = names_by_user_id.get(first_revision.created_by)
        revision.actor_name = names_by_user_id.get(revision.actor_id) if revision.actor_id else None
    return revisions
