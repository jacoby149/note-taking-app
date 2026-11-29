"""Application configuration.

All runtime knobs are read from environment variables (12-factor). Values can be
overridden by a local `.env` file (which is gitignored) or by the real
environment when running in Docker.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    # --- App -----------------------------------------------------------------
    app_name: str = "Port of Spain Notes"
    api_v1_prefix: str = "/api/v1"
    debug: bool = False

    # --- Database ------------------------------------------------------------
    # Default points at the `db` service defined in docker-compose.yml.
    # Override to `sqlite:///./dev.db` for a no-Docker local run.
    database_url: str = "postgresql+psycopg://notes:notes@db:5432/notes"

    # --- Auth ----------------------------------------------------------------
    # In production, set a long random value. This default is for local dev only.
    jwt_secret: str = "dev-secret-change-me-in-production"
    jwt_algorithm: str = "HS256"
    # Access tokens live for 24 hours by default.
    jwt_expire_minutes: int = 60 * 24


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
