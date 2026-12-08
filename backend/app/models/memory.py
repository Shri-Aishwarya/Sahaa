"""Personal memory models with categories, approval workflow, and ownership."""

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

# Request text that is trimmed before length checks, so whitespace-only values are rejected.
TitleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ContentText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]

# PATCH fields that may be omitted but never set to null (the stored column is NOT NULL).
MEMORY_NON_NULLABLE_UPDATE_FIELDS = (
    "status",
    "category",
    "title",
    "content_ta",
    "tags",
    "is_pinned",
)


def reject_explicit_null(value: Any) -> Any:
    """Reject an explicitly sent null for a field that cannot be cleared.

    Used as a ``mode="before"`` field validator. Pydantic does not validate
    defaults, so omitted fields never reach this check; only a null that the
    client actually sent does.
    """
    if value is None:
        raise ValueError("This field cannot be null. Omit it to leave it unchanged.")
    return value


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
    title: TitleText
    content_ta: ContentText
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=5)
    source_session_id: str = Field(min_length=1, max_length=128)
    source_quote: str = Field(min_length=1, max_length=500)
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    supersedes_memory_id: str | None = None


class MemoryCreateRequest(BaseModel):
    """Request for a user to manually add an approved personal memory."""

    category: MemoryCategory
    title: TitleText
    content_ta: ContentText
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=5)
    is_pinned: bool = False


class MemoryUpdateRequest(BaseModel):
    """Partial update payload to edit, approve, archive, restore, or pin a memory.

    PATCH contract:
    - An omitted field is left unchanged.
    - ``content_en`` is the only nullable field; null (or an empty string) clears it.
    - Every other field rejects an explicit null with 400 ``VALIDATION_ERROR``.
    - Unknown or read-only fields (``owner_uid``, ``source_quote``, ...) are rejected.
    """

    model_config = ConfigDict(extra="forbid")

    status: MemoryStatus | None = None
    category: MemoryCategory | None = None
    title: TitleText | None = None
    content_ta: ContentText | None = None
    content_en: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = Field(default=None, max_length=5)
    is_pinned: bool | None = None

    _reject_nulls = field_validator(*MEMORY_NON_NULLABLE_UPDATE_FIELDS, mode="before")(
        reject_explicit_null
    )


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
