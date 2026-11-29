"""Schemas for the note endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(default="")
    # Optional: omit / null for a personal note; set to share with that team.
    team_id: str | None = None


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None)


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
