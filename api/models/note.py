"""NoteRevision — one row of the append-only note revision log.

A note's *current state* is its latest revision; its *history* is the list of
all revisions, oldest first. Both are the same dataclass — the API just
projects different fields.

The `deleted` event is a tombstone: the note disappears from live views, but
its full revision history remains available (the audit trail).
"""

from dataclasses import dataclass
from datetime import datetime

NOTE_CREATED = "created"
NOTE_UPDATED = "updated"
NOTE_DELETED = "deleted"


@dataclass
class NoteRevision:
    """One saved version of a note, including deletion events kept for history."""

    id: str
    revision: int
    event: str  # NOTE_CREATED | NOTE_UPDATED | NOTE_DELETED
    title: str
    content: str
    team_id: str | None  # None = personal note
    created_by: str
    created_at: datetime  # immutable — when the note first existed
    occurred_at: datetime  # when this revision happened
    actor_id: str | None = None
    base_revision: int | None = None
    merge_revision: int | None = None
    created_by_name: str | None = None  # resolved for authorized history reads
    actor_name: str | None = None

    @property
    def updated_at(self) -> datetime:
        """Current-state views expose the latest revision's time as updated_at."""
        return self.occurred_at

    @property
    def is_deleted(self) -> bool:
        """Tell live views whether this revision marks the note as deleted."""
        return self.event == NOTE_DELETED
