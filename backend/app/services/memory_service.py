"""Personal memory service enforcing ownership, grounding, and approval rules."""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from uuid import uuid4

from ..core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from ..models.memory import (
    MemoryBatchReviewRequest,
    MemoryCandidateCreateRequest,
    MemoryCategory,
    MemoryCreateRequest,
    MemoryRecord,
    MemoryStatus,
    MemoryUpdateRequest,
)
from ..repositories.interfaces import MemoryRepository


def _clean_tags(tags: list[str]) -> list[str]:
    """Normalize and deduplicate up to 5 non-empty tags."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        tag = raw.strip()
        if not tag:
            continue
        key = tag.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(tag)
        if len(cleaned) == 5:
            break
    return cleaned


TransactionFactory = Callable[[], AbstractContextManager[object]]


class MemoryService:
    """Business logic for Pillar 2 personal memory lifecycle and strict isolation."""

    def __init__(
        self,
        memory_repo: MemoryRepository,
        *,
        min_confidence: float = 0.70,
        transaction_factory: TransactionFactory | None = None,
    ) -> None:
        self._repo = memory_repo
        self._min_confidence = min_confidence
        self._tx = transaction_factory or nullcontext

    def _get_owned_or_raise(self, caller_uid: str, memory_id: str) -> MemoryRecord:
        record = self._repo.get_by_id(memory_id)
        if record is None:
            raise NotFoundError(
                code="MEMORY_NOT_FOUND",
                message="The requested memory does not exist.",
            )
        if record.owner_uid != caller_uid:
            raise ForbiddenError(
                code="FORBIDDEN",
                message="You do not have permission to access another user's memory.",
            )
        return record

    def create_candidate(
        self,
        owner_uid: str,
        payload: MemoryCandidateCreateRequest,
    ) -> MemoryRecord:
        """Stage a grounded memory candidate in `pending_approval` status."""
        quote = payload.source_quote.strip()
        if not quote:
            raise ValidationAppError(
                code="UNGROUNDED_MEMORY_CANDIDATE",
                message="Memory candidates must include a non-empty source_quote.",
            )

        if payload.extraction_confidence < self._min_confidence:
            raise ValidationAppError(
                code="LOW_CONFIDENCE_CANDIDATE",
                message=(
                    f"Extraction confidence {payload.extraction_confidence:.2f} is below "
                    f"the minimum threshold {self._min_confidence:.2f}."
                ),
            )

        if payload.supersedes_memory_id is not None:
            self._get_owned_or_raise(owner_uid, payload.supersedes_memory_id)

        now = datetime.now(UTC)
        candidate = MemoryRecord(
            memory_id=f"mem_{uuid4().hex}",
            owner_uid=owner_uid,
            status=MemoryStatus.PENDING_APPROVAL,
            category=payload.category,
            title=payload.title.strip(),
            content_ta=payload.content_ta.strip(),
            content_en=payload.content_en.strip() if payload.content_en else None,
            tags=_clean_tags(payload.tags),
            is_pinned=False,
            source_session_id=payload.source_session_id.strip(),
            source_quote=quote,
            extraction_confidence=payload.extraction_confidence,
            supersedes_memory_id=payload.supersedes_memory_id,
            created_at=now,
            updated_at=now,
        )
        return self._repo.create(candidate)

    def create_manual_memory(
        self,
        owner_uid: str,
        payload: MemoryCreateRequest,
    ) -> MemoryRecord:
        """Create an explicitly user-authored memory directly in `approved` status."""
        now = datetime.now(UTC)
        memory = MemoryRecord(
            memory_id=f"mem_{uuid4().hex}",
            owner_uid=owner_uid,
            status=MemoryStatus.APPROVED,
            category=payload.category,
            title=payload.title.strip(),
            content_ta=payload.content_ta.strip(),
            content_en=payload.content_en.strip() if payload.content_en else None,
            tags=_clean_tags(payload.tags),
            is_pinned=payload.is_pinned,
            created_at=now,
            updated_at=now,
        )
        return self._repo.create(memory)

    def get_memory(self, caller_uid: str, memory_id: str) -> MemoryRecord:
        """Fetch a single memory owned by the caller."""
        return self._get_owned_or_raise(caller_uid, memory_id)

    def list_memories(
        self,
        caller_uid: str,
        *,
        status: MemoryStatus | None = None,
        category: MemoryCategory | None = None,
        query: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[MemoryRecord], int]:
        """List memories owned by the caller."""
        return self._repo.list_for_user(
            caller_uid,
            status=status,
            category=category,
            query=query,
            limit=limit,
            offset=offset,
        )

    def approve_memory(self, caller_uid: str, memory_id: str) -> MemoryRecord:
        """Approve a pending memory candidate so it becomes eligible for retrieval."""
        record = self._get_owned_or_raise(caller_uid, memory_id)
        if record.status == MemoryStatus.ARCHIVED:
            raise ConflictError(
                code="INVALID_STATE_TRANSITION",
                message="Archived memories cannot be approved via the approve endpoint.",
            )
        if record.status == MemoryStatus.APPROVED:
            return record

        updated = record.model_copy(
            update={
                "status": MemoryStatus.APPROVED,
                "updated_at": datetime.now(UTC),
            }
        )
        return self._repo.update(updated)

    def update_memory(
        self,
        caller_uid: str,
        memory_id: str,
        payload: MemoryUpdateRequest,
    ) -> MemoryRecord:
        """Edit, approve, archive, or pin/unpin a memory owned by the caller."""
        record = self._get_owned_or_raise(caller_uid, memory_id)
        updates = payload.model_dump(exclude_unset=True)

        target_status = updates.get("status", record.status)
        if (
            target_status == MemoryStatus.PENDING_APPROVAL
            and record.status != MemoryStatus.PENDING_APPROVAL
        ):
            raise ConflictError(
                code="INVALID_STATE_TRANSITION",
                message="An approved or archived memory cannot revert to pending_approval.",
            )

        target_pinned = updates.get("is_pinned", record.is_pinned)
        if target_status == MemoryStatus.ARCHIVED and "is_pinned" not in updates:
            target_pinned = False
            updates["is_pinned"] = False

        if target_pinned and target_status != MemoryStatus.APPROVED:
            raise ConflictError(
                code="APPROVAL_REQUIRED",
                message="Only approved memories can be pinned.",
            )

        if "title" in updates and updates["title"] is not None:
            updates["title"] = updates["title"].strip()
        if "content_ta" in updates and updates["content_ta"] is not None:
            updates["content_ta"] = updates["content_ta"].strip()
        if "content_en" in updates and updates["content_en"] is not None:
            updates["content_en"] = updates["content_en"].strip() or None
        if "tags" in updates and updates["tags"] is not None:
            updates["tags"] = _clean_tags(updates["tags"])

        updated = record.model_copy(
            update={
                **updates,
                "updated_at": datetime.now(UTC),
            }
        )
        return self._repo.update(updated)

    def batch_review(
        self,
        caller_uid: str,
        payload: MemoryBatchReviewRequest,
    ) -> dict[str, list[str]]:
        """Atomically validate ownership and apply approve/delete decisions."""
        with self._tx():
            validated: list[tuple[MemoryRecord, str]] = []
            for decision in payload.decisions:
                record = self._get_owned_or_raise(caller_uid, decision.memory_id)
                if decision.action == "approve" and record.status == MemoryStatus.ARCHIVED:
                    raise ConflictError(
                        code="INVALID_STATE_TRANSITION",
                        message=f"Memory {record.memory_id} is archived and cannot be approved.",
                    )
                validated.append((record, decision.action))

            approved_ids: list[str] = []
            deleted_ids: list[str] = []
            for record, action in validated:
                if action == "approve":
                    self.approve_memory(caller_uid, record.memory_id)
                    approved_ids.append(record.memory_id)
                else:
                    self._repo.delete(record.memory_id)
                    deleted_ids.append(record.memory_id)

            return {"approved_ids": approved_ids, "deleted_ids": deleted_ids}

    def delete_memory(self, caller_uid: str, memory_id: str) -> None:
        """Hard-delete a memory owned by the caller."""
        self._get_owned_or_raise(caller_uid, memory_id)
        self._repo.delete(memory_id)

    def retrieve_approved_context(
        self,
        caller_uid: str,
        *,
        query: str | None = None,
        limit: int = 8,
    ) -> list[MemoryRecord]:
        """Return approved-only memories for conversational continuity."""
        with self._tx():
            records = self._repo.retrieve_approved_context(
                caller_uid,
                query=query,
                limit=limit,
            )
            now = datetime.now(UTC)
            refreshed: list[MemoryRecord] = []
            for rec in records:
                updated = rec.model_copy(update={"last_referenced_at": now})
                refreshed.append(self._repo.update(updated))
            return refreshed
