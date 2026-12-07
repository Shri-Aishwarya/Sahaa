"""Personal memory models with categories, approval workflow, and ownership."""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class MemoryCategory(str, Enum):
    """Life-oriented memory categories aligned with Pillar 2."""

    STORY = "story"
    INTEREST = "interest"
    PERSON = "person"
    ROUTINE = "routine"
    PREFERENCE = "preference"
    ONGOING_THREAD = "ongoing_thread"


class MemoryStatus(str, Enum):
    """Consent lifecycle states for a personal memory."""

    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    ARCHIVED = "archived"


class MemoryRecord(BaseModel):
    """Stored personal memory record owned by a single user."""

    memory_id: str
    owner_uid: str = Field(min_length=1, max_length=128)
    status: MemoryStatus
    category: MemoryCategory
    title: str = Field(min_length=1, max_length=80)
    content_ta: str = Field(min_length=1, max_length=500)
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=5)
    is_pinned: bool = False
    source_session_id: str | None = Field(default=None, max_length=128)
    source_quote: str | None = Field(default=None, max_length=500)
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    supersedes_memory_id: str | None = None
    last_referenced_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MemoryCandidateCreateRequest(BaseModel):
    """Request to stage an extracted memory candidate awaiting user approval."""

    category: MemoryCategory
    title: str = Field(min_length=1, max_length=80)
    content_ta: str = Field(min_length=1, max_length=500)
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=5)
    source_session_id: str = Field(min_length=1, max_length=128)
    source_quote: str = Field(min_length=1, max_length=500)
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    supersedes_memory_id: str | None = None


class MemoryCreateRequest(BaseModel):
    """Request for a user to manually add an approved personal memory."""

    category: MemoryCategory
    title: str = Field(min_length=1, max_length=80)
    content_ta: str = Field(min_length=1, max_length=500)
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=5)
    is_pinned: bool = False


class MemoryUpdateRequest(BaseModel):
    """Partial update payload to edit, approve, archive, or pin a memory."""

    status: MemoryStatus | None = None
    category: MemoryCategory | None = None
    title: str | None = Field(default=None, min_length=1, max_length=80)
    content_ta: str | None = Field(default=None, min_length=1, max_length=500)
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = Field(default=None, max_length=5)
    is_pinned: bool | None = None


class MemoryBatchDecision(BaseModel):
    """Single decision inside a batch candidate review request."""

    memory_id: str = Field(min_length=1)
    action: Literal["approve", "delete"]


class MemoryBatchReviewRequest(BaseModel):
    """Batch approval or deletion of extracted memory candidates."""

    decisions: list[MemoryBatchDecision] = Field(min_length=1, max_length=50)


class MemoryListResponse(BaseModel):
    """Paginated memory list response."""

    items: list[MemoryRecord]
    total: int
    next_offset: int | None = None


class MemoryContextResponse(BaseModel):
    """Approved-only memory records eligible for session prompt injection."""

    items: list[MemoryRecord]
    total: int
