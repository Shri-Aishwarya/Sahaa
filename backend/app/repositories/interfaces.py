"""Abstract repository contracts decoupled from storage technology."""

from abc import ABC, abstractmethod

from ..models.conversation import ConversationRecord, TurnRecord
from ..models.memory import MemoryCategory, MemoryRecord, MemoryStatus
from ..models.user import UserProfile


class UserRepository(ABC):
    """Persistence contract for user profiles."""

    @abstractmethod
    def get_by_uid(self, uid: str) -> UserProfile | None:
        """Fetch a user profile by UID, or None if missing."""

    @abstractmethod
    def save(self, profile: UserProfile) -> UserProfile:
        """Create or replace a user profile."""

    @abstractmethod
    def delete(self, uid: str) -> bool:
        """Delete a user profile by UID; return True if it existed."""


class MemoryRepository(ABC):
    """Persistence contract for user-owned personal memories."""

    @abstractmethod
    def get_by_id(self, memory_id: str) -> MemoryRecord | None:
        """Fetch a memory by ID regardless of owner (caller enforces ownership)."""

    @abstractmethod
    def create(self, memory: MemoryRecord) -> MemoryRecord:
        """Persist a new memory record."""

    @abstractmethod
    def update(self, memory: MemoryRecord) -> MemoryRecord:
        """Persist changes to an existing memory record."""

    @abstractmethod
    def delete(self, memory_id: str) -> bool:
        """Hard-delete a memory record by ID; return True if deleted."""

    @abstractmethod
    def delete_all_for_user(self, owner_uid: str) -> int:
        """Hard-delete all memories owned by a user; return deleted count."""

    @abstractmethod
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
        """List memories owned by a specific user with optional filters."""

    @abstractmethod
    def list_successors(self, owner_uid: str, memory_id: str) -> list[MemoryRecord]:
        """Return the owner's memories (any status) whose `supersedes_memory_id` is `memory_id`.

        Ordered oldest first. Used to walk supersession history forward.
        """

    @abstractmethod
    def retrieve_approved_context(
        self,
        owner_uid: str,
        *,
        query: str | None = None,
        limit: int = 8,
    ) -> list[MemoryRecord]:
        """Retrieve approved-only memories for conversational context."""


class ConversationRepository(ABC):
    """Persistence contract for conversation sessions and their turns."""

    @abstractmethod
    def create_session(self, session: ConversationRecord) -> ConversationRecord:
        """Persist a new conversation session."""

    @abstractmethod
    def get_session(self, session_id: str) -> ConversationRecord | None:
        """Fetch a session by ID regardless of owner (caller enforces ownership)."""

    @abstractmethod
    def update_session(self, session: ConversationRecord) -> ConversationRecord:
        """Persist changes to an existing session."""

    @abstractmethod
    def list_sessions(
        self, owner_uid: str, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[ConversationRecord], int]:
        """List a user's sessions, most recently updated first."""

    @abstractmethod
    def delete_session(self, session_id: str) -> bool:
        """Delete a session and all of its turns."""

    @abstractmethod
    def delete_all_for_user(self, owner_uid: str) -> int:
        """Delete every session and turn owned by a user; return sessions deleted."""

    @abstractmethod
    def add_turn(self, turn: TurnRecord) -> TurnRecord:
        """Append a turn. (session_id, seq) must be unique."""

    @abstractmethod
    def list_turns(self, session_id: str, *, last: int | None = None) -> list[TurnRecord]:
        """Turns of a session in order; with `last`, only the most recent N."""

    @abstractmethod
    def delete_turns(self, session_id: str) -> int:
        """Delete all turns of a session, keeping the session record."""
