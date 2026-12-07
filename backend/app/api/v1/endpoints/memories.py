"""Personal memory candidate, approval, retrieval, editing, and deletion endpoints."""

from fastapi import APIRouter, Depends, Query, status

from ....core.auth import get_current_user_id
from ....core.config import Settings, get_settings
from ....models.memory import (
    MemoryBatchReviewRequest,
    MemoryCandidateCreateRequest,
    MemoryCategory,
    MemoryContextResponse,
    MemoryCreateRequest,
    MemoryListResponse,
    MemoryRecord,
    MemoryStatus,
    MemoryUpdateRequest,
)
from ....services.memory_service import MemoryService
from ...deps import get_memory_service

router = APIRouter()


@router.post(
    "/candidates",
    response_model=MemoryRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_memory_candidate(
    payload: MemoryCandidateCreateRequest,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRecord:
    """Stage an extracted memory candidate awaiting user approval."""
    return memory_service.create_candidate(uid, payload)


@router.post(
    "",
    response_model=MemoryRecord,
    status_code=status.HTTP_201_CREATED,
)
async def create_manual_memory(
    payload: MemoryCreateRequest,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRecord:
    """Manually add an approved memory for the authenticated user."""
    return memory_service.create_manual_memory(uid, payload)


@router.get("", response_model=MemoryListResponse)
async def list_memories(
    memory_status: MemoryStatus | None = Query(default=None, alias="status"),
    category: MemoryCategory | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    limit: int | None = Query(default=None, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
    settings: Settings = Depends(get_settings),
) -> MemoryListResponse:
    """List personal memories owned by the authenticated user."""
    resolved_limit = limit or settings.memory_default_limit
    items, total = memory_service.list_memories(
        uid,
        status=memory_status,
        category=category,
        query=q,
        limit=resolved_limit,
        offset=offset,
    )
    next_offset = offset + len(items) if offset + len(items) < total else None
    return MemoryListResponse(items=items, total=total, next_offset=next_offset)


@router.get("/context", response_model=MemoryContextResponse)
async def retrieve_memory_context(
    q: str | None = Query(default=None, max_length=200),
    limit: int | None = Query(default=None, ge=1, le=20),
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
    settings: Settings = Depends(get_settings),
) -> MemoryContextResponse:
    """Retrieve approved-only memories eligible for conversation context."""
    resolved_limit = limit or settings.memory_max_context_items
    items = memory_service.retrieve_approved_context(
        uid,
        query=q,
        limit=resolved_limit,
    )
    return MemoryContextResponse(items=items, total=len(items))


@router.post("/batch-review")
async def batch_review_memories(
    payload: MemoryBatchReviewRequest,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> dict[str, list[str]]:
    """Approve or delete multiple candidate memories owned by the caller."""
    return memory_service.batch_review(uid, payload)


@router.get("/{memory_id}", response_model=MemoryRecord)
async def get_memory(
    memory_id: str,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRecord:
    """Get a single personal memory owned by the authenticated user."""
    return memory_service.get_memory(uid, memory_id)


@router.post("/{memory_id}/approve", response_model=MemoryRecord)
async def approve_memory(
    memory_id: str,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRecord:
    """Approve a pending memory candidate."""
    return memory_service.approve_memory(uid, memory_id)


@router.patch("/{memory_id}", response_model=MemoryRecord)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRecord:
    """Edit, approve, archive, or pin a personal memory."""
    return memory_service.update_memory(uid, memory_id, payload)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: str,
    uid: str = Depends(get_current_user_id),
    memory_service: MemoryService = Depends(get_memory_service),
) -> None:
    """Permanently delete a personal memory owned by the caller."""
    memory_service.delete_memory(uid, memory_id)
