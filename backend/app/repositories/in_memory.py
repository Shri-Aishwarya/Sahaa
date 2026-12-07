"""Local in-memory repository implementations for optional ephemeral testing."""

from threading import RLock

from ..models.memory import MemoryCategory, MemoryRecord, MemoryStatus
from ..models.user import UserProfile
from .interfaces import MemoryRepository, UserRepository
from .query_utils import matches_memory_query, tokenize_query


class InMemoryUserRepository(UserRepository):
    """Thread-safe in-memory user store."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._users: dict[str, UserProfile] = {}

    def get_by_uid(self, uid: str) -> UserProfile | None:
        with self._lock:
            profile = self._users.get(uid)
            return profile.model_copy(deep=True) if profile is not None else None

    def save(self, profile: UserProfile) -> UserProfile:
        with self._lock:
            stored = profile.model_copy(deep=True)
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

    def __init__(self) -> None:
        self._lock = RLock()
        self._memories: dict[str, MemoryRecord] = {}

    def get_by_id(self, memory_id: str) -> MemoryRecord | None:
        with self._lock:
            record = self._memories.get(memory_id)
            return record.model_copy(deep=True) if record is not None else None

    def create(self, memory: MemoryRecord) -> MemoryRecord:
        with self._lock:
            stored = memory.model_copy(deep=True)
            self._memories[stored.memory_id] = stored
            return stored.model_copy(deep=True)

    def update(self, memory: MemoryRecord) -> MemoryRecord:
        with self._lock:
            stored = memory.model_copy(deep=True)
            self._memories[stored.memory_id] = stored
            return stored.model_copy(deep=True)

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            return self._memories.pop(memory_id, None) is not None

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
