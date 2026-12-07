"""Tests for root and v1 health endpoints and configuration defaults."""

from fastapi.testclient import TestClient

from backend.app.core.config import Settings, get_settings
from backend.app.main import app
from backend.main import app as compat_app

client = TestClient(app)


def test_root_returns_welcome_payload() -> None:
    """GET / returns the expected Sahaa welcome payload."""
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to Sahaa!",
        "project": "Sahaa - AI Companion",
        "status": "running",
    }


def test_v1_health_returns_ok_payload() -> None:
    """GET /api/v1/health returns the expected v1 health payload."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Sahaa Backend",
        "version": "0.1.0",
    }


def test_compatibility_entrypoint_exposes_same_app() -> None:
    """backend.main:app exposes the same application as backend.app.main:app."""
    assert compat_app is app
    compat_client = TestClient(compat_app)
    assert compat_client.get("/api/v1/health").status_code == 200


def test_settings_env_override(monkeypatch) -> None:
    """Settings respects SAHAA_ environment variable overrides."""
    get_settings.cache_clear()
    try:
        monkeypatch.setenv("SAHAA_ENVIRONMENT", "staging")
        monkeypatch.setenv("SAHAA_DEBUG", "true")
        settings = Settings()
        assert settings.environment == "staging"
        assert settings.debug is True
        assert settings.api_v1_prefix == "/api/v1"
    finally:
        get_settings.cache_clear()
