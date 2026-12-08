# Sahaa (சகா) — API & WebSocket Specification

**Document Status:** Baseline Specification (v1.1 — Planned Contract, Not Yet Implemented or Tested)  
**Base URL:** `https://{cloud-run-url}/api/v1`  
**WebSocket URL:** `wss://{cloud-run-url}/api/v1/ws/voice/{session_id}`  
**Authentication:** Firebase Authentication ID Token (`Authorization: Bearer <id_token>`)

> **Implementation note (2026-12-08):** This document is the planned contract. The local backend implements only the health, user-profile and memory endpoints, and differs from this spec in places: development-only `X-Dev-User-Id` auth instead of Firebase tokens, `offset`/`next_offset` paging instead of cursors, additional `/memories/candidates`, `/memories/context` and `/memories/{id}/approve` endpoints, `403 FORBIDDEN` for another user's memory, and `204` for `DELETE /users/me`. The implemented behaviour, including PATCH null semantics and memory status transitions, is documented in `backend/README.md`.

---

## 1. Conventions, Authentication & Error Model

### 1.1 Authentication & Authorization
- Every REST endpoint (except `/health`) requires `Authorization: Bearer <firebase_id_token>`.
- FastAPI verifies the JWT signature, issuer, audience, and expiry via `firebase_admin.auth.verify_id_token(token, check_revoked=True)`.
- Every resource access enforces ownership (`token.uid == resource.uid`) or active consented family membership (`token.uid in connection.member_uids and connection.status == "accepted"`).

### 1.2 Standard Error Envelope
All `4xx`/`5xx` JSON responses use a consistent structure:

```json
{
  "error": {
    "code": "MEMORY_NOT_FOUND",
    "message": "The requested memory does not exist or belongs to another user.",
    "details": {},
    "request_id": "req_01J..."
  }
}
```

| HTTP Status | Standard Error Codes | Meaning |
| :--- | :--- | :--- |
| `400` | `VALIDATION_ERROR`, `INVALID_AUDIO_FORMAT` | Malformed input or unsupported MIME/sample rate |
| `401` | `AUTH_MISSING`, `AUTH_INVALID_TOKEN`, `AUTH_TOKEN_EXPIRED` | Missing/invalid/revoked Firebase ID token |
| `403` | `FORBIDDEN`, `CONSENT_REQUIRED`, `CONNECTION_REVOKED` | Ownership failure or missing family permission |
| `404` | `SESSION_NOT_FOUND`, `MEMORY_NOT_FOUND`, `INVITE_NOT_FOUND` | Missing resource |
| `409` | `INVITE_ALREADY_USED`, `CONNECTION_EXISTS` | State conflict |
| `410` | `INVITE_EXPIRED` | Invite TTL exceeded |
| `429` | `RATE_LIMITED` | Per-user rate limit exceeded |
| `502` / `503` | `VERTEX_UPSTREAM_ERROR`, `VERTEX_MODEL_ACCESS_DENIED`, `VERTEX_UNAVAILABLE` | Upstream Vertex AI failure (including close code `1008` route/allowlist error) |

---

## 2. Health & System Endpoints

### `GET /api/v1/health`
Unauthenticated readiness probe for Cloud Run.
- **Response `200`:**
```json
{
  "status": "ok",
  "version": "0.1.0",
  "region": "asia-south1",
  "vertex_live_model": "gemini-3.8-live",
  "vertex_live_location": "asia-south1",
  "dependencies": {
    "firestore": "ok",
    "vertex_ai_configured": true
  }
}
```

---

## 3. User Profile & Accessibility Endpoints

### `POST /api/v1/users/bootstrap`
Idempotently initializes or fetches `users/{uid}` immediately after mobile sign-in.
- **Request:**
```json
{
  "display_name": "Karthik",
  "primary_language": "ta-IN",
  "preferred_dialect": "chennai",
  "language_mix": "tanglish"
}
```
- **Response `200` / `201`:** Full user profile document (omitting internal fields).

### `GET /api/v1/users/me`
Returns authenticated user's profile, language, dialect, speech speed, accessibility, and privacy settings.

### `PATCH /api/v1/users/me`
Updates user preferences.
- **Request (partial allowed):**
```json
{
  "preferred_dialect": "tirunelveli",
  "speech_speed": 0.9,
  "accessibility": {
    "font_scale": 1.3,
    "high_contrast": true,
    "show_live_captions": true
  },
  "privacy": {
    "save_transcripts": false,
    "memory_approval_mode": "manual_review"
  }
}
```
- **Response `200`:** Updated user profile.

### `DELETE /api/v1/users/me`
Hard-deletes the user's Firestore subcollections (`memories`, `conversations`, `turns`, `family_reminders`, `push_tokens`), revokes active `family_connections`, purges user-owned GCS audio objects, and deletes the Firebase Auth record.
- **Response `202`:** `{ "status": "deletion_scheduled", "uid": "..." }`

