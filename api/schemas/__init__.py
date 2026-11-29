"""Pydantic v2 schemas — the public contract of the API.

`*Create`/`*Login` models validate incoming request bodies.
`*Out` models serialize domain objects into responses.
"""

from schemas.auth import Token, UserCreate, UserLogin, UserOut, UserRegisterResponse
from schemas.notes import NoteCreate, NoteOut, NoteRevisionOut, NoteUpdate
from schemas.teams import (
    MemberCreate,
    MemberOut,
    MemberRoleUpdate,
    TeamCreate,
    TeamDetailOut,
    TeamOut,
)

__all__ = [
    "Token",
    "UserCreate",
    "UserLogin",
    "UserOut",
    "UserRegisterResponse",
    "NoteCreate",
    "NoteOut",
    "NoteRevisionOut",
    "NoteUpdate",
    "MemberCreate",
    "MemberOut",
    "MemberRoleUpdate",
    "TeamCreate",
    "TeamDetailOut",
    "TeamOut",
]
