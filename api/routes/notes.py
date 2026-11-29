"""Note routes: create, list, read, update, delete, and full history.

Handlers are thin: parse input, call the service, serialize the result. Access
rules and the append-only revision log live in `services/notes.py`.
"""

from fastapi import APIRouter, Query, Response

from database import DbClient
from schemas import NoteCreate, NoteOut, NoteRevisionOut, NoteUpdate
from services import notes as note_service
from services.auth import CurrentUser

router = APIRouter(prefix="/notes", tags=["notes"])


@router.post("", response_model=NoteOut, status_code=201)
def create_note(body: NoteCreate, user: CurrentUser, db: DbClient):
    """Create a note (appends the first revision). Omit `team_id` for a
    personal note, or set it to share with a team you belong to."""
    return note_service.create_note(
        db,
        creator=user,
        title=body.title,
        content=body.content,
        team_id=body.team_id,
    )


@router.get("", response_model=list[NoteOut])
def list_notes(
    user: CurrentUser,
    db: DbClient,
    team_id: str | None = Query(default=None, description="Only notes of this team."),
    q: str | None = Query(
        default=None, min_length=1, description="Match all words in title and content."
    ),
):
    """List the current state of the user's notes: personal notes plus notes
    from every team they belong to. Deleted notes are excluded. Optionally
    filter by team or full-text query."""
    return note_service.list_notes(db, user=user, team_id=team_id, search_query=q)


@router.get("/{note_id}", response_model=NoteOut)
def get_note(note_id: str, user: CurrentUser, db: DbClient):
    """Read a note's current state. Returns 404 for notes that were deleted —
    their content lives on in the history endpoint."""
    return note_service.get_note(db, user=user, note_id=note_id)


@router.get("/{note_id}/history", response_model=list[NoteRevisionOut])
def note_history(note_id: str, user: CurrentUser, db: DbClient):
    """The note's full audit trail: every revision (created, each update, and
    the deletion event), oldest first. Available even after the note is
    deleted — that's the point of the append-only design."""
    return note_service.get_note_history(db, user=user, note_id=note_id)


@router.put("/{note_id}", response_model=NoteOut)
def update_note(note_id: str, body: NoteUpdate, user: CurrentUser, db: DbClient):
    """Append a new revision, starting from the latest or an explicit base.
    Omitted fields come from the base. A merge records a second source.
    The note's team cannot change."""
    return note_service.update_note(
        db,
        user=user,
        note_id=note_id,
        title=body.title,
        content=body.content,
        base_revision=body.base_revision,
        merge_revision=body.merge_revision,
    )


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: str, user: CurrentUser, db: DbClient):
    """Delete a note (appends a 'deleted' tombstone). The note disappears from
    live views but its history remains available."""
    note_service.delete_note(db, user=user, note_id=note_id)
    return Response(status_code=204)
