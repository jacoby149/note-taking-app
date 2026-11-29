"""Pydantic v2 schemas — the public contract of the API.

`*In` models validate incoming request bodies/queries.
`*Out` models serialize domain objects into responses.
"""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field

# --------------------------------------------------------------------------- #
# Auth / User
# --------------------------------------------------------------------------- #


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserRegisterResponse(UserOut):
    """Returned on registration: the user plus a ready-to-use token."""

    access_token: str
    token_type: str = "bearer"


# --------------------------------------------------------------------------- #
# Teams
# --------------------------------------------------------------------------- #


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    owner_id: int
    created_at: datetime
    # Computed at the router (len of memberships); not an ORM attribute.
    member_count: int


class TeamDetailOut(TeamOut):
    members: list["MemberOut"]


class MemberCreate(BaseModel):
    email: EmailStr


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: str


# --------------------------------------------------------------------------- #
# Notes
# --------------------------------------------------------------------------- #


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(default="")
    # Optional: omit / null for a personal note; set to share with that team.
    team_id: int | None = None


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None)


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    team_id: int | None
    created_by: int
    created_at: datetime
    updated_at: datetime
