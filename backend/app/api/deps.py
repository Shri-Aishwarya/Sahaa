"""FastAPI dependency providers and repository selection factory."""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from threading import RLock

from fastapi import Depends, Request

from ..core.config import Settings, get_settings
from ..core.exceptions import ServiceUnavailableError
from ..db.sqlite import SQLiteDatabase
from ..repositories.in_memory import (
    InMemoryConversationRepository,
    InMemoryMemoryRepository,
    InMemoryTransactionManager,
    InMemoryUserRepository,
)
from ..repositories.interfaces import ConversationRepository, MemoryRepository, UserRepository
from ..repositories.sqlite import (
    SQLiteConversationRepository,
    SQLiteMemoryRepository,
    SQLiteUserRepository,
)
from ..services.ai_provider import AIProvider
from ..services.conversation_service import ConversationService
from ..services.memory_service import MemoryService
from ..services.speech_to_text import SpeechToTextProvider
from ..services.user_service import UserService

TransactionFactory = Callable[[], AbstractContextManager[object]]


@dataclass(frozen=True)
class StorageBundle:
    """Selected repository implementations and optional database handle."""

    user_repo: UserRepository
    memory_repo: MemoryRepository
    db: SQLiteDatabase | None
    transaction_factory: TransactionFactory
    # None unless SAHAA_CONVERSATION_STORAGE_ENABLED is true.
    conversation_repo: ConversationRepository | None = None


def build_storage_bundle(settings: Settings) -> StorageBundle:
    """Select repository implementations based on `SAHAA_STORAGE_BACKEND`."""
    if settings.storage_backend == "sqlite":
        db = SQLiteDatabase(
            settings.resolved_database_path(),
            include_conversation_schema=settings.conversation_storage_enabled,
        )
        return StorageBundle(
            user_repo=SQLiteUserRepository(db),
            memory_repo=SQLiteMemoryRepository(db),
            db=db,
            transaction_factory=db.transaction,
            conversation_repo=(
                SQLiteConversationRepository(db) if settings.conversation_storage_enabled else None
            ),
        )

    shared_lock = RLock()
    user_repo = InMemoryUserRepository(shared_lock)
    memory_repo = InMemoryMemoryRepository(shared_lock)
    conversation_repo = (
        InMemoryConversationRepository(shared_lock)
        if settings.conversation_storage_enabled
        else None
    )
    repos = [user_repo, memory_repo] + ([conversation_repo] if conversation_repo else [])
    tx_manager = InMemoryTransactionManager(shared_lock, *repos)
    return StorageBundle(
        user_repo=user_repo,
        memory_repo=memory_repo,
        db=None,
        transaction_factory=tx_manager.transaction,
        conversation_repo=conversation_repo,
    )


def get_user_repository(request: Request) -> UserRepository:
    """Resolve the active UserRepository instance from application state."""
    return request.app.state.user_repo


def get_memory_repository(request: Request) -> MemoryRepository:
    """Resolve the active MemoryRepository instance from application state."""
    return request.app.state.memory_repo


def get_transaction_factory(request: Request) -> TransactionFactory:
    """Resolve the active transaction context factory from application state."""
    return getattr(request.app.state, "transaction_factory", nullcontext)


def get_optional_conversation_repository(request: Request) -> ConversationRepository | None:
    return getattr(request.app.state, "conversation_repo", None)


def get_user_service(
    user_repo: UserRepository = Depends(get_user_repository),
    memory_repo: MemoryRepository = Depends(get_memory_repository),
    tx_factory: TransactionFactory = Depends(get_transaction_factory),
    conversation_repo: ConversationRepository | None = Depends(
        get_optional_conversation_repository
    ),
) -> UserService:
    """Construct a UserService bound to active repositories."""
    return UserService(
        user_repo=user_repo,
        memory_repo=memory_repo,
        transaction_factory=tx_factory,
        conversation_repo=conversation_repo,
    )


def get_memory_service(
    memory_repo: MemoryRepository = Depends(get_memory_repository),
    settings: Settings = Depends(get_settings),
    tx_factory: TransactionFactory = Depends(get_transaction_factory),
) -> MemoryService:
    """Construct a MemoryService bound to active repository and settings."""
    return MemoryService(
        memory_repo=memory_repo,
        min_confidence=settings.memory_min_confidence,
        transaction_factory=tx_factory,
    )


def get_ai_provider(request: Request) -> AIProvider:
    return request.app.state.ai_provider


def get_speech_to_text(request: Request) -> SpeechToTextProvider:
    return request.app.state.speech_to_text


def get_conversation_service(
    request: Request,
    user_repo: UserRepository = Depends(get_user_repository),
    memory_service: MemoryService = Depends(get_memory_service),
    tx_factory: TransactionFactory = Depends(get_transaction_factory),
    provider: AIProvider = Depends(get_ai_provider),
    settings: Settings = Depends(get_settings),
) -> ConversationService:
    """Construct a ConversationService, or 503 when conversation storage is disabled."""
    conversation_repo = get_optional_conversation_repository(request)
    if conversation_repo is None:
        raise ServiceUnavailableError(
            code="CONVERSATIONS_DISABLED",
            message=(
                "Conversation storage is disabled on this server "
                "(set SAHAA_CONVERSATION_STORAGE_ENABLED=true)."
            ),
        )
    return ConversationService(
        conversation_repo,
        user_repo,
        memory_service,
        provider,
        transaction_factory=tx_factory,
        history_turns=settings.conversation_history_turns,
        max_context_memories=settings.memory_max_context_items,
        max_message_chars=settings.conversation_max_message_chars,
        extraction_enabled=settings.memory_extraction_enabled,
        max_extraction_candidates=settings.memory_extraction_max_candidates,
        simulated_memories=settings.dev_simulated_memories,
        speech_to_text=request.app.state.speech_to_text,
        max_audio_bytes=settings.stt_max_audio_bytes,
    )
