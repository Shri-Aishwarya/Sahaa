"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SQLITE_PATH = REPO_ROOT / "backend" / "data" / "sahaa.db"


def resolve_sqlite_database_path(database_url: str) -> Path | Literal[":memory:"]:
    """Parse a sqlite URL or file path into a resolved Path or ':memory:'."""
    raw = database_url.strip()
    if raw in {":memory:", "sqlite:///:memory:"}:
        return ":memory:"

    if raw.startswith("sqlite:///"):
        path_part = raw.removeprefix("sqlite:///")
    elif raw.startswith("sqlite://"):
        path_part = raw.removeprefix("sqlite://")
    else:
        path_part = raw

    candidate = Path(path_part)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    return candidate.resolve()


class Settings(BaseSettings):
    """Backend runtime settings with environment-variable overrides."""

    model_config = SettingsConfigDict(
        env_prefix="SAHAA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_title: str = "Sahaa API"
    app_description: str = "Backend services for the Sahaa AI Companion"
    app_version: str = "0.1.0"
    project_name: str = "Sahaa - AI Companion"
    service_name: str = "Sahaa Backend"
    api_v1_prefix: str = "/api/v1"
    environment: str = "development"
    debug: bool = False

    # Local-development authentication and persistent storage configuration
    auth_mode: Literal["dev_header"] = "dev_header"
    storage_backend: Literal["sqlite", "in_memory"] = "sqlite"
    database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"

    # Memory grounding and retrieval defaults (Pillar 2)
    memory_min_confidence: float = Field(default=0.70, ge=0.0, le=1.0)
    memory_default_limit: int = Field(default=20, ge=1, le=50)
    memory_max_context_items: int = Field(default=8, ge=1, le=20)

    def resolved_database_path(self) -> Path | Literal[":memory:"]:
        """Return the resolved SQLite filesystem path or ':memory:'."""
        return resolve_sqlite_database_path(self.database_url)


@lru_cache
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()
