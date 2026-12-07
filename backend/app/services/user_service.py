"""User profile business logic and preference management."""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime

from ..core.exceptions import NotFoundError
from ..models.user import (
    AccessibilitySettings,
    PrivacySettings,
    UserBootstrapRequest,
    UserProfile,
    UserProfileUpdateRequest,
)
from ..repositories.interfaces import MemoryRepository, UserRepository

TransactionFactory = Callable[[], AbstractContextManager[object]]


class UserService:
    """Service abstraction over user profile persistence."""

    def __init__(
        self,
        user_repo: UserRepository,
        memory_repo: MemoryRepository | None = None,
        transaction_factory: TransactionFactory | None = None,
    ) -> None:
        self._user_repo = user_repo
        self._memory_repo = memory_repo
        self._tx = transaction_factory or nullcontext

    def bootstrap_user(self, uid: str, payload: UserBootstrapRequest) -> tuple[UserProfile, bool]:
        """Return existing user profile or create a new one on first sign-in."""
        existing = self._user_repo.get_by_uid(uid)
        if existing is not None:
            return existing, False

        now = datetime.now(UTC)
        profile = UserProfile(
            uid=uid,
            display_name=payload.display_name.strip(),
            primary_language=payload.primary_language,
            preferred_dialect=payload.preferred_dialect,
            language_mix=payload.language_mix,
            speech_speed=payload.speech_speed,
            accessibility=AccessibilitySettings(),
            privacy=PrivacySettings(),
            onboarding_completed=False,
            created_at=now,
            updated_at=now,
        )
        return self._user_repo.save(profile), True

    def get_profile(self, uid: str) -> UserProfile:
        """Return the authenticated user's profile or raise NotFoundError."""
        profile = self._user_repo.get_by_uid(uid)
        if profile is None:
            raise NotFoundError(
                code="USER_NOT_FOUND",
                message="User profile has not been initialized.",
            )
        return profile

    def update_profile(self, uid: str, payload: UserProfileUpdateRequest) -> UserProfile:
        """Apply partial preference updates to the authenticated user's profile."""
        profile = self.get_profile(uid)
        updates = payload.model_dump(exclude_unset=True, exclude={"accessibility", "privacy"})

        if "display_name" in updates and updates["display_name"] is not None:
            updates["display_name"] = updates["display_name"].strip()

        accessibility = profile.accessibility
        if payload.accessibility is not None:
            acc_updates = payload.accessibility.model_dump(exclude_unset=True)
            accessibility = accessibility.model_copy(update=acc_updates)

        privacy = profile.privacy
        if payload.privacy is not None:
            priv_updates = payload.privacy.model_dump(exclude_unset=True)
            privacy = privacy.model_copy(update=priv_updates)

        updated = profile.model_copy(
            update={
                **updates,
                "accessibility": accessibility,
                "privacy": privacy,
                "updated_at": datetime.now(UTC),
            }
        )
        return self._user_repo.save(updated)

    def delete_profile(self, uid: str) -> None:
        """Delete user profile and cascade-delete owned personal memories atomically."""
        with self._tx():
            existed = self._user_repo.delete(uid)
            if not existed:
                raise NotFoundError(
                    code="USER_NOT_FOUND",
                    message="User profile has not been initialized.",
                )
            if self._memory_repo is not None:
                self._memory_repo.delete_all_for_user(uid)
