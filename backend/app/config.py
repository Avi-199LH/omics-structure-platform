"""Application configuration.

Every tunable value is read from the environment, never hard-coded, so the same
image runs in development, test and deployment. Nothing here is a secret today
(all our data sources are public and keyless), but the mechanism is in place so
that if a credentialled source is ever added, it arrives through the environment
and never through the frontend.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Application ---
    app_name: str = "Omics Structure Platform"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"

    # --- Database ---
    # SQLite by default: a single file, no server, nothing to install. That
    # is what makes `uvicorn app.main:app` work on a fresh laptop.
    #
    # Set DATABASE_URL to a PostgreSQL URL for a real deployment, which is
    # what docker-compose does. The schema is identical either way; see
    # app/models/types.py.
    database_url: str = "sqlite:///./omics_platform.db"

    # --- Cache / queue ---
    # Optional. Empty means "cache in memory", which is all a laptop needs.
    # docker-compose sets REDIS_URL. It is not on by default because every
    # lookup would first wait several seconds for a server that is not there.
    redis_url: str = ""

    # --- CORS ---
    # The frontend dev server. In production the frontend is served by the same
    # origin, so this list is normally empty.
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # --- External API behaviour ---
    # A descriptive, non-identifying User-Agent. We deliberately do not put any
    # personal contact detail here.
    http_user_agent: str = "OmicsStructurePlatform/0.1 (academic research tool)"
    http_timeout_seconds: float = 30.0
    http_max_retries: int = 3
    http_backoff_base_seconds: float = 0.5

    # Cache lifetimes, in seconds. KEGG background data changes on the order of
    # days, so a 24 hour cache is both polite to KEGG and accurate enough.
    cache_ttl_reference_data: int = 24 * 60 * 60
    cache_ttl_entity: int = 6 * 60 * 60
    cache_ttl_short: int = 15 * 60

    # --- Docking ---
    vina_binary_path: str = "/usr/local/bin/vina"
    docking_max_exhaustiveness: int = 32
    docking_max_box_size_angstrom: float = 30.0
    docking_timeout_seconds: int = 3600

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Cached so the environment is parsed once per process."""
    return Settings()
