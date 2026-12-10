"""SQLite concurrency, error envelope, dev-auth guard and restart persistence tests."""

from pathlib import Path
import threading

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import Settings
from backend.app.db.sqlite import SQLiteDatabase
from backend.app.main import create_app

A = {"X-Dev-User-Id": "user_a"}
_USER_ROW = (
    "INSERT INTO users VALUES "
    "(?, 'n', NULL, 'ta-IN', 'standard', 'tanglish', 1.0, 'v', '{}', '{}', 0, 't', 't')"
)


def _run_concurrent_transactions(db: SQLiteDatabase, workers: int = 4) -> list[str]:
    """Open `workers` read-then-write transactions that overlap in time."""
    errors: list[str] = []
    ready = threading.Barrier(workers, timeout=10)

    def work(i: int) -> None:
        try:
            ready.wait()
            with db.transaction() as conn:
                conn.execute("SELECT COUNT(*) FROM users").fetchone()
                conn.execute(_USER_ROW, (f"u{i}",))
        except Exception as exc:  # collected, asserted below
            errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=work, args=(i,)) for i in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return errors


@pytest.mark.parametrize("target", ["memory", "file"])
def test_concurrent_transactions_from_threads_all_commit(tmp_path: Path, target: str) -> None:
    """Regression (:memory:): a second thread's BEGIN failed on the shared connection.

    For file databases this also covers BEGIN IMMEDIATE: overlapping deferred
    read-then-write transactions can fail with "database is locked".
    """
    db = SQLiteDatabase(":memory:" if target == "memory" else tmp_path / "threads.db")
    db.initialize()
    try:
        errors = _run_concurrent_transactions(db)
        assert errors == []
        with db.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 4
    finally:
        db.close()


def test_memory_database_is_empty_after_close() -> None:
    """Documented limitation: a :memory: database does not survive close()."""
    db = SQLiteDatabase(":memory:")
    db.initialize()
    with db.transaction() as conn:
        conn.execute(_USER_ROW, ("u1",))
    db.close()
    db.initialize()
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    db.close()


def test_unhandled_error_returns_envelope_without_internal_details() -> None:
    """Regression: unexpected exceptions returned plain-text 500s."""
    app = create_app(settings_override=Settings(storage_backend="in_memory"))

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("SELECT secret FROM memories")

    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get("/boom", headers={"X-Request-ID": "req_test"})

    assert resp.status_code == 500
    assert resp.json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "An unexpected server error occurred.",
            "details": {},
            "request_id": "req_test",
        }
    }


def test_missing_body_field_returns_documented_validation_envelope() -> None:
    """Regression: request validation returned FastAPI's 422 {"detail": ...}."""
    app = create_app(settings_override=Settings(storage_backend="in_memory"))
    with TestClient(app) as client:
        resp = client.post("/api/v1/memories", headers=A, json={"title": "only a title"})

    assert resp.status_code == 400
    error = resp.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    missing = {tuple(entry["loc"]) for entry in error["details"]["errors"]}
    assert {("body", "category"), ("body", "content_ta")} <= missing
    assert "detail" not in resp.json()


@pytest.mark.parametrize("environment", ["production", "staging", "prod", ""])
def test_dev_header_auth_refuses_to_start_outside_development(environment: str) -> None:
    """X-Dev-User-Id trusts the caller, so the app must not build in a deployed environment."""
    with pytest.raises(RuntimeError, match="dev_header"):
        create_app(settings_override=Settings(environment=environment, storage_backend="in_memory"))


@pytest.mark.parametrize("environment", ["development", "test", "Development"])
def test_dev_header_auth_allowed_in_development_and_test(environment: str) -> None:
    app = create_app(settings_override=Settings(environment=environment, storage_backend="in_memory"))
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200


def test_lifecycle_changes_persist_across_sqlite_restart(tmp_path: Path) -> None:
    """Edits, archive/restore, pin state and deletions survive an app restart."""
    settings = Settings(
        storage_backend="sqlite",
        database_url=f"sqlite:///{(tmp_path / 'restart.db').as_posix()}",
    )
    with TestClient(create_app(settings_override=settings)) as first:
        restored = first.post(
            "/api/v1/memories",
            headers=A,
            json={"category": "story", "title": "திருமணம்", "content_ta": "1978-ல் மதுரையில் திருமணம்."},
        ).json()["memory_id"]
        archived = first.post(
            "/api/v1/memories",
            headers=A,
            json={"category": "interest", "title": "கிரிக்கெட்", "content_ta": "கிரிக்கெட் பார்ப்பார்.", "is_pinned": True},
        ).json()["memory_id"]
        deleted = first.post(
            "/api/v1/memories",
            headers=A,
            json={"category": "routine", "title": "நடை", "content_ta": "மாலை நடை."},
        ).json()["memory_id"]
        first.patch(f"/api/v1/memories/{restored}", headers=A, json={"status": "archived"})
        first.patch(f"/api/v1/memories/{restored}", headers=A, json={"status": "approved", "content_en": None})
        first.patch(f"/api/v1/memories/{restored}", headers=A, json={"title": "திருமண நாள்", "is_pinned": True})
        first.patch(f"/api/v1/memories/{archived}", headers=A, json={"status": "archived"})
        first.delete(f"/api/v1/memories/{deleted}", headers=A)

    with TestClient(create_app(settings_override=settings)) as second:
        got_restored = second.get(f"/api/v1/memories/{restored}", headers=A).json()
        got_archived = second.get(f"/api/v1/memories/{archived}", headers=A).json()
        assert (got_restored["status"], got_restored["title"], got_restored["is_pinned"]) == (
            "approved",
            "திருமண நாள்",
            True,
        )
        assert (got_archived["status"], got_archived["is_pinned"]) == ("archived", False)
        assert second.get(f"/api/v1/memories/{deleted}", headers=A).status_code == 404
        context = second.get("/api/v1/memories/context", headers=A).json()["items"]
        assert [m["memory_id"] for m in context] == [restored]


def test_cors_allows_only_configured_origins(client) -> None:
    allowed = client.options(
        "/api/v1/users/me",
        headers={
            "Origin": "http://localhost:8081",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Dev-User-Id",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:8081"
    assert "access-control-allow-credentials" not in allowed.headers

    denied = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert denied.status_code == 200
    assert "access-control-allow-origin" not in denied.headers
