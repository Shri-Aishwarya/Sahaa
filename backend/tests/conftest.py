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


def _settings_for(backend: str, db_url: str) -> Settings:
    if backend == "sqlite_file":
        return Settings(storage_backend="sqlite", database_url=db_url)
    if backend == "sqlite_memory":
        return Settings(storage_backend="sqlite", database_url=":memory:")
    return Settings(storage_backend="in_memory")


STORAGE_BACKENDS = ["sqlite_file", "sqlite_memory", "in_memory"]


@pytest.fixture(params=STORAGE_BACKENDS)
def client(request: pytest.FixtureRequest, db_url: str) -> Iterator[TestClient]:
    """TestClient on a fresh app, run once per storage backend.

    Server exceptions are re-raised, so an unexpected error fails the test loudly.
    """
    app = create_app(settings_override=_settings_for(request.param, db_url))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(params=STORAGE_BACKENDS)
def any_client(request: pytest.FixtureRequest, db_url: str) -> Iterator[TestClient]:
    """TestClient run once per storage backend, to check they share one API contract.

    - sqlite_file: SQLite on a temporary file (the default runtime backend)
    - sqlite_memory: SQLite with database_url=":memory:" (single shared connection)
    - in_memory: the Python dict repositories (lock + snapshot transactions)

    Server exceptions are returned as responses (not re-raised) so tests can
    assert on the 500 status and error envelope a real client would see.
    """
    app = create_app(settings_override=_settings_for(request.param, db_url))
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def user_a_headers() -> dict[str, str]:
    """Authentication header for primary test user A."""
    return {"X-Dev-User-Id": "user_a"}


@pytest.fixture
def user_b_headers() -> dict[str, str]:
    """Authentication header for secondary test user B."""
    return {"X-Dev-User-Id": "user_b"}
