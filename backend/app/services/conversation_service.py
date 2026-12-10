"""Text conversation sessions: start, exchange messages, end, review, delete.

Flow per message: store nothing until the AI replies, then store the user turn
and the reply together in one transaction. The AI call happens outside the
transaction so a slow model never holds the database write lock.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
import logging
from uuid import uuid4

from ..core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    SahaaAppError,
    ServiceUnavailableError,
    UpstreamError,
    ValidationAppError,
)
from ..models.conversation import (
    ConversationDetail,
    ConversationEndResponse,
    ConversationRecord,
    ConversationStatus,
    InputMode,
    MessageResponse,
    TranscriptionResponse,
    TurnRecord,
    TurnRole,
)
from ..models.memory import MemoryRecord, MemoryStatus
from ..models.user import UserProfile
from ..repositories.interfaces import ConversationRepository, UserRepository
from .ai_provider import AIProvider, AIProviderError, ChatMessage
from .memory_extraction import DEV_SIMULATED_TAG, MemoryExtractor, simulate_candidates
from .memory_service import MemoryService
from .prompt_builder import build_conversation_system_prompt
from .safety import DISTRESS_FLAG, HELPLINES, detect_distress
from .speech_to_text import (
    SpeechToTextError,
    SpeechToTextProvider,
    UnconfiguredSpeechToText,
    language_hint_for,
    normalise_audio_type,
    validate_audio,
)

logger = logging.getLogger(__name__)

TransactionFactory = Callable[[], AbstractContextManager[object]]


class ConversationService:
    def __init__(
        self,
        conversations: ConversationRepository,
        users: UserRepository,
        memory_service: MemoryService,
        provider: AIProvider,
        *,
        transaction_factory: TransactionFactory | None = None,
        history_turns: int = 20,
        max_context_memories: int = 8,
        max_message_chars: int = 2000,
        extraction_enabled: bool = True,
        max_extraction_candidates: int = 5,
        simulated_memories: bool = False,
        speech_to_text: SpeechToTextProvider | None = None,
        max_audio_bytes: int = 5_000_000,
    ) -> None:
        self._conversations = conversations
        self._users = users
        self._memories = memory_service
        self._provider = provider
        self._tx = transaction_factory or nullcontext
        self._history_turns = history_turns
        self._max_context = max_context_memories
        self._max_chars = max_message_chars
        self._extraction_enabled = extraction_enabled
        # Development-only TEST suggestions; only ever used with the stub.
        self._simulated = simulated_memories and provider.is_stub
        self._stt = speech_to_text or UnconfiguredSpeechToText()
        self._max_audio_bytes = max_audio_bytes
        self._extractor = MemoryExtractor(
            provider, memory_service, max_candidates=max_extraction_candidates
        )

    # --- helpers -------------------------------------------------------------

    def _profile(self, uid: str) -> UserProfile:
        profile = self._users.get_by_uid(uid)
        if profile is None:
            raise NotFoundError(
                code="USER_NOT_FOUND",
                message="Create your profile (POST /users/bootstrap) before starting a conversation.",
            )
        return profile

    def _owned(self, uid: str, session_id: str) -> ConversationRecord:
        session = self._conversations.get_session(session_id)
        if session is None:
            raise NotFoundError(
                code="CONVERSATION_NOT_FOUND", message="The requested conversation does not exist."
            )
        if session.owner_uid != uid:
            raise ForbiddenError(
                code="FORBIDDEN",
                message="You do not have permission to access another user's conversation.",
            )
        return session

    def _current_context(self, uid: str, session: ConversationRecord) -> list[MemoryRecord]:
        """Injected memories that are still approved now (edits, archives and deletes apply mid-session)."""
        current: list[MemoryRecord] = []
        for memory_id in session.injected_memory_ids:
            try:
                record = self._memories.get_memory(uid, memory_id)
            except (NotFoundError, ForbiddenError):
                continue
            if record.status == MemoryStatus.APPROVED:
                current.append(record)
        return current

    @staticmethod
    def _map_provider_error(exc: AIProviderError) -> Exception:
        details = {"retryable": exc.retryable}
        if exc.code == "AI_NOT_CONFIGURED":
            return ServiceUnavailableError(code=exc.code, message=exc.message, details=details)
        return UpstreamError(code=exc.code, message=exc.message, details=details)

    # --- operations ----------------------------------------------------------

    def start(self, uid: str) -> ConversationRecord:
        self._profile(uid)
        memories = self._memories.retrieve_approved_context(uid, limit=self._max_context)
        if not self._provider.is_stub:
            # Development TEST data never reaches a real model.
            memories = [m for m in memories if DEV_SIMULATED_TAG not in m.tags]
        now = datetime.now(UTC)
        session = ConversationRecord(
            session_id=f"sess_{uuid4().hex}",
            owner_uid=uid,
            status=ConversationStatus.ACTIVE,
            provider=self._provider.name,
            model=self._provider.model,
            injected_memory_ids=[m.memory_id for m in memories],
            started_at=now,
            updated_at=now,
        )
        with self._tx():
            created = self._conversations.create_session(session)
            self._memories.mark_referenced(uid, memories)
        return created

    def list(self, uid: str, *, limit: int, offset: int) -> tuple[list[ConversationRecord], int]:
        return self._conversations.list_sessions(uid, limit=limit, offset=offset)

    def get(self, uid: str, session_id: str) -> ConversationDetail:
        session = self._owned(uid, session_id)
        return ConversationDetail(
            conversation=session, turns=self._conversations.list_turns(session_id)
        )

    def transcribe(
        self, uid: str, session_id: str, audio: bytes, content_type: str | None
    ) -> TranscriptionResponse:
        """Transcribe a recording for an active conversation. Stores nothing.

        The audio and transcript are not persisted or logged; the user reviews
        the text and sends it as a message (input_mode "voice").
        """
        canonical = normalise_audio_type(content_type)
        session = self._owned(uid, session_id)
        if session.status != ConversationStatus.ACTIVE:
            raise ConflictError(
                code="CONVERSATION_ENDED", message="This conversation has ended; start a new one."
            )
        profile = self._profile(uid)
        validate_audio(audio, canonical, self._max_audio_bytes)
        hint = language_hint_for(profile.language_mix)
        try:
            transcript = self._stt.transcribe(audio, canonical, language_hint=hint)
        except SpeechToTextError as exc:
            logger.warning("Speech-to-text error %s in %s", exc.code, session_id)
            details = {"retryable": exc.retryable}
            if exc.code == "STT_NOT_CONFIGURED":
                raise ServiceUnavailableError(code=exc.code, message=exc.message, details=details) from exc
            if exc.code == "STT_NO_SPEECH":
                raise ValidationAppError(code=exc.code, message=exc.message, details=details) from exc
            raise UpstreamError(code=exc.code, message=exc.message, details=details) from exc
        text = transcript.text.strip()[: self._max_chars]
        return TranscriptionResponse(
            text=text, provider=self._stt.name, model=self._stt.model, language_hint=hint
        )

    def send_message(
        self, uid: str, session_id: str, text: str, input_mode: InputMode = "text"
    ) -> MessageResponse:
        if len(text) > self._max_chars:
            raise ValidationAppError(
                code="MESSAGE_TOO_LONG",
                message=f"Messages can be at most {self._max_chars} characters.",
                details={"max_chars": self._max_chars},
            )
        session = self._owned(uid, session_id)
        if session.status != ConversationStatus.ACTIVE:
            raise ConflictError(
                code="CONVERSATION_ENDED", message="This conversation has ended; start a new one."
            )
        profile = self._profile(uid)
        memories = self._current_context(uid, session)
        history = self._conversations.list_turns(session_id, last=self._history_turns)
        while history and history[0].role != TurnRole.USER:
            history = history[1:]  # model history must start with a user turn

        messages = [
            ChatMessage(role="user" if t.role == TurnRole.USER else "assistant", text=t.text)
            for t in history
        ]
        messages.append(ChatMessage(role="user", text=text))
        distress = detect_distress(text)

        try:
            reply = self._provider.generate(
                build_conversation_system_prompt(profile, memories), messages
            )
        except AIProviderError as exc:
            logger.warning("AI provider error %s in %s", exc.code, session_id)
            raise self._map_provider_error(exc) from exc

        with self._tx():
            current = self._owned(uid, session_id)
            if current.status != ConversationStatus.ACTIVE:
                raise ConflictError(
                    code="CONVERSATION_ENDED",
                    message="This conversation ended while the reply was being generated.",
                )
            now = datetime.now(UTC)
            seq = current.turn_count + 1
            user_turn = self._conversations.add_turn(
                TurnRecord(
                    turn_id=f"turn_{uuid4().hex}",
                    session_id=session_id,
                    owner_uid=uid,
                    seq=seq,
                    role=TurnRole.USER,
                    text=text,
                    safety_flag=DISTRESS_FLAG if distress else None,
                    input_mode=input_mode,
                    created_at=now,
                )
            )
            assistant_turn = self._conversations.add_turn(
                TurnRecord(
                    turn_id=f"turn_{uuid4().hex}",
                    session_id=session_id,
                    owner_uid=uid,
                    seq=seq + 1,
                    role=TurnRole.ASSISTANT,
                    text=reply[:8000],
                    created_at=now,
                )
            )
            updated = self._conversations.update_session(
                current.model_copy(update={"turn_count": seq + 1, "updated_at": now})
            )
        return MessageResponse(
            conversation=updated,
            user_turn=user_turn,
            assistant_turn=assistant_turn,
            safety_resources=HELPLINES if distress else [],
            is_stub_reply=self._provider.is_stub,
        )

    def end(self, uid: str, session_id: str) -> ConversationEndResponse:
        session = self._owned(uid, session_id)
        if session.status == ConversationStatus.ENDED:
            return ConversationEndResponse(conversation=session)  # idempotent

        profile = self._profile(uid)
        turns = self._conversations.list_turns(session_id)
        candidate_ids: list[str] = []
        if not self._extraction_enabled or not turns:
            extraction_status = "skipped"
        elif self._provider.is_stub:
            extraction_status = "skipped"
            if self._simulated:
                try:
                    candidate_ids = [
                        m.memory_id
                        for m in simulate_candidates(self._memories, uid, session_id, turns)
                    ]
                    extraction_status = "simulated"
                except SahaaAppError as exc:
                    logger.warning("Simulated suggestion failed in %s: %s", session_id, exc.code)
                    extraction_status = "failed"
        else:
            try:
                candidate_ids = [
                    m.memory_id for m in self._extractor.extract(uid, session_id, turns)
                ]
                extraction_status = "completed"
            except (AIProviderError, ValueError) as exc:
                # Ending must not fail because extraction failed.
                logger.warning("Memory extraction failed in %s: %s", session_id, type(exc).__name__)
                extraction_status = "failed"

        with self._tx():
            current = self._owned(uid, session_id)
            keep_transcript = profile.privacy.save_transcripts
            if not keep_transcript:
                self._conversations.delete_turns(session_id)
            now = datetime.now(UTC)
            ended = self._conversations.update_session(
                current.model_copy(
                    update={
                        "status": ConversationStatus.ENDED,
                        "ended_at": now,
                        "updated_at": now,
                        "extraction_status": extraction_status,
                        "transcript_saved": keep_transcript,
                    }
                )
            )
        return ConversationEndResponse(conversation=ended, candidate_memory_ids=candidate_ids)

    def delete(self, uid: str, session_id: str) -> None:
        with self._tx():
            self._owned(uid, session_id)
            self._conversations.delete_session(session_id)
