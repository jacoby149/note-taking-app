"""Team business logic: creation, listing, and owner-only membership management.

Everything is append-only (knowledge-base/ADR-2):
  * creating a team appends a `teams` row and a 'joined' membership event for
    the owner;
  * adding/removing a member appends a 'joined'/'left' event; the *latest*
    event per (team, user) — via ReplacingMergeTree + FINAL — is the state.
"""

from database import DbClient, insert_row, query_one, query_rows
from errors import BadRequestError, ConflictError, NotFoundError, PermissionDeniedError
from models import Team, TeamMembership, new_id, utcnow
from models.team_member import MEMBER_JOINED, MEMBER_LEFT, ROLE_MEMBER, ROLE_OWNER
from models.user import User


def _team_row_or_raise(db: DbClient, team_id: str) -> Team:
    row = query_one(
        db,
        "SELECT id, name, description, owner_id, created_at FROM teams WHERE id = %(id)s LIMIT 1",
        {"id": team_id},
    )
    if row is None:
        raise NotFoundError("Team not found")
    return Team(**row)


def get_membership_state(db: DbClient, *, user_id: str, team_id: str) -> str | None:
    """The latest membership event ('joined'/'left'), or None if never a member."""
    row = query_one(
        db,
        "SELECT event FROM team_members FINAL WHERE team_id = %(t)s AND user_id = %(u)s LIMIT 1",
        {"t": team_id, "u": user_id},
    )
    return row["event"] if row else None


def is_team_member(db: DbClient, *, user_id: str, team_id: str) -> bool:
    return get_membership_state(db, user_id=user_id, team_id=team_id) == MEMBER_JOINED


# --- Operations ------------------------------------------------------------- #
def create_team(db: DbClient, *, owner: User, name: str, description: str) -> Team:
    """Create a team (appends a row) and add the owner as its first member."""
    dup = query_one(
        db,
        "SELECT count() AS c FROM teams WHERE owner_id = %(o)s AND name = %(n)s",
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
        )
        GROUP BY t.id, t.name, t.description, t.owner_id, t.created_at
        ORDER BY t.created_at
        """,
        {"u": user_id, "joined": MEMBER_JOINED},
    )
    return [Team(**row) for row in rows]


def get_team_detail(db: DbClient, *, user: User, team_id: str) -> tuple[Team, list[TeamMembership]]:
    """Team plus its current members. Members only."""
    team = _team_row_or_raise(db, team_id)
    if get_membership_state(db, user_id=user.id, team_id=team_id) != MEMBER_JOINED:
        raise PermissionDeniedError("You are not a member of this team")

    rows = query_rows(
        db,
        """
        SELECT m.user_id,
               CASE WHEN m.user_id = %(owner)s THEN %(owner_role)s ELSE %(member_role)s END AS role,
               m.occurred_at,
               u.email,
               u.full_name
        FROM team_members AS m FINAL
        LEFT JOIN users AS u ON u.id = m.user_id
        WHERE m.team_id = %(t)s AND m.event = %(joined)s
        ORDER BY m.occurred_at
        """,
        {"t": team_id, "owner": team.owner_id, "joined": MEMBER_JOINED,
         "owner_role": ROLE_OWNER, "member_role": ROLE_MEMBER},
    )
    members = [
        TeamMembership(
            team_id=team_id,
            user_id=r["user_id"],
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
    """Add a member by email (appends a 'joined' event). Owner only."""
    team = _team_row_or_raise(db, team_id)
    if team.owner_id != actor.id:
        raise PermissionDeniedError("Only the team owner can add members")

    target = query_one(
        db, "SELECT id, email, full_name FROM users WHERE email = %(e)s LIMIT 1", {"e": email}
    )
    if target is None:
        raise NotFoundError("No user with that email")
    if get_membership_state(db, user_id=target["id"], team_id=team_id) == MEMBER_JOINED:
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


def remove_member(db: DbClient, *, actor: User, team_id: str, user_id: str) -> None:
    """Remove a member (appends a 'left' event). Owner only; the owner stays."""
    team = _team_row_or_raise(db, team_id)
    if team.owner_id != actor.id:
        raise PermissionDeniedError("Only the team owner can remove members")
    if user_id == team.owner_id:
        raise BadRequestError("Cannot remove the team owner")
    if get_membership_state(db, user_id=user_id, team_id=team_id) != MEMBER_JOINED:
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
