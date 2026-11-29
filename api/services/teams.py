"""Team lifecycle, membership, and roles over append-only tables."""

from time import time_ns

from database import DbClient, insert_row, query_one, query_rows
from errors import BadRequestError, ConflictError, NotFoundError, PermissionDeniedError
from models import Team, TeamMembership, new_id, utcnow
from models.team_member import MEMBER_JOINED, MEMBER_LEFT, ROLE_ADMIN, ROLE_MEMBER, ROLE_OWNER
from models.user import User


def get_active_team(db: DbClient, team_id: str) -> Team:
    row = query_one(
        db,
        "SELECT id, name, description, owner_id, created_at FROM teams WHERE id = %(id)s"
        " AND id NOT IN (SELECT team_id FROM deleted_teams WHERE team_id = %(id)s) LIMIT 1",
        {"id": team_id},
    )
    if row is None:
        raise NotFoundError("Team not found")
    return Team(**row)


def _membership(db: DbClient, *, user_id: str, team_id: str) -> dict | None:
    return query_one(
        db,
        "SELECT event, seq FROM team_members FINAL WHERE team_id = %(t)s AND user_id = %(u)s"
        " AND team_id NOT IN (SELECT team_id FROM deleted_teams WHERE team_id = %(t)s) LIMIT 1",
        {"t": team_id, "u": user_id},
    )


def is_team_member(db: DbClient, *, user_id: str, team_id: str) -> bool:
    membership = _membership(db, user_id=user_id, team_id=team_id)
    return membership is not None and membership["event"] == MEMBER_JOINED


def _assigned_role(db: DbClient, *, team_id: str, user_id: str, seq: int) -> dict | None:
    return query_one(
        db,
        "SELECT role, version FROM team_member_roles FINAL"
        " WHERE team_id = %(t)s AND user_id = %(u)s AND membership_seq = %(s)s LIMIT 1",
        {"t": team_id, "u": user_id, "s": seq},
    )


def _require_manager(db: DbClient, *, team: Team, actor: User) -> None:
    if team.owner_id == actor.id:
        return
    membership = _membership(db, user_id=actor.id, team_id=team.id)
    if membership is not None and membership["event"] == MEMBER_JOINED:
        role = _assigned_role(db, team_id=team.id, user_id=actor.id, seq=membership["seq"])
        if role is not None and role["role"] == ROLE_ADMIN:
            return
    raise PermissionDeniedError("Only the team owner or an admin can manage members")


# --- Operations ------------------------------------------------------------- #
def create_team(db: DbClient, *, owner: User, name: str, description: str) -> Team:
    """Create a team (appends a row) and add the owner as its first member."""
    dup = query_one(
        db,
        "SELECT count() AS c FROM teams WHERE owner_id = %(o)s AND name = %(n)s"
        " AND id NOT IN (SELECT team_id FROM deleted_teams)",
        {"o": owner.id, "n": name},
    )
    if dup["c"]:
        raise ConflictError("You already have a team with this name")

    now = utcnow()
    team = Team(id=new_id(), name=name, description=description, owner_id=owner.id, created_at=now, member_count=1)
    insert_row(db, "teams", {
        "id": team.id, "name": team.name, "description": team.description,
        "owner_id": team.owner_id, "created_at": team.created_at,
    })
    insert_row(db, "team_members", {
        "team_id": team.id, "user_id": owner.id,
        "event": MEMBER_JOINED, "seq": 1, "occurred_at": now,
    })
    return team


def delete_team(db: DbClient, *, actor: User, team_id: str) -> None:
    team = get_active_team(db, team_id)
    if team.owner_id != actor.id:
        raise PermissionDeniedError("Only the team owner can delete the team")
    insert_row(db, "deleted_teams", {"team_id": team_id, "deleted_at": utcnow()})


