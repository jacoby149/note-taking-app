"""Team — a group of users, with an owner.

Teams are immutable in this API (one row per team, never updated).
"""

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Team:
    """A named workspace with an owner; its member list is tracked separately."""

    id: str
    name: str
    description: str
    owner_id: str
    created_at: datetime
    member_count: int = 0  # filled in when known (list/detail views)
