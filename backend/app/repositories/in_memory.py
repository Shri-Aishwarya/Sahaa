"""Local in-memory repository implementations for optional ephemeral testing.

Records are re-validated on every write so that this backend rejects the same
invalid records that SQLite's NOT NULL / CHECK constraints reject, instead of
silently storing them.

Transactions: `InMemoryTransactionManager` gives this backend the same
guarantees the service layer relies on from SQLite. The user and memory
repositories share one re-entrant lock, so a transaction excludes every other
thread for its whole duration (like SQLite's BEGIN IMMEDIATE), and the
outermost transaction restores a snapshot of both stores if it fails.
"""

from __future__ import annotations  # threading.RLock is a factory, not a class

from collections.abc import Iterator
from contextlib import contextmanager
from threading import RLock

from ..models.conversation import ConversationRecord, TurnRecord
from ..models.memory import MemoryCategory, MemoryRecord, MemoryStatus
from ..models.user import UserProfile
from .interfaces import ConversationRepository, MemoryRepository, UserRepository
from .query_utils import matches_memory_query, tokenize_query


class InMemoryUserRepository(UserRepository):
    """Thread-safe in-memory user store."""

    def __init__(self, lock: RLock | None = None) -> None:
        self._lock = lock or RLock()
        self._users: dict[str, UserProfile] = {}

    def _snapshot(self) -> dict[str, UserProfile]:
        return dict(self._users)

    def _restore(self, snapshot: dict[str, UserProfile]) -> None:
        self._users = snapshot

    def get_by_uid(self, uid: str) -> UserProfile | None:
        with self._lock:
            profile = self._users.get(uid)
            return profile.model_copy(deep=True) if profile is not None else None

    def save(self, profile: UserProfile) -> UserProfile:
        with self._lock:
            stored = UserProfile.model_validate(profile.model_dump())
            self._users[stored.uid] = stored
            return stored.model_copy(deep=True)

    def delete(self, uid: str) -> bool:
        with self._lock:
            return self._users.pop(uid, None) is not None

    def clear(self) -> None:
        """Reset stored users."""
        with self._lock:
            self._users.clear()


class InMemoryMemoryRepository(MemoryRepository):
    """Thread-safe in-memory memory store."""

    def __init__(self, lock: RLock | None = None) -> None:
        self._lock = lock or RLock()
        self._memories: dict[str, MemoryRecord] = {}

    # Stored records are never mutated in place (writes replace the dict entry),
    # so a shallow copy of the dict is a complete snapshot.
    def _snapshot(self) -> dict[str, MemoryRecord]:
        return dict(self._memories)

    def _restore(self, snapshot: dict[str, MemoryRecord]) -> None:
        self._memories = snapshot

    def get_by_id(self, memory_id: str) -> MemoryRecord | None:
        with self._lock:
            record = self._memories.get(memory_id)
            return record.model_copy(deep=True) if record is not None else None

    def create(self, memory: MemoryRecord) -> MemoryRecord:
        with self._lock:
            stored = MemoryRecord.model_validate(memory.model_dump())
            self._memories[stored.memory_id] = stored
            return stored.model_copy(deep=True)

    def update(self, memory: MemoryRecord) -> MemoryRecord:
        with self._lock:
            stored = MemoryRecord.model_validate(memory.model_dump())
            self._memories[stored.memory_id] = stored
            return stored.model_copy(deep=True)

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            existed = self._memories.pop(memory_id, None) is not None
            if existed:
                # Mirror SQLite's `ON DELETE SET NULL` on supersedes_memory_id.
                linked = [
                    mid
                    for mid, rec in self._memories.items()
                    if rec.supersedes_memory_id == memory_id
                ]
                for mid in linked:
                    self._memories[mid] = self._memories[mid].model_copy(
                        update={"supersedes_memory_id": None}
                    )
            return existed

    def delete_all_for_user(self, owner_uid: str) -> int:
        with self._lock:
            target_ids = [
                mid for mid, rec in self._memories.items() if rec.owner_uid == owner_uid
            ]
            for mid in target_ids:
                del self._memories[mid]
            return len(target_ids)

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
        with self._lock:
            tokens = tokenize_query(query)
            filtered: list[MemoryRecord] = []
            for rec in self._memories.values():
                if rec.owner_uid != owner_uid:
                    continue
                if status is not None and rec.status != status:
                    continue
                if category is not None and rec.category != category:
                    continue
                if tokens and matches_memory_query(rec, tokens) == 0:
                    continue
                filtered.append(rec.model_copy(deep=True))

            filtered.sort(key=lambda item: item.updated_at, reverse=True)
            total = len(filtered)
            return filtered[offset : offset + limit], total

    def list_successors(self, owner_uid: str, memory_id: str) -> list[MemoryRecord]:
        with self._lock:
            successors = [
                rec.model_copy(deep=True)
                for rec in self._memories.values()
                if rec.owner_uid == owner_uid and rec.supersedes_memory_id == memory_id
            ]
            successors.sort(key=lambda item: (item.created_at, item.memory_id))
            return successors

    def retrieve_approved_context(
        self,
        owner_uid: str,
        *,
        query: str | None = None,
        limit: int = 8,
    ) -> list[MemoryRecord]:
        with self._lock:
            tokens = tokenize_query(query)
            approved = [
                rec.model_copy(deep=True)
                for rec in self._memories.values()
                if rec.owner_uid == owner_uid and rec.status == MemoryStatus.APPROVED
            ]
            if tokens:
                approved.sort(
                    key=lambda item: (
                        item.is_pinned,
                        matches_memory_query(item, tokens),
                        item.updated_at,
                    ),
                    reverse=True,
                )
            else:
                approved.sort(
                    key=lambda item: (item.is_pinned, item.updated_at),
                    reverse=True,
                )
            return approved[:limit]

    def clear(self) -> None:
        """Reset stored memories."""
        with self._lock:
            self._memories.clear()


