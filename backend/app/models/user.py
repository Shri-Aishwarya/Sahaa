"""User profile, dialect, accessibility, and privacy Pydantic models."""

from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .memory import reject_explicit_null

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Dialect(str, Enum):
    """Supported Tamil regional dialect targets (Pillar 1)."""

    COIMBATORE = "coimbatore"
    TIRUNELVELI = "tirunelveli"
    CHENNAI = "chennai"
    STANDARD = "standard"


class LanguageMix(str, Enum):
    """Preferred conversational Tamil/English code-switching balance."""

    TAMIL_PRIMARY = "tamil_primary"
    TANGLISH = "tanglish"
    TAMIL_PURE = "tamil_pure"


class MemoryApprovalMode(str, Enum):
    """How extracted memory candidates are confirmed (Pillar 2)."""

    MANUAL_REVIEW = "manual_review"
    VOICE_CONFIRM = "voice_confirm"


class AccessibilitySettings(BaseModel):
    """Accessibility preferences supporting Pillar 4."""

    font_scale: float = Field(default=1.0, ge=1.0, le=1.5)
    high_contrast: bool = False
    show_live_captions: bool = True
    haptic_feedback: bool = True


class AccessibilitySettingsUpdate(BaseModel):
    """Partial update payload for accessibility settings (fields may be omitted, not nulled)."""

    model_config = ConfigDict(extra="forbid")

    font_scale: float | None = Field(default=None, ge=1.0, le=1.5)
    high_contrast: bool | None = None
    show_live_captions: bool | None = None
    haptic_feedback: bool | None = None

    _reject_nulls = field_validator(
        "font_scale", "high_contrast", "show_live_captions", "haptic_feedback", mode="before"
    )(reject_explicit_null)


class PrivacySettings(BaseModel):
    """User privacy and consent controls."""

    save_transcripts: bool = True
    memory_approval_mode: MemoryApprovalMode = MemoryApprovalMode.MANUAL_REVIEW


class PrivacySettingsUpdate(BaseModel):
    """Partial update payload for privacy settings (fields may be omitted, not nulled)."""

    model_config = ConfigDict(extra="forbid")

    save_transcripts: bool | None = None
    memory_approval_mode: MemoryApprovalMode | None = None

    _reject_nulls = field_validator(
        "save_transcripts", "memory_approval_mode", mode="before"
    )(reject_explicit_null)


class UserProfile(BaseModel):
    """Canonical user profile stored in the user repository."""

    uid: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)
    phone_e164: str | None = Field(default=None, max_length=20)
    primary_language: str = Field(default="ta-IN", min_length=2, max_length=16)
    preferred_dialect: Dialect = Dialect.STANDARD
    language_mix: LanguageMix = LanguageMix.TANGLISH
    speech_speed: float = Field(default=1.0, ge=0.75, le=1.25)
    voice_name: str = Field(default="Aoede", min_length=1, max_length=40)
    accessibility: AccessibilitySettings = Field(default_factory=AccessibilitySettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    onboarding_completed: bool = False
    created_at: datetime
    updated_at: datetime


class UserBootstrapRequest(BaseModel):
    """Initializes or fetches a user profile after authentication."""

    display_name: DisplayName
    primary_language: str = Field(default="ta-IN", min_length=2, max_length=16)
    preferred_dialect: Dialect = Dialect.STANDARD
    language_mix: LanguageMix = LanguageMix.TANGLISH
    speech_speed: float = Field(default=1.0, ge=0.75, le=1.25)


class UserProfileUpdateRequest(BaseModel):
    """Partial update payload for the authenticated user's profile.

    Same contract as memory PATCH: omitted fields are unchanged, explicit nulls
    are rejected (no profile field here is clearable), unknown fields are rejected.
    """

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName | None = None
    primary_language: str | None = Field(default=None, min_length=2, max_length=16)
    preferred_dialect: Dialect | None = None
    language_mix: LanguageMix | None = None
    speech_speed: float | None = Field(default=None, ge=0.75, le=1.25)
    voice_name: str | None = Field(default=None, min_length=1, max_length=40)
    onboarding_completed: bool | None = None
    accessibility: AccessibilitySettingsUpdate | None = None
    privacy: PrivacySettingsUpdate | None = None

    _reject_nulls = field_validator(
        "display_name",
        "primary_language",
        "preferred_dialect",
        "language_mix",
        "speech_speed",
        "voice_name",
        "onboarding_completed",
        "accessibility",
        "privacy",
        mode="before",
    )(reject_explicit_null)
