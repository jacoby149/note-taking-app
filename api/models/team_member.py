"""TeamMembership — the current state of a (team, user) membership.

Backed by the append-only `team_members` event log: every add/remove inserts a
new event row ('joined' / 'left'); the latest event (max seq) is the current
state, materialized here.
"""

from dataclasses import dataclass
from datetime import datetime

MEMBER_JOINED = "joined"
MEMBER_LEFT = "left"

ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"


@dataclass
class TeamMembership:
    """Show who belongs to a team and what role they have there."""

    team_id: str
    user_id: str
    role: str  # ROLE_OWNER | ROLE_ADMIN | ROLE_MEMBER
    event: str  # the latest event that produced this state ('joined' here)
    occurred_at: datetime
    email: str = ""
    full_name: str = ""

    @property
    def id(self) -> str:
        """The member's user id — what the API presents as the member id."""
        return self.user_id
