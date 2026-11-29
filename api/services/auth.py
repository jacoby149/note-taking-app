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

from config import settings
from database import DbClient, insert_row, query_one
from errors import AuthenticationError, ConflictError
from models import User, new_id, utcnow

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_bearer_scheme = HTTPBearer(auto_error=False)

_USER_COLUMNS = "id, email, password_hash, full_name, created_at"


def _user_from_row(row: dict) -> User:
    """Turn a database row into the account record used for authentication."""
    return User(
        id=row["id"],
        email=row["email"],
        password_hash=row["password_hash"],
        full_name=row["full_name"],
        created_at=row["created_at"],
    )


# --- Passwords -------------------------------------------------------------- #
def hash_password(password: str) -> str:
    """Create a salted bcrypt hash so we never store the password itself."""
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Check a submitted password against the saved hash without decoding it."""
    return pwd_context.verify(plain, hashed)


# --- Tokens ----------------------------------------------------------------- #
def create_access_token(user_id: str) -> str:
    """Create a signed JWT whose `sub` claim is the user id."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": user_id, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


# --- Accounts --------------------------------------------------------------- #
def register_user(db: DbClient, *, email: str, password: str, full_name: str) -> User:
    """Create an account (one append-only row). ConflictError if email is taken."""
    existing = query_one(db, f"SELECT {_USER_COLUMNS} FROM users WHERE email = %(email)s LIMIT 1", {"email": email})
    if existing is not None:
        raise ConflictError("Email already registered")

    user = User(id=new_id(), email=email, password_hash=hash_password(password), full_name=full_name, created_at=utcnow())
    insert_row(db, "users", {
        "id": user.id,
        "email": user.email,
        "password_hash": user.password_hash,
        "full_name": user.full_name,
        "created_at": user.created_at,
    })
    return user


def authenticate_user(db: DbClient, *, email: str, password: str) -> User | None:
    """Return the user if the credentials are valid, otherwise None."""
    row = query_one(db, f"SELECT {_USER_COLUMNS} FROM users WHERE email = %(email)s LIMIT 1", {"email": email})
    if row is None or not verify_password(password, row["password_hash"]):
        return None
    return _user_from_row(row)


# --- Request authentication ------------------------------------------------- #
def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    db: DbClient,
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

    row = query_one(db, f"SELECT {_USER_COLUMNS} FROM users WHERE id = %(id)s LIMIT 1", {"id": sub})
    if row is None:
        raise AuthenticationError()
    return _user_from_row(row)


CurrentUser = Annotated[User, Depends(get_current_user)]
