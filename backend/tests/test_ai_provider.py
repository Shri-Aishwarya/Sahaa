"""Gemini REST client and provider selection, tested offline with httpx.MockTransport."""

import json

import httpx
import pytest
from pydantic import SecretStr

from backend.app.core.config import Settings
from backend.app.services.ai_provider import (
    AIProviderError,
    ChatMessage,
    GeminiProvider,
    StubProvider,
    UnconfiguredProvider,
    build_ai_provider,
)

FAKE_KEY = "test-key-not-real"


def _provider(handler) -> GeminiProvider:
    return GeminiProvider(
        api_key=FAKE_KEY,
        model="test-model",
        api_base="https://example.invalid/v1beta/",
        timeout_seconds=5,
        max_output_tokens=256,
        temperature=0.7,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _ok(text: str) -> httpx.Response:
    return httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]}
    )


def test_request_shape_and_key_in_header_only() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return _ok("வணக்கம்")

    reply = _provider(handler).generate(
        "SYSTEM",
        [ChatMessage("user", "hi"), ChatMessage("assistant", "hello"), ChatMessage("user", "எப்படி?")],
    )
    assert reply == "வணக்கம்"
    assert seen["url"] == "https://example.invalid/v1beta/models/test-model:generateContent"
    assert FAKE_KEY not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == FAKE_KEY
    body = seen["body"]
    assert body["systemInstruction"] == {"parts": [{"text": "SYSTEM"}]}
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["contents"][2]["parts"][0]["text"] == "எப்படி?"
    assert body["generationConfig"]["maxOutputTokens"] == 256
    assert "responseMimeType" not in body["generationConfig"]


def test_json_mode_sets_mime_type_and_zero_temperature() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return _ok('{"memories": []}')

    _provider(handler).generate("S", [ChatMessage("user", "x")], json_output=True)
    config = seen["body"]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["temperature"] == 0.0


def test_thought_parts_are_excluded() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [
                {"text": "internal reasoning", "thought": True},
                {"text": "final answer"},
            ]}}]},
        )

    assert _provider(handler).generate("S", [ChatMessage("user", "x")]) == "final answer"


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (429, "AI_RATE_LIMITED", True),
        (401, "AI_ACCESS_DENIED", False),
        (403, "AI_ACCESS_DENIED", False),
        (404, "AI_MODEL_NOT_FOUND", False),
        (400, "AI_UPSTREAM_ERROR", False),
        (500, "AI_UPSTREAM_ERROR", True),
        (503, "AI_UPSTREAM_ERROR", True),
    ],
)
def test_http_errors_map_to_stable_codes(status: int, code: str, retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": f"details mentioning {FAKE_KEY}"}})

    with pytest.raises(AIProviderError) as info:
        _provider(handler).generate("S", [ChatMessage("user", "x")])
    assert info.value.code == code
    assert info.value.retryable is retryable
    # Upstream error bodies are never copied into our error messages.
    assert FAKE_KEY not in info.value.message


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "AI_RESPONSE_BLOCKED"),
        ({"candidates": []}, "AI_EMPTY_RESPONSE"),
        ({"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}, "AI_RESPONSE_BLOCKED"),
        ({"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "  "}]}}]}, "AI_EMPTY_RESPONSE"),
    ],
)
def test_blocked_or_empty_responses(payload: dict, code: str) -> None:
    with pytest.raises(AIProviderError) as info:
        _provider(lambda r: httpx.Response(200, json=payload)).generate("S", [ChatMessage("user", "x")])
    assert info.value.code == code


def test_invalid_json_body() -> None:
    with pytest.raises(AIProviderError) as info:
        _provider(lambda r: httpx.Response(200, content=b"<html>")).generate("S", [ChatMessage("user", "x")])
    assert info.value.code == "AI_UPSTREAM_ERROR"


def test_timeout_and_network_errors() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def network(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(AIProviderError) as info:
        _provider(timeout).generate("S", [ChatMessage("user", "x")])
    assert (info.value.code, info.value.retryable) == ("AI_TIMEOUT", True)
    with pytest.raises(AIProviderError) as info:
        _provider(network).generate("S", [ChatMessage("user", "x")])
    assert (info.value.code, info.value.retryable) == ("AI_UPSTREAM_ERROR", True)


def test_build_provider_selection() -> None:
    assert isinstance(build_ai_provider(Settings(storage_backend="in_memory")), StubProvider)

    missing = build_ai_provider(Settings(storage_backend="in_memory", ai_provider="gemini"))
    assert isinstance(missing, UnconfiguredProvider)
    with pytest.raises(AIProviderError) as info:
        missing.generate("S", [])
    assert info.value.code == "AI_NOT_CONFIGURED"
    assert "SAHAA_GEMINI_MODEL" in info.value.message

    configured = build_ai_provider(
        Settings(
            storage_backend="in_memory",
            ai_provider="gemini",
            gemini_api_key=SecretStr(FAKE_KEY),
            gemini_model="test-model",
        )
    )
    assert isinstance(configured, GeminiProvider)
    assert configured.model == "test-model"


def test_api_key_is_not_exposed_by_settings_repr() -> None:
    settings = Settings(storage_backend="in_memory", gemini_api_key=SecretStr(FAKE_KEY))
    assert FAKE_KEY not in repr(settings)
    assert FAKE_KEY not in str(settings.model_dump())
