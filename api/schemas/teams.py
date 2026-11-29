"""Schemas for the team endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class MemberCreate(BaseModel):
    """Identify an existing account to add to a team by email."""

    email: EmailStr


class MemberRoleUpdate(BaseModel):
    """Promote or demote a member without changing the team's owner."""

    role: Literal["admin", "member"]


class MemberOut(BaseModel):
    """The member profile and role shown on the team roster."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    role: Literal["owner", "admin", "member"]


class TeamCreate(BaseModel):
    """Name a new team and optionally describe what it's for."""

    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)


class TeamOut(BaseModel):
    """The team summary, including who owns it and how many people belong to it."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    owner_id: str
    created_at: datetime
    member_count: int


class TeamDetailOut(TeamOut):
    """The team summary with its current roster included."""

    members: list[MemberOut]
