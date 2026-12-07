"""Tests for user profile models, service abstraction, and /api/v1/users routes."""

from fastapi.testclient import TestClient


def test_users_require_auth_header(client: TestClient) -> None:
    """Missing or invalid X-Dev-User-Id returns 401 standard error envelope."""
    resp = client.get("/api/v1/users/me")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "AUTH_MISSING"
    assert "request_id" in body["error"]

    bad_resp = client.get("/api/v1/users/me", headers={"X-Dev-User-Id": "bad uid"})
    assert bad_resp.status_code == 401
    assert bad_resp.json()["error"]["code"] == "AUTH_INVALID_TOKEN"


def test_user_bootstrap_get_and_partial_update(
    client: TestClient,
    user_a_headers: dict[str, str],
) -> None:
    """User bootstrap is idempotent and PATCH preserves untouched nested fields."""
    assert client.get("/api/v1/users/me", headers=user_a_headers).status_code == 404

    create_resp = client.post(
        "/api/v1/users/bootstrap",
        headers=user_a_headers,
        json={
            "display_name": "Karthik",
            "primary_language": "ta-IN",
            "preferred_dialect": "chennai",
            "language_mix": "tanglish",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["uid"] == "user_a"
    assert created["preferred_dialect"] == "chennai"
    assert created["accessibility"]["font_scale"] == 1.0
    assert created["privacy"]["memory_approval_mode"] == "manual_review"

    repeat_resp = client.post(
        "/api/v1/users/bootstrap",
        headers=user_a_headers,
        json={"display_name": "Ignored On Repeat"},
    )
    assert repeat_resp.status_code == 200
    assert repeat_resp.json()["display_name"] == "Karthik"

    patch_resp = client.patch(
        "/api/v1/users/me",
        headers=user_a_headers,
        json={
            "preferred_dialect": "tirunelveli",
            "speech_speed": 0.9,
            "accessibility": {"font_scale": 1.3, "high_contrast": True},
            "privacy": {"save_transcripts": False},
        },
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["preferred_dialect"] == "tirunelveli"
    assert updated["speech_speed"] == 0.9
    assert updated["accessibility"]["font_scale"] == 1.3
    assert updated["accessibility"]["high_contrast"] is True
    assert updated["accessibility"]["show_live_captions"] is True
    assert updated["privacy"]["save_transcripts"] is False
    assert updated["privacy"]["memory_approval_mode"] == "manual_review"


def test_user_delete_cascades_only_owned_memories(
    client: TestClient,
    user_a_headers: dict[str, str],
    user_b_headers: dict[str, str],
) -> None:
    """Deleting a user removes their profile and memories without affecting other users."""
    client.post(
        "/api/v1/users/bootstrap",
        headers=user_a_headers,
        json={"display_name": "User A"},
    )
    client.post(
        "/api/v1/users/bootstrap",
        headers=user_b_headers,
        json={"display_name": "User B"},
    )

    mem_a = client.post(
        "/api/v1/memories",
        headers=user_a_headers,
        json={
            "category": "interest",
            "title": "Gardening",
            "content_ta": "மாடியில் செடிகள் வளர்ப்பது பிடிக்கும்.",
        },
    ).json()["memory_id"]

    mem_b = client.post(
        "/api/v1/memories",
        headers=user_b_headers,
        json={
            "category": "interest",
            "title": "Music",
            "content_ta": "இளையராஜா பாடல்கள் பிடிக்கும்.",
        },
    ).json()["memory_id"]

    del_resp = client.delete("/api/v1/users/me", headers=user_a_headers)
    assert del_resp.status_code == 204
    assert client.get("/api/v1/users/me", headers=user_a_headers).status_code == 404
    assert client.get(f"/api/v1/memories/{mem_a}", headers=user_a_headers).status_code == 404
    assert client.get(f"/api/v1/memories/{mem_b}", headers=user_b_headers).status_code == 200
