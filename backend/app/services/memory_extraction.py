"""Grounded memory candidate extraction from a finished conversation.

The AI proposes candidates; the server decides. A candidate is kept only if:
- it parses and passes the normal candidate validation,
- its `source_quote` appears verbatim (whitespace-normalised) in one of the
  user's own messages in this session (assistant text never counts),
- its confidence meets the configured minimum,
- it does not duplicate an existing pending or approved memory.
Kept candidates are stored as `pending_approval`; the user decides what is saved.
"""

import json
import logging
import re

from pydantic import ValidationError

from ..core.exceptions import SahaaAppError
from ..models.conversation import TurnRecord, TurnRole
from ..models.memory import MemoryCandidateCreateRequest, MemoryRecord, MemoryStatus
from .ai_provider import AIProvider, ChatMessage
from .memory_service import MemoryService
from .prompt_builder import build_extraction_prompt

logger = logging.getLogger(__name__)

_WS = re.compile(r"\s+")
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def _normalise(text: str) -> str:
    return _WS.sub(" ", text).strip()


def _parse_items(raw: str) -> list[dict]:
    cleaned = _FENCE.sub("", raw.strip())
    data = json.loads(cleaned)
    items = data.get("memories") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("Extraction response has no 'memories' list")
    return [item for item in items if isinstance(item, dict)]


# Development-only simulated suggestions (SAHAA_DEV_SIMULATED_MEMORIES).
DEV_SIMULATED_TAG = "dev_simulated"
SIMULATED_TITLE_PREFIX = "சோதனை · TEST: "
SIMULATED_CONTENT_PREFIX = "சோதனைத் தரவு — AI உருவாக்கியது அல்ல. TEST DATA, not AI-generated: "
_SIMULATED_QUOTE_MAX = 300


def simulate_candidates(
    memory_service: MemoryService, owner_uid: str, session_id: str, turns: list[TurnRecord]
) -> list[MemoryRecord]:
    """Create at most one labelled TEST suggestion without AI.

    It copies the start of the user's longest message verbatim, so it is
    grounded in what the user typed and invents nothing. It is marked three
    ways (tag, title prefix, content prefix) so it cannot pass for an
    AI-generated memory, and the conversation's extraction_status is
    "simulated". It still needs the user's approval like any candidate.
    """
    user_texts = [_normalise(t.text) for t in turns if t.role == TurnRole.USER]
    user_texts = [text for text in user_texts if text]
    if not user_texts:
        return []
    quote = max(user_texts, key=len)[:_SIMULATED_QUOTE_MAX].strip()
    title = (SIMULATED_TITLE_PREFIX + quote)[:80].strip()
    content = SIMULATED_CONTENT_PREFIX + quote

    existing, _ = memory_service.list_memories(owner_uid, limit=500)
    if any(
        record.status in (MemoryStatus.PENDING_APPROVAL, MemoryStatus.APPROVED)
        and DEV_SIMULATED_TAG in record.tags
        and record.source_quote == quote
        for record in existing
    ):
        return []
    request = MemoryCandidateCreateRequest(
        category="story",
        title=title,
        content_ta=content,
        content_en=None,
        tags=[DEV_SIMULATED_TAG],
        source_session_id=session_id,
        source_quote=quote,
        # Not a model score: the quote is a verbatim copy, so it is grounded.
        extraction_confidence=1.0,
    )
    return [memory_service.create_candidate(owner_uid, request)]


class MemoryExtractor:
    def __init__(
        self,
        provider: AIProvider,
        memory_service: MemoryService,
        *,
        max_candidates: int,
    ) -> None:
        self._provider = provider
        self._memories = memory_service
        self._max = max_candidates

    def extract(self, owner_uid: str, session_id: str, turns: list[TurnRecord]) -> list[MemoryRecord]:
        """Create grounded pending candidates. Raises AIProviderError/ValueError on failure."""
        user_texts = [t.text for t in turns if t.role == TurnRole.USER]
        if not user_texts:
            return []
        system, content = build_extraction_prompt(user_texts, self._max)
        raw = self._provider.generate(
            system, [ChatMessage(role="user", text=content)], json_output=True
        )
        items = _parse_items(raw)

        grounding = [_normalise(text) for text in user_texts]
        existing, _ = self._memories.list_memories(owner_uid, limit=500)
        seen = {
            key
            for record in existing
            if record.status in (MemoryStatus.PENDING_APPROVAL, MemoryStatus.APPROVED)
            for key in (record.title.casefold(), _normalise(record.content_ta).casefold())
        }

        created: list[MemoryRecord] = []
        for item in items[: self._max]:
            quote = _normalise(str(item.get("source_quote") or ""))
            if not quote or not any(quote in text for text in grounding):
                logger.info("Dropped ungrounded memory candidate in %s", session_id)
                continue
            try:
                request = MemoryCandidateCreateRequest(
                    category=item.get("category"),
                    title=str(item.get("title") or ""),
                    content_ta=str(item.get("content_ta") or ""),
                    content_en=(str(item["content_en"]) if item.get("content_en") else None),
                    tags=[str(tag) for tag in (item.get("tags") or [])][:5],
                    source_session_id=session_id,
                    source_quote=quote,
                    extraction_confidence=float(item.get("confidence", 0.0)),
                )
            except (ValidationError, TypeError, ValueError):
                logger.info("Dropped invalid memory candidate in %s", session_id)
                continue
            keys = {request.title.casefold(), _normalise(request.content_ta).casefold()}
            if keys & seen:
                continue
            try:
                record = self._memories.create_candidate(owner_uid, request)
            except SahaaAppError:
                # e.g. LOW_CONFIDENCE_CANDIDATE: the server threshold decides.
                continue
            seen |= keys
            created.append(record)
        return created
