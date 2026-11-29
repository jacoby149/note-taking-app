"""Team business logic: creation, listing, and owner-only membership management."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from models import Team, TeamMember, User


def get_team_or_raise(db: Session, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise NotFoundError("Team not found")
    return team


def get_membership(db: Session, user: User, team_id: int) -> TeamMember | None:
    """The user's membership row for a team, or None if they are not a member."""
    return db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id,
            TeamMember.user_id == user.id,
        )
    )


def is_team_member(db: Session, user: User, team_id: int) -> bool:
    return get_membership(db, user, team_id) is not None


def is_team_owner(db: Session, user: User, team_id: int) -> bool:
    membership = get_membership(db, user, team_id)
    return membership is not None and membership.role == "owner"


# --- Operations ------------------------------------------------------------- #
def create_team(db: Session, *, owner: User, name: str, description: str) -> Team:
    """Create a team; the owner is added as the `owner` member."""
    dup = db.scalar(select(Team).where(Team.name == name, Team.owner_id == owner.id))
    if dup is not None:
        raise ConflictError("You already have a team with this name")

    team = Team(name=name, description=description, owner_id=owner.id)
    db.add(team)
    db.flush()  # assign team.id so we can link the owner membership
    db.add(TeamMember(team_id=team.id, user_id=owner.id, role="owner"))
    db.commit()
    db.refresh(team)
    return team


def list_teams_for_user(db: Session, user: User) -> list[Team]:
    """Every team the user belongs to."""
    memberships = db.scalars(
        select(TeamMember).where(TeamMember.user_id == user.id)
    ).all()
    if not memberships:
        return []
    team_ids = [m.team_id for m in memberships]
    return list(db.scalars(select(Team).where(Team.id.in_(team_ids))).all())


def get_team_detail(db: Session, user: User, team_id: int) -> Team:
    """Team for detail views. Members only."""
    team = get_team_or_raise(db, team_id)
    if get_membership(db, user, team_id) is None:
        raise PermissionDeniedError("You are not a member of this team")
    return team


def add_member(db: Session, *, actor: User, team_id: int, email: str) -> TeamMember:
    """Add a member by email. Owner only."""
    get_team_or_raise(db, team_id)
    if not is_team_owner(db, actor, team_id):
        raise PermissionDeniedError("Only the team owner can add members")

    target = db.scalar(select(User).where(User.email == email))
    if target is None:
        raise NotFoundError("No user with that email")
    if get_membership(db, target, team_id) is not None:
        raise ConflictError("User is already a member")

    member = TeamMember(team_id=team_id, user_id=target.id, role="member")
    db.add(member)
    db.commit()
    db.refresh(member)
    return member


def remove_member(db: Session, *, actor: User, team_id: int, user_id: int) -> None:
    """Remove a member. Owner only; the owner themselves cannot be removed."""
    get_team_or_raise(db, team_id)
    if not is_team_owner(db, actor, team_id):
        raise PermissionDeniedError("Only the team owner can remove members")

    membership = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id, TeamMember.user_id == user_id
        )
    )
    if membership is None:
        raise NotFoundError("User is not a member of this team")
    if membership.role == "owner":
        raise BadRequestError("Cannot remove the team owner")

    db.delete(membership)
    db.commit()
