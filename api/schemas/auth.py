"""Schemas for the auth endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    """The email, password, and display name needed to create an account."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)


class UserLogin(BaseModel):
    """The credentials a caller submits in exchange for an access token."""

    email: EmailStr
    password: str


class UserOut(BaseModel):
    """The account profile the API can return without exposing its password hash."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    created_at: datetime


class Token(BaseModel):
    """A signed access token and how to send it on later requests."""

    access_token: str
    token_type: str = "bearer"


class UserRegisterResponse(UserOut):
    """Returned on registration: the user plus a ready-to-use token."""

    access_token: str
    token_type: str = "bearer"
