"""Team endpoints: create teams, list your teams, manage membership (owner-only)."""

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (
    CurrentUser,
    DbSession,
    get_team_membership,
    is_team_owner,
)
from ..models import Team, TeamMember, User
from ..schemas import MemberCreate, MemberOut, TeamCreate, TeamDetailOut, TeamOut

router = APIRouter(prefix="/teams", tags=["teams"])


def _get_team_or_404(db: Session, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found")
    return team


def _team_out(team: Team) -> TeamOut:
    return TeamOut(
        id=team.id,
        name=team.name,
        description=team.description,
        owner_id=team.owner_id,
        created_at=team.created_at,
        member_count=len(team.members),
    )


@router.post("", response_model=TeamOut, status_code=201)
def create_team(body: TeamCreate, user: CurrentUser, db: DbSession):
    """Create a team. The creator becomes the team owner."""
    dup = db.scalar(select(Team).where(Team.name == body.name, Team.owner_id == user.id))
    if dup is not None:
        raise HTTPException(status_code=409, detail="You already have a team with this name")

    team = Team(name=body.name, description=body.description, owner_id=user.id)
    db.add(team)
    db.flush()  # assign team.id so we can link the owner membership
    db.add(TeamMember(team_id=team.id, user_id=user.id, role="owner"))
    db.commit()
    db.refresh(team)
    return _team_out(team)


@router.get("", response_model=list[TeamOut])
def list_teams(user: CurrentUser, db: DbSession):
    """List every team the current user belongs to."""
    memberships = db.scalars(
        select(TeamMember).where(TeamMember.user_id == user.id)
    ).all()
    if not memberships:
        return []
    team_ids = [m.team_id for m in memberships]
    teams = db.scalars(select(Team).where(Team.id.in_(team_ids))).all()
    return [_team_out(t) for t in teams]


@router.get("/{team_id}", response_model=TeamDetailOut)
def get_team(team_id: int, user: CurrentUser, db: DbSession):
    """Team detail including its members. Members only."""
    team = _get_team_or_404(db, team_id)
    if get_team_membership(db, user, team_id) is None:
        raise HTTPException(status_code=403, detail="You are not a member of this team")

    members = [
        MemberOut(id=m.user.id, email=m.user.email, full_name=m.user.full_name, role=m.role)
        for m in team.members
    ]
    return TeamDetailOut(
        id=team.id,
        name=team.name,
        description=team.description,
        owner_id=team.owner_id,
        created_at=team.created_at,
        member_count=len(team.members),
        members=members,
    )


@router.post("/{team_id}/members", response_model=MemberOut, status_code=201)
def add_member(team_id: int, body: MemberCreate, user: CurrentUser, db: DbSession):
    """Add a member by email. Owner only."""
    _get_team_or_404(db, team_id)
    if not is_team_owner(db, user, team_id):
        raise HTTPException(status_code=403, detail="Only the team owner can add members")

    target = db.scalar(select(User).where(User.email == body.email))
    if target is None:
        raise HTTPException(status_code=404, detail="No user with that email")
    if get_team_membership(db, target, team_id) is not None:
        raise HTTPException(status_code=409, detail="User is already a member")

    member = TeamMember(team_id=team_id, user_id=target.id, role="member")
    db.add(member)
    db.commit()
    db.refresh(member)
    return MemberOut(
        id=member.user.id, email=member.user.email,
        full_name=member.user.full_name, role=member.role,
    )


@router.delete("/{team_id}/members/{user_id}", status_code=204)
def remove_member(team_id: int, user_id: int, user: CurrentUser, db: DbSession):
    """Remove a member. Owner only. Cannot remove the owner."""
    _get_team_or_404(db, team_id)
    if not is_team_owner(db, user, team_id):
        raise HTTPException(status_code=403, detail="Only the team owner can remove members")

    membership = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id, TeamMember.user_id == user_id
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="User is not a member of this team")
    if membership.role == "owner":
        raise HTTPException(status_code=400, detail="Cannot remove the team owner")

    db.delete(membership)
    db.commit()
    return Response(status_code=204)
