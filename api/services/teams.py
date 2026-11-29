"""Team lifecycle, membership, and roles over append-only tables."""

from time import time_ns

from database import DbClient, insert_row, query_one, query_rows
from errors import BadRequestError, ConflictError, NotFoundError, PermissionDeniedError
from models import Team, TeamMembership, new_id, utcnow
from models.team_member import MEMBER_JOINED, MEMBER_LEFT, ROLE_ADMIN, ROLE_MEMBER, ROLE_OWNER
from models.user import User


def get_active_team(db: DbClient, team_id: str) -> Team:
    """Load a team that exists and hasn't been deleted."""
    row = query_one(
        db,
        """
        SELECT id, name, description, owner_id, created_at
        FROM teams
        WHERE id = %(team_id)s
          AND id NOT IN (SELECT team_id FROM deleted_teams WHERE team_id = %(team_id)s)
        LIMIT 1
        """,
        {"team_id": team_id},
    )
    if row is None:
        raise NotFoundError("Team not found")
    return Team(**row)


def _latest_membership_event(db: DbClient, *, user_id: str, team_id: str) -> dict | None:
    """Read the last join or leave event. Deleted teams have no active members."""
    # FINAL picks the newest event even before ClickHouse merges older rows.
    return query_one(
        db,
        """
        SELECT event, seq FROM team_members FINAL
        WHERE team_id = %(team_id)s AND user_id = %(user_id)s
          AND team_id NOT IN (SELECT team_id FROM deleted_teams WHERE team_id = %(team_id)s)
        LIMIT 1
        """,
        {"team_id": team_id, "user_id": user_id},
    )


def is_team_member(db: DbClient, *, user_id: str, team_id: str) -> bool:
    """Check whether the user still belongs to a team that is active."""
    membership_event = _latest_membership_event(db, user_id=user_id, team_id=team_id)
    return membership_event is not None and membership_event["event"] == MEMBER_JOINED


def _find_role_assignment(
    db: DbClient, *, team_id: str, user_id: str, membership_sequence: int
) -> dict | None:
    """Look up a role for this join only, so rejoining can't restore an old role."""
    return query_one(
        db,
        """
        SELECT role, version FROM team_member_roles FINAL
        WHERE team_id = %(team_id)s AND user_id = %(user_id)s
          AND membership_seq = %(membership_sequence)s
        LIMIT 1
        """,
        {"team_id": team_id, "user_id": user_id, "membership_sequence": membership_sequence},
    )


def _require_membership_manager(db: DbClient, *, team: Team, actor: User) -> None:
    """Allow only the owner or a current admin to add or remove members."""
    if team.owner_id == actor.id:
        return
    membership_event = _latest_membership_event(db, user_id=actor.id, team_id=team.id)
    if membership_event is not None and membership_event["event"] == MEMBER_JOINED:
        role_assignment = _find_role_assignment(
            db, team_id=team.id, user_id=actor.id, membership_sequence=membership_event["seq"]
        )
        if role_assignment is not None and role_assignment["role"] == ROLE_ADMIN:
            return
    raise PermissionDeniedError("Only the team owner or an admin can manage members")


def _next_membership_sequence(db: DbClient, *, team_id: str, user_id: str) -> int:
    """Number the next membership event after the last join or leave."""
    return query_one(
        db,
        """
        SELECT coalesce(max(seq), 0) + 1 AS next_sequence FROM team_members
        WHERE team_id = %(team_id)s AND user_id = %(user_id)s
        """,
        {"team_id": team_id, "user_id": user_id},
    )["next_sequence"]


def create_team(db: DbClient, *, owner: User, name: str, description: str) -> Team:
    """Create a team and add its owner as the first member."""
    team_count_row = query_one(
        db,
        """
        SELECT count() AS existing_team_count FROM teams
        WHERE owner_id = %(owner_id)s AND name = %(name)s
          AND id NOT IN (SELECT team_id FROM deleted_teams)
        """,
        {"owner_id": owner.id, "name": name},
    )
    if team_count_row["existing_team_count"]:
        raise ConflictError("You already have a team with this name")

    now = utcnow()
    team = Team(
        id=new_id(),
        name=name,
        description=description,
        owner_id=owner.id,
        created_at=now,
        member_count=1,
    )
    insert_row(
        db,
        "teams",
        {
            "id": team.id,
            "name": team.name,
            "description": team.description,
            "owner_id": team.owner_id,
            "created_at": team.created_at,
        },
    )
    insert_row(
        db,
        "team_members",
        {
            "team_id": team.id,
            "user_id": owner.id,
            "event": MEMBER_JOINED,
            "seq": 1,
            "occurred_at": now,
        },
    )
    return team


def delete_team(db: DbClient, *, actor: User, team_id: str) -> None:
    """Let the owner close access to a team without erasing its note history."""
    team = get_active_team(db, team_id)
    if team.owner_id != actor.id:
        raise PermissionDeniedError("Only the team owner can delete the team")
    insert_row(db, "deleted_teams", {"team_id": team_id, "deleted_at": utcnow()})


def list_teams_for_user(db: DbClient, *, user_id: str) -> list[Team]:
    """Every team the user belongs to, with its current member count."""
    rows = query_rows(
        db,
        """
        SELECT team.id, team.name, team.description, team.owner_id, team.created_at,
               count(membership.user_id) AS member_count
        FROM teams AS team
        LEFT JOIN team_members AS membership FINAL
            ON membership.team_id = team.id AND membership.event = %(joined_event)s
        WHERE team.id IN (
            SELECT team_id FROM team_members FINAL
            WHERE user_id = %(user_id)s AND event = %(joined_event)s
        ) AND team.id NOT IN (SELECT team_id FROM deleted_teams)
        GROUP BY team.id, team.name, team.description, team.owner_id, team.created_at
        ORDER BY team.created_at
        """,
        {"user_id": user_id, "joined_event": MEMBER_JOINED},
    )
    return [Team(**row) for row in rows]


