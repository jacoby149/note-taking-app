"""Team routes: create, list, detail, delete, and membership management.

Handlers are thin: parse input, call the service, serialize the result.
"""

from fastapi import APIRouter, Response

from database import DbClient
from models import TeamMembership
from schemas import MemberCreate, MemberOut, MemberRoleUpdate, TeamCreate, TeamDetailOut, TeamOut
from services import teams as team_service
from services.auth import CurrentUser

router = APIRouter(prefix="/teams", tags=["teams"])


def _member_response(membership: TeamMembership) -> MemberOut:
    """Expose the member's profile and role without the internal membership event."""
    return MemberOut(
        id=membership.user_id,
        email=membership.email,
        full_name=membership.full_name,
        role=membership.role,
    )


@router.post("", response_model=TeamOut, status_code=201)
def create_team(body: TeamCreate, user: CurrentUser, db: DbClient):
    """Create a team. The creator becomes the team owner."""
    return team_service.create_team(db, owner=user, name=body.name, description=body.description)


@router.get("", response_model=list[TeamOut])
def list_teams(user: CurrentUser, db: DbClient):
    """List every team the current user belongs to."""
    return team_service.list_teams_for_user(db, user_id=user.id)


@router.get("/{team_id}", response_model=TeamDetailOut)
def get_team(team_id: str, user: CurrentUser, db: DbClient):
    """Team detail including its members. Members only."""
    team, members = team_service.get_team_detail(db, user=user, team_id=team_id)
    team_fields = TeamOut.model_validate(team).model_dump()
    team_fields["member_count"] = len(members)
    return TeamDetailOut(
        **team_fields,
        members=[_member_response(membership) for membership in members],
    )


@router.delete("/{team_id}", status_code=204)
def delete_team(team_id: str, user: CurrentUser, db: DbClient):
    """Delete a team and close access to its notes. Owner only."""
    team_service.delete_team(db, actor=user, team_id=team_id)
    return Response(status_code=204)


@router.post("/{team_id}/members", response_model=MemberOut, status_code=201)
def add_member(team_id: str, body: MemberCreate, user: CurrentUser, db: DbClient):
    """Add a regular member by email. Owner or admin."""
    membership = team_service.add_member(db, actor=user, team_id=team_id, email=body.email)
    return _member_response(membership)


@router.patch("/{team_id}/members/{user_id}", status_code=204)
def update_member_role(
    team_id: str, user_id: str, body: MemberRoleUpdate, user: CurrentUser, db: DbClient
):
    """Promote or demote a current member. Owner only."""
    team_service.update_member_role(
        db, actor=user, team_id=team_id, user_id=user_id, role=body.role
    )
    return Response(status_code=204)


@router.delete("/{team_id}/members/{user_id}", status_code=204)
def remove_member(team_id: str, user_id: str, user: CurrentUser, db: DbClient):
    """Remove a non-owner member. Owner or admin."""
    team_service.remove_member(db, actor=user, team_id=team_id, user_id=user_id)
    return Response(status_code=204)
