"""Conversation endpoints: text messages, and push-to-talk voice input.

Voice input is two steps, so the user stays in control of what is stored:
1. `POST /{id}/transcriptions` with the recorded audio as the raw request body
   returns a transcript. Nothing is stored; the audio is discarded.
2. The user reviews or edits the text and sends it with `POST /{id}/messages`
   and `input_mode: "voice"`.
Real-time streaming voice (Gemini Live) is a separate, later milestone.
"""

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.concurrency import run_in_threadpool

from ....core.auth import get_current_user_id
from ....core.config import Settings, get_settings
from ....models.conversation import (
    ConversationDetail,
    ConversationEndResponse,
    ConversationListResponse,
    ConversationRecord,
    MessageRequest,
    MessageResponse,
    TranscriptionResponse,
)
from ....services.conversation_service import ConversationService
from ....services.speech_to_text import AudioTooLargeError, normalise_audio_type
from ...deps import get_conversation_service

router = APIRouter()


@router.post("", response_model=ConversationRecord, status_code=status.HTTP_201_CREATED)
def start_conversation(
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationRecord:
    """Start a session; the user's approved memories are attached as context."""
    return service.start(uid)


@router.get("", response_model=ConversationListResponse)
def list_conversations(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationListResponse:
    items, total = service.list(uid, limit=limit, offset=offset)
    next_offset = offset + len(items) if offset + len(items) < total else None
    return ConversationListResponse(items=items, total=total, next_offset=next_offset)


@router.get("/{session_id}", response_model=ConversationDetail)
def get_conversation(
    session_id: str,
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationDetail:
    return service.get(uid, session_id)


@router.post("/{session_id}/messages", response_model=MessageResponse)
def send_message(
    session_id: str,
    payload: MessageRequest,
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
) -> MessageResponse:
    """Send a message and receive Sahaa's reply. Both turns are stored together."""
    return service.send_message(uid, session_id, payload.text, payload.input_mode)


async def _read_body_limited(request: Request, max_bytes: int) -> bytes:
    """Read the request body, refusing more than `max_bytes` without buffering it all."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise AudioTooLargeError(max_bytes)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise AudioTooLargeError(max_bytes)
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/{session_id}/transcriptions",
    response_model=TranscriptionResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def transcribe_recording(
    session_id: str,
    request: Request,
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
    settings: Settings = Depends(get_settings),
) -> TranscriptionResponse:
    """Transcribe a push-to-talk recording (raw audio body, `Content-Type: audio/...`).

    Returns text for the user to review; stores nothing.
    """
    content_type = request.headers.get("content-type")
    normalise_audio_type(content_type)  # 415 before reading the body
    audio = await _read_body_limited(request, settings.stt_max_audio_bytes)
    return await run_in_threadpool(service.transcribe, uid, session_id, audio, content_type)


@router.post("/{session_id}/end", response_model=ConversationEndResponse)
def end_conversation(
    session_id: str,
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationEndResponse:
    """End the session and propose grounded memory candidates for review."""
    return service.end(uid, session_id)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    session_id: str,
    uid: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
) -> None:
    service.delete(uid, session_id)
