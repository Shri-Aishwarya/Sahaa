"""Personal memory service enforcing ownership, grounding, and approval rules."""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from uuid import uuid4

from pydantic import ValidationError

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

# Status changes allowed through PATCH. Same-status updates are no-ops.
# - pending_approval -> approved   (user approves a candidate)
# - pending_approval -> archived   (user sets a candidate aside without approving it)
# - approved -> archived           (user hides a memory from conversation context)
# - archived -> approved           (user restores an archived memory)
# Nothing may return to pending_approval: approval is a one-way consent step.
ALLOWED_STATUS_TRANSITIONS: dict[MemoryStatus, frozenset[MemoryStatus]] = {
    MemoryStatus.PENDING_APPROVAL: frozenset(
        {MemoryStatus.PENDING_APPROVAL, MemoryStatus.APPROVED, MemoryStatus.ARCHIVED}
    ),
    MemoryStatus.APPROVED: frozenset({MemoryStatus.APPROVED, MemoryStatus.ARCHIVED}),
    MemoryStatus.ARCHIVED: frozenset({MemoryStatus.ARCHIVED, MemoryStatus.APPROVED}),
}


def check_status_transition(current: MemoryStatus, target: MemoryStatus) -> None:
    """Raise ConflictError unless `current -> target` is an allowed status change."""
    if target not in ALLOWED_STATUS_TRANSITIONS[current]:
        raise ConflictError(
            code="INVALID_STATE_TRANSITION",
            message=f"A memory cannot move from {current.value} to {target.value}.",
            details={"from": current.value, "to": target.value},
        )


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
            target = self._get_owned_or_raise(owner_uid, payload.supersedes_memory_id)
            if target.status != MemoryStatus.APPROVED:
                raise ConflictError(
                    code="SUPERSEDE_TARGET_NOT_APPROVED",
                    message=(
                        "Only an approved memory can be superseded; "
                        f"memory {target.memory_id} is {target.status.value}."
                    ),
                    details={
                        "superseded_memory_id": target.memory_id,
                        "status": target.status.value,
                    },
                )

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

    @staticmethod
    def _ensure_candidate_approvable(record: MemoryRecord) -> None:
        """Candidate review (approve endpoint, batch review) only acts on candidates.

        Restoring an archived memory is a separate, explicit user action done with
        PATCH ``{"status": "approved"}``, so candidate review refuses archived memories.
        """
        if record.status == MemoryStatus.ARCHIVED:
            raise ConflictError(
                code="INVALID_STATE_TRANSITION",
                message=(
                    f"Memory {record.memory_id} is archived. Candidate review cannot "
                    "approve it; restore it with PATCH status=approved instead."
                ),
                details={"from": record.status.value, "to": MemoryStatus.APPROVED.value},
            )

    # --- Supersession -------------------------------------------------------
    #
    # `supersedes_memory_id` links form a history tree per fact: the oldest
    # version is the root, each replacement points at the version it replaced.
    # Invariant: at most one memory in a tree is approved.
    #
    # When memory R becomes approved (through /approve, batch approve, or PATCH
    # status=approved, including restoring an archived memory):
    # - every approved ancestor of R is archived and unpinned, and R takes over
    #   the pin if any of them was pinned;
    # - if an approved memory is a descendant of R (a newer version), the request
    #   fails with 409 MEMORY_SUPERSEDED;
    # - if an approved memory is elsewhere in the tree (a competing replacement),
    #   the request fails with 409 SUPERSESSION_CONFLICT.
    # Removing (archiving or deleting) a replacement never restores anything.
    #
    # The checks and the writes run in one transaction. Every backend's
    # transaction excludes other writers for its whole duration (SQLite BEGIN
    # IMMEDIATE, the :memory: connection lock, the in-memory store lock), so a
    # concurrent approval cannot pass the same check before this one writes.
    # No schema constraint is used: see backend/README.md.

    _MAX_HISTORY_DEPTH = 1000  # defensive bound; links cannot form cycles via the API

    def _ancestors(self, record: MemoryRecord) -> list[MemoryRecord]:
        """Versions that `record` replaced, nearest first."""
        ancestors: list[MemoryRecord] = []
        seen = {record.memory_id}
        cursor = record
        while (
            cursor.supersedes_memory_id is not None
            and cursor.supersedes_memory_id not in seen
            and len(ancestors) < self._MAX_HISTORY_DEPTH
        ):
            parent = self._repo.get_by_id(cursor.supersedes_memory_id)
            if parent is None:
                break  # deleted; links to it are cleared on every backend
            if parent.owner_uid != record.owner_uid:
                raise ForbiddenError(
                    code="FORBIDDEN",
                    message="You do not have permission to supersede another user's memory.",
                )
            ancestors.append(parent)
            seen.add(parent.memory_id)
            cursor = parent
        return ancestors

    def _descendants(self, record: MemoryRecord) -> list[MemoryRecord]:
        """Every later version of `record`, at any depth."""
        found: list[MemoryRecord] = []
        seen = {record.memory_id}
        frontier = [record.memory_id]
        while frontier and len(found) < self._MAX_HISTORY_DEPTH:
            next_frontier: list[str] = []
            for memory_id in frontier:
                for child in self._repo.list_successors(record.owner_uid, memory_id):
                    if child.memory_id not in seen:
                        seen.add(child.memory_id)
                        found.append(child)
                        next_frontier.append(child.memory_id)
            frontier = next_frontier
        return found

    def _prepare_approval(self, record: MemoryRecord) -> tuple[list[MemoryRecord], str]:
        """Check `record` may become approved.

        Returns the approved ancestors to archive and the id of the history
        tree's root. Must run inside the transaction that does the writes.
        """
        ancestors = self._ancestors(record)
        root = ancestors[-1] if ancestors else record
        ancestor_ids = {item.memory_id for item in ancestors}
        newer_ids = {item.memory_id for item in self._descendants(record)}

        for member in [root, *self._descendants(root)]:
            if (
                member.status != MemoryStatus.APPROVED
                or member.memory_id == record.memory_id
                or member.memory_id in ancestor_ids
            ):
                continue
            if member.memory_id in newer_ids:
                raise ConflictError(
                    code="MEMORY_SUPERSEDED",
                    message=(
                        f"Memory {record.memory_id} was replaced by approved memory "
                        f"{member.memory_id}; archive or delete that memory first."
                    ),
                    details={
                        "memory_id": record.memory_id,
                        "approved_successor_id": member.memory_id,
                    },
                )
            raise ConflictError(
                code="SUPERSESSION_CONFLICT",
                message=(
                    f"Another version of this memory, {member.memory_id}, is already "
                    "approved; only one version can be approved at a time."
                ),
                details={
                    "memory_id": record.memory_id,
                    "superseded_memory_id": record.supersedes_memory_id,
                    "approved_successor_id": member.memory_id,
                },
            )

        to_archive = [item for item in ancestors if item.status == MemoryStatus.APPROVED]
        return to_archive, root.memory_id

    def _archive_superseded(self, targets: list[MemoryRecord], now: datetime) -> None:
        for target in targets:
            self._repo.update(
                target.model_copy(
                    update={"status": MemoryStatus.ARCHIVED, "is_pinned": False, "updated_at": now}
                )
            )

    def approve_memory(self, caller_uid: str, memory_id: str) -> MemoryRecord:
        """Approve a pending memory candidate so it becomes eligible for retrieval.

        If the candidate supersedes an approved memory, that memory is archived
        and its pin moves to the candidate, in the same transaction.
        """
        with self._tx():
            record = self._get_owned_or_raise(caller_uid, memory_id)
            self._ensure_candidate_approvable(record)
            if record.status == MemoryStatus.APPROVED:
                return record

            check_status_transition(record.status, MemoryStatus.APPROVED)
            superseded, _ = self._prepare_approval(record)
            now = datetime.now(UTC)
            updated = record.model_copy(
                update={
                    "status": MemoryStatus.APPROVED,
                    "is_pinned": record.is_pinned or any(item.is_pinned for item in superseded),
                    "updated_at": now,
                }
            )
            self._archive_superseded(superseded, now)
            return self._repo.update(updated)

    def update_memory(
        self,
        caller_uid: str,
        memory_id: str,
        payload: MemoryUpdateRequest,
    ) -> MemoryRecord:
        """Edit, approve, archive, restore, or pin/unpin a memory owned by the caller.

        The request model has already rejected explicit nulls for non-nullable
        fields, unknown fields, and blank text. The merged record is validated
        again before it is stored, so an invalid record can never reach either
        repository implementation.
        """
        with self._tx():
            record = self._get_owned_or_raise(caller_uid, memory_id)
            updates = payload.model_dump(exclude_unset=True)
            return self._apply_update(record, updates)

    def _apply_update(self, record: MemoryRecord, updates: dict) -> MemoryRecord:
        target_status = updates.get("status", record.status)
        check_status_transition(record.status, target_status)

        superseded: list[MemoryRecord] = []
        if target_status == MemoryStatus.APPROVED and record.status != MemoryStatus.APPROVED:
            superseded, _ = self._prepare_approval(record)
            if any(item.is_pinned for item in superseded) and "is_pinned" not in updates:
                updates["is_pinned"] = True

        target_pinned = updates.get("is_pinned", record.is_pinned)
        if target_status == MemoryStatus.ARCHIVED and "is_pinned" not in updates:
            target_pinned = False
            updates["is_pinned"] = False

        if target_pinned and target_status != MemoryStatus.APPROVED:
            raise ConflictError(
                code="APPROVAL_REQUIRED",
                message="Only approved memories can be pinned.",
            )

        if updates.get("content_en") is not None:
            updates["content_en"] = updates["content_en"].strip() or None
        if "tags" in updates:
            updates["tags"] = _clean_tags(updates["tags"])

        now = datetime.now(UTC)
        try:
            updated = MemoryRecord.model_validate(
                {
                    **record.model_dump(),
                    **updates,
                    "updated_at": now,
                }
            )
        except ValidationError as exc:
            # Defensive: request validation should already prevent this.
            raise ValidationAppError(
                code="VALIDATION_ERROR",
                message="The update would produce an invalid memory record.",
                details={"fields": sorted({str(err["loc"][0]) for err in exc.errors()})},
            ) from exc
        self._archive_superseded(superseded, now)
        return self._repo.update(updated)

    def batch_review(
        self,
        caller_uid: str,
        payload: MemoryBatchReviewRequest,
    ) -> dict[str, list[str]]:
        """Atomically validate ownership and apply approve/delete decisions."""
        memory_ids = [decision.memory_id for decision in payload.decisions]
        duplicates = sorted({mid for mid in memory_ids if memory_ids.count(mid) > 1})
        if duplicates:
            raise ValidationAppError(
                code="DUPLICATE_MEMORY_ID",
                message="Each memory may appear only once in a batch review.",
                details={"memory_ids": duplicates},
            )

        with self._tx():
            # Validate every decision before the first write. Writes re-check, and
            # the transaction rolls back everything if any of them fails.
            validated: list[tuple[MemoryRecord, str]] = []
            approved_in_tree: dict[str, str] = {}  # history-tree root -> memory approved in batch
            for decision in payload.decisions:
                record = self._get_owned_or_raise(caller_uid, decision.memory_id)
                if decision.action == "approve":
                    self._ensure_candidate_approvable(record)
                    if record.status != MemoryStatus.APPROVED:
                        _, root_id = self._prepare_approval(record)
                        if root_id in approved_in_tree:
                            raise ConflictError(
                                code="SUPERSESSION_CONFLICT",
                                message=(
                                    f"Memories {approved_in_tree[root_id]} and "
                                    f"{record.memory_id} are versions of the same memory; "
                                    "approve only one of them."
                                ),
                                details={
                                    "memory_ids": [approved_in_tree[root_id], record.memory_id],
                                },
                            )
                        approved_in_tree[root_id] = record.memory_id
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
        with self._tx():
            self._get_owned_or_raise(caller_uid, memory_id)
            self._repo.delete(memory_id)

    def retrieve_approved_context(
        self,
        caller_uid: str,
        *,
        query: str | None = None,
        limit: int = 8,
    ) -> list[MemoryRecord]:
        """Return approved-only memories for conversational continuity.

        Read-only. `last_referenced_at` is updated only when memories are
        actually injected into a conversation (see `mark_referenced`).
        """
        return self._repo.retrieve_approved_context(
            caller_uid,
            query=query,
            limit=limit,
        )

    def mark_referenced(self, caller_uid: str, memories: list[MemoryRecord]) -> list[MemoryRecord]:
        """Record that these approved memories were injected into a conversation."""
        with self._tx():
            now = datetime.now(UTC)
            refreshed: list[MemoryRecord] = []
            for record in memories:
                current = self._repo.get_by_id(record.memory_id)
                if current is None or current.owner_uid != caller_uid:
                    continue
                refreshed.append(
                    self._repo.update(current.model_copy(update={"last_referenced_at": now}))
                )
            return refreshed
