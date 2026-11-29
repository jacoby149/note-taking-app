"""Note endpoints: create, list, read, update, delete.

Access rule (ADR-1): a note is readable/editable by its creator, and — if it is
a team note — by every member of that team. Personal notes are creator-only.
"""

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import CurrentUser, DbSession, can_access_note, is_team_member
from ..models import Note, Team, TeamMember
from ..schemas import NoteCreate, NoteOut, NoteUpdate

router = APIRouter(prefix="/notes", tags=["notes"])


def _accessible_note_or_4xx(db: Session, user, note_id: int) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found")
    if not can_access_note(db, user, note):
        raise HTTPException(status_code=403, detail="You do not have access to this note")
    return note


@router.post("", response_model=NoteOut, status_code=201)
def create_note(body: NoteCreate, user: CurrentUser, db: DbSession):
    """Create a note. Omit `team_id` for a personal note, or set it to share
    with a team you belong to."""
    if body.team_id is not None:
        if db.get(Team, body.team_id) is None:
            raise HTTPException(status_code=404, detail="Team not found")
        if not is_team_member(db, user, body.team_id):
            raise HTTPException(status_code=403, detail="You are not a member of that team")

    note = Note(
        title=body.title,
        content=body.content,
        created_by=user.id,
        team_id=body.team_id,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.get("", response_model=list[NoteOut])
def list_notes(
    user: CurrentUser,
    db: DbSession,
    team_id: int | None = Query(default=None, description="Only notes of this team."),
    q: str | None = Query(default=None, min_length=1, description="Search in title/content."),
):
    """List the user's notes: their personal notes plus notes from every team
    they belong to. Optionally filter by team or full-text query."""
    stmt = select(Note)

    if team_id is not None:
        if not is_team_member(db, user, team_id):
            raise HTTPException(status_code=403, detail="You are not a member of that team")
        stmt = stmt.where(Note.team_id == team_id)
    else:
        my_team_ids = [
            m.team_id
            for m in db.scalars(
                select(TeamMember).where(TeamMember.user_id == user.id)
            ).all()
        ]
        conditions = [Note.created_by == user.id]
        if my_team_ids:
            conditions.append(Note.team_id.in_(my_team_ids))
        stmt = stmt.where(or_(*conditions))

    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Note.title.ilike(like), Note.content.ilike(like)))

    return db.scalars(stmt.order_by(Note.created_at.desc())).all()


@router.get("/{note_id}", response_model=NoteOut)
def get_note(note_id: int, user: CurrentUser, db: DbSession):
    """Read a note the user can access."""
    return _accessible_note_or_4xx(db, user, note_id)


@router.put("/{note_id}", response_model=NoteOut)
def update_note(note_id: int, body: NoteUpdate, user: CurrentUser, db: DbSession):
    """Update a note's title and/or content. (team_id is immutable.)"""
    note = _accessible_note_or_4xx(db, user, note_id)
    if body.title is not None:
        note.title = body.title
    if body.content is not None:
        note.content = body.content
    db.commit()
    db.refresh(note)
    return note


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: int, user: CurrentUser, db: DbSession):
    """Delete a note the user can access."""
    note = _accessible_note_or_4xx(db, user, note_id)
    db.delete(note)
    db.commit()
    return Response(status_code=204)
