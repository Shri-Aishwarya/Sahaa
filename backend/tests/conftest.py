"""Shared pytest fixtures for isolated SQLite-backed FastAPI backend testing."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    """Provide an isolated temporary SQLite database URL per test."""
    db_file = tmp_path / "sahaa_test.db"
    return f"sqlite:///{db_file.as_posix()}"


@pytest.fixture
def client(db_url: str) -> Iterator[TestClient]:
    """Provide a TestClient backed by a fresh SQLite-enabled app instance."""
    settings = Settings(storage_backend="sqlite", database_url=db_url)
    app = create_app(settings_override=settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def user_a_headers() -> dict[str, str]:
    """Authentication header for primary test user A."""
    return {"X-Dev-User-Id": "user_a"}


@pytest.fixture
def user_b_headers() -> dict[str, str]:
    """Authentication header for secondary test user B."""
    return {"X-Dev-User-Id": "user_b"}
