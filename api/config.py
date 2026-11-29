"""Application configuration.

All runtime knobs are read from environment variables (12-factor). Values can be
overridden by a local `.env` file (which is gitignored) or by the real
environment when running in Docker.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Collect runtime settings from the environment and the local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    # --- App -----------------------------------------------------------------
    app_name: str = "Nothing Notes"
    api_v1_prefix: str = "/api/v1"
    debug: bool = False

    # --- ClickHouse ----------------------------------------------------------
    # Defaults target a local server for no-Docker dev runs; docker-compose.yml
    # points these at the `clickhouse` service.
    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_user: str = "notes"
    clickhouse_password: str = "notes"
    clickhouse_database: str = "notes"

    # --- Auth ----------------------------------------------------------------
    # In production, set a long random value. This default is for local dev only.
    jwt_secret: str = "dev-secret-change-me-in-production"
    jwt_algorithm: str = "HS256"
    # Access tokens live for 24 hours by default.
    jwt_expire_minutes: int = 60 * 24

    # --- Private note images --------------------------------------------------
    minio_endpoint: str | None = None  # host:port, reachable only from the API
    minio_access_key: str = ""
    minio_secret_key: str = ""
    minio_bucket: str = "note-images"
    minio_secure: bool = True


@lru_cache
def get_settings() -> Settings:
    """Load settings once so the whole app uses the same configuration."""
    return Settings()


settings = get_settings()
