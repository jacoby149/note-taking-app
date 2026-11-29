"""Shared pytest fixtures.

The whole suite runs against a single in-memory SQLite database, so it needs no
Docker or external Postgres. The app is pointed at `sqlite://` *before* it is
imported, and the request DB session is overridden to use a shared
`StaticPool` engine (one connection, so every session sees the same data).
"""

import os

# Force a self-contained database for the test run, before the app is imported.
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture(autouse=True)
def _db():
    """Fresh schema for every test, torn down afterwards."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    """A TestClient whose `get_db` dependency is routed to the test database."""

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def auth_headers_factory(client):
    """Build a Bearer-token header dict by registering a fresh user."""

    def _make(email="user@example.com", password="password123", full_name="User"):
        r = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
        )
        assert r.status_code == 201, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _make
