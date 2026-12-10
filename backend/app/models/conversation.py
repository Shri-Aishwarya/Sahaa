"""Conversation session and turn models (text conversation; voice comes later)."""

from datetime import datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class ConversationStatus(str, Enum):
    ACTIVE = "active"
    ENDED = "ended"


class TurnRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


# "simulated": development-only TEST suggestions were created without AI
# (SAHAA_DEV_SIMULATED_MEMORIES); see memory_extraction.simulate_candidates.
# How a user turn was produced.
InputMode = Literal["text", "voice"]

ExtractionStatus = Literal["not_started", "completed", "skipped", "failed", "simulated"]


class ConversationRecord(BaseModel):
    """One conversation session owned by a single user."""

    session_id: str
    owner_uid: str = Field(min_length=1, max_length=128)
    status: ConversationStatus
    provider: str = Field(min_length=1, max_length=40)
    model: str | None = Field(default=None, max_length=120)
    # Audit trail: which approved memories were supplied to the AI for this session.
    injected_memory_ids: list[str] = Field(default_factory=list)
    turn_count: int = Field(default=0, ge=0)
    extraction_status: ExtractionStatus = "not_started"
    # False once turns were deleted at session end because the user turned off
    # privacy.save_transcripts.
    transcript_saved: bool = True
    started_at: datetime
    ended_at: datetime | None = None
    updated_at: datetime


class TurnRecord(BaseModel):
    """One message in a conversation."""

    turn_id: str
    session_id: str
    owner_uid: str = Field(min_length=1, max_length=128)
    seq: int = Field(ge=1)
    role: TurnRole
    text: str = Field(min_length=1, max_length=8000)
    # Set on user turns when the basic distress check matched (see services/safety.py).
    safety_flag: str | None = Field(default=None, max_length=40)
    # How the user produced this turn. "voice": spoken, transcribed, and then
    # confirmed (and possibly edited) by the user before sending. Assistant
    # turns are always "text". Audio itself is never stored.
    input_mode: InputMode = "text"
    created_at: datetime


MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class MessageRequest(BaseModel):
    """A user message sent to an active conversation."""

    model_config = ConfigDict(extra="forbid")

    text: MessageText
    input_mode: InputMode = "text"


class TranscriptionResponse(BaseModel):
    """Speech-to-text result. Nothing is stored: the user reviews the text and
    sends it with `POST /conversations/{id}/messages` (`input_mode: "voice"`)."""

    text: str
    provider: str
    model: str | None = None
    language_hint: str
    stored: Literal[False] = False


class SafetyResource(BaseModel):
    name: str
    phone: str
    description: str


class MessageResponse(BaseModel):
    """Result of one exchange: the stored user turn and the assistant reply."""

    conversation: ConversationRecord
    user_turn: TurnRecord
    assistant_turn: TurnRecord
    # Non-empty when the basic distress check matched the user's message.
    safety_resources: list[SafetyResource] = Field(default_factory=list)
    # True when replies come from the development stub, not a real AI model.
    is_stub_reply: bool = False


class ConversationDetail(BaseModel):
    conversation: ConversationRecord
    turns: list[TurnRecord]


class ConversationListResponse(BaseModel):
    items: list[ConversationRecord]
    total: int
    next_offset: int | None = None


class ConversationEndResponse(BaseModel):
    conversation: ConversationRecord
    # Pending memory candidates created from this session, awaiting user review.
    candidate_memory_ids: list[str] = Field(default_factory=list)
