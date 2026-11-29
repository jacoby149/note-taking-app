"""Auth endpoints: register, login, and the current-user profile."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (
    CurrentUser,
    create_access_token,
    get_db,
    hash_password,
    verify_password,
)
from ..models import User
from ..schemas import Token, UserCreate, UserLogin, UserOut, UserRegisterResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRegisterResponse, status_code=201)
def register(body: UserCreate, db: Session = Depends(get_db)):
    """Create an account. Returns the new user plus a ready-to-use JWT."""
    exists = db.scalar(select(User).where(User.email == body.email))
    if exists:
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        full_name=body.full_name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    data = UserOut.model_validate(user).model_dump()
    return UserRegisterResponse(**data, access_token=create_access_token(user.id))


@router.post("/login", response_model=Token)
def login(body: UserLogin, db: Session = Depends(get_db)):
    """Exchange credentials for a JWT. Returns 401 on any mismatch."""
    user = db.scalar(select(User).where(User.email == body.email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return Token(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    """Return the authenticated user's profile."""
    return user
