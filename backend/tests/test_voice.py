"""Voice input: speech capabilities, push-to-talk transcription, voice turns.

Speech-to-text is replaced by a scripted fake (or a mocked Gemini HTTP API).
These tests prove the plumbing, validation and privacy rules; they say nothing
about recognition quality, which needs a live provider and native speakers.
"""

import base64
from collections.abc import Iterator
import json
import logging
from pathlib import Path
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.ai_provider import AIProvider, ChatMessage, GeminiProvider
from backend.app.services.speech_to_text import (
    NO_SPEECH_MARKER,
    GeminiSpeechToText,
    SpeechToTextError,
    SpeechToTextProvider,
    Transcript,
    UnconfiguredSpeechToText,
    build_speech_to_text,
    normalise_audio_type,
)

API = "/api/v1"
CONV = f"{API}/conversations"
A = {"X-Dev-User-Id": "user_a"}
B = {"X-Dev-User-Id": "user_b"}
BACKENDS = ["sqlite_file", "sqlite_memory", "in_memory"]

WAV = b"RIFF" + (100).to_bytes(4, "little") + b"WAVEfmt " + bytes(120)
WEBM = b"\x1a\x45\xdf\xa3" + bytes(120)
AAC = b"\xff\xf1" + bytes(120)
M4A = b"\x00\x00\x00\x20ftypM4A " + bytes(120)
SECRET_PHRASE = "என் பேத்தி கவியா நாளைக்கு வர்றா"


class FakeSTT(SpeechToTextProvider):
    name = "fake-stt"
    model = "fake-stt-1"

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.text = SECRET_PHRASE
        self.error: SpeechToTextError | None = None

    def transcribe(self, audio: bytes, mime_type: str, *, language_hint: str) -> Transcript:
        self.calls.append({"audio": audio, "mime": mime_type, "hint": language_hint})
        if self.error:
            raise self.error
        return Transcript(text=self.text)


class EchoAI(AIProvider):
    name = "echo"
    model = "echo-1"

    def __init__(self) -> None:
        self.extraction = '{"memories": []}'

    def generate(self, system: str, messages: list[ChatMessage], *, json_output: bool = False) -> str:
        return self.extraction if json_output else "சரி, சொல்லுங்க."


def _settings(backend: str, tmp_path: Path, **overrides) -> Settings:
    base = {"conversation_storage_enabled": True, **overrides}
    if backend == "sqlite_file":
        return Settings(storage_backend="sqlite", database_url=f"sqlite:///{(tmp_path / 'voice.db').as_posix()}", **base)
    if backend == "sqlite_memory":
        return Settings(storage_backend="sqlite", database_url=":memory:", **base)
    return Settings(storage_backend="in_memory", **base)


@pytest.fixture
def stt() -> FakeSTT:
    return FakeSTT()


@pytest.fixture(params=BACKENDS)
def client(request: pytest.FixtureRequest, tmp_path: Path, stt: FakeSTT) -> Iterator[TestClient]:
    app = create_app(settings_override=_settings(request.param, tmp_path, stt_max_audio_bytes=5_000))
    with TestClient(app) as test_client:
        app.state.speech_to_text = stt
        app.state.ai_provider = EchoAI()
        yield test_client


@pytest.fixture
def default_client(tmp_path: Path) -> Iterator[TestClient]:
    """Out-of-the-box configuration: no speech-to-text provider connected."""
    with TestClient(create_app(settings_override=_settings("in_memory", tmp_path))) as test_client:
        yield test_client


def _bootstrap(client: TestClient, headers=A, language_mix: str = "tanglish") -> None:
    resp = client.post(f"{API}/users/bootstrap", headers=headers, json={"display_name": "மீனா", "language_mix": language_mix})
    assert resp.status_code in (200, 201), resp.text


