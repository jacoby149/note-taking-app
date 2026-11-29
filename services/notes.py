"""Note business logic, including the sharing/access rule.

The access rule (knowledge-base ADR-1): a user can access a note if they created
it, or — for team notes — if they are a member of the note's team. Personal
notes (team_id NULL) are creator-only.
"""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from errors import NotFoundError, PermissionDeniedError
from models import Note, Team, TeamMember, User
from services.teams import is_team_member


def can_access_note(db: Session, user: User, note: Note) -> bool:
    """Whether `user` may read/edit `note`."""
    if note.created_by == user.id:
        return True
    if note.team_id is None:
        return False
    return is_team_member(db, user, note.team_id)


def create_note(
    db: Session,
    *,
    creator: User,
    title: str,
    content: str,
    team_id: int | None = None,
) -> Note:
    """Create a note; personal unless `team_id` is given (must be a member)."""
    if team_id is not None:
        if db.get(Team, team_id) is None:
            raise NotFoundError("Team not found")
        if not is_team_member(db, creator, team_id):
            raise PermissionDeniedError("You are not a member of that team")

    note = Note(
        title=title,
        content=content,
        created_by=creator.id,
        team_id=team_id,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def list_notes(
    db: Session,
    *,
    user: User,
    team_id: int | None = None,
    q: str | None = None,
) -> list[Note]:
    """The user's personal notes plus notes from every team they belong to.

    Optionally filter to one team (membership required) and/or search title +
    content with a case-insensitive substring.
    """
    stmt = select(Note)

    if team_id is not None:
        if not is_team_member(db, user, team_id):
            raise PermissionDeniedError("You are not a member of that team")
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

    return list(db.scalars(stmt.order_by(Note.created_at.desc())).all())


def get_accessible_note(db: Session, user: User, note_id: int) -> Note:
    """A note the user can access, or NotFound/PermissionDenied."""
    note = db.get(Note, note_id)
    if note is None:
        raise NotFoundError("Note not found")
    if not can_access_note(db, user, note):
        raise PermissionDeniedError("You do not have access to this note")
    return note


def update_note(
    db: Session,
    user: User,
    note_id: int,
    *,
    title: str | None = None,
    content: str | None = None,
) -> Note:
    """Update title and/or content. `team_id` is immutable by design."""
    note = get_accessible_note(db, user, note_id)
    if title is not None:
        note.title = title
    if content is not None:
        note.content = content
    db.commit()
    db.refresh(note)
    return note


def delete_note(db: Session, user: User, note_id: int) -> None:
    """Delete a note the user can access."""
    note = get_accessible_note(db, user, note_id)
    db.delete(note)
    db.commit()