### `POST /api/v1/users/me/push-tokens`
Registers/refreshes an Expo push token.
- **Request:** `{ "token": "ExponentPushToken[xxx]", "platform": "android" }`
- **Response `200`:** `{ "token_id": "...", "is_active": true }`

### `DELETE /api/v1/users/me/push-tokens/{token_id}`
Deactivates push notifications for the device (e.g., on sign-out).

---

## 4. Voice Session & Real-Time WebSocket Protocol

### `POST /api/v1/sessions`
Creates a logical voice session, embeds any optional topic seed (`initial_context_hint`), retrieves pinned + top-K approved memories from Firestore (`find_nearest`), and persists the session document.
- **Request:**
```json
{
  "initial_context_hint": "evening check-in",
  "client_capabilities": {
    "audio_in": "pcm16_16k_mono",
    "audio_out": "pcm16_24k_mono"
  }
}
```
- **Response `201`:**
```json
{
  "session_id": "sess_01J...",
  "ws_path": "/api/v1/ws/voice/sess_01J...",
  "retrieved_memory_count": 6,
  "model_id": "gemini-3.8-live",
  "dialect": "chennai",
  "speech_speed": 1.0
}
```

### `WS /api/v1/ws/voice/{session_id}`
Bidirectional real-time voice channel between Mobile App and FastAPI Relay, which connects via `google-genai` to Vertex AI `LlmBidiService/BidiGenerateContent` (`gemini-3.8-live`) with `SessionResumptionConfig` and `ContextWindowCompressionConfig` enabled.

#### Step 1: WebSocket Handshake & Auth (Security Rule: Never pass tokens in URL query params)
- Client connects to `wss://{host}/api/v1/ws/voice/{session_id}`.
- Client sends its **first text frame** within 5 seconds:
```json
{
  "type": "auth",
  "token": "<firebase_id_token>"
}
```
- If valid and `session.uid == token.uid`, server opens Vertex AI `client.aio.live.connect(...)` (forwarding `audio/pcm;rate=16000` blobs) and replies:
```json
{
  "type": "session.ready",
  "session_id": "sess_01J...",
  "audio_in": { "encoding": "pcm_s16le", "sample_rate": 16000, "channels": 1 },
  "audio_out": { "encoding": "pcm_s16le", "sample_rate": 24000, "channels": 1 },
  "speech_speed": 1.0
}
```
- On auth failure, server closes WebSocket with custom close code `4401`. If Vertex AI rejects the upstream live handshake (e.g., WebSocket `1008` model/location access error), server emits `error` (`VERTEX_MODEL_ACCESS_DENIED`, `recoverable: false`) and closes cleanly.

#### Step 2: Client → Server Frames
| Frame Type | Format | Payload |
| :--- | :--- | :--- |
| Binary Audio Chunk | Binary WebSocket frame | Raw 16-bit signed little-endian PCM, 16 kHz, mono (40–100 ms per frame = 1,280–3,200 bytes) |
| `ping` | JSON Text frame | `{ "type": "ping", "ts": 1733090000 }` |
| `user.text` (fallback/debug) | JSON Text frame | `{ "type": "user.text", "text": "வணக்கம் சகா" }` |
| `session.update_speed` | JSON Text frame | `{ "type": "session.update_speed", "speech_speed": 0.75 }` |
| `session.end` | JSON Text frame | `{ "type": "session.end" }` |

#### Step 3: Server → Client Frames
| Frame Type | Format | Payload / Purpose |
| :--- | :--- | :--- |
| Binary Audio Chunk | Binary WebSocket frame | Raw 16-bit signed little-endian PCM, 24 kHz, mono from Vertex AI |
| `transcript.user` | JSON Text frame | `{ "type": "transcript.user", "text": "...", "is_final": true }` |
| `transcript.assistant` | JSON Text frame | `{ "type": "transcript.assistant", "text": "...", "is_final": false }` |
| `assistant.interrupted` | JSON Text frame | `{ "type": "assistant.interrupted" }` — Mobile MUST immediately flush audio playback queue |
| `assistant.turn_complete` | JSON Text frame | `{ "type": "assistant.turn_complete" }` |
| `session.reconnecting` | JSON Text frame | `{ "type": "session.reconnecting", "reason": "upstream_refresh" }` (Vertex ~10-min `go_away` handled transparently using saved `session_resumption` handle) |
| `safety.helpline` | JSON Text frame | `{ "type": "safety.helpline", "resources": [...] }` (if distress guardrail triggers) |
| `error` | JSON Text frame | `{ "type": "error", "code": "...", "message": "...", "recoverable": true }` |

### `POST /api/v1/sessions/{session_id}/end`
Explicitly marks a session ended (idempotent if already closed via WS) and dispatches the asynchronous memory extraction pipeline.
- **Response `200`:** `{ "session_id": "...", "status": "ended", "memory_extraction_status": "pending" }`

### `GET /api/v1/sessions` & `GET /api/v1/sessions/{session_id}`
Lists recent voice sessions and (if `save_transcripts == true`) turn transcripts.

