"""SQLite connection management, transaction safety, and schema initialization."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Literal

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS users (
        uid TEXT PRIMARY KEY,
        display_name TEXT NOT NULL,
        phone_e164 TEXT,
        primary_language TEXT NOT NULL,
        preferred_dialect TEXT NOT NULL,
        language_mix TEXT NOT NULL,
        speech_speed REAL NOT NULL,
        voice_name TEXT NOT NULL,
        accessibility_json TEXT NOT NULL,
        privacy_json TEXT NOT NULL,
        onboarding_completed INTEGER NOT NULL DEFAULT 0 CHECK (onboarding_completed IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS memories (
        memory_id TEXT PRIMARY KEY,
        owner_uid TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending_approval', 'approved', 'archived')),
        category TEXT NOT NULL CHECK (
            category IN ('story', 'interest', 'person', 'routine', 'preference', 'ongoing_thread')
        ),
        title TEXT NOT NULL,
        content_ta TEXT NOT NULL,
        content_en TEXT,
        tags_json TEXT NOT NULL,
        is_pinned INTEGER NOT NULL DEFAULT 0 CHECK (is_pinned IN (0, 1)),
        source_session_id TEXT,
        source_quote TEXT,
        extraction_confidence REAL,
        supersedes_memory_id TEXT,
        last_referenced_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (supersedes_memory_id) REFERENCES memories(memory_id) ON DELETE SET NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_memories_owner_status_updated
        ON memories (owner_uid, status, updated_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_memories_owner_category_updated
        ON memories (owner_uid, category, updated_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_memories_owner_context
        ON memories (owner_uid, status, is_pinned DESC, updated_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_memories_supersedes
        ON memories (supersedes_memory_id)
    """,
)


# Created only when conversation storage is enabled (see Settings).
CONVERSATION_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS conversations (
        session_id TEXT PRIMARY KEY,
        owner_uid TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('active', 'ended')),
        provider TEXT NOT NULL,
        model TEXT,
        injected_memory_ids_json TEXT NOT NULL,
        turn_count INTEGER NOT NULL DEFAULT 0,
        extraction_status TEXT NOT NULL CHECK (
            extraction_status IN ('not_started', 'completed', 'skipped', 'failed', 'simulated')
        ),
        transcript_saved INTEGER NOT NULL DEFAULT 1 CHECK (transcript_saved IN (0, 1)),
        started_at TEXT NOT NULL,
        ended_at TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_conversations_owner_updated
        ON conversations (owner_uid, updated_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS turns (
        turn_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        owner_uid TEXT NOT NULL,
        seq INTEGER NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        text TEXT NOT NULL,
        safety_flag TEXT,
        input_mode TEXT NOT NULL DEFAULT 'text' CHECK (input_mode IN ('text', 'voice')),
        created_at TEXT NOT NULL,
        UNIQUE (session_id, seq),
        FOREIGN KEY (session_id) REFERENCES conversations(session_id) ON DELETE CASCADE
    )
    """,
)


# Columns added to conversation tables after they were first created. Applied
# with ALTER TABLE ... ADD COLUMN only when missing: additive, existing rows
# keep their data and take the default.
_ADDED_COLUMNS = (
    (
        "turns",
        "input_mode",
        "TEXT NOT NULL DEFAULT 'text' CHECK (input_mode IN ('text', 'voice'))",
    ),
)


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, column, definition in _ADDED_COLUMNS:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


class SQLiteDatabase:
    """Manages SQLite connections, PRAGMA enforcement, and re-entrant transactions.

    File databases open one short-lived connection per operation or transaction.
    `:memory:` databases must share a single connection (each new connection
    would be a separate empty database), so access to it is serialized with a
    lock held for the whole operation or transaction. The `:memory:` database
    lives only as long as that connection: after `close()` its data is gone.
    """

    def __init__(
        self,
        db_path: Path | Literal[":memory:"],
        *,
        include_conversation_schema: bool = False,
    ) -> None:
        self.db_path = db_path
        self.include_conversation_schema = include_conversation_schema
        self._is_memory = db_path == ":memory:"
        self._shared_memory_conn: sqlite3.Connection | None = None
        self._memory_lock = RLock()
        self._tx_conn: ContextVar[sqlite3.Connection | None] = ContextVar(
            f"sqlite_tx_conn_{id(self)}",
            default=None,
        )

    def _configure_connection(self, conn: sqlite3.Connection) -> sqlite3.Connection:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def initialize(self) -> None:
        """Create parent directories, tables, and indexes if they do not exist."""
        if isinstance(self.db_path, Path):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        statements = SCHEMA_STATEMENTS
        if self.include_conversation_schema:
            statements = statements + CONVERSATION_SCHEMA_STATEMENTS
        with self.transaction() as conn:
            for statement in statements:
                conn.execute(statement)
            if self.include_conversation_schema:
                _add_missing_columns(conn)

    def close(self) -> None:
        """Close any held shared in-memory connection on shutdown."""
        with self._memory_lock:
            if self._shared_memory_conn is not None:
                self._shared_memory_conn.close()
                self._shared_memory_conn = None

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield an active transaction connection or a configured SQLite connection."""
        active_tx = self._tx_conn.get()
        if active_tx is not None:
            yield active_tx
            return

        if self._is_memory:
            # Serialize use of the one shared connection across threads; otherwise a
            # second thread's BEGIN fails with "cannot start a transaction within a
            # transaction", or its writes silently join another thread's transaction.
            with self._memory_lock:
                if self._shared_memory_conn is None:
                    raw = sqlite3.connect(
                        ":memory:",
                        isolation_level=None,
                        check_same_thread=False,
                    )
                    self._shared_memory_conn = self._configure_connection(raw)
                yield self._shared_memory_conn
            return

        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        try:
            self._configure_connection(conn)
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection wrapped in an atomic commit/rollback block."""
        active_tx = self._tx_conn.get()
        if active_tx is not None:
            yield active_tx
            return

        with self.connection() as conn:
            # IMMEDIATE takes the write lock up front. With a deferred BEGIN, two
            # read-then-write transactions on a file database can both hold read
            # locks and one fails with "database is locked" when it tries to write,
            # without waiting for busy_timeout.
            conn.execute("BEGIN IMMEDIATE")
            token = self._tx_conn.set(conn)
            try:
                yield conn
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                self._tx_conn.reset(token)