def list_teams_for_user(db: DbClient, *, user_id: str) -> list[Team]:
    """Every team the user belongs to, with its current member count."""
    rows = query_rows(
        db,
        """
        SELECT t.id, t.name, t.description, t.owner_id, t.created_at,
               count(m.user_id) AS member_count
        FROM teams AS t
        LEFT JOIN team_members AS m FINAL ON m.team_id = t.id AND m.event = %(joined)s
        WHERE t.id IN (
            SELECT team_id FROM team_members FINAL
            WHERE user_id = %(u)s AND event = %(joined)s
        ) AND t.id NOT IN (SELECT team_id FROM deleted_teams)
        GROUP BY t.id, t.name, t.description, t.owner_id, t.created_at
        ORDER BY t.created_at
        """,
        {"u": user_id, "joined": MEMBER_JOINED},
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
        SELECT m.user_id AS member_id,
               CASE WHEN m.user_id = %(owner)s THEN %(owner_role)s
                    WHEN r.role = %(admin_role)s THEN %(admin_role)s
                    ELSE %(member_role)s END AS role,
               m.occurred_at AS occurred_at,
               u.email AS email,
               u.full_name AS full_name
        FROM team_members AS m FINAL
        LEFT JOIN (
            SELECT user_id, membership_seq, role FROM team_member_roles FINAL WHERE team_id = %(t)s
        ) AS r ON r.user_id = m.user_id AND r.membership_seq = m.seq
        LEFT JOIN users AS u ON u.id = m.user_id
        WHERE m.team_id = %(t)s AND m.event = %(joined)s
        ORDER BY m.occurred_at
        """,
        {"t": team_id, "owner": team.owner_id, "joined": MEMBER_JOINED,
         "owner_role": ROLE_OWNER, "admin_role": ROLE_ADMIN, "member_role": ROLE_MEMBER},
    )
    members = [
        TeamMembership(
            team_id=team_id,
            user_id=r["member_id"],
            role=r["role"],
            event=MEMBER_JOINED,
            occurred_at=r["occurred_at"],
            email=r["email"],
            full_name=r["full_name"],
        )
        for r in rows
    ]
    return team, members


def add_member(db: DbClient, *, actor: User, team_id: str, email: str) -> TeamMembership:
    """Add a regular member by email (appends a 'joined' event)."""
    team = get_active_team(db, team_id)
    _require_manager(db, team=team, actor=actor)

    target = query_one(
        db, "SELECT id, email, full_name FROM users WHERE email = %(e)s LIMIT 1", {"e": email}
    )
    if target is None:
        raise NotFoundError("No user with that email")
    if is_team_member(db, user_id=target["id"], team_id=team_id):
        raise ConflictError("User is already a member")

    seq = query_one(
        db,
        "SELECT coalesce(max(seq), 0) + 1 AS next FROM team_members WHERE team_id = %(t)s AND user_id = %(u)s",
        {"t": team_id, "u": target["id"]},
    )["next"]
    now = utcnow()
    insert_row(db, "team_members", {
        "team_id": team_id, "user_id": target["id"],
        "event": MEMBER_JOINED, "seq": seq, "occurred_at": now,
    })
    return TeamMembership(
        team_id=team_id,
        user_id=target["id"],
        role=ROLE_MEMBER,
        event=MEMBER_JOINED,
        occurred_at=now,
        email=target["email"],
        full_name=target["full_name"],
    )


def update_member_role(db: DbClient, *, actor: User, team_id: str, user_id: str, role: str) -> None:
    team = get_active_team(db, team_id)
    if team.owner_id != actor.id:
        raise PermissionDeniedError("Only the team owner can change roles")
    if user_id == team.owner_id:
        raise BadRequestError("Cannot change the team owner's role")
    if role not in (ROLE_ADMIN, ROLE_MEMBER):
        raise BadRequestError("Invalid member role")
    membership = _membership(db, user_id=user_id, team_id=team_id)
    if membership is None or membership["event"] != MEMBER_JOINED:
        raise NotFoundError("User is not a member of this team")
    seq = membership["seq"]
    previous = _assigned_role(db, team_id=team_id, user_id=user_id, seq=seq)
    insert_row(db, "team_member_roles", {
        "team_id": team_id, "user_id": user_id, "membership_seq": seq, "role": role,
        "version": max(time_ns(), previous["version"] + 1 if previous else 1),
    })


def remove_member(db: DbClient, *, actor: User, team_id: str, user_id: str) -> None:
    """Remove a member (appends a 'left' event). The owner stays."""
    team = get_active_team(db, team_id)
    _require_manager(db, team=team, actor=actor)
    if user_id == team.owner_id:
        raise BadRequestError("Cannot remove the team owner")
    if not is_team_member(db, user_id=user_id, team_id=team_id):
        raise NotFoundError("User is not a member of this team")

    seq = query_one(
        db,
        "SELECT coalesce(max(seq), 0) + 1 AS next FROM team_members WHERE team_id = %(t)s AND user_id = %(u)s",
        {"t": team_id, "u": user_id},
    )["next"]
    now = utcnow()
    insert_row(db, "team_members", {
        "team_id": team_id, "user_id": user_id,
        "event": MEMBER_LEFT, "seq": seq, "occurred_at": now,
    })
