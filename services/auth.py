"""Authentication: password hashing, JWT lifecycle, registration and login.

Also exposes `get_current_user`, the FastAPI dependency that every protected
route uses, and the `CurrentUser` shortcut type for route signatures.
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from database import DbSession
from errors import AuthenticationError, ConflictError
from models import User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_bearer_scheme = HTTPBearer(auto_error=False)


# --- Passwords -------------------------------------------------------------- #
def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# --- Tokens ----------------------------------------------------------------- #
def create_access_token(user_id: int) -> str:
    """Create a signed JWT whose `sub` claim is the user id."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


# --- Accounts --------------------------------------------------------------- #
def register_user(db: Session, *, email: str, password: str, full_name: str) -> User:
    """Create an account. Raises ConflictError if the email is already taken."""
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise ConflictError("Email already registered")

    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, *, email: str, password: str) -> User | None:
    """Return the user if the credentials are valid, otherwise None."""
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user


# --- Request authentication ------------------------------------------------- #
def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    db: DbSession,
) -> User:
    """Resolve the authenticated user from the Bearer token.

    Raises AuthenticationError (→ 401) on any failure: missing header, bad
    signature, expired token, or unknown user.
    """
    if credentials is None:
        raise AuthenticationError()
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError:
        raise AuthenticationError()

    sub = payload.get("sub")
    if sub is None:
        raise AuthenticationError()
    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise AuthenticationError()

    user = db.get(User, user_id)
    if user is None:
        raise AuthenticationError()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
