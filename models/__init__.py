"""Domain models (plain dataclasses) for the append-only ClickHouse backend.

There is no ORM here: ClickHouse is a columnar, append-only store, so services
issue explicit SQL through the official clickhouse-connect client (see
`database.py`) and shape the results into these dataclasses. This keeps the
models folder where you'd expect it — the domain's types — without pretending
a row-store ORM fits a column store.
"""

import uuid
from datetime import datetime, timezone

from models.note import NoteRevision
from models.team import Team
from models.team_member import TeamMembership
from models.user import User

__all__ = ["User", "Team", "TeamMembership", "NoteRevision", "new_id", "utcnow"]


def new_id() -> str:
    """A fresh, app-generated entity id (UUIDv4 as string)."""
    return str(uuid.uuid4())


def utcnow() -> datetime:
    """Aware UTC now — stored as-is in DateTime64(3, 'UTC') columns."""
    return datetime.now(timezone.utc)
