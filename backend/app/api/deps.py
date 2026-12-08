"""FastAPI dependency providers and repository selection factory."""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from threading import RLock

from fastapi import Depends, Request

from ..core.config import Settings, get_settings
from ..db.sqlite import SQLiteDatabase
from ..repositories.in_memory import (
    InMemoryMemoryRepository,
    InMemoryTransactionManager,
    InMemoryUserRepository,
)
from ..repositories.interfaces import MemoryRepository, UserRepository
from ..repositories.sqlite import SQLiteMemoryRepository, SQLiteUserRepository
from ..services.memory_service import MemoryService
from ..services.user_service import UserService

TransactionFactory = Callable[[], AbstractContextManager[object]]


@dataclass(frozen=True)
class StorageBundle:
    """Selected repository implementations and optional database handle."""

    user_repo: UserRepository
    memory_repo: MemoryRepository
    db: SQLiteDatabase | None
    transaction_factory: TransactionFactory


def build_storage_bundle(settings: Settings) -> StorageBundle:
    """Select repository implementations based on `SAHAA_STORAGE_BACKEND`."""
    if settings.storage_backend == "sqlite":
        db = SQLiteDatabase(settings.resolved_database_path())
        return StorageBundle(
            user_repo=SQLiteUserRepository(db),
            memory_repo=SQLiteMemoryRepository(db),
            db=db,
            transaction_factory=db.transaction,
        )

    shared_lock = RLock()
    user_repo = InMemoryUserRepository(shared_lock)
    memory_repo = InMemoryMemoryRepository(shared_lock)
    tx_manager = InMemoryTransactionManager(shared_lock, user_repo, memory_repo)
    return StorageBundle(
        user_repo=user_repo,
        memory_repo=memory_repo,
        db=None,
        transaction_factory=tx_manager.transaction,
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


def get_user_service(
    user_repo: UserRepository = Depends(get_user_repository),
    memory_repo: MemoryRepository = Depends(get_memory_repository),
    tx_factory: TransactionFactory = Depends(get_transaction_factory),
) -> UserService:
    """Construct a UserService bound to active repositories."""
    return UserService(
        user_repo=user_repo,
        memory_repo=memory_repo,
        transaction_factory=tx_factory,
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
