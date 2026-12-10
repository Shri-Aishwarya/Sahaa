"""SQLite repository implementations using parameterized queries."""

from datetime import UTC, datetime
import json
import sqlite3

from ..db.sqlite import SQLiteDatabase
from ..models.conversation import ConversationRecord, ConversationStatus, TurnRecord, TurnRole
from ..models.memory import MemoryCategory, MemoryRecord, MemoryStatus
from ..models.user import (
    AccessibilitySettings,
    Dialect,
    LanguageMix,
    PrivacySettings,
    UserProfile,
)
from .interfaces import ConversationRepository, MemoryRepository, UserRepository
from .query_utils import matches_memory_query, tokenize_query


def _to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _from_iso(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)


def _row_to_user(row: sqlite3.Row) -> UserProfile:
    return UserProfile(
        uid=row["uid"],
        display_name=row["display_name"],
        phone_e164=row["phone_e164"],
        primary_language=row["primary_language"],
        preferred_dialect=Dialect(row["preferred_dialect"]),
        language_mix=LanguageMix(row["language_mix"]),
        speech_speed=row["speech_speed"],
        voice_name=row["voice_name"],
        accessibility=AccessibilitySettings.model_validate_json(row["accessibility_json"]),
        privacy=PrivacySettings.model_validate_json(row["privacy_json"]),
        onboarding_completed=bool(row["onboarding_completed"]),
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
    )


def _row_to_memory(row: sqlite3.Row) -> MemoryRecord:
    return MemoryRecord(
        memory_id=row["memory_id"],
        owner_uid=row["owner_uid"],
        status=MemoryStatus(row["status"]),
        category=MemoryCategory(row["category"]),
        title=row["title"],
        content_ta=row["content_ta"],
        content_en=row["content_en"],
        tags=json.loads(row["tags_json"]),
        is_pinned=bool(row["is_pinned"]),
        source_session_id=row["source_session_id"],
        source_quote=row["source_quote"],
        extraction_confidence=row["extraction_confidence"],
        supersedes_memory_id=row["supersedes_memory_id"],
        last_referenced_at=_from_iso(row["last_referenced_at"]),
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
    )


class SQLiteUserRepository(UserRepository):
    """SQLite-backed user profile repository."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self._db = db

    def get_by_uid(self, uid: str) -> UserProfile | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE uid = ?",
                (uid,),
            ).fetchone()
            return _row_to_user(row) if row is not None else None

    def save(self, profile: UserProfile) -> UserProfile:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    uid,
                    display_name,
                    phone_e164,
                    primary_language,
                    preferred_dialect,
                    language_mix,
                    speech_speed,
                    voice_name,
                    accessibility_json,
                    privacy_json,
                    onboarding_completed,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                    display_name = excluded.display_name,
                    phone_e164 = excluded.phone_e164,
                    primary_language = excluded.primary_language,
                    preferred_dialect = excluded.preferred_dialect,
                    language_mix = excluded.language_mix,
                    speech_speed = excluded.speech_speed,
                    voice_name = excluded.voice_name,
                    accessibility_json = excluded.accessibility_json,
                    privacy_json = excluded.privacy_json,
                    onboarding_completed = excluded.onboarding_completed,
                    updated_at = excluded.updated_at
                """,
                (
                    profile.uid,
                    profile.display_name,
                    profile.phone_e164,
                    profile.primary_language,
                    profile.preferred_dialect.value,
                    profile.language_mix.value,
                    profile.speech_speed,
                    profile.voice_name,
                    profile.accessibility.model_dump_json(),
                    profile.privacy.model_dump_json(),
                    int(profile.onboarding_completed),
                    _to_iso(profile.created_at),
                    _to_iso(profile.updated_at),
                ),
            )
            row = conn.execute(
                "SELECT * FROM users WHERE uid = ?",
                (profile.uid,),
            ).fetchone()
            assert row is not None
            return _row_to_user(row)

    def delete(self, uid: str) -> bool:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM users WHERE uid = ?",
                (uid,),
            )
            return cursor.rowcount > 0


