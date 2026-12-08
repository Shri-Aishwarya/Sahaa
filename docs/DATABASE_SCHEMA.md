# Sahaa (சகா) — Database & Storage Schema

**Document Status:** Baseline Specification (v1.1 — Planned, Not Yet Provisioned or Tested)  
**Primary Database:** Google Cloud Firestore (Native Mode)  
**Companion Binary Storage:** Cloud Storage for Firebase (GCS) for Family Voice Notes  
**Vector Search:** Firestore Native KNN (`find_nearest`, `COSINE`, `768` dimensions)

---

## 1. Design Principles

1. **Tenant & Privacy Isolation:** Every user's private profile, conversations, memories, reminders, and push tokens reside strictly under `users/{userId}/...`. No family endpoint or cross-user query ever reads `users/{userId}/conversations` or private `users/{userId}/memories`.
2. **Inclusive, Language-Extensible Modeling:** User profiles store `primary_language` (initially `"ta-IN"`) and `preferred_dialect` so Tamil is the initial language focus without restricting who can use Sahaa or preventing future Indian-language expansion.
3. **Consent-First Memory Lifecycle:** Extracted memories enter `pending_approval` with explicit provenance (`source_session_id`, `source_quote`, `extraction_confidence`) and are **never** injected into future conversations until `status == "approved"`.
4. **Firestore Documented Limits Compliance:**
   - Maximum document size: 1 MiB (audio binaries never stored in Firestore; stored in GCS with metadata in `family_voice_messages`).
   - Maximum vector index dimension: **2,048** (`gemini-embedding-001` configured with `output_dimensionality=768`).
   - High-cardinality turn transcripts stored in a subcollection (`conversations/{sessionId}/turns/{turnId}`) rather than an ever-growing array on the session document.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    USER ||--o{ MEMORY : "owns (users/{uid}/memories)"
    USER ||--o{ CONVERSATION : "has (users/{uid}/conversations)"
    CONVERSATION ||--o{ TURN : "contains (turns/{turnId})"
    CONVERSATION ||--o{ MEMORY : "source_session_id"
    USER ||--o{ PUSH_TOKEN : "registers (push_tokens)"
    USER ||--o{ FAMILY_REMINDER : "configures (family_reminders)"
    USER ||--o{ FAMILY_INVITE : "creates (family_invites)"
    USER ||--o{ FAMILY_CONNECTION : "participates in (member_uids)"
    FAMILY_CONNECTION ||--o{ FAMILY_VOICE_MESSAGE : "authorizes (connection_id)"
    MEMORY ||--o| FAMILY_VOICE_MESSAGE : "explicitly shared_story"

    USER {
        string uid PK
        string display_name
        string primary_language
        string preferred_dialect
        float speech_speed
        string memory_approval_mode
        timestamp created_at
    }

    MEMORY {
        string memory_id PK
        string category
        string status
        string content_ta
        string content_en
        string source_session_id FK
        string source_quote
        float extraction_confidence
        boolean is_pinned
        vector embedding_768
    }

    CONVERSATION {
        string session_id PK
        string status
        string model_id
        string vertex_location
        string dialect_used
        string resumption_handle
        int turn_count
        timestamp started_at
        timestamp ended_at
    }

    FAMILY_CONNECTION {
        string connection_id PK
        string requester_uid FK
        string recipient_uid FK
        array member_uids
        string status
        map labels_by_uid
        map permissions_by_uid
    }

    FAMILY_VOICE_MESSAGE {
        string message_id PK
        string connection_id FK
        string sender_uid FK
        string recipient_uid FK
        string message_type
        string gcs_object_path
        int duration_sec
        string text_body
        boolean is_listened
    }
```

---

## 3. Firestore Collections Specification

### 3.1 `users/{userId}`
Stores profile, language/dialect preference, accessibility controls, and privacy settings.

| Field | Type | Required | Description / Allowed Values |
| :--- | :--- | :--- | :--- |
| `uid` | `string` | Yes | Firebase Auth UID (matches document ID) |
| `display_name` | `string` | Yes | Preferred name (e.g., `"Karthik"`, `"Meenakshi"`, `"Anbu"`) |
| `phone_e164` | `string \| null` | No | Optional verified phone number (redacted from family responses unless consented) |
| `primary_language` | `string` | Yes | Initial default `"ta-IN"` (extensible for future Indian languages) |
| `preferred_dialect` | `string` | Yes | `"coimbatore"` \| `"tirunelveli"` \| `"chennai"` \| `"standard"` (default: `"standard"`) |
| `language_mix` | `string` | Yes | `"tamil_primary"` \| `"tanglish"` \| `"tamil_pure"` (default: `"tanglish"`) |
| `speech_speed` | `number` | Yes | `0.75` \| `0.9` \| `1.0` \| `1.15` \| `1.25` (default: `1.0`) |
| `voice_name` | `string` | Yes | Prebuilt Gemini Live voice (e.g., `"Aoede"`, `"Kore"`, `"Puck"`) |
| `accessibility` | `map` | Yes | `{ font_scale: 1.0–1.5, high_contrast: bool, show_live_captions: bool, haptic_feedback: bool }` |
| `privacy` | `map` | Yes | `{ save_transcripts: bool (default true), memory_approval_mode: "manual_review" \| "voice_confirm" }` |
| `onboarding_completed` | `boolean` | Yes | Whether initial language, dialect & privacy onboarding finished |
| `created_at` | `timestamp` | Yes | Server timestamp |
| `updated_at` | `timestamp` | Yes | Server timestamp |

---

### 3.2 `users/{userId}/memories/{memoryId}`
Stores personal memories, ongoing life threads, preferences, and their 768-dimension semantic vectors.

| Field | Type | Required | Description / Allowed Values |
| :--- | :--- | :--- | :--- |
| `memory_id` | `string` | Yes | UUID / Firestore doc ID |
| `status` | `string` | Yes | `"pending_approval"` \| `"approved"` \| `"archived"` |
| `category` | `string` | Yes | `"story"` \| `"interest"` \| `"person"` \| `"routine"` \| `"preference"` \| `"ongoing_thread"` |
| `title` | `string` | Yes | Short human-readable title (Tamil or Tanglish, ≤ 80 chars) |
| `content_ta` | `string` | Yes | Memory summary in natural Tamil/Tanglish (≤ 500 chars) |
| `content_en` | `string` | No | Optional English gloss for cross-lingual inspection/eval |
| `tags` | `array<string>` | No | Max 5 topical tags (e.g., `["gardening", "music"]`) |
| `is_pinned` | `boolean` | Yes | Always include in session prompt regardless of vector rank (default `false`) |
| `source_session_id` | `string \| null` | No | Originating `session_id` (`null` if manually added by user) |
| `source_quote` | `string \| null` | No | Verbatim user utterance snippet grounding the memory (anti-hallucination guard) |
| `extraction_confidence` | `number \| null` | No | `0.0–1.0` from structured extractor (`>= 0.70` required to persist candidate) |
| `supersedes_memory_id` | `string \| null` | No | Points to an older memory if this updates an ongoing life thread. *Implemented (local backend, 2026-12-08):* at most one memory per supersession history is `approved`; approving a replacement archives the older approved version and keeps it as history. See `backend/README.md`. |
| `embedding` | `Vector(768)` | Yes | `gemini-embedding-001` (`output_dimensionality=768`) over `title + content_ta + content_en` |
| `last_referenced_at` | `timestamp \| null` | No | Updated when retrieved into a session |
| `created_at` | `timestamp` | Yes | Server timestamp |
| `updated_at` | `timestamp` | Yes | Server timestamp |

---

### 3.3 `users/{userId}/conversations/{sessionId}`
Tracks logical voice sessions across potential WebSocket reconnections.

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `session_id` | `string` | Yes | UUID |
| `status` | `string` | Yes | `"initializing"` \| `"active"` \| `"reconnecting"` \| `"ended"` \| `"failed"` |
| `dialect_used` | `string` | Yes | Snapshot of dialect at session start |
| `model_id` | `string` | Yes | Vertex AI model ID used (`"gemini-3.8-live"`) |
| `vertex_location` | `string` | Yes | Resolved Vertex AI endpoint location (`"asia-south1"` \| `"global"`) |
| `resumption_handle` | `string \| null` | No | Latest `live_session_resumption_update.new_handle` (server-side TTL documented up to 24h) |
| `injected_memory_ids` | `array<string>` | No | Memory IDs loaded into this session's context (auditability) |
| `turn_count` | `number` | Yes | Total user+assistant turns |
| `duration_sec` | `number` | Yes | Cumulative active audio duration |
| `memory_extraction_status` | `string` | Yes | `"pending"` \| `"completed"` \| `"skipped"` \| `"failed"` |
| `extracted_candidate_count` | `number` | Yes | Count of `pending_approval` memories created |
| `safety_flag` | `boolean` | Yes | `true` only if crisis/distress guardrail activated (no clinical label) |
| `started_at` | `timestamp` | Yes | Server timestamp |
| `ended_at` | `timestamp \| null` | No | Server timestamp |

#### Subcollection: `users/{userId}/conversations/{sessionId}/turns/{turnId}`
Created only if `users/{userId}.privacy.save_transcripts == true` (otherwise held ephemerally in backend memory during active session for opt-in memory extraction and purged on session end).

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `turn_index` | `number` | Yes | Sequential integer |
| `speaker` | `string` | Yes | `"user"` \| `"assistant"` |
| `transcript` | `string` | Yes | From `input_audio_transcription` / `output_audio_transcription` |
| `was_interrupted` | `boolean` | Yes | Whether barge-in occurred |
| `timestamp` | `timestamp` | Yes | Server timestamp |

---

### 3.4 `family_invites/{inviteCode}`
Short-lived, single-use invite tokens for consent-based family pairing.

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `invite_code` | `string` | Yes | 8–10 char human-friendly uppercase code (e.g., `SAHAA-7K4M`) |
| `creator_uid` | `string` | Yes | User creating the invite |
| `creator_display_name` | `string` | Yes | Shown in invite preview before accepting |
| `proposed_relationship` | `string` | Yes | E.g., `"Mother"`, `"Father"`, `"Sister"`, `"Brother"`, `"Son"`, `"Daughter"`, `"Grandparent"`, `"Friend"` |
| `status` | `string` | Yes | `"active"` \| `"accepted"` \| `"expired"` \| `"revoked"` |
| `expires_at` | `timestamp` | Yes | Default: `created_at + 48 hours` |
| `accepted_by_uid` | `string \| null` | No | UID of acceptor once claimed |
| `created_at` | `timestamp` | Yes | Server timestamp |

---

### 3.5 `family_connections/{connectionId}`
Represents a mutually consented link between two users.

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `connection_id` | `string` | Yes | Deterministic sorted pair hash or UUID |
| `requester_uid` | `string` | Yes | Invite creator UID |
| `recipient_uid` | `string` | Yes | Invite acceptor UID |
| `member_uids` | `array<string>` | Yes | `[requester_uid, recipient_uid]` (for `array-contains` queries) |
| `status` | `string` | Yes | `"accepted"` \| `"revoked"` |
| `labels_by_uid` | `map` | Yes | `{ "<uidA>": "Sister", "<uidB>": "Brother" }` |
| `permissions_by_uid` | `map` | Yes | Per-user granular consent flags: `{ "<uid>": { can_send_voice_notes: bool, can_receive_shared_stories: bool } }` |
| `revoked_by_uid` | `string \| null` | No | Set if either party revokes consent |
| `created_at` | `timestamp` | Yes | Server timestamp |
| `updated_at` | `timestamp` | Yes | Server timestamp |

---

### 3.6 `family_voice_messages/{messageId}`
Metadata for asynchronous voice notes and explicitly shared story cards.

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `message_id` | `string` | Yes | UUID |
| `connection_id` | `string` | Yes | Must reference an `"accepted"` `family_connections` doc |
| `sender_uid` | `string` | Yes | Author UID |
| `recipient_uid` | `string` | Yes | Target connected member UID |
| `message_type` | `string` | Yes | `"voice_note"` \| `"shared_story"` |
| `gcs_object_path` | `string \| null` | No | E.g., `family-audio/{connection_id}/{message_id}.m4a` (for `voice_note`) |
| `mime_type` | `string \| null` | No | `"audio/mp4"` \| `"audio/aac"` \| `"audio/ogg"` |
| `duration_sec` | `number \| null` | No | `1–180` seconds |
| `text_body` | `string \| null` | No | Optional caption or explicitly shared story text |
| `source_memory_id` | `string \| null` | No | Set only if user explicitly shared a memory card |
| `is_listened` | `boolean` | Yes | Default `false` |
| `listened_at` | `timestamp \| null` | No | Timestamp when recipient played it |
| `created_at` | `timestamp` | Yes | Server timestamp |

---

### 3.7 `users/{userId}/family_reminders/{reminderId}`
User-configured gentle reminders to stay connected with loved ones.

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `reminder_id` | `string` | Yes | UUID |
| `connection_id` | `string` | Yes | Linked family connection |
| `target_label` | `string` | Yes | E.g., `"Call Priya"` |
| `cadence` | `string` | Yes | `"daily"` \| `"weekly"` \| `"custom_days"` |
| `days_of_week` | `array<int>` | No | `0–6` (Sun–Sat) |
| `time_local` | `string` | Yes | `"HH:MM"` in user timezone |
| `timezone` | `string` | Yes | IANA TZ (default `"Asia/Kolkata"`) |
| `is_enabled` | `boolean` | Yes | Default `true` |
| `last_sent_at` | `timestamp \| null` | No | Prevents duplicate sends |
| `created_at` | `timestamp` | Yes | Server timestamp |

---

### 3.8 `users/{userId}/push_tokens/{tokenId}`
Stores Expo Push Tokens for notifications.

| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `token` | `string` | Yes | `ExponentPushToken[...]` |
| `platform` | `string` | Yes | `"android"` \| `"ios"` |
| `is_active` | `boolean` | Yes | Invalidated automatically if Expo reports `DeviceNotRegistered` |
| `updated_at` | `timestamp` | Yes | Server timestamp |

---

## 4. Required Firestore Indexes

### 4.1 Vector Index (Required for Memory Retrieval)
Firestore `find_nearest` combined with `.where("status", "==", "approved")` requires a **composite vector index** on `memories`:
- **Collection ID:** `memories` (subcollection scope under `users/{userId}/memories`)
- **Fields:**
  1. `status` (`ASCENDING`)
  2. `embedding` (`VECTOR` — `dimension: 768`, `flat` index)

### 4.2 Composite Query Indexes
1. `memories`: `(status ASC, updated_at DESC)` — list pending/approved memories in Memories tab.
2. `memories`: `(status ASC, category ASC, updated_at DESC)` — filter memories by category.
3. `conversations`: `(status ASC, started_at DESC)` — active/recent sessions.
4. `family_connections`: `(member_uids ARRAY_CONTAINS, status ASC, updated_at DESC)` — list active connections.
5. `family_voice_messages`: `(recipient_uid ASC, created_at DESC)` and `(connection_id ASC, created_at DESC)` — inbox & thread ordering.

---

## 5. Cloud Storage (GCS) Bucket Layout & Lifecycle

- **Bucket:** `gs://{project-id}-sahaa-media` (single region `asia-south1`, uniform bucket-level access, Google-managed encryption at rest).
- **Object Path:** `family-audio/{connection_id}/{message_id}.{ext}`
- **Access Control:** Bucket is **completely private**. No public URLs. Mobile uploads via backend-issued **5-minute V4 Signed PUT URL** (with `Content-Type` and max `5 MiB` size constraint) and plays back via **15-minute V4 Signed GET URL** after backend verifies active connection ownership.
- **Deletion Cascade:** When a user revokes a `family_connection` or deletes their account (`DELETE /api/v1/users/me`), backend enqueues cleanup of associated GCS objects and Firestore documents.

---

## 6. Firestore Security Rules Strategy

Because all business logic, consent validation, and signed URL generation run on FastAPI (Cloud Run using Admin SDK), client-side Firestore Security Rules enforce **Zero Direct Write**:

```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /users/{userId}/{document=**} {
      allow read: if request.auth != null && request.auth.uid == userId;
      allow write: if false; // All mutations go through authenticated FastAPI backend
    }
    match /family_connections/{connId} {
      allow read: if request.auth != null
        && request.auth.uid in resource.data.member_uids
        && resource.data.status == 'accepted';
      allow write: if false;
    }
    match /{document=**} {
      allow read, write: if false;
    }
  }
}
```
*(Note: Until provisioned and tested via Firebase Emulator / live project, these rules remain a planned specification.)*
