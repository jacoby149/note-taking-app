"""Authentication and authorization helpers.

- Password hashing (bcrypt via passlib)
- JWT creation / verification
- `get_current_user` FastAPI dependency (stateless bearer-token auth)
- The single place that decides whether a user may touch a note / team
  (the access-control logic from knowledge-base ADR-1)
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import Note, TeamMember, User

# --- Password hashing ------------------------------------------------------- #
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# --- JWT -------------------------------------------------------------------- #
def create_access_token(user_id: int) -> str:
    """Create a signed JWT whose `sub` claim is the user id."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Resolve the authenticated user from the Bearer token, or 401."""
    if credentials is None:
        raise _unauthorized()
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError:
        raise _unauthorized()

    sub = payload.get("sub")
    if sub is None:
        raise _unauthorized()
    try:
        user_id = int(sub)
    except ValueError:
        raise _unauthorized()

    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


# --- Authorization helpers (ADR-1: the sharing model) ----------------------- #
CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[Session, Depends(get_db)]


def get_team_membership(
    db: Session, user: User, team_id: int
) -> TeamMember | None:
    """Return the user's membership row for a team, or None if not a member."""
    return db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id,
            TeamMember.user_id == user.id,
        )
    )


def is_team_member(db: Session, user: User, team_id: int) -> bool:
    return get_team_membership(db, user, team_id) is not None


def is_team_owner(db: Session, user: User, team_id: int) -> bool:
    membership = get_team_membership(db, user, team_id)
    return membership is not None and membership.role == "owner"


def can_access_note(db: Session, user: User, note: Note) -> bool:
    """A user can access a note if they created it, or (for team notes) if they
    are a member of the note's team. Personal notes are creator-only."""
    if note.created_by == user.id:
        return True
    if note.team_id is None:
        return False
    return is_team_member(db, user, note.team_id)
