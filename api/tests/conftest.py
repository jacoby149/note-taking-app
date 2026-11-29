"""Shared pytest fixtures.

The suite runs against a real ClickHouse server (started by Docker Compose),
using its own `notes_test` database so it never touches the app's `notes` db.
A fresh schema is created before every test, so tests are isolated.

    docker compose up -d clickhouse
    pytest
"""

import os

# Point the app at the local ClickHouse. Values match docker-compose.yml.
os.environ.setdefault("CLICKHOUSE_HOST", "localhost")
os.environ.setdefault("CLICKHOUSE_PORT", "8123")
os.environ.setdefault("CLICKHOUSE_USER", "notes")
os.environ.setdefault("CLICKHOUSE_PASSWORD", "notes")
os.environ.setdefault("CLICKHOUSE_DATABASE", "notes")

import threading

import pytest
from clickhouse_connect import get_client
from fastapi.testclient import TestClient

import database as db_mod
from database import get_db
from main import app

TEST_DATABASE = "notes_test"


@pytest.fixture(scope="session")
def _ch():
    """A client bound to the test database (created once per session)."""
    host = os.environ["CLICKHOUSE_HOST"]
    port = int(os.environ["CLICKHOUSE_PORT"])
    user = os.environ["CLICKHOUSE_USER"]
    password = os.environ["CLICKHOUSE_PASSWORD"]

    admin = get_client(host=host, port=port, username=user, password=password, database="system")
    admin.command(f"CREATE DATABASE IF NOT EXISTS {TEST_DATABASE}")

    test_client = get_client(
        host=host, port=port, username=user, password=password, database=TEST_DATABASE
    )
    yield test_client
    admin.command(f"DROP DATABASE IF EXISTS {TEST_DATABASE}")


@pytest.fixture(autouse=True)
def _fresh_schema(_ch):
    """Drop + recreate the schema so every test starts from a clean state."""
    for table in ("notes", "deleted_teams", "team_member_roles", "team_members", "teams", "users"):
        _ch.command(f"DROP TABLE IF EXISTS {table}")
    for statement in db_mod.schema_statements():
        _ch.command(statement)
    yield


@pytest.fixture
def client(_ch):
    """A TestClient whose `get_db` dependency is routed to the test database.

    The override hands out a thread-local, sessionless client, like production.
    """
    tl = threading.local()
    host = os.environ["CLICKHOUSE_HOST"]
    port = int(os.environ["CLICKHOUSE_PORT"])
    user = os.environ["CLICKHOUSE_USER"]
    password = os.environ["CLICKHOUSE_PASSWORD"]

    def override_get_db():
        """Keep app requests on the test database, with one client per worker."""
        c = getattr(tl, "client", None)
        if c is None:
            c = get_client(host=host, port=port, username=user, password=password, database=TEST_DATABASE, autogenerate_session_id=False)
            tl.client = c
        yield c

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
        """Register one test user and return headers for their future requests."""
        r = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
        )
        assert r.status_code == 201, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return _make
