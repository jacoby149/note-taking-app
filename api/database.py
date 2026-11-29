"""ClickHouse access layer, built on the official clickhouse-connect client.

ClickHouse is append-only: this application never UPDATEs or DELETEs a row.
Every change is recorded as a new row (an event / a note revision), and current
state is derived at query time with `ReplacingMergeTree` + `FINAL` — see
`db/schema.sql` and knowledge-base/02-architecture.md.
"""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from clickhouse_connect import get_client as _ch_get_client
from clickhouse_connect.driver import Client
from fastapi import Depends

from config import settings

logger = logging.getLogger("port_of_spain")

SCHEMA_PATH = Path(__file__).parent / "db" / "schema.sql"

_client: Client | None = None


def get_client() -> Client:
    """The shared, long-lived ClickHouse client (created once per process)."""
    global _client
    if _client is None:
        _client = _ch_get_client(
            host=settings.clickhouse_host,
            port=settings.clickhouse_port,
            username=settings.clickhouse_user,
            password=settings.clickhouse_password,
            database=settings.clickhouse_database,
        )
    return _client


def get_db() -> Iterator[Client]:
    """FastAPI dependency: the shared client (stateless per request, do not
    close it — it is reused for the life of the process)."""
    yield get_client()


# Convenience shortcut for use in route signatures.
DbClient = Annotated[Client, Depends(get_db)]


# --- Small query helpers ------------------------------------------------------ #
def query_rows(db: Client, sql: str, parameters: dict | None = None) -> list[dict]:
    """Run a SELECT and return rows as dicts keyed by column name."""
    result = db.query(sql, parameters=parameters or {})
    return [dict(zip(result.column_names, row)) for row in result.result_rows]


def query_one(db: Client, sql: str, parameters: dict | None = None) -> dict | None:
    rows = query_rows(db, sql, parameters)
    return rows[0] if rows else None


def insert_row(db: Client, table: str, record: dict) -> None:
    """Append one row. The only kind of write this app ever does."""
    column_names = list(record.keys())
    db.insert(table, data=[tuple(record.values())], column_names=column_names)


# --- Schema management --------------------------------------------------------- #
def _strip_sql_comment(line: str) -> str:
    """Remove a `-- ...` comment from a line (whole-line or inline).

    Safe for db/schema.sql, whose string literals never contain `--`.
    """
    idx = line.find("--")
    return line if idx == -1 else line[:idx]


def schema_statements() -> list[str]:
    """The DDL statements from db/schema.sql (each idempotent: IF NOT EXISTS).

    Comments are stripped BEFORE splitting on ';' so a ';' inside a comment
    can never break a statement apart.
    """
    text = SCHEMA_PATH.read_text()
    code = "\n".join(_strip_sql_comment(line).rstrip() for line in text.splitlines())
    return [statement.strip() for statement in code.split(";") if statement.strip()]


def init_db() -> None:
    """Ensure the database and tables exist (idempotent)."""
    db = get_client()
    database = settings.clickhouse_database
    existing = db.query(
        "SELECT count() FROM system.databases WHERE database = %(database)s",
        parameters={"database": database},
    )
    if not existing.result_rows[0][0]:
        logger.info("Creating ClickHouse database %r", database)
        db.command(f"CREATE DATABASE {database}")
    for statement in schema_statements():
        db.command(statement)
