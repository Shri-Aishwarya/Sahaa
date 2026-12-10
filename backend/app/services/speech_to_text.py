"""Speech-to-text (voice input) providers and audio validation.

The app records a short clip only while the user holds a recording open, then
uploads it for transcription. The server:
- validates type, size and file signature,
- transcribes it in memory with the configured provider,
- never stores or logs the audio or the transcript (the user reviews the text
  and sends it as a normal message).

Providers:
- `UnconfiguredSpeechToText` (default): reports that transcription is not
  connected. Nothing is ever faked.
- `GeminiSpeechToText`: Gemini Developer API with inline audio. Implemented
  and tested against a mocked HTTP API only; Tamil/Tanglish accuracy is
  unmeasured until it is run live (see evaluation/).
Future Tamil-specialised providers implement `SpeechToTextProvider`.
"""

from abc import ABC, abstractmethod
import base64
from dataclasses import dataclass

from ..core.config import Settings
from ..core.exceptions import SahaaAppError, ValidationAppError
from ..models.user import LanguageMix
from .ai_provider import AIProviderError, GeminiProvider


class SpeechToTextError(Exception):
    """A transcription failed. `code` is a stable API error code."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class Transcript:
    text: str


class SpeechToTextProvider(ABC):
    name: str
    model: str | None = None
    available: bool = True

    @abstractmethod
    def transcribe(self, audio: bytes, mime_type: str, *, language_hint: str) -> Transcript:
        """Return the transcript. Raise SpeechToTextError on failure or no speech."""


class UnconfiguredSpeechToText(SpeechToTextProvider):
    available = False

    def __init__(self, name: str = "none", reason: str = "Speech recognition is not connected on this server.") -> None:
        self.name = name
        self._reason = reason

    def transcribe(self, audio: bytes, mime_type: str, *, language_hint: str) -> Transcript:
        raise SpeechToTextError("STT_NOT_CONFIGURED", self._reason)


NO_SPEECH_MARKER = "[NO_SPEECH]"

_LANGUAGE_HINTS = {
    LanguageMix.TANGLISH: "Tamil mixed with English (Tanglish)",
    LanguageMix.TAMIL_PRIMARY: "mostly Tamil, with some English words",
    LanguageMix.TAMIL_PURE: "Tamil",
}


def language_hint_for(language_mix: LanguageMix) -> str:
    return _LANGUAGE_HINTS.get(language_mix, "Tamil or English")


def transcription_instruction(language_hint: str) -> str:
    return (
        "You are a speech-to-text engine. Transcribe the speaker's words exactly as spoken. "
        f"The speaker usually speaks {language_hint}. Write Tamil words in Tamil script and "
        "English words in Latin script, as spoken; do not translate, correct, summarise, "
        "answer or add anything. Do not guess unclear words: mark them as [unclear]. "
        f"If there is no intelligible speech, output exactly {NO_SPEECH_MARKER}. "
        "Output only the transcript."
    )


class GeminiSpeechToText(SpeechToTextProvider):
    name = "gemini"

    def __init__(self, gemini: GeminiProvider) -> None:
        self._gemini = gemini
        self.model = gemini.model

    def transcribe(self, audio: bytes, mime_type: str, *, language_hint: str) -> Transcript:
        body = {
            "systemInstruction": {"parts": [{"text": transcription_instruction(language_hint)}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": mime_type, "data": base64.b64encode(audio).decode("ascii")}},
                        {"text": "Transcribe this recording."},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 1024},
        }
        try:
            text = self._gemini.generate_content(body).strip()
        except AIProviderError as exc:
            code = "STT_" + exc.code.removeprefix("AI_")
            raise SpeechToTextError(code, exc.message.replace("AI service", "speech service"), retryable=exc.retryable) from exc
        if not text or text == NO_SPEECH_MARKER:
            raise SpeechToTextError("STT_NO_SPEECH", "No speech was recognised in the recording.")
        return Transcript(text=text)


def build_speech_to_text(settings: Settings) -> SpeechToTextProvider:
    if settings.stt_provider == "none":
        return UnconfiguredSpeechToText()
    model = settings.stt_model or settings.gemini_model
    missing = [
        name
        for name, value in (("SAHAA_GEMINI_API_KEY", settings.gemini_api_key), ("SAHAA_STT_MODEL or SAHAA_GEMINI_MODEL", model))
        if not value
    ]
    if missing:
        return UnconfiguredSpeechToText(
            "gemini", f"Gemini speech recognition is selected but not configured: set {', '.join(missing)}."
        )
    assert settings.gemini_api_key is not None and model is not None
    return GeminiSpeechToText(
        GeminiProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model=model,
            api_base=settings.gemini_api_base,
            timeout_seconds=settings.gemini_timeout_seconds,
            max_output_tokens=1024,
            temperature=0.0,
        )
    )


# --- audio validation -----------------------------------------------------------

# Canonical MIME type -> accepted aliases. Recording formats used by the app:
# Android AAC (ADTS), iOS WAV, web WebM/Opus.
ACCEPTED_AUDIO_TYPES: dict[str, tuple[str, ...]] = {
    "audio/aac": ("audio/aac", "audio/aacp", "audio/x-aac"),
    "audio/wav": ("audio/wav", "audio/wave", "audio/x-wav", "audio/vnd.wave"),
    "audio/webm": ("audio/webm",),
    "audio/mp4": ("audio/mp4", "audio/m4a", "audio/x-m4a"),
    "audio/ogg": ("audio/ogg", "audio/opus"),
    "audio/mpeg": ("audio/mpeg", "audio/mp3"),
    "audio/flac": ("audio/flac", "audio/x-flac"),
}
_ALIASES = {alias: canonical for canonical, aliases in ACCEPTED_AUDIO_TYPES.items() for alias in aliases}
MIN_AUDIO_BYTES = 64


def _signature_matches(canonical: str, data: bytes) -> bool:
    head = data[:16]
    if canonical == "audio/wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if canonical == "audio/webm":
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if canonical == "audio/mp4":
        return head[4:8] == b"ftyp"
    if canonical == "audio/ogg":
        return head[:4] == b"OggS"
    if canonical == "audio/flac":
        return head[:4] == b"fLaC"
    if canonical == "audio/aac":
        return head[:4] == b"ADIF" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xF6 == 0xF0)
    if canonical == "audio/mpeg":
        return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    return False


class UnsupportedAudioError(SahaaAppError):
    def __init__(self, message: str) -> None:
        super().__init__(status_code=415, code="UNSUPPORTED_AUDIO_TYPE", message=message,
                         details={"accepted_types": sorted(ACCEPTED_AUDIO_TYPES)})


class AudioTooLargeError(SahaaAppError):
    def __init__(self, max_bytes: int) -> None:
        super().__init__(status_code=413, code="AUDIO_TOO_LARGE",
                         message=f"The recording is larger than {max_bytes} bytes.",
                         details={"max_bytes": max_bytes})


def normalise_audio_type(content_type: str | None) -> str:
    """Map a Content-Type header (parameters allowed) to a canonical audio type, or raise 415."""
    base = (content_type or "").split(";", 1)[0].strip().lower()
    canonical = _ALIASES.get(base)
    if canonical is None:
        raise UnsupportedAudioError(f"Unsupported audio type '{base or '(none)'}'.")
    return canonical


def validate_audio(data: bytes, canonical_type: str, max_bytes: int) -> None:
    if len(data) > max_bytes:
        raise AudioTooLargeError(max_bytes)
    if len(data) < MIN_AUDIO_BYTES:
        raise ValidationAppError(code="AUDIO_EMPTY", message="The recording is empty or too short.")
    if not _signature_matches(canonical_type, data):
        raise ValidationAppError(
            code="AUDIO_INVALID",
            message=f"The recording does not look like {canonical_type} audio.",
        )