class InMemoryConversationRepository(ConversationRepository):
    """Thread-safe in-memory conversation store."""

    def __init__(self, lock: RLock | None = None) -> None:
        self._lock = lock or RLock()
        self._sessions: dict[str, ConversationRecord] = {}
        self._turns: dict[str, list[TurnRecord]] = {}

    def _snapshot(self) -> tuple[dict[str, ConversationRecord], dict[str, list[TurnRecord]]]:
        return dict(self._sessions), {sid: list(turns) for sid, turns in self._turns.items()}

    def _restore(
        self, snapshot: tuple[dict[str, ConversationRecord], dict[str, list[TurnRecord]]]
    ) -> None:
        self._sessions, self._turns = snapshot

    def create_session(self, session: ConversationRecord) -> ConversationRecord:
        with self._lock:
            if session.session_id in self._sessions:
                raise ValueError(f"Session {session.session_id} already exists")
            stored = ConversationRecord.model_validate(session.model_dump())
            self._sessions[stored.session_id] = stored
            self._turns[stored.session_id] = []
            return stored.model_copy(deep=True)

    def get_session(self, session_id: str) -> ConversationRecord | None:
        with self._lock:
            record = self._sessions.get(session_id)
            return record.model_copy(deep=True) if record is not None else None

    def update_session(self, session: ConversationRecord) -> ConversationRecord:
        with self._lock:
            stored = ConversationRecord.model_validate(session.model_dump())
            self._sessions[stored.session_id] = stored
            return stored.model_copy(deep=True)

    def list_sessions(
        self, owner_uid: str, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[ConversationRecord], int]:
        with self._lock:
            owned = [s for s in self._sessions.values() if s.owner_uid == owner_uid]
            owned.sort(key=lambda item: (item.updated_at, item.session_id), reverse=True)
            return [s.model_copy(deep=True) for s in owned[offset : offset + limit]], len(owned)

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            self._turns.pop(session_id, None)
            return self._sessions.pop(session_id, None) is not None

    def delete_all_for_user(self, owner_uid: str) -> int:
        with self._lock:
            ids = [sid for sid, s in self._sessions.items() if s.owner_uid == owner_uid]
            for sid in ids:
                self.delete_session(sid)
            return len(ids)

    def add_turn(self, turn: TurnRecord) -> TurnRecord:
        with self._lock:
            if turn.session_id not in self._sessions:
                raise ValueError(f"Session {turn.session_id} does not exist")
            turns = self._turns.setdefault(turn.session_id, [])
            if any(existing.seq == turn.seq for existing in turns):
                raise ValueError(f"Turn seq {turn.seq} already exists in {turn.session_id}")
            stored = TurnRecord.model_validate(turn.model_dump())
            turns.append(stored)
            turns.sort(key=lambda item: item.seq)
            return stored.model_copy(deep=True)

    def list_turns(self, session_id: str, *, last: int | None = None) -> list[TurnRecord]:
        with self._lock:
            turns = self._turns.get(session_id, [])
            selected = turns if last is None else turns[-last:] if last > 0 else []
            return [t.model_copy(deep=True) for t in selected]

    def delete_turns(self, session_id: str) -> int:
        with self._lock:
            removed = len(self._turns.get(session_id, []))
            if session_id in self._turns:
                self._turns[session_id] = []
            return removed


class InMemoryTransactionManager:
    """Re-entrant, all-or-nothing transactions over the in-memory repositories.

    The lock must be the same RLock passed to every repository, so that no other
    thread can read or write while a transaction is open. Only the outermost
    transaction snapshots and, on any exception, restores the stores.
    """

    def __init__(
        self,
        lock: RLock,
        *repos: InMemoryUserRepository | InMemoryMemoryRepository | InMemoryConversationRepository,
    ) -> None:
        self._lock = lock
        self._repos = repos
        self._depth = 0  # only modified by the thread holding the lock

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._lock:
            outermost = self._depth == 0
            snapshots = [repo._snapshot() for repo in self._repos] if outermost else []
            self._depth += 1
            try:
                yield None
            except BaseException:
                if outermost:
                    for repo, snapshot in zip(self._repos, snapshots):
                        repo._restore(snapshot)
                raise
            finally:
                self._depth -= 1
