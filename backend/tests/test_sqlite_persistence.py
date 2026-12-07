"""Tests verifying SQLite schema creation, repository recreation, transactions, and storage DI."""

from datetime import UTC, datetime
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import Settings, get_settings
from backend.app.db.sqlite import SQLiteDatabase
from backend.app.main import create_app
from backend.app.models.memory import MemoryCategory, MemoryRecord, MemoryStatus
from backend.app.models.user import UserProfile
from backend.app.repositories.in_memory import InMemoryMemoryRepository, InMemoryUserRepository
from backend.app.repositories.sqlite import SQLiteMemoryRepository, SQLiteUserRepository
from backend.app.services.memory_service import MemoryService


def test_sqlite_schema_indexes_and_foreign_keys_initialized_on_startup(tmp_path: Path) -> None:
    """App startup creates tables, indexes, and enforces SQLite foreign keys."""
    db_file = tmp_path / "nested" / "sahaa.db"
    settings = Settings(storage_backend="sqlite", database_url=f"sqlite:///{db_file.as_posix()}")
    app = create_app(settings_override=settings)

    with TestClient(app):
        assert db_file.exists()
        with app.state.db.connection() as conn:
            fk_status = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            assert fk_status == 1

            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            assert {"users", "memories"}.issubset(tables)

            indexes = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                ).fetchall()
            }
            assert {
                "idx_memories_owner_status_updated",
                "idx_memories_owner_category_updated",
                "idx_memories_owner_context",
                "idx_memories_supersedes",
            }.issubset(indexes)

            # Foreign key rejects invalid supersedes_memory_id
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO memories (
                        memory_id, owner_uid, status, category, title, content_ta,
                        tags_json, is_pinned, supersedes_memory_id, created_at, updated_at
                    )
                    VALUES (
                        'mem_bad', 'user_a', 'approved', 'story', 'Bad', 'Content',
                        '[]', 0, 'nonexistent_parent', '2026-12-04T00:00:00+00:00',
                        '2026-12-04T00:00:00+00:00'
                    )
                    """
                )


def test_user_and_memory_survive_direct_repository_recreation(tmp_path: Path) -> None:
    """User profiles and memories survive recreating SQLite repositories on the same file."""
    db_file = tmp_path / "repo_recreate.db"
    now = datetime.now(UTC)

    db1 = SQLiteDatabase(db_file)
    db1.initialize()
    user_repo_1 = SQLiteUserRepository(db1)
    mem_repo_1 = SQLiteMemoryRepository(db1)

    user_repo_1.save(
        UserProfile(
            uid="uid_repo_test",
            display_name="Anbu",
            created_at=now,
            updated_at=now,
        )
    )
    mem_repo_1.create(
        MemoryRecord(
            memory_id="mem_repo_1",
            owner_uid="uid_repo_test",
            status=MemoryStatus.APPROVED,
            category=MemoryCategory.INTEREST,
            title="Filter Coffee",
            content_ta="காலை ஃபில்டர் காபி பிடிக்கும்.",
            tags=["coffee"],
            is_pinned=True,
            created_at=now,
            updated_at=now,
        )
    )
    db1.close()

    # Recreate fresh database wrapper and repository instances (without overwriting existing DB)
    db2 = SQLiteDatabase(db_file)
    db2.initialize()
    user_repo_2 = SQLiteUserRepository(db2)
    mem_repo_2 = SQLiteMemoryRepository(db2)

    loaded_user = user_repo_2.get_by_uid("uid_repo_test")
    assert loaded_user is not None
    assert loaded_user.display_name == "Anbu"

    loaded_mem = mem_repo_2.get_by_id("mem_repo_1")
    assert loaded_mem is not None
    assert loaded_mem.owner_uid == "uid_repo_test"
    assert loaded_mem.is_pinned is True
    assert loaded_mem.tags == ["coffee"]
    db2.close()


def test_user_and_memory_data_persists_across_app_restarts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Profiles, nested preferences, and memories survive full app shutdown and restart."""
    db_file = tmp_path / "persistent_sahaa.db"
    monkeypatch.setenv("SAHAA_DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("SAHAA_STORAGE_BACKEND", "sqlite")
    get_settings.cache_clear()

    headers = {"X-Dev-User-Id": "user_persist"}
    try:
        app_one = create_app()
        with TestClient(app_one) as client_one:
            boot_resp = client_one.post(
                "/api/v1/users/bootstrap",
                headers=headers,
                json={
                    "display_name": "Meenakshi",
                    "primary_language": "ta-IN",
                    "preferred_dialect": "coimbatore",
                    "language_mix": "tamil_primary",
                },
            )
            assert boot_resp.status_code == 201

            patch_resp = client_one.patch(
                "/api/v1/users/me",
                headers=headers,
                json={
                    "speech_speed": 0.75,
                    "accessibility": {"font_scale": 1.4, "high_contrast": True},
                    "privacy": {"save_transcripts": False, "memory_approval_mode": "voice_confirm"},
                },
            )
            assert patch_resp.status_code == 200

            approved_mem = client_one.post(
                "/api/v1/memories",
                headers=headers,
                json={
                    "category": "story",
                    "title": "பள்ளி நினைவுகள்",
                    "content_ta": "சிறுவயதில் கோயம்புத்தூர் பள்ளியில் படித்த கதை.",
                    "tags": ["childhood", "coimbatore"],
                    "is_pinned": True,
                },
            ).json()

            pending_mem = client_one.post(
                "/api/v1/memories/candidates",
                headers=headers,
                json={
                    "category": "ongoing_thread",
                    "title": "தோட்ட வேலை",
                    "content_ta": "புதிய மல்லிகை செடி நட்டுள்ளார்.",
                    "source_session_id": "sess_restart_1",
                    "source_quote": "நேத்து ஒரு மல்லிகை செடி நட்டேன்",
                    "extraction_confidence": 0.91,
                    "supersedes_memory_id": approved_mem["memory_id"],
                },
            ).json()

        get_settings.cache_clear()
        app_two = create_app()
        with TestClient(app_two) as client_two:
            profile = client_two.get("/api/v1/users/me", headers=headers).json()
            assert profile["display_name"] == "Meenakshi"
            assert profile["preferred_dialect"] == "coimbatore"
            assert profile["speech_speed"] == 0.75
            assert profile["accessibility"]["font_scale"] == 1.4
            assert profile["accessibility"]["high_contrast"] is True
            assert profile["privacy"]["save_transcripts"] is False
            assert profile["privacy"]["memory_approval_mode"] == "voice_confirm"

            ctx = client_two.get("/api/v1/memories/context", headers=headers).json()
            assert [item["memory_id"] for item in ctx["items"]] == [approved_mem["memory_id"]]
            assert ctx["items"][0]["is_pinned"] is True

            fetched_pending = client_two.get(
                f"/api/v1/memories/{pending_mem['memory_id']}",
                headers=headers,
            ).json()
            assert fetched_pending["status"] == "pending_approval"
            assert fetched_pending["source_quote"] == "நேத்து ஒரு மல்லிகை செடி நட்டேன்"
            assert fetched_pending["extraction_confidence"] == 0.91
            assert fetched_pending["supersedes_memory_id"] == approved_mem["memory_id"]

            assert (
                client_two.delete(
                    f"/api/v1/memories/{approved_mem['memory_id']}",
                    headers=headers,
                ).status_code
                == 204
            )
            after_parent_delete = client_two.get(
                f"/api/v1/memories/{pending_mem['memory_id']}",
                headers=headers,
            ).json()
            assert after_parent_delete["supersedes_memory_id"] is None
    finally:
        get_settings.cache_clear()


def test_storage_backend_env_selects_in_memory_repositories(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SAHAA_STORAGE_BACKEND=in_memory selects the in-memory repositories via DI."""
    monkeypatch.setenv("SAHAA_STORAGE_BACKEND", "in_memory")
    get_settings.cache_clear()
    try:
        app = create_app()
        assert isinstance(app.state.user_repo, InMemoryUserRepository)
        assert isinstance(app.state.memory_repo, InMemoryMemoryRepository)
        assert app.state.db is None
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/users/bootstrap",
                headers={"X-Dev-User-Id": "mem_user"},
                json={"display_name": "Ephemeral"},
            )
            assert resp.status_code == 201
    finally:
        get_settings.cache_clear()


def test_sqlite_transaction_rolls_back_multi_write_on_error(tmp_path: Path) -> None:
    """A failure inside a multi-operation transaction rolls back prior writes atomically."""
    db = SQLiteDatabase(tmp_path / "atomic.db")
    db.initialize()
    repo = SQLiteMemoryRepository(db)
    now = datetime.now(UTC)

    repo.create(
        MemoryRecord(
            memory_id="m_ok",
            owner_uid="u1",
            status=MemoryStatus.PENDING_APPROVAL,
            category=MemoryCategory.STORY,
            title="One",
            content_ta="ஒன்று",
            created_at=now,
            updated_at=now,
        )
    )
    repo.create(
        MemoryRecord(
            memory_id="m_fail",
            owner_uid="u1",
            status=MemoryStatus.PENDING_APPROVAL,
            category=MemoryCategory.STORY,
            title="Two",
            content_ta="இரண்டு",
            created_at=now,
            updated_at=now,
        )
    )

    class FailingDeleteRepo(SQLiteMemoryRepository):
        def delete(self, memory_id: str) -> bool:
            raise RuntimeError("Simulated mid-transaction failure")

    service = MemoryService(
        FailingDeleteRepo(db),
        transaction_factory=db.transaction,
    )

    from backend.app.models.memory import MemoryBatchDecision, MemoryBatchReviewRequest

    with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
        service.batch_review(
            "u1",
            MemoryBatchReviewRequest(
                decisions=[
                    MemoryBatchDecision(memory_id="m_ok", action="approve"),
                    MemoryBatchDecision(memory_id="m_fail", action="delete"),
                ]
            ),
        )

    # Because the transaction rolled back, m_ok must still be pending_approval
    assert repo.get_by_id("m_ok").status == MemoryStatus.PENDING_APPROVAL
    assert repo.get_by_id("m_fail") is not None
    db.close()
