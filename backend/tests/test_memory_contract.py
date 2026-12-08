"""Memory API contract tests, run against every storage backend.

Each test uses the `any_client` fixture, so it runs three times: SQLite on a
file, SQLite `:memory:`, and the in-memory repositories. A test that passes on
one backend and fails on another is a parity bug.

Regression tests for bugs found in the 2026-12-08 hardening sprint are marked
with "Regression:" in their docstring.
"""

from typing import Any

from fastapi.testclient import TestClient
import pytest

MEMORIES = "/api/v1/memories"
A = {"X-Dev-User-Id": "user_a"}
B = {"X-Dev-User-Id": "user_b"}


def _manual(client: TestClient, headers: dict[str, str] = A, **overrides: Any) -> dict:
    body = {
        "category": "routine",
        "title": "காலை காபி",
        "content_ta": "தினமும் காலை ஃபில்டர் காபி குடிப்பார்.",
        "content_en": "Drinks filter coffee every morning.",
        "tags": ["coffee"],
        **overrides,
    }
    resp = client.post(MEMORIES, headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _candidate(client: TestClient, headers: dict[str, str] = A, **overrides: Any) -> dict:
    body = {
        "category": "person",
        "title": "மகள் பிரியா",
        "content_ta": "மகள் பிரியா பெங்களூரில் வேலை செய்கிறார்.",
        "source_session_id": "sess_contract",
        "source_quote": "என் பொண்ணு பிரியா பெங்களூருல வேலை பாக்குறா",
        "extraction_confidence": 0.9,
        **overrides,
    }
    resp = client.post(f"{MEMORIES}/candidates", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _get(client: TestClient, memory_id: str, headers: dict[str, str] = A) -> dict:
    resp = client.get(f"{MEMORIES}/{memory_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _patch(client: TestClient, memory_id: str, body: dict, headers: dict[str, str] = A):
    return client.patch(f"{MEMORIES}/{memory_id}", headers=headers, json=body)


def _assert_validation_error(resp, field: str | None = None) -> None:
    assert resp.status_code == 400, resp.text
    error = resp.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["request_id"]
    if field is not None:
        locs = [entry["loc"] for entry in error["details"]["errors"]]
        assert any(field in loc for loc in locs), locs


def _stable(record: dict) -> dict:
    """A record without fields that legitimately change on a no-op request."""
    return {k: v for k, v in record.items() if k not in {"updated_at", "last_referenced_at"}}


# --- PATCH: explicit nulls, omitted fields, invalid values -------------------


@pytest.mark.parametrize(
    "field", ["status", "category", "title", "content_ta", "tags", "is_pinned"]
)
def test_patch_explicit_null_on_non_nullable_field_is_rejected(
    any_client: TestClient, field: str
) -> None:
    """Regression: explicit null returned 500 on SQLite and saved a corrupt record in memory."""
    memory = _manual(any_client)

    resp = _patch(any_client, memory["memory_id"], {field: None})

    _assert_validation_error(resp, field)
    assert _stable(_get(any_client, memory["memory_id"])) == _stable(memory)


def test_patch_null_on_nullable_content_en_clears_it(any_client: TestClient) -> None:
    """content_en is the only nullable field: null or blank clears it."""
    memory = _manual(any_client)

    cleared = _patch(any_client, memory["memory_id"], {"content_en": None})
    assert cleared.status_code == 200
    assert cleared.json()["content_en"] is None

    _patch(any_client, memory["memory_id"], {"content_en": "Filter coffee"})
    blank = _patch(any_client, memory["memory_id"], {"content_en": "   "})
    assert blank.status_code == 200
    assert blank.json()["content_en"] is None


def test_patch_omitted_fields_are_unchanged(any_client: TestClient) -> None:
    """Only the sent fields change; text is trimmed."""
    memory = _manual(any_client)

    resp = _patch(any_client, memory["memory_id"], {"title": "  புதிய தலைப்பு  "})

    assert resp.status_code == 200
    updated = resp.json()
    assert updated["title"] == "புதிய தலைப்பு"
    for key in ("status", "category", "content_ta", "content_en", "tags", "is_pinned"):
        assert updated[key] == memory[key]


@pytest.mark.parametrize(
    "body, field",
    [
        ({"status": "deleted"}, "status"),
        ({"category": "secret"}, "category"),
        ({"title": ""}, "title"),
        ({"title": "   "}, "title"),
        ({"title": "x" * 81}, "title"),
        ({"content_ta": "\t "}, "content_ta"),
        ({"tags": ["a", "b", "c", "d", "e", "f"]}, "tags"),
        ({"is_pinned": "maybe"}, "is_pinned"),
        ({"owner_uid": "user_b"}, "owner_uid"),
        ({"source_quote": "rewritten"}, "source_quote"),
        ({"titel": "typo"}, "titel"),
    ],
)
def test_patch_invalid_or_read_only_values_are_rejected(
    any_client: TestClient, body: dict, field: str
) -> None:
    """Regression (whitespace title): '   ' passed min_length, then was stripped and stored empty."""
    memory = _manual(any_client)

    resp = _patch(any_client, memory["memory_id"], body)

    _assert_validation_error(resp, field)
    assert _stable(_get(any_client, memory["memory_id"])) == _stable(memory)


def test_create_with_blank_title_is_a_validation_error_not_500(any_client: TestClient) -> None:
    """Regression: a whitespace-only title on create raised an unhandled error (500)."""
    manual = any_client.post(
        MEMORIES,
        headers=A,
        json={"category": "story", "title": "   ", "content_ta": "கதை"},
    )
    _assert_validation_error(manual, "title")

    candidate = any_client.post(
        f"{MEMORIES}/candidates",
        headers=A,
        json={
            "category": "story",
            "title": "கதை",
            "content_ta": "   ",
            "source_session_id": "s",
            "source_quote": "q",
            "extraction_confidence": 0.9,
        },
    )
    _assert_validation_error(candidate, "content_ta")
    assert any_client.get(MEMORIES, headers=A).json()["total"] == 0


def test_validation_errors_do_not_echo_submitted_values(any_client: TestClient) -> None:
    """Error details name the field but never repeat private text back."""
    memory = _manual(any_client)
    secret = "தனிப்பட்ட " * 60  # over 500 characters

    resp = _patch(any_client, memory["memory_id"], {"content_ta": secret})

    _assert_validation_error(resp, "content_ta")
    assert "தனிப்பட்ட" not in resp.text


# --- Lifecycle transitions ---------------------------------------------------


@pytest.mark.parametrize(
    "start, target, expected_status",
    [
        ("pending_approval", "approved", 200),
        ("pending_approval", "archived", 200),
        ("pending_approval", "pending_approval", 200),
        ("approved", "archived", 200),
        ("approved", "approved", 200),
        ("approved", "pending_approval", 409),
        ("archived", "approved", 200),
        ("archived", "archived", 200),
        ("archived", "pending_approval", 409),
    ],
)
def test_patch_status_transition_table(
    any_client: TestClient, start: str, target: str, expected_status: int
) -> None:
    """PATCH follows ALLOWED_STATUS_TRANSITIONS in memory_service.py exactly."""
    memory_id = _candidate(any_client)["memory_id"]
    if start != "pending_approval":
        assert _patch(any_client, memory_id, {"status": "approved"}).status_code == 200
    if start == "archived":
        assert _patch(any_client, memory_id, {"status": "archived"}).status_code == 200

    resp = _patch(any_client, memory_id, {"status": target})

    assert resp.status_code == expected_status, resp.text
    if expected_status == 409:
        assert resp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
        assert _get(any_client, memory_id)["status"] == start
    else:
        assert resp.json()["status"] == target


def test_approve_endpoint_is_for_candidates_and_is_idempotent(any_client: TestClient) -> None:
    """/approve approves a candidate, repeats harmlessly, and refuses archived memories."""
    memory_id = _candidate(any_client)["memory_id"]

    first = any_client.post(f"{MEMORIES}/{memory_id}/approve", headers=A)
    again = any_client.post(f"{MEMORIES}/{memory_id}/approve", headers=A)
    assert first.status_code == again.status_code == 200
    assert again.json()["status"] == "approved"

    _patch(any_client, memory_id, {"status": "archived"})
    archived = any_client.post(f"{MEMORIES}/{memory_id}/approve", headers=A)
    assert archived.status_code == 409
    assert archived.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
    assert _get(any_client, memory_id)["status"] == "archived"


def test_archive_and_restore(any_client: TestClient) -> None:
    """Archiving unpins and hides from context; restoring via PATCH brings it back unpinned."""
    memory = _manual(any_client, is_pinned=True)
    memory_id = memory["memory_id"]

    archived = _patch(any_client, memory_id, {"status": "archived"}).json()
    assert archived["status"] == "archived"
    assert archived["is_pinned"] is False
    assert any_client.get(f"{MEMORIES}/context", headers=A).json()["total"] == 0

    restored = _patch(any_client, memory_id, {"status": "approved"}).json()
    assert restored["status"] == "approved"
    assert restored["is_pinned"] is False
    context = any_client.get(f"{MEMORIES}/context", headers=A).json()
    assert [m["memory_id"] for m in context["items"]] == [memory_id]


def test_pin_and_unpin_rules(any_client: TestClient) -> None:
    """Only approved memories can be pinned; pinned memories lead the context."""
    pending_id = _candidate(any_client)["memory_id"]
    older = _manual(any_client, title="பழையது")
    newer = _manual(any_client, title="புதியது")

    pin_pending = _patch(any_client, pending_id, {"is_pinned": True})
    assert pin_pending.status_code == 409
    assert pin_pending.json()["error"]["code"] == "APPROVAL_REQUIRED"

    archive_and_pin = _patch(any_client, older["memory_id"], {"status": "archived", "is_pinned": True})
    assert archive_and_pin.status_code == 409
    assert _get(any_client, older["memory_id"])["status"] == "approved"

    assert _patch(any_client, older["memory_id"], {"is_pinned": True}).json()["is_pinned"] is True
    context = any_client.get(f"{MEMORIES}/context", headers=A).json()["items"]
    assert [m["memory_id"] for m in context] == [older["memory_id"], newer["memory_id"]]

    assert _patch(any_client, older["memory_id"], {"is_pinned": False}).json()["is_pinned"] is False


def test_editing_an_approved_memory_keeps_its_approval_and_provenance(
    any_client: TestClient,
) -> None:
    """Edits change only the edited fields; status, source_quote and confidence stay."""
    candidate = _candidate(any_client)
    memory_id = candidate["memory_id"]
    any_client.post(f"{MEMORIES}/{memory_id}/approve", headers=A)

    edited = _patch(
        any_client,
        memory_id,
        {"content_ta": "மகள் பிரியா சென்னையில் வேலை செய்கிறார்.", "tags": [" family ", "Family"]},
    ).json()

    assert edited["status"] == "approved"
    assert edited["content_ta"] == "மகள் பிரியா சென்னையில் வேலை செய்கிறார்."
    assert edited["tags"] == ["family"]
    assert edited["source_quote"] == candidate["source_quote"]
    assert edited["extraction_confidence"] == candidate["extraction_confidence"]


def test_rejecting_candidates_by_delete_and_batch(any_client: TestClient) -> None:
    """A rejected candidate is deleted outright, singly or through batch review."""
    single = _candidate(any_client)["memory_id"]
    keep = _candidate(any_client, title="வைத்துக்கொள்")["memory_id"]
    drop = _candidate(any_client, title="நீக்கு")["memory_id"]

    assert any_client.delete(f"{MEMORIES}/{single}", headers=A).status_code == 204
    batch = any_client.post(
        f"{MEMORIES}/batch-review",
        headers=A,
        json={"decisions": [{"memory_id": keep, "action": "approve"}, {"memory_id": drop, "action": "delete"}]},
    )

    assert batch.status_code == 200
    assert batch.json() == {"approved_ids": [keep], "deleted_ids": [drop]}
    assert any_client.get(f"{MEMORIES}/{single}", headers=A).status_code == 404
    assert any_client.get(f"{MEMORIES}/{drop}", headers=A).status_code == 404
    assert any_client.delete(f"{MEMORIES}/{drop}", headers=A).status_code == 404
    context = any_client.get(f"{MEMORIES}/context", headers=A).json()["items"]
    assert [m["memory_id"] for m in context] == [keep]


def test_batch_review_rejects_duplicate_ids_without_writing(any_client: TestClient) -> None:
    """Regression: the same memory twice in one batch was processed twice."""
    memory_id = _candidate(any_client)["memory_id"]

    resp = any_client.post(
        f"{MEMORIES}/batch-review",
        headers=A,
        json={"decisions": [{"memory_id": memory_id, "action": "approve"}, {"memory_id": memory_id, "action": "delete"}]},
    )

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "DUPLICATE_MEMORY_ID"
    assert _get(any_client, memory_id)["status"] == "pending_approval"


def test_batch_review_refuses_archived_memory_without_writing(any_client: TestClient) -> None:
    """One archived memory in a batch rejects the whole batch before anything is written."""
    pending_id = _candidate(any_client)["memory_id"]
    archived_id = _manual(any_client)["memory_id"]
    _patch(any_client, archived_id, {"status": "archived"})

    resp = any_client.post(
        f"{MEMORIES}/batch-review",
        headers=A,
        json={"decisions": [{"memory_id": pending_id, "action": "approve"}, {"memory_id": archived_id, "action": "approve"}]},
    )

    assert resp.status_code == 409
    assert _get(any_client, pending_id)["status"] == "pending_approval"
    assert _get(any_client, archived_id)["status"] == "archived"


def test_context_contains_only_approved_memories(any_client: TestClient) -> None:
    """Pending, archived and other users' memories never appear in context."""
    approved = _manual(any_client)["memory_id"]
    _candidate(any_client)
    archived = _manual(any_client, title="காப்பகம்")["memory_id"]
    _patch(any_client, archived, {"status": "archived"})
    _manual(any_client, headers=B, title="B's memory")

    items = any_client.get(f"{MEMORIES}/context", headers=A).json()["items"]
    assert [m["memory_id"] for m in items] == [approved]
    assert all(m["status"] == "approved" and m["owner_uid"] == "user_a" for m in items)


# --- Ownership and isolation -------------------------------------------------


def test_other_user_cannot_change_or_see_memory_through_any_route(
    any_client: TestClient,
) -> None:
    """Every single-memory route refuses user B; user A's record stays unchanged."""
    memory = _manual(any_client)
    memory_id = memory["memory_id"]
    _patch(any_client, memory_id, {"status": "archived"})
    before = _get(any_client, memory_id)

    attempts = [
        any_client.get(f"{MEMORIES}/{memory_id}", headers=B),
        any_client.patch(f"{MEMORIES}/{memory_id}", headers=B, json={"status": "approved"}),
        any_client.patch(f"{MEMORIES}/{memory_id}", headers=B, json={"content_en": None}),
        any_client.post(f"{MEMORIES}/{memory_id}/approve", headers=B),
        any_client.delete(f"{MEMORIES}/{memory_id}", headers=B),
        any_client.post(
            f"{MEMORIES}/batch-review",
            headers=B,
            json={"decisions": [{"memory_id": memory_id, "action": "delete"}]},
        ),
    ]

    assert [r.status_code for r in attempts] == [403] * len(attempts)
    assert all(r.json()["error"]["code"] == "FORBIDDEN" for r in attempts)
    assert _get(any_client, memory_id) == before
    assert any_client.get(MEMORIES, headers=B).json()["total"] == 0
    assert any_client.get(f"{MEMORIES}/context", headers=B).json()["total"] == 0


def test_unknown_memory_returns_404(any_client: TestClient) -> None:
    """Missing IDs return MEMORY_NOT_FOUND on every single-memory route."""
    missing = f"{MEMORIES}/mem_does_not_exist"
    responses = [
        any_client.get(missing, headers=A),
        any_client.patch(missing, headers=A, json={"title": "x"}),
        any_client.post(f"{missing}/approve", headers=A),
        any_client.delete(missing, headers=A),
    ]
    assert [r.status_code for r in responses] == [404] * 4
    assert all(r.json()["error"]["code"] == "MEMORY_NOT_FOUND" for r in responses)


# --- User profile PATCH contract --------------------------------------------


@pytest.mark.parametrize(
    "body, field",
    [
        ({"display_name": None}, "display_name"),
        ({"preferred_dialect": None}, "preferred_dialect"),
        ({"speech_speed": None}, "speech_speed"),
        ({"onboarding_completed": None}, "onboarding_completed"),
        ({"accessibility": None}, "accessibility"),
        ({"accessibility": {"font_scale": None}}, "font_scale"),
        ({"privacy": {"save_transcripts": None}}, "save_transcripts"),
        ({"display_name": "   "}, "display_name"),
        ({"speech_speed": 2.0}, "speech_speed"),
        ({"uid": "user_b"}, "uid"),
        ({"privacy": {"share_everything": True}}, "share_everything"),
    ],
)
def test_user_patch_rejects_nulls_unknown_and_invalid_fields(
    any_client: TestClient, body: dict, field: str
) -> None:
    """Regression: user PATCH used the same unvalidated merge as memory PATCH."""
    any_client.post("/api/v1/users/bootstrap", headers=A, json={"display_name": "Valli"})
    before = any_client.get("/api/v1/users/me", headers=A).json()

    resp = any_client.patch("/api/v1/users/me", headers=A, json=body)

    _assert_validation_error(resp, field)
    assert any_client.get("/api/v1/users/me", headers=A).json() == before


def test_user_bootstrap_with_blank_name_is_a_validation_error(any_client: TestClient) -> None:
    """Regression: a whitespace-only display_name raised an unhandled error (500)."""
    resp = any_client.post("/api/v1/users/bootstrap", headers=A, json={"display_name": "  "})
    _assert_validation_error(resp, "display_name")
    assert any_client.get("/api/v1/users/me", headers=A).status_code == 404
