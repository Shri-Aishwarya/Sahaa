"""Compatibility entry point preserving `uvicorn backend.main:app`."""

try:
    from backend.app.main import app
except ModuleNotFoundError as exc:
    if exc.name != "backend":
        raise
    from app.main import app

__all__ = ["app"]
