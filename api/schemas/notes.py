"""Schemas for the note endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NoteCreate(BaseModel):
    """The first version of a note, personal unless a team is chosen."""

    title: str = Field(min_length=1, max_length=255)
    content: str = Field(default="")
    # Optional: omit / null for a personal note; set to share with that team.
    team_id: str | None = None


class NoteUpdate(BaseModel):
    """An edit that can start from an older version or record a second merge source."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None)
    base_revision: int | None = Field(default=None, ge=1, le=2**63 - 1)
    merge_revision: int | None = Field(default=None, ge=1, le=2**63 - 1)


class NoteOut(BaseModel):
    """A note's current state (its latest revision)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    content: str
    team_id: str | None
    created_by: str
    created_at: datetime
    updated_at: datetime


class NoteRevisionOut(BaseModel):
    """One entry of a note's full revision history (the audit trail)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    revision: int
    event: str  # 'created' | 'updated' | 'deleted'
    title: str
    content: str
    team_id: str | None
    created_by: str
    created_at: datetime
    occurred_at: datetime
    created_by_name: str | None
    actor_id: str | None
    actor_name: str | None
    base_revision: int | None
    merge_revision: int | None