def get_team_detail(db: DbClient, *, user: User, team_id: str) -> tuple[Team, list[TeamMembership]]:
    """Team plus its current members. Members only."""
    team = get_active_team(db, team_id)
    if not is_team_member(db, user_id=user.id, team_id=team_id):
        raise PermissionDeniedError("You are not a member of this team")

    rows = query_rows(
        db,
        """
        SELECT membership.user_id AS member_id,
               CASE
                   WHEN membership.user_id = %(owner_id)s THEN %(owner_role)s
                   WHEN assignment.role = %(admin_role)s THEN %(admin_role)s
                   ELSE %(member_role)s
               END AS role,
               membership.occurred_at AS occurred_at,
               member.email AS email,
               member.full_name AS full_name
        FROM team_members AS membership FINAL
        LEFT JOIN (
            SELECT user_id, membership_seq, role FROM team_member_roles FINAL
            WHERE team_id = %(team_id)s
        ) AS assignment
            ON assignment.user_id = membership.user_id AND assignment.membership_seq = membership.seq
        LEFT JOIN users AS member ON member.id = membership.user_id
        WHERE membership.team_id = %(team_id)s AND membership.event = %(joined_event)s
        ORDER BY membership.occurred_at
        """,
        {
            "team_id": team_id,
            "owner_id": team.owner_id,
            "joined_event": MEMBER_JOINED,
            "owner_role": ROLE_OWNER,
            "admin_role": ROLE_ADMIN,
            "member_role": ROLE_MEMBER,
        },
    )
    members = [
        TeamMembership(
            team_id=team_id,
            user_id=row["member_id"],
            role=row["role"],
            event=MEMBER_JOINED,
            occurred_at=row["occurred_at"],
            email=row["email"],
            full_name=row["full_name"],
        )
        for row in rows
    ]
    return team, members


def add_member(db: DbClient, *, actor: User, team_id: str, email: str) -> TeamMembership:
    """Add a regular member by email (appends a 'joined' event)."""
    team = get_active_team(db, team_id)
    _require_membership_manager(db, team=team, actor=actor)

    user_to_add = query_one(
        db,
        "SELECT id, email, full_name FROM users WHERE email = %(email)s LIMIT 1",
        {"email": email},
    )
    if user_to_add is None:
        raise NotFoundError("No user with that email")
    if is_team_member(db, user_id=user_to_add["id"], team_id=team_id):
        raise ConflictError("User is already a member")

    membership_sequence = _next_membership_sequence(db, team_id=team_id, user_id=user_to_add["id"])
    joined_at = utcnow()
    insert_row(
        db,
        "team_members",
        {
            "team_id": team_id,
            "user_id": user_to_add["id"],
            "event": MEMBER_JOINED,
            "seq": membership_sequence,
            "occurred_at": joined_at,
        },
    )
    return TeamMembership(
        team_id=team_id,
        user_id=user_to_add["id"],
        role=ROLE_MEMBER,
        event=MEMBER_JOINED,
        occurred_at=joined_at,
        email=user_to_add["email"],
        full_name=user_to_add["full_name"],
    )


def update_member_role(db: DbClient, *, actor: User, team_id: str, user_id: str, role: str) -> None:
    """Let the owner change a current member's role without changing ownership."""
    team = get_active_team(db, team_id)
    if team.owner_id != actor.id:
        raise PermissionDeniedError("Only the team owner can change roles")
    if user_id == team.owner_id:
        raise BadRequestError("Cannot change the team owner's role")
    if role not in (ROLE_ADMIN, ROLE_MEMBER):
        raise BadRequestError("Invalid member role")
    membership_event = _latest_membership_event(db, user_id=user_id, team_id=team_id)
    if membership_event is None or membership_event["event"] != MEMBER_JOINED:
        raise NotFoundError("User is not a member of this team")

    membership_sequence = membership_event["seq"]
    previous_assignment = _find_role_assignment(
        db, team_id=team_id, user_id=user_id, membership_sequence=membership_sequence
    )
    # The newest assignment must have a higher version even if the clock moved back.
    minimum_version = previous_assignment["version"] + 1 if previous_assignment else 1
    insert_row(
        db,
        "team_member_roles",
        {
            "team_id": team_id,
            "user_id": user_id,
            "membership_seq": membership_sequence,
            "role": role,
            "version": max(time_ns(), minimum_version),
        },
    )


def remove_member(db: DbClient, *, actor: User, team_id: str, user_id: str) -> None:
    """Remove a member (appends a 'left' event). The owner stays."""
    team = get_active_team(db, team_id)
    _require_membership_manager(db, team=team, actor=actor)
    if user_id == team.owner_id:
        raise BadRequestError("Cannot remove the team owner")
    if not is_team_member(db, user_id=user_id, team_id=team_id):
        raise NotFoundError("User is not a member of this team")

    membership_sequence = _next_membership_sequence(db, team_id=team_id, user_id=user_id)
    insert_row(
        db,
        "team_members",
        {
            "team_id": team_id,
            "user_id": user_id,
            "event": MEMBER_LEFT,
            "seq": membership_sequence,
            "occurred_at": utcnow(),
        },
    )
