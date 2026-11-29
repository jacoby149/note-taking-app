"""Note routes: create, list, read, update, delete.

Handlers are thin: parse input, call the service, serialize the result. Access
rules live in `services/notes.py` (knowledge-base ADR-1).
"""

from fastapi import APIRouter, Query, Response

from database import DbSession
from schemas import NoteCreate, NoteOut, NoteUpdate
from services import notes as note_service
from services.auth import CurrentUser

router = APIRouter(prefix="/notes", tags=["notes"])


@router.post("", response_model=NoteOut, status_code=201)
def create_note(body: NoteCreate, user: CurrentUser, db: DbSession):
    """Create a note. Omit `team_id` for a personal note, or set it to share
    with a team you belong to."""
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
    db: DbSession,
    team_id: int | None = Query(default=None, description="Only notes of this team."),
    q: str | None = Query(default=None, min_length=1, description="Search in title/content."),
):
    """List the user's notes: personal notes plus notes from every team they
    belong to. Optionally filter by team or full-text query."""
    return note_service.list_notes(db, user=user, team_id=team_id, q=q)


@router.get("/{note_id}", response_model=NoteOut)
def get_note(note_id: int, user: CurrentUser, db: DbSession):
    """Read a note the user can access."""
    return note_service.get_accessible_note(db, user, note_id)


@router.put("/{note_id}", response_model=NoteOut)
def update_note(note_id: int, body: NoteUpdate, user: CurrentUser, db: DbSession):
    """Update a note's title and/or content. (team_id is immutable.)"""
    return note_service.update_note(
        db, user, note_id, title=body.title, content=body.content
    )


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: int, user: CurrentUser, db: DbSession):
    """Delete a note the user can access."""
    note_service.delete_note(db, user, note_id)
    return Response(status_code=204)
