"""Team routes: create, list, detail, and owner-only membership management.

Handlers are thin: parse input, call the service, serialize the result.
"""

from fastapi import APIRouter, Response

from database import DbSession
from schemas import MemberCreate, MemberOut, TeamCreate, TeamDetailOut, TeamOut
from services import teams as team_service
from services.auth import CurrentUser

router = APIRouter(prefix="/teams", tags=["teams"])


def _member_out(m) -> MemberOut:
    """A member is presented as their user (id/email/name), with the role."""
    return MemberOut(
        id=m.user.id, email=m.user.email, full_name=m.user.full_name, role=m.role
    )


@router.post("", response_model=TeamOut, status_code=201)
def create_team(body: TeamCreate, user: CurrentUser, db: DbSession):
    """Create a team. The creator becomes the team owner."""
    return team_service.create_team(
        db, owner=user, name=body.name, description=body.description
    )


@router.get("", response_model=list[TeamOut])
def list_teams(user: CurrentUser, db: DbSession):
    """List every team the current user belongs to."""
    return team_service.list_teams_for_user(db, user)


@router.get("/{team_id}", response_model=TeamDetailOut)
def get_team(team_id: int, user: CurrentUser, db: DbSession):
    """Team detail including its members. Members only."""
    team = team_service.get_team_detail(db, user, team_id)
    base = TeamOut.model_validate(team)
    return TeamDetailOut(**base.model_dump(), members=[_member_out(m) for m in team.members])


@router.post("/{team_id}/members", response_model=MemberOut, status_code=201)
def add_member(team_id: int, body: MemberCreate, user: CurrentUser, db: DbSession):
    """Add a member by email. Owner only."""
    member = team_service.add_member(db, actor=user, team_id=team_id, email=body.email)
    return _member_out(member)


@router.delete("/{team_id}/members/{user_id}", status_code=204)
def remove_member(team_id: int, user_id: int, user: CurrentUser, db: DbSession):
    """Remove a member. Owner only. Cannot remove the owner."""
    team_service.remove_member(db, actor=user, team_id=team_id, user_id=user_id)
    return Response(status_code=204)
