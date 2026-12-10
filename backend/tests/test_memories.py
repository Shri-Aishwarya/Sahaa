"""Tests for memory CRUD, approval enforcement, and cross-user access prevention."""

from fastapi.testclient import TestClient


def _candidate_payload(
    *,
    title: str = "பன்னீர் ரோஜா செடி",
    content_ta: str = "மாடியில் பன்னீர் ரோஜா செடிகள் வளர்ப்பதில் ஆர்வம்.",
    source_quote: str = "இன்னைக்கு மாடியில நாலு பன்னீர் ரோஜா பூத்திருக்கு சகா",
    confidence: float = 0.88,
    supersedes_memory_id: str | None = None,
) -> dict:
    payload = {
        "category": "interest",
        "title": title,
        "content_ta": content_ta,
        "content_en": "Interested in growing paneer roses on the terrace.",
        "tags": ["gardening", "roses", "Gardening"],
        "source_session_id": "sess_local_01",
        "source_quote": source_quote,
        "extraction_confidence": confidence,
    }
    if supersedes_memory_id is not None:
        payload["supersedes_memory_id"] = supersedes_memory_id
    return payload


def test_memory_crud_lifecycle(
    client: TestClient,
    user_a_headers: dict[str, str],
) -> None:
    """Verify candidate creation, approval, retrieval, editing, and deletion."""
    # 1. Stage candidate memory
    cand_resp = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(),
    )
    assert cand_resp.status_code == 201
    candidate = cand_resp.json()
    memory_id = candidate["memory_id"]
    assert candidate["owner_uid"] == "user_a"
    assert candidate["status"] == "pending_approval"
    assert candidate["tags"] == ["gardening", "roses"]
    assert candidate["created_at"]
    assert candidate["updated_at"]

    # 2. List pending memories
    list_resp = client.get(
        "/api/v1/memories",
        headers=user_a_headers,
        params={"status": "pending_approval", "category": "interest", "q": "ரோஜா"},
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert list_resp.json()["items"][0]["memory_id"] == memory_id

    # 3. Approve candidate
    approve_resp = client.post(
        f"/api/v1/memories/{memory_id}/approve",
        headers=user_a_headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"

    # 4. Edit and pin approved memory
    edit_resp = client.patch(
        f"/api/v1/memories/{memory_id}",
        headers=user_a_headers,
        json={
            "content_ta": "மாடியில் பன்னீர் ரோஜா மற்றும் மல்லிகை வளர்ப்பது பிடிக்கும்.",
            "is_pinned": True,
        },
    )
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["is_pinned"] is True
    assert "மல்லிகை" in edited["content_ta"]

    # 5. Single retrieve
    get_resp = client.get(f"/api/v1/memories/{memory_id}", headers=user_a_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["memory_id"] == memory_id

    # 6. Delete memory
    del_resp = client.delete(f"/api/v1/memories/{memory_id}", headers=user_a_headers)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/memories/{memory_id}", headers=user_a_headers).status_code == 404


def test_candidate_anti_false_memory_validation(
    client: TestClient,
    user_a_headers: dict[str, str],
) -> None:
    """Reject ungrounded or low-confidence candidates to prevent false memories."""
    ungrounded = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(source_quote="   "),
    )
    assert ungrounded.status_code == 400
    assert ungrounded.json()["error"]["code"] == "UNGROUNDED_MEMORY_CANDIDATE"

    low_conf = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(confidence=0.55),
    )
    assert low_conf.status_code == 400
    assert low_conf.json()["error"]["code"] == "LOW_CONFIDENCE_CANDIDATE"


def test_approval_enforcement_in_context_and_pinning(
    client: TestClient,
    user_a_headers: dict[str, str],
) -> None:
    """Pending and archived memories must never enter context or be pinned."""
    cand = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(title="Pending Story", content_ta="காலை நடைப்பயிற்சி"),
    ).json()
    pending_id = cand["memory_id"]

    # Context retrieval excludes pending memories
    ctx_before = client.get("/api/v1/memories/context", headers=user_a_headers)
    assert ctx_before.status_code == 200
    assert ctx_before.json()["total"] == 0

    # Pinning a pending memory is rejected
    pin_pending = client.patch(
        f"/api/v1/memories/{pending_id}",
        headers=user_a_headers,
        json={"is_pinned": True},
    )
    assert pin_pending.status_code == 409
    assert pin_pending.json()["error"]["code"] == "APPROVAL_REQUIRED"

    # Manual memory is immediately approved and enters context
    manual = client.post(
        "/api/v1/memories",
        headers=user_a_headers,
        json={
            "category": "routine",
            "title": "Morning Coffee",
            "content_ta": "தினமும் காலை 7 மணிக்கு ஃபில்டர் காபி குடிப்பது வழக்கம்.",
            "is_pinned": True,
        },
    ).json()

    ctx_after_manual = client.get("/api/v1/memories/context", headers=user_a_headers)
    assert ctx_after_manual.status_code == 200
    assert [m["memory_id"] for m in ctx_after_manual.json()["items"]] == [manual["memory_id"]]
    # Reading context has no side effects (audit M1); last_referenced_at is set
    # only when a conversation injects the memory.
    assert ctx_after_manual.json()["items"][0]["last_referenced_at"] is None

    # Approve candidate -> now both appear in context
    client.post(f"/api/v1/memories/{pending_id}/approve", headers=user_a_headers)
    ctx_after_approve = client.get("/api/v1/memories/context", headers=user_a_headers)
    assert ctx_after_approve.json()["total"] == 2

    # Approved memory cannot revert to pending_approval
    revert_resp = client.patch(
        f"/api/v1/memories/{pending_id}",
        headers=user_a_headers,
        json={"status": "pending_approval"},
    )
    assert revert_resp.status_code == 409
    assert revert_resp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

    # Archive removes it from context and unpins
    archive_resp = client.patch(
        f"/api/v1/memories/{manual['memory_id']}",
        headers=user_a_headers,
        json={"status": "archived"},
    )
    assert archive_resp.status_code == 200
    assert archive_resp.json()["is_pinned"] is False
    ctx_final = client.get("/api/v1/memories/context", headers=user_a_headers)
    assert [m["memory_id"] for m in ctx_final.json()["items"]] == [pending_id]


