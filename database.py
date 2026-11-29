"""Database engine, session factory, and the declarative base.

The engine is built from `settings.database_url`. The same ORM works against
Postgres (production/Docker) and SQLite (tests), which is what lets the test
suite run with no external services.
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models (see `models/`)."""


def _make_engine(url: str):
    # SQLite (used by tests / local no-docker runs) needs this flag so sessions
    # can be used across threads (e.g. FastAPI's test client).
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency that yields a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Convenience shortcut for use in route signatures.
DbSession = Annotated[Session, Depends(get_db)]


def init_db() -> None:
    """Create tables that don't exist yet.

    NOTE: this is a greenfield shortcut. It creates tables but does NOT manage
    schema *evolution*. The plan is to adopt Alembic for migrations (see the
    knowledge base, ADR-2).
    """
    import models  # noqa: F401  — importing registers the models on Base.metadata

    Base.metadata.create_all(bind=engine)
