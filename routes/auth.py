"""Auth routes: register, login, current-user profile."""

from fastapi import APIRouter

from database import DbSession
from errors import AuthenticationError
from schemas import Token, UserCreate, UserLogin, UserOut, UserRegisterResponse
from services import auth as auth_service
from services.auth import CurrentUser, create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRegisterResponse, status_code=201)
def register(body: UserCreate, db: DbSession):
    """Create an account. Returns the new user plus a ready-to-use JWT."""
    user = auth_service.register_user(
        db, email=body.email, password=body.password, full_name=body.full_name
    )
    data = UserOut.model_validate(user).model_dump()
    return UserRegisterResponse(**data, access_token=create_access_token(user.id))


@router.post("/login", response_model=Token)
def login(body: UserLogin, db: DbSession):
    """Exchange credentials for a JWT."""
    user = auth_service.authenticate_user(db, email=body.email, password=body.password)
    if user is None:
        raise AuthenticationError("Invalid email or password")
    return Token(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    """Return the authenticated user's profile."""
    return user
