"""Team routes: create, list, detail, and owner-only membership management.

Handlers are thin: parse input, call the service, serialize the result.
"""

from fastapi import APIRouter, Response

from database import DbClient
from schemas import MemberCreate, MemberOut, TeamCreate, TeamDetailOut, TeamOut
from services import teams as team_service
from services.auth import CurrentUser

router = APIRouter(prefix="/teams", tags=["teams"])


def _member_out(m) -> MemberOut:
    """A membership is presented as the member's user (id/email/name) + role."""
    return MemberOut(id=m.user_id, email=m.email, full_name=m.full_name, role=m.role)


@router.post("", response_model=TeamOut, status_code=201)
def create_team(body: TeamCreate, user: CurrentUser, db: DbClient):
    """Create a team. The creator becomes the team owner."""
    return team_service.create_team(
        db, owner=user, name=body.name, description=body.description
    )


@router.get("", response_model=list[TeamOut])
def list_teams(user: CurrentUser, db: DbClient):
    """List every team the current user belongs to."""
    return team_service.list_teams_for_user(db, user_id=user.id)


@router.get("/{team_id}", response_model=TeamDetailOut)
def get_team(team_id: str, user: CurrentUser, db: DbClient):
    """Team detail including its members. Members only."""
    team, members = team_service.get_team_detail(db, user=user, team_id=team_id)
    payload = TeamOut.model_validate(team).model_dump()
    payload["member_count"] = len(members)
    payload["members"] = [_member_out(m) for m in members]
    return TeamDetailOut(**payload)


@router.post("/{team_id}/members", response_model=MemberOut, status_code=201)
def add_member(team_id: str, body: MemberCreate, user: CurrentUser, db: DbClient):
    """Add a member by email. Owner only."""
    return _member_out(team_service.add_member(db, actor=user, team_id=team_id, email=body.email))


@router.delete("/{team_id}/members/{user_id}", status_code=204)
def remove_member(team_id: str, user_id: str, user: CurrentUser, db: DbClient):
    """Remove a member. Owner only. Cannot remove the owner."""
    team_service.remove_member(db, actor=user, team_id=team_id, user_id=user_id)
    return Response(status_code=204)