---

## 5. Personal Memory Vault Endpoints

### `GET /api/v1/memories`
Lists user's memories with filtering.
- **Query Params:** `status` (`pending_approval` | `approved` | `archived`), `category`, `q` (optional semantic or keyword query), `limit` (default `20`, max `50`), `cursor`.
- **Response `200`:**
```json
{
  "items": [
    {
      "memory_id": "mem_01J...",
      "status": "pending_approval",
      "category": "interest",
      "title": "பன்னீர் ரோஜா செடி வளர்ப்பு",
      "content_ta": "மாடியில் பன்னீர் ரோஜா செடிகள் வளர்ப்பதில் மிகுந்த ஆர்வம் உள்ளது.",
      "source_session_id": "sess_01J...",
      "source_quote": "இன்னைக்கு மாடியில நாலு பன்னீர் ரோஜா பூத்திருக்கு சகா",
      "is_pinned": false,
      "created_at": "2026-12-02T01:00:00Z"
    }
  ],
  "next_cursor": null
}
```

### `POST /api/v1/memories`
Allows the user to manually add a memory (immediately `status = "approved"`, embedded with `gemini-embedding-001` 768-dim).

### `PATCH /api/v1/memories/{memory_id}`
Approve a `pending_approval` memory, edit `title` / `content_ta` / `category`, or toggle `is_pinned`. Recomputes the 768-dim embedding automatically if text changed.
- **Request:**
```json
{
  "status": "approved",
  "content_ta": "மாடியில் பன்னீர் ரோஜா மற்றும் மல்லிகை செடிகள் வளர்ப்பது பிடிக்கும்.",
  "is_pinned": true
}
```

### `POST /api/v1/memories/batch-review`
Approve or delete multiple candidate memories after a conversation.
- **Request:**
```json
{
  "decisions": [
    { "memory_id": "mem_1", "action": "approve" },
    { "memory_id": "mem_2", "action": "delete" }
  ]
}
```

### `DELETE /api/v1/memories/{memory_id}`
Permanently deletes the memory document and its vector embedding from Firestore.
- **Response `204` No Content**

---

## 6. Intergenerational Family Connection Endpoints

> [!IMPORTANT]
> **Privacy Firewall Guarantee:** None of the `/api/v1/family/*` endpoints can read, query, or return data from `users/{uid}/conversations` or private `users/{uid}/memories`.

### `POST /api/v1/family/invites`
Generates a 48-hour invite code.
- **Request:** `{ "proposed_relationship": "Sister" }`
- **Response `201`:** `{ "invite_code": "SAHAA-7K4M", "expires_at": "2026-12-04T01:00:00Z", "deep_link": "sahaa://family/invite/SAHAA-7K4M" }`

### `POST /api/v1/family/invites/{invite_code}/accept`
Accepts an active invite and creates a mutually consented `family_connections` record.
- **Request:** `{ "relationship_label_for_inviter": "Brother" }`
- **Response `201`:** Created `family_connections` object.

### `GET /api/v1/family/connections`
Lists active (`accepted`) family connections for the current user.

### `PATCH /api/v1/family/connections/{connection_id}`
Updates the caller's granular consent flags (`can_send_voice_notes`, `can_receive_shared_stories`) or revokes (`status: "revoked"`).

### `DELETE /api/v1/family/connections/{connection_id}`
Immediately revokes the connection so neither party can send/access future messages.

### `POST /api/v1/family/messages/upload-url`
Requests a short-lived (5-minute) GCS V4 Signed PUT URL to upload an encrypted family voice note.
- **Request:** `{ "connection_id": "conn_1", "mime_type": "audio/mp4", "size_bytes": 184320 }`
- **Response `200`:** `{ "message_id": "msg_01J...", "gcs_object_path": "family-audio/conn_1/msg_01J.m4a", "upload_url": "https://storage.googleapis.com/...", "expires_in_sec": 300 }`

### `POST /api/v1/family/messages`
Commits a voice note (after upload) or an explicitly user-shared story card, and triggers an Expo Push Notification to the recipient.
- **Request:**
```json
{
  "message_id": "msg_01J...",
  "connection_id": "conn_1",
  "message_type": "voice_note",
  "gcs_object_path": "family-audio/conn_1/msg_01J.m4a",
  "mime_type": "audio/mp4",
  "duration_sec": 24,
  "text_body": "இன்னைக்கு வேலை முடிஞ்சதும் பேசலாமா?"
}
```
- **Response `201`:** Created message metadata with 15-minute signed playback URL.

### `GET /api/v1/family/messages`
Lists voice notes and shared stories for the user (filterable by `connection_id`), returning short-lived (15-minute) Signed GET URLs for audio playback.

### `PATCH /api/v1/family/messages/{message_id}/read`
Marks a received message as `is_listened: true`.

### `GET / POST / PATCH / DELETE /api/v1/family/reminders`
CRUD endpoints for optional user-configured reminders to connect with a specific family member.