def test_batch_review_approves_and_deletes(
    client: TestClient,
    user_a_headers: dict[str, str],
) -> None:
    """Batch review approves selected candidates and deletes rejected ones."""
    m1 = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(title="Keep"),
    ).json()["memory_id"]
    m2 = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(title="Discard"),
    ).json()["memory_id"]

    resp = client.post(
        "/api/v1/memories/batch-review",
        headers=user_a_headers,
        json={
            "decisions": [
                {"memory_id": m1, "action": "approve"},
                {"memory_id": m2, "action": "delete"},
            ]
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"approved_ids": [m1], "deleted_ids": [m2]}
    assert client.get(f"/api/v1/memories/{m1}", headers=user_a_headers).json()["status"] == "approved"
    assert client.get(f"/api/v1/memories/{m2}", headers=user_a_headers).status_code == 404


def test_cross_user_access_prevention_on_every_memory_operation(
    client: TestClient,
    user_a_headers: dict[str, str],
    user_b_headers: dict[str, str],
) -> None:
    """User B is strictly blocked from reading, approving, editing, or deleting User A's memories."""
    # Unauthenticated calls fail with 401
    assert client.get("/api/v1/memories").status_code == 401
    assert client.get("/api/v1/memories/context").status_code == 401

    a_cand = client.post(
        "/api/v1/memories/candidates",
        headers=user_a_headers,
        json=_candidate_payload(title="Private Story A"),
    ).json()
    a_id = a_cand["memory_id"]

    b_cand = client.post(
        "/api/v1/memories/candidates",
        headers=user_b_headers,
        json=_candidate_payload(title="Private Story B"),
    ).json()
    b_id = b_cand["memory_id"]

    # Listing and context are isolated per user
    b_list = client.get("/api/v1/memories", headers=user_b_headers).json()
    assert [item["memory_id"] for item in b_list["items"]] == [b_id]

    client.post(f"/api/v1/memories/{a_id}/approve", headers=user_a_headers)
    assert client.get("/api/v1/memories/context", headers=user_b_headers).json()["total"] == 0

    # Direct single-resource operations fail with 403
    assert client.get(f"/api/v1/memories/{a_id}", headers=user_b_headers).status_code == 403
    assert (
        client.post(f"/api/v1/memories/{a_id}/approve", headers=user_b_headers).status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/memories/{a_id}",
            headers=user_b_headers,
            json={"title": "Tampered"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/memories/{a_id}", headers=user_b_headers).status_code == 403

    # Mixed batch review touching User A's memory rejects atomically without mutating User B's item
    batch_resp = client.post(
        "/api/v1/memories/batch-review",
        headers=user_b_headers,
        json={
            "decisions": [
                {"memory_id": b_id, "action": "approve"},
                {"memory_id": a_id, "action": "delete"},
            ]
        },
    )
    assert batch_resp.status_code == 403
    assert (
        client.get(f"/api/v1/memories/{b_id}", headers=user_b_headers).json()["status"]
        == "pending_approval"
    )
    assert client.get(f"/api/v1/memories/{a_id}", headers=user_a_headers).status_code == 200

    # Superseding another user's memory is forbidden
    supersede_resp = client.post(
        "/api/v1/memories/candidates",
        headers=user_b_headers,
        json=_candidate_payload(supersedes_memory_id=a_id),
    )
    assert supersede_resp.status_code == 403