class SQLiteMemoryRepository(MemoryRepository):
    """SQLite-backed personal memory repository."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self._db = db

    def get_by_id(self, memory_id: str) -> MemoryRecord | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM memories WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
            return _row_to_memory(row) if row is not None else None

    def create(self, memory: MemoryRecord) -> MemoryRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO memories (
                    memory_id,
                    owner_uid,
                    status,
                    category,
                    title,
                    content_ta,
                    content_en,
                    tags_json,
                    is_pinned,
                    source_session_id,
                    source_quote,
                    extraction_confidence,
                    supersedes_memory_id,
                    last_referenced_at,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory.memory_id,
                    memory.owner_uid,
                    memory.status.value,
                    memory.category.value,
                    memory.title,
                    memory.content_ta,
                    memory.content_en,
                    json.dumps(memory.tags, ensure_ascii=False),
                    int(memory.is_pinned),
                    memory.source_session_id,
                    memory.source_quote,
                    memory.extraction_confidence,
                    memory.supersedes_memory_id,
                    _to_iso(memory.last_referenced_at),
                    _to_iso(memory.created_at),
                    _to_iso(memory.updated_at),
                ),
            )
            row = conn.execute(
                "SELECT * FROM memories WHERE memory_id = ?",
                (memory.memory_id,),
            ).fetchone()
            assert row is not None
            return _row_to_memory(row)

    def update(self, memory: MemoryRecord) -> MemoryRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE memories SET
                    status = ?,
                    category = ?,
                    title = ?,
                    content_ta = ?,
                    content_en = ?,
                    tags_json = ?,
                    is_pinned = ?,
                    source_session_id = ?,
                    source_quote = ?,
                    extraction_confidence = ?,
                    supersedes_memory_id = ?,
                    last_referenced_at = ?,
                    updated_at = ?
                WHERE memory_id = ? AND owner_uid = ?
                """,
                (
                    memory.status.value,
                    memory.category.value,
                    memory.title,
                    memory.content_ta,
                    memory.content_en,
                    json.dumps(memory.tags, ensure_ascii=False),
                    int(memory.is_pinned),
                    memory.source_session_id,
                    memory.source_quote,
                    memory.extraction_confidence,
                    memory.supersedes_memory_id,
                    _to_iso(memory.last_referenced_at),
                    _to_iso(memory.updated_at),
                    memory.memory_id,
                    memory.owner_uid,
                ),
            )
            row = conn.execute(
                "SELECT * FROM memories WHERE memory_id = ?",
                (memory.memory_id,),
            ).fetchone()
            assert row is not None
            return _row_to_memory(row)

    def delete(self, memory_id: str) -> bool:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM memories WHERE memory_id = ?",
                (memory_id,),
            )
            return cursor.rowcount > 0

    def delete_all_for_user(self, owner_uid: str) -> int:
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM memories WHERE owner_uid = ?",
                (owner_uid,),
            )
            return cursor.rowcount

    def list_for_user(
        self,
        owner_uid: str,
        *,
        status: MemoryStatus | None = None,
        category: MemoryCategory | None = None,
        query: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[MemoryRecord], int]:
        clauses = ["owner_uid = ?"]
        params: list[object] = [owner_uid]
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        if category is not None:
            clauses.append("category = ?")
            params.append(category.value)

        where_sql = " AND ".join(clauses)
        tokens = tokenize_query(query)

        with self._db.connection() as conn:
            if not tokens:
                count_row = conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM memories WHERE {where_sql}",
                    params,
                ).fetchone()
                total = int(count_row["cnt"]) if count_row is not None else 0
                rows = conn.execute(
                    f"SELECT * FROM memories WHERE {where_sql} ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                    [*params, limit, offset],
                ).fetchall()
                return [_row_to_memory(row) for row in rows], total

            rows = conn.execute(
                f"SELECT * FROM memories WHERE {where_sql} ORDER BY updated_at DESC",
                params,
            ).fetchall()
            records = [_row_to_memory(row) for row in rows]
            filtered = [rec for rec in records if matches_memory_query(rec, tokens) > 0]
            return filtered[offset : offset + limit], len(filtered)

    def list_successors(self, owner_uid: str, memory_id: str) -> list[MemoryRecord]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM memories
                WHERE owner_uid = ? AND supersedes_memory_id = ?
                ORDER BY created_at ASC, memory_id ASC
                """,
                (owner_uid, memory_id),
            ).fetchall()
            return [_row_to_memory(row) for row in rows]

    def retrieve_approved_context(
        self,
        owner_uid: str,
        *,
        query: str | None = None,
        limit: int = 8,
    ) -> list[MemoryRecord]:
        tokens = tokenize_query(query)
        with self._db.connection() as conn:
            if not tokens:
                rows = conn.execute(
                    """
                    SELECT * FROM memories
                    WHERE owner_uid = ? AND status = ?
                    ORDER BY is_pinned DESC, updated_at DESC
                    LIMIT ?
                    """,
                    (owner_uid, MemoryStatus.APPROVED.value, limit),
                ).fetchall()
                return [_row_to_memory(row) for row in rows]

            rows = conn.execute(
                """
                SELECT * FROM memories
                WHERE owner_uid = ? AND status = ?
                ORDER BY is_pinned DESC, updated_at DESC
                """,
                (owner_uid, MemoryStatus.APPROVED.value),
            ).fetchall()
            records = [_row_to_memory(row) for row in rows]
            records.sort(
                key=lambda item: (
                    item.is_pinned,
                    matches_memory_query(item, tokens),
                    item.updated_at,
                ),
                reverse=True,
            )
            return records[:limit]


def _row_to_session(row: sqlite3.Row) -> ConversationRecord:
    return ConversationRecord(
        session_id=row["session_id"],
        owner_uid=row["owner_uid"],
        status=ConversationStatus(row["status"]),
        provider=row["provider"],
        model=row["model"],
        injected_memory_ids=json.loads(row["injected_memory_ids_json"]),
        turn_count=row["turn_count"],
        extraction_status=row["extraction_status"],
        transcript_saved=bool(row["transcript_saved"]),
        started_at=_from_iso(row["started_at"]),
        ended_at=_from_iso(row["ended_at"]),
        updated_at=_from_iso(row["updated_at"]),
    )


def _row_to_turn(row: sqlite3.Row) -> TurnRecord:
    return TurnRecord(
        turn_id=row["turn_id"],
        session_id=row["session_id"],
        owner_uid=row["owner_uid"],
        seq=row["seq"],
        role=TurnRole(row["role"]),
        text=row["text"],
        safety_flag=row["safety_flag"],
        input_mode=row["input_mode"],
        created_at=_from_iso(row["created_at"]),
    )


class SQLiteConversationRepository(ConversationRepository):
    """SQLite-backed conversation sessions and turns."""

    def __init__(self, db: SQLiteDatabase) -> None:
        self._db = db

    def _session_params(self, session: ConversationRecord) -> tuple:
        return (
            session.owner_uid,
            session.status.value,
            session.provider,
            session.model,
            json.dumps(session.injected_memory_ids),
            session.turn_count,
            session.extraction_status,
            int(session.transcript_saved),
            _to_iso(session.started_at),
            _to_iso(session.ended_at),
            _to_iso(session.updated_at),
            session.session_id,
        )

    def create_session(self, session: ConversationRecord) -> ConversationRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO conversations (
                    owner_uid, status, provider, model, injected_memory_ids_json,
                    turn_count, extraction_status, transcript_saved,
                    started_at, ended_at, updated_at, session_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._session_params(session),
            )
        stored = self.get_session(session.session_id)
        assert stored is not None
        return stored

    def get_session(self, session_id: str) -> ConversationRecord | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE session_id = ?", (session_id,)
            ).fetchone()
            return _row_to_session(row) if row is not None else None

    def update_session(self, session: ConversationRecord) -> ConversationRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                UPDATE conversations SET
                    owner_uid = ?, status = ?, provider = ?, model = ?,
                    injected_memory_ids_json = ?, turn_count = ?, extraction_status = ?,
                    transcript_saved = ?, started_at = ?, ended_at = ?, updated_at = ?
                WHERE session_id = ?
                """,
                self._session_params(session),
            )
        stored = self.get_session(session.session_id)
        assert stored is not None
        return stored

    def list_sessions(
        self, owner_uid: str, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[ConversationRecord], int]:
        with self._db.connection() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE owner_uid = ?", (owner_uid,)
            ).fetchone()[0]
            rows = conn.execute(
                """
                SELECT * FROM conversations WHERE owner_uid = ?
                ORDER BY updated_at DESC, session_id DESC LIMIT ? OFFSET ?
                """,
                (owner_uid, limit, offset),
            ).fetchall()
            return [_row_to_session(row) for row in rows], int(total)

    def delete_session(self, session_id: str) -> bool:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM turns WHERE session_id = ?", (session_id,))
            cursor = conn.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
            return cursor.rowcount > 0

    def delete_all_for_user(self, owner_uid: str) -> int:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM turns WHERE owner_uid = ?", (owner_uid,))
            cursor = conn.execute("DELETE FROM conversations WHERE owner_uid = ?", (owner_uid,))
            return cursor.rowcount

    def add_turn(self, turn: TurnRecord) -> TurnRecord:
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO turns (
                    turn_id, session_id, owner_uid, seq, role, text, safety_flag,
                    input_mode, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn.turn_id,
                    turn.session_id,
                    turn.owner_uid,
                    turn.seq,
                    turn.role.value,
                    turn.text,
                    turn.safety_flag,
                    turn.input_mode,
                    _to_iso(turn.created_at),
                ),
            )
        return turn.model_copy(deep=True)

    def list_turns(self, session_id: str, *, last: int | None = None) -> list[TurnRecord]:
        with self._db.connection() as conn:
            if last is None:
                rows = conn.execute(
                    "SELECT * FROM turns WHERE session_id = ? ORDER BY seq ASC", (session_id,)
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM (
                        SELECT * FROM turns WHERE session_id = ? ORDER BY seq DESC LIMIT ?
                    ) ORDER BY seq ASC
                    """,
                    (session_id, last),
                ).fetchall()
            return [_row_to_turn(row) for row in rows]

    def delete_turns(self, session_id: str) -> int:
        with self._db.transaction() as conn:
            return conn.execute("DELETE FROM turns WHERE session_id = ?", (session_id,)).rowcount
