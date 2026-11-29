"""FastAPI application entry point.

Run locally (with Docker):  docker compose up --build
Run the app directly:        uvicorn main:app --reload
"""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from config import settings
from database import get_client, init_db
from errors import AppError
from routes import api_router

__version__ = "0.1.0"

logger = logging.getLogger("nothing_notes")


def _wait_for_db(tries: int = 15, delay: float = 1.0) -> None:
    """Wait for ClickHouse to accept connections.

    In Docker the ClickHouse service may take a moment to be ready even with a
    healthcheck, so we retry briefly instead of failing the whole boot.
    """
    client = get_client()
    last_exc: Exception | None = None
    for attempt in range(1, tries + 1):
        try:
            client.ping()
            return
        except Exception as exc:  # noqa: BLE001 - retry on any connection error
            last_exc = exc
            logger.warning("Database not ready (attempt %d/%d): %s", attempt, tries, exc)
            time.sleep(delay)
    raise RuntimeError(f"Could not connect to the database: {last_exc}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Prepare the database before the app starts handling requests."""
    # Startup: make sure we can reach the DB, then ensure tables exist.
    _wait_for_db()
    init_db()
    yield
    # Shutdown: nothing to clean up (stateless app).


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description="Nothing Notes — git for notes: an append-only, team note-taking API where every edit and deletion stays in the revision log.",
    lifespan=lifespan,
)

app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/healthz", tags=["ops"])
def healthz() -> dict:
    """Liveness probe (no auth)."""
    return {"status": "ok"}


@app.exception_handler(AppError)
async def domain_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Map expected domain errors (raised by services) to their HTTP responses."""
    return JSONResponse(
        status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Turn any unexpected error into a clean JSON 500 (no stack traces)."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})