def _session(client: TestClient, headers=A) -> str:
    resp = client.post(CONV, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["session_id"]


def _transcribe(client: TestClient, sid: str, body: bytes = WAV, content_type: str | None = "audio/wav", headers=A):
    h = dict(headers)
    if content_type is not None:
        h["Content-Type"] = content_type
    return client.post(f"{CONV}/{sid}/transcriptions", headers=h, content=body)


# --- capabilities ----------------------------------------------------------------


def test_capabilities_default_reports_no_speech_recognition(default_client: TestClient) -> None:
    resp = default_client.get(f"{API}/speech/capabilities", headers=A)
    assert resp.status_code == 200
    body = resp.json()
    assert body["speech_to_text"]["available"] is False
    assert body["speech_to_text"]["provider"] == "none"
    assert body["speech_to_text"]["max_recording_seconds"] == 60
    assert "audio/webm" in body["speech_to_text"]["accepted_types"]
    assert body["text_to_speech"]["server_available"] is False


def test_capabilities_requires_auth(default_client: TestClient) -> None:
    assert default_client.get(f"{API}/speech/capabilities").status_code == 401


def test_capabilities_reports_connected_provider(client: TestClient) -> None:
    body = client.get(f"{API}/speech/capabilities", headers=A).json()["speech_to_text"]
    assert body["available"] is True and body["provider"] == "fake-stt"
    assert body["max_audio_bytes"] == 5_000


# --- transcription ------------------------------------------------------------------


def test_default_server_refuses_transcription_honestly(default_client: TestClient) -> None:
    _bootstrap(default_client)
    sid = _session(default_client)
    resp = _transcribe(default_client, sid)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "STT_NOT_CONFIGURED"


@pytest.mark.parametrize(
    ("body", "content_type", "canonical"),
    [(WAV, "audio/wav", "audio/wav"), (WEBM, "audio/webm;codecs=opus", "audio/webm"),
     (AAC, "audio/aac", "audio/aac"), (M4A, "audio/x-m4a", "audio/mp4")],
)
def test_transcription_returns_text_and_stores_nothing(
    client: TestClient, stt: FakeSTT, body: bytes, content_type: str, canonical: str
) -> None:
    _bootstrap(client, language_mix="tamil_primary")
    sid = _session(client)
    resp = _transcribe(client, sid, body, content_type)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data == {
        "text": SECRET_PHRASE, "provider": "fake-stt", "model": "fake-stt-1",
        "language_hint": "mostly Tamil, with some English words", "stored": False,
    }
    assert stt.calls[-1]["audio"] == body and stt.calls[-1]["mime"] == canonical
    detail = client.get(f"{CONV}/{sid}", headers=A).json()
    assert detail["turns"] == [] and detail["conversation"]["turn_count"] == 0


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/octet-stream", "video/webm"])
def test_unsupported_content_type_rejected(client: TestClient, stt: FakeSTT, content_type) -> None:
    _bootstrap(client)
    sid = _session(client)
    resp = _transcribe(client, sid, WAV, content_type)
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_AUDIO_TYPE"
    assert stt.calls == []


@pytest.mark.parametrize(
    ("body", "content_type", "code"),
    [(b"", "audio/wav", "AUDIO_EMPTY"), (WAV[:20], "audio/wav", "AUDIO_EMPTY"),
     (WEBM, "audio/wav", "AUDIO_INVALID"), (b"<html>" + bytes(100), "audio/webm", "AUDIO_INVALID")],
)
def test_empty_or_mislabelled_audio_rejected(client: TestClient, stt: FakeSTT, body: bytes, content_type: str, code: str) -> None:
    _bootstrap(client)
    sid = _session(client)
    resp = _transcribe(client, sid, body, content_type)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == code
    assert stt.calls == []


def test_oversized_audio_rejected(client: TestClient, stt: FakeSTT) -> None:
    _bootstrap(client)
    sid = _session(client)
    resp = _transcribe(client, sid, WAV + bytes(6_000))
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "AUDIO_TOO_LARGE"
    assert stt.calls == []


def test_oversized_streamed_audio_without_length_rejected(client: TestClient, stt: FakeSTT) -> None:
    _bootstrap(client)
    sid = _session(client)

    def chunks():
        yield WAV
        for _ in range(10):
            yield bytes(1_000)

    resp = client.post(f"{CONV}/{sid}/transcriptions", headers={**A, "Content-Type": "audio/wav"}, content=chunks())
    assert resp.status_code == 413
    assert stt.calls == []


def test_other_user_cannot_transcribe_into_my_conversation(client: TestClient, stt: FakeSTT) -> None:
    _bootstrap(client)
    _bootstrap(client, headers=B)
    sid = _session(client)
    resp = _transcribe(client, sid, headers=B)
    assert resp.status_code == 403
    assert stt.calls == []


def test_unknown_or_ended_conversation(client: TestClient, stt: FakeSTT) -> None:
    _bootstrap(client)
    assert _transcribe(client, "sess_missing").status_code == 404
    sid = _session(client)
    client.post(f"{CONV}/{sid}/end", headers=A)
    resp = _transcribe(client, sid)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "CONVERSATION_ENDED"
    assert stt.calls == []


def test_transcription_requires_auth(client: TestClient) -> None:
    resp = client.post(f"{CONV}/sess_x/transcriptions", headers={"Content-Type": "audio/wav"}, content=WAV)
    assert resp.status_code == 401


@pytest.mark.parametrize(
    ("error", "status", "retryable"),
    [
        (SpeechToTextError("STT_NO_SPEECH", "No speech."), 400, False),
        (SpeechToTextError("STT_RATE_LIMITED", "Slow down.", retryable=True), 502, True),
        (SpeechToTextError("STT_TIMEOUT", "Timed out.", retryable=True), 502, True),
        (SpeechToTextError("STT_NOT_CONFIGURED", "Not connected."), 503, False),
    ],
)
def test_provider_errors_map_to_stable_codes(client: TestClient, stt: FakeSTT, error, status: int, retryable: bool) -> None:
    _bootstrap(client)
    sid = _session(client)
    stt.error = error
    resp = _transcribe(client, sid)
    assert resp.status_code == status
    body = resp.json()["error"]
    assert body["code"] == error.code and body["details"]["retryable"] is retryable


def test_audio_and_transcript_are_never_logged(client: TestClient, stt: FakeSTT, caplog: pytest.LogCaptureFixture) -> None:
    _bootstrap(client)
    sid = _session(client)
    with caplog.at_level(logging.DEBUG):
        assert _transcribe(client, sid).status_code == 200
        stt.error = SpeechToTextError("STT_UPSTREAM_ERROR", "Failed.")
        assert _transcribe(client, sid).status_code == 502
    assert SECRET_PHRASE not in caplog.text
    assert base64.b64encode(WAV).decode()[:20] not in caplog.text


# --- voice turns ---------------------------------------------------------------------


def test_voice_message_is_stored_with_input_mode(client: TestClient) -> None:
    _bootstrap(client)
    sid = _session(client)
    text = _transcribe(client, sid).json()["text"]
    resp = client.post(f"{CONV}/{sid}/messages", headers=A, json={"text": text, "input_mode": "voice"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user_turn"]["input_mode"] == "voice"
    assert resp.json()["assistant_turn"]["input_mode"] == "text"
    typed = client.post(f"{CONV}/{sid}/messages", headers=A, json={"text": "typed"}).json()
    assert typed["user_turn"]["input_mode"] == "text"
    modes = [t["input_mode"] for t in client.get(f"{CONV}/{sid}", headers=A).json()["turns"]]
    assert modes == ["voice", "text", "text", "text"]


def test_invalid_input_mode_rejected(client: TestClient) -> None:
    _bootstrap(client)
    sid = _session(client)
    resp = client.post(f"{CONV}/{sid}/messages", headers=A, json={"text": "hi", "input_mode": "telepathy"})
    assert resp.status_code == 400


def test_voice_turns_ground_memory_suggestions(tmp_path: Path, stt: FakeSTT) -> None:
    """A confirmed voice message is the user's own words for grounding, like typed text."""
    ai = EchoAI()
    ai.extraction = json.dumps({"memories": [{
        "category": "person", "title": "பேத்தி கவியா", "content_ta": "பேத்தி கவியா",
        "source_quote": "பேத்தி கவியா நாளைக்கு வர்றா", "confidence": 0.9,
    }]}, ensure_ascii=False)
    app = create_app(settings_override=_settings("in_memory", tmp_path))
    with TestClient(app) as c:
        app.state.speech_to_text = stt
        app.state.ai_provider = ai
        _bootstrap(c)
        sid = _session(c)
        text = _transcribe(c, sid).json()["text"]
        c.post(f"{CONV}/{sid}/messages", headers=A, json={"text": text, "input_mode": "voice"})
        ended = c.post(f"{CONV}/{sid}/end", headers=A).json()
        assert len(ended["candidate_memory_ids"]) == 1
        memory = c.get(f"{API}/memories/{ended['candidate_memory_ids'][0]}", headers=A).json()
        assert memory["status"] == "pending_approval"


def test_input_mode_persists_across_restart(tmp_path: Path) -> None:
    settings = _settings("sqlite_file", tmp_path)
    app = create_app(settings_override=settings)
    with TestClient(app) as c:
        app.state.ai_provider = EchoAI()
        _bootstrap(c)
        sid = _session(c)
        c.post(f"{CONV}/{sid}/messages", headers=A, json={"text": "பேசுறேன்", "input_mode": "voice"})
    with TestClient(create_app(settings_override=settings)) as c:
        turns = c.get(f"{CONV}/{sid}", headers=A).json()["turns"]
        assert turns[0]["input_mode"] == "voice"


def test_existing_turns_table_gains_input_mode_column(tmp_path: Path) -> None:
    """A database created before voice input keeps its turns; they read as text."""
    db = tmp_path / "old.db"
    settings = Settings(storage_backend="sqlite", database_url=f"sqlite:///{db.as_posix()}", conversation_storage_enabled=True)
    app = create_app(settings_override=settings)
    with TestClient(app) as c:
        app.state.ai_provider = EchoAI()
        _bootstrap(c)
        sid = _session(c)
        c.post(f"{CONV}/{sid}/messages", headers=A, json={"text": "பழைய செய்தி"})
    # Rebuild the turns table in its pre-voice shape, keeping the rows.
    conn = sqlite3.connect(db)
    with conn:
        conn.execute("ALTER TABLE turns RENAME TO turns_new")
        conn.execute(
            """CREATE TABLE turns (turn_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, owner_uid TEXT NOT NULL,
            seq INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, safety_flag TEXT,
            created_at TEXT NOT NULL, UNIQUE (session_id, seq))"""
        )
        conn.execute(
            "INSERT INTO turns SELECT turn_id, session_id, owner_uid, seq, role, text, safety_flag, created_at FROM turns_new"
        )
        conn.execute("DROP TABLE turns_new")
    assert "input_mode" not in {r[1] for r in conn.execute("PRAGMA table_info(turns)")}
    conn.close()

    with TestClient(create_app(settings_override=settings)) as c:
        turns = c.get(f"{CONV}/{sid}", headers=A).json()["turns"]
        assert [t["text"] for t in turns][0] == "பழைய செய்தி"
        assert {t["input_mode"] for t in turns} == {"text"}
    conn = sqlite3.connect(db)
    assert "input_mode" in {r[1] for r in conn.execute("PRAGMA table_info(turns)")}
    conn.close()


def test_storage_flag_off_adds_no_conversation_columns(tmp_path: Path) -> None:
    db = tmp_path / "plain.db"
    settings = Settings(storage_backend="sqlite", database_url=f"sqlite:///{db.as_posix()}")
    with TestClient(create_app(settings_override=settings)):
        pass
    conn = sqlite3.connect(db)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert "turns" not in tables


# --- providers -------------------------------------------------------------------------


def _gemini_stt(handler) -> GeminiSpeechToText:
    return GeminiSpeechToText(
        GeminiProvider(
            api_key="test-key-123", model="stt-model", api_base="https://example.test/v1beta",
            timeout_seconds=5, max_output_tokens=1024, temperature=0.0,
            client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
    )


def _ok(text: str) -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]})


def test_gemini_stt_sends_inline_audio_with_key_in_header() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        return _ok("  வணக்கம் Sahaa  ")

    result = _gemini_stt(handler).transcribe(WAV, "audio/wav", language_hint="Tamil")
    assert result.text == "வணக்கம் Sahaa"
    assert seen["url"] == "https://example.test/v1beta/models/stt-model:generateContent"
    assert seen["key"] == "test-key-123" and "test-key-123" not in seen["url"]
    part = seen["body"]["contents"][0]["parts"][0]["inlineData"]
    assert part == {"mimeType": "audio/wav", "data": base64.b64encode(WAV).decode()}
    instruction = seen["body"]["systemInstruction"]["parts"][0]["text"]
    assert "do not translate" in instruction and NO_SPEECH_MARKER in instruction
    assert seen["body"]["generationConfig"]["temperature"] == 0.0


@pytest.mark.parametrize(
    ("response", "code", "retryable"),
    [
        (_ok(NO_SPEECH_MARKER), "STT_NO_SPEECH", False),
        (httpx.Response(429, json={}), "STT_RATE_LIMITED", True),
        (httpx.Response(403, json={}), "STT_ACCESS_DENIED", False),
        (httpx.Response(503, json={}), "STT_UPSTREAM_ERROR", True),
    ],
)
def test_gemini_stt_errors(response: httpx.Response, code: str, retryable: bool) -> None:
    with pytest.raises(SpeechToTextError) as info:
        _gemini_stt(lambda request: response).transcribe(WAV, "audio/wav", language_hint="Tamil")
    assert info.value.code == code and info.value.retryable is retryable


def test_build_speech_to_text_selection() -> None:
    assert isinstance(build_speech_to_text(Settings()), UnconfiguredSpeechToText)
    missing = build_speech_to_text(Settings(stt_provider="gemini"))
    assert isinstance(missing, UnconfiguredSpeechToText) and missing.name == "gemini" and not missing.available
    built = build_speech_to_text(
        Settings(stt_provider="gemini", gemini_api_key=SecretStr("k"), gemini_model="chat-m", stt_model="stt-m")
    )
    assert isinstance(built, GeminiSpeechToText) and built.model == "stt-m" and built.available
    fallback = build_speech_to_text(Settings(stt_provider="gemini", gemini_api_key=SecretStr("k"), gemini_model="chat-m"))
    assert fallback.model == "chat-m"


@pytest.mark.parametrize(
    ("header", "expected"),
    [("audio/webm;codecs=opus", "audio/webm"), ("AUDIO/WAV", "audio/wav"), ("audio/x-m4a", "audio/mp4"), ("audio/aac", "audio/aac")],
)
def test_normalise_audio_type(header: str, expected: str) -> None:
    assert normalise_audio_type(header) == expected
