"""Conversational AI providers.

- `StubProvider`: deterministic, clearly labelled placeholder replies for local
  development and demos without credentials. It is NOT an AI model.
- `GeminiProvider`: calls the Gemini Developer API `generateContent` REST
  endpoint from the server with an API key. The key is held server-side only.

Vertex AI and Gemini Live (real-time voice) are separate, later milestones.
Model names are configuration, never hard-coded: availability must be checked
against the live API (see backend/scripts/check_gemini.py).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

import httpx

from ..core.config import Settings

Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    text: str


class AIProviderError(Exception):
    """A provider call failed. `code` is a stable API error code."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class AIProvider(ABC):
    name: str
    model: str | None = None
    is_stub: bool = False

    @abstractmethod
    def generate(
        self,
        system: str,
        messages: list[ChatMessage],
        *,
        json_output: bool = False,
    ) -> str:
        """Return the model's text reply. Raise AIProviderError on failure."""


STUB_PREFIX = "[சோதனை பதில் — AI அல்ல / Development stub — not AI]"


class StubProvider(AIProvider):
    """Placeholder replies so the app can be exercised end to end without a key."""

    name = "stub"
    model = None
    is_stub = True

    def generate(
        self,
        system: str,
        messages: list[ChatMessage],
        *,
        json_output: bool = False,
    ) -> str:
        if json_output:
            # The stub never proposes memories: it cannot understand the conversation.
            return '{"memories": []}'
        last_user = next((m.text for m in reversed(messages) if m.role == "user"), "")
        preview = last_user if len(last_user) <= 120 else last_user[:117] + "..."
        return f"{STUB_PREFIX} நீங்கள் சொன்னது: “{preview}”"


class GeminiProvider(AIProvider):
    """Gemini Developer API (`models/{model}:generateContent`) over HTTPS."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        api_base: str,
        timeout_seconds: float,
        max_output_tokens: int,
        temperature: float,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._url = f"{api_base.rstrip('/')}/models/{model}:generateContent"
        self._max_output_tokens = max_output_tokens
        self._temperature = temperature
        self._client = client or httpx.Client(timeout=timeout_seconds)

    def _body(self, system: str, messages: list[ChatMessage], json_output: bool) -> dict:
        generation_config: dict = {
            "maxOutputTokens": self._max_output_tokens,
            "temperature": 0.0 if json_output else self._temperature,
        }
        if json_output:
            generation_config["responseMimeType"] = "application/json"
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {
                    "role": "user" if m.role == "user" else "model",
                    "parts": [{"text": m.text}],
                }
                for m in messages
            ],
            "generationConfig": generation_config,
        }

    def generate(
        self,
        system: str,
        messages: list[ChatMessage],
        *,
        json_output: bool = False,
    ) -> str:
        return self.generate_content(self._body(system, messages, json_output))

    def generate_content(self, body: dict) -> str:
        """POST a raw `generateContent` body and return the reply text.

        Shared by chat and speech-to-text (which sends inline audio). Raises
        AIProviderError with a stable code on any failure.
        """
        try:
            response = self._client.post(
                self._url,
                headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                json=body,
            )
        except httpx.TimeoutException as exc:
            raise AIProviderError(
                "AI_TIMEOUT", "The AI service did not respond in time.", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                "AI_UPSTREAM_ERROR", "Could not reach the AI service.", retryable=True
            ) from exc

        if response.status_code == 429:
            raise AIProviderError(
                "AI_RATE_LIMITED", "The AI service rate limit was reached.", retryable=True
            )
        if response.status_code in (401, 403):
            raise AIProviderError(
                "AI_ACCESS_DENIED", "The AI service rejected the server's credentials."
            )
        if response.status_code == 404:
            raise AIProviderError(
                "AI_MODEL_NOT_FOUND", f"The configured model '{self.model}' was not found."
            )
        if response.status_code >= 500:
            raise AIProviderError(
                "AI_UPSTREAM_ERROR",
                f"The AI service failed (HTTP {response.status_code}).",
                retryable=True,
            )
        if response.status_code != 200:
            raise AIProviderError(
                "AI_UPSTREAM_ERROR", f"The AI service returned HTTP {response.status_code}."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise AIProviderError("AI_UPSTREAM_ERROR", "The AI service returned invalid JSON.") from exc

        block_reason = (data.get("promptFeedback") or {}).get("blockReason")
        if block_reason:
            raise AIProviderError(
                "AI_RESPONSE_BLOCKED", f"The AI service blocked the request ({block_reason})."
            )
        candidates = data.get("candidates") or []
        if not candidates:
            raise AIProviderError("AI_EMPTY_RESPONSE", "The AI service returned no reply.")
        first = candidates[0]
        parts = (first.get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
        if not text:
            reason = first.get("finishReason", "UNKNOWN")
            code = "AI_RESPONSE_BLOCKED" if reason in {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"} else "AI_EMPTY_RESPONSE"
            raise AIProviderError(code, f"The AI service returned no text (finishReason={reason}).")
        return text


class UnconfiguredProvider(AIProvider):
    """Selected provider is missing configuration; every call fails clearly."""

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self._reason = reason

    def generate(self, system: str, messages: list[ChatMessage], *, json_output: bool = False) -> str:
        raise AIProviderError("AI_NOT_CONFIGURED", self._reason)


def build_ai_provider(settings: Settings) -> AIProvider:
    """Create the provider selected by `SAHAA_AI_PROVIDER`."""
    if settings.ai_provider == "stub":
        return StubProvider()
    missing = [
        name
        for name, value in (
            ("SAHAA_GEMINI_API_KEY", settings.gemini_api_key),
            ("SAHAA_GEMINI_MODEL", settings.gemini_model),
        )
        if not value
    ]
    if missing:
        return UnconfiguredProvider(
            "gemini", f"Gemini is selected but not configured: set {', '.join(missing)}."
        )
    assert settings.gemini_api_key is not None and settings.gemini_model is not None
    return GeminiProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        api_base=settings.gemini_api_base,
        timeout_seconds=settings.gemini_timeout_seconds,
        max_output_tokens=settings.ai_max_output_tokens,
        temperature=settings.ai_temperature,
    )
