"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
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
    # Browser origins allowed to call the API (the Expo web dev server by default).
    # Native apps do not send Origin and are unaffected. JSON list in the env var.
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:8081", "http://127.0.0.1:8081"]
    )

    memory_extraction_enabled: bool = True
    memory_extraction_max_candidates: int = Field(default=5, ge=1, le=10)

    # Conversation storage. Enabling it creates the `conversations` and `turns`
    # tables in the SQLite database on startup (additive; existing data is not
    # touched). Off by default so an existing local database is only changed
    # when someone opts in.
    conversation_storage_enabled: bool = False
    conversation_history_turns: int = Field(default=20, ge=2, le=100)
    conversation_max_message_chars: int = Field(default=2000, ge=1, le=8000)

    # Conversational AI provider. "stub" returns clearly labelled placeholder
    # replies for local development without credentials; it is not AI.
    # "gemini" calls the Gemini Developer API from the server; the key never
    # leaves the backend. The model name must be set explicitly.
    ai_provider: Literal["stub", "gemini"] = "stub"
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    ai_max_output_tokens: int = Field(default=1024, ge=64, le=8192)
    ai_temperature: float = Field(default=0.7, ge=0.0, le=2.0)

    # Speech-to-text (voice input). "none": not connected; the app can record
    # and play back audio but cannot transcribe it, and says so. "gemini":
    # sends the recording to the Gemini Developer API from the server (same key
    # as the conversation model; SAHAA_STT_MODEL overrides the model). Audio is
    # processed in memory and never stored or logged.
    stt_provider: Literal["none", "gemini"] = "none"
    stt_model: str | None = None
    stt_max_audio_bytes: int = Field(default=5_000_000, ge=1_000, le=20_000_000)
    # Enforced by the app's recorder (the server cannot measure duration
    # without decoding audio); reported to clients via /speech/capabilities.
    voice_max_recording_seconds: int = Field(default=60, ge=5, le=300)

    # DEVELOPMENT ONLY. With the stub provider (no AI), ending a conversation
    # creates one clearly labelled TEST suggestion that copies a sentence the
    # user actually typed, so the review/approve flow can be exercised without
    # a key. Never allowed with a real AI provider or outside development.
    dev_simulated_memories: bool = False

    @model_validator(mode="after")
    def _check_dev_simulated_memories(self) -> "Settings":
        if self.dev_simulated_memories and (
            self.ai_provider != "stub" or self.environment != "development"
        ):
            raise ValueError(
                "SAHAA_DEV_SIMULATED_MEMORIES requires SAHAA_AI_PROVIDER=stub and "
                "SAHAA_ENVIRONMENT=development."
            )
        return self

    def resolved_database_path(self) -> Path | Literal[":memory:"]:
        """Return the resolved SQLite filesystem path or ':memory:'."""
        return resolve_sqlite_database_path(self.database_url)


@lru_cache
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()
