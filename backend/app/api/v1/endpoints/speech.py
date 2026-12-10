"""Voice capability discovery for the app."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ....core.auth import get_current_user_id
from ....core.config import Settings, get_settings
from ....services.speech_to_text import ACCEPTED_AUDIO_TYPES

router = APIRouter()


class SpeechToTextCapability(BaseModel):
    available: bool
    provider: str
    model: str | None
    accepted_types: list[str]
    max_audio_bytes: int
    max_recording_seconds: int


class TextToSpeechCapability(BaseModel):
    server_available: bool
    note: str


class SpeechCapabilities(BaseModel):
    speech_to_text: SpeechToTextCapability
    text_to_speech: TextToSpeechCapability


@router.get("/capabilities", response_model=SpeechCapabilities)
def speech_capabilities(
    request: Request,
    _uid: str = Depends(get_current_user_id),
    settings: Settings = Depends(get_settings),
) -> SpeechCapabilities:
    """What voice features this server supports right now. Makes no external calls."""
    stt = request.app.state.speech_to_text
    return SpeechCapabilities(
        speech_to_text=SpeechToTextCapability(
            available=stt.available,
            provider=stt.name,
            model=stt.model,
            accepted_types=sorted(ACCEPTED_AUDIO_TYPES),
            max_audio_bytes=settings.stt_max_audio_bytes,
            max_recording_seconds=settings.voice_max_recording_seconds,
        ),
        text_to_speech=TextToSpeechCapability(
            server_available=False,
            note="Replies are read aloud by the device's own text-to-speech engine.",
        ),
    )
