# Sahaa Backend (Local Development)

FastAPI service for Sahaa (`backend/`), currently configured for local development with persistent SQLite storage and local dev-header authentication (`X-Dev-User-Id`).

## Storage Configuration

| Environment Variable | Default | Options / Notes |
| :--- | :--- | :--- |
| `SAHAA_STORAGE_BACKEND` | `sqlite` | `sqlite` (persistent local DB) or `in_memory` (ephemeral isolated testing) |
| `SAHAA_DATABASE_URL` | `sqlite:///backend/data/sahaa.db` | SQLite URL (`sqlite:///...`, `sqlite:///:memory:`) or file path; relative paths resolve from repository root |
| `SAHAA_AUTH_MODE` | `dev_header` | Local dev auth via `X-Dev-User-Id` header (Firebase Auth not yet integrated) |

## Database Location & Backup Considerations

- **Default Location:** `backend/data/sahaa.db` (outside OS temp/cache folders, excluded from Git via root `.gitignore`).
- **Startup Initialization:** Tables (`users`, `memories`) and indexes are created idempotently on FastAPI startup (`CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`). Existing database files are never overwritten or deleted on startup.
- **WAL Files (`-wal`, `-shm`):** SQLite runs in `WAL` (Write-Ahead Logging) journal mode with `PRAGMA foreign_keys = ON`.
- **Safe Backups:** Because WAL mode keeps recent committed pages in `sahaa.db-wal` until checkpointed, **do not** copy only `sahaa.db` while the backend is running. Either stop the server first, or create a consistent hot backup using Python/SQLite's online backup API:

```powershell
.\backend\.venv\Scripts\python.exe -c "import sqlite3; src=sqlite3.connect('backend/data/sahaa.db'); dst=sqlite3.connect('backend/data/sahaa_backup.db'); src.backup(dst); dst.close(); src.close()"
```

## Development-only authentication (not production-ready)

`X-Dev-User-Id` is **not authentication**. The server trusts whatever user ID the caller sends, so any caller can read, change or delete any user's data by sending that user's ID. It exists only so that ownership rules can be exercised locally.

- The app **refuses to start** with `SAHAA_AUTH_MODE=dev_header` unless `SAHAA_ENVIRONMENT` is `development` (the default) or `test` (`backend/app/core/auth.py`, `ensure_auth_mode_allowed`).
- No production authentication mode exists yet. Firebase ID-token verification is planned, not implemented.
- Do not expose this server beyond your own machine.

## Implemented API contract

### Error responses

Every error, including request validation failures and unexpected server errors, uses one envelope:

```json
{"error": {"code": "VALIDATION_ERROR", "message": "...", "details": {}, "request_id": "req_..."}}
```

| Status | When | Example codes |
| :--- | :--- | :--- |
| `400` | Malformed, missing, unknown or invalid fields; domain rules | `VALIDATION_ERROR`, `UNGROUNDED_MEMORY_CANDIDATE`, `LOW_CONFIDENCE_CANDIDATE`, `DUPLICATE_MEMORY_ID` |
| `401` | Missing or malformed `X-Dev-User-Id` | `AUTH_MISSING`, `AUTH_INVALID_TOKEN` |
| `403` | Memory belongs to another user | `FORBIDDEN` |
| `404` | Memory or profile does not exist | `MEMORY_NOT_FOUND`, `USER_NOT_FOUND` |
| `409` | Disallowed state change | `INVALID_STATE_TRANSITION`, `APPROVAL_REQUIRED` |
| `500` | Unexpected server error (no internal details returned) | `INTERNAL_ERROR` |

`VALIDATION_ERROR` details list each failing field's location, message and type. They never echo the submitted value, because it may be private memory text.

### PATCH semantics (`PATCH /memories/{id}`, `PATCH /users/me`)

| Request | Result |
| :--- | :--- |
| Field omitted | Unchanged |
| `null` on a nullable field (only memory `content_en`) | Field cleared; an empty or blank `content_en` also clears it |
| `null` on any other field, including nested `accessibility` / `privacy` fields | `400 VALIDATION_ERROR`, nothing written |
| Unknown or read-only field (`owner_uid`, `uid`, `source_quote`, `extraction_confidence`, ...) | `400 VALIDATION_ERROR`, nothing written |
| Invalid value (bad enum, out of range, too long, blank or whitespace-only text) | `400 VALIDATION_ERROR`, nothing written |

Text fields are trimmed. Tags are trimmed and de-duplicated case-insensitively. The merged record is validated again before it is stored, so neither storage backend can save an invalid record.

### Memory status lifecycle

| From → To | `PATCH status` | `POST /{id}/approve` and batch `approve` |
| :--- | :--- | :--- |
| `pending_approval` → `approved` | Allowed | Allowed |
| `pending_approval` → `archived` | Allowed | — |
| `approved` → `archived` | Allowed; also unpins | — |
| `archived` → `approved` (restore) | Allowed; stays unpinned | **409**: candidate review only acts on candidates |
| any → `pending_approval` | **409** | — |
| same → same | No-op | No-op (idempotent) |

- Only `approved` memories can be pinned (`409 APPROVAL_REQUIRED` otherwise).
- Rejecting a candidate means deleting it (`DELETE /{id}` or batch `delete`).
- Batch review validates every decision before writing. A duplicate ID, another user's memory or an archived memory rejects the whole batch.
- `GET /memories/context` returns approved memories only, pinned first, for the caller only. It is read-only; `last_referenced_at` changes only when a conversation uses the memory.

### Supersession (corrected or updated memories)

A candidate may set `supersedes_memory_id` to say "this replaces that memory". The links form a history tree per fact (oldest version at the root). **At most one memory in a history tree is approved**, so only the current version reaches conversation context, while every earlier version is kept.

| Situation | Result |
| :--- | :--- |
| Create a candidate superseding a memory that is not `approved` | `409 SUPERSEDE_TARGET_NOT_APPROVED` (also `404` if missing, `403` if another user's) |
| A replacement becomes approved (`/approve`, batch approve, PATCH, or restoring it) | Every approved older version is archived and unpinned, in the same transaction; the replacement takes over the pin if any of them was pinned (unless the same PATCH sets `is_pinned`) |
| A newer version is already approved | `409 MEMORY_SUPERSEDED`, nothing written (e.g. restoring A when C replaced B replaced A) |
| A competing version elsewhere in the tree is approved | `409 SUPERSESSION_CONFLICT`, nothing written (also when one batch approves two versions of the same memory) |
| The superseded memory was deleted | Link is cleared on every backend; the replacement is approved on its own |
| A replacement is archived or deleted | Nothing is restored automatically; the older version stays archived until the user restores it |
| Repeat an approval | No-op; older versions are not touched again |

History is traced by following `supersedes_memory_id` from the newest version back. Older versions keep their content, `source_quote`, `extraction_confidence` and `created_at`.

**Concurrency and atomicity.** The checks and all writes for one approval (or one batch) run in a single transaction, and every backend's transaction excludes other writers for its whole duration: SQLite `BEGIN IMMEDIATE` (also across processes sharing the file), the `:memory:` connection lock, and the in-memory store lock. Two simultaneous approvals of competing versions therefore produce exactly one approved version; a failure part-way leaves nothing changed.

**No schema change.** No database constraint enforces the one-approved-per-tree rule. A partial unique index on `supersedes_memory_id` could only cover direct siblings, not whole trees, and creating it on an existing database that already contains two approved replacements of one memory (possible before this rule existed) would fail at startup. Existing data is not rewritten: a tree that already has two approved versions keeps them until the user archives one, and further approvals in that tree return `409`.

### Text conversations (`/conversations`)

A text-based development milestone; real-time voice is a separate milestone.
Off by default: set `SAHAA_CONVERSATION_STORAGE_ENABLED=true` (this adds the
`conversations` and `turns` tables on startup; existing data is untouched).
While it is off, every `/conversations` route returns `503 CONVERSATIONS_DISABLED`.

| Method | Path | Notes |
| :--- | :--- | :--- |
| POST | `/conversations` | Start a session (requires a profile). The user's approved memories are attached; their IDs are recorded in `injected_memory_ids` and their `last_referenced_at` is updated |
| GET | `/conversations` | The caller's sessions, most recently updated first (`limit`, `offset`) |
| GET | `/conversations/{id}` | Session and turns |
| POST | `/conversations/{id}/messages` | `{"text": "...", "input_mode": "text"\|"voice"}` (max 2000 chars; `input_mode` defaults to `text`) → stored user turn, assistant turn, `safety_resources`, `is_stub_reply` |
| POST | `/conversations/{id}/transcriptions` | Raw audio body (see *Voice input* below) → `{text, provider, model, language_hint, stored: false}`. Stores nothing |
| POST | `/conversations/{id}/end` | Ends the session (idempotent) and proposes grounded memory candidates. `extraction_status`: `completed`, `skipped` (stub, disabled or no turns), `failed`, or `simulated` (development test suggestions) |
| DELETE | `/conversations/{id}` | Deletes the session and its turns; memories are kept |

- **Atomic turns.** Nothing is stored until the AI replies; the user turn and the reply are stored together. On an AI failure (`502 AI_TIMEOUT`, `AI_RATE_LIMITED`, `AI_UPSTREAM_ERROR`, `AI_RESPONSE_BLOCKED`, ...; `503 AI_NOT_CONFIGURED`) no turn is stored and `details.retryable` says whether to retry.
- **Context.** Only approved memories are sent to the model, as JSON data inside the system instruction, with rules: Sahaa is an AI, does not replace people or professional help, never invents facts about the user. A memory archived, edited or deleted mid-session takes effect on the next message.
- **Safety net.** A simple keyword check (English, Tanglish, Tamil) on every user message adds helpline details (Tele-MANAS 14416, 112) to the response and flags the turn. It is not a clinical assessment.
- **Grounded extraction.** On `end`, the model proposes candidates from the user's own messages only. A candidate is kept only if its `source_quote` appears verbatim in a user message, it passes validation and the confidence threshold, and it does not duplicate an existing pending or approved memory. Kept candidates are `pending_approval`. Extraction failure never blocks ending (`extraction_status: "failed"`).
- **Privacy.** With `privacy.save_transcripts: false`, turns are deleted when the session ends (`transcript_saved: false`); pending candidates keep only their short source quote. `DELETE /users/me` deletes all sessions and turns.

**AI provider.** `SAHAA_AI_PROVIDER=stub` (default) returns replies prefixed
`[சோதனை பதில் — AI அல்ல / Development stub — not AI]` and never creates
memories. `SAHAA_AI_PROVIDER=gemini` calls the Gemini Developer API
`generateContent` endpoint from the server; set `SAHAA_GEMINI_API_KEY` and
`SAHAA_GEMINI_MODEL` in `backend/.env` (git-ignored; see `backend/.env.example`).
`backend/scripts/check_gemini.py` lists the models the key can use without
printing the key.

**Development-only test suggestions.** `SAHAA_DEV_SIMULATED_MEMORIES=true` lets
the review flow be tried without a key. It is allowed only with
`SAHAA_AI_PROVIDER=stub` and `SAHAA_ENVIRONMENT=development`; settings fail to
load otherwise. On `end`, it creates at most one `pending_approval` suggestion
that copies the start of the user's longest message verbatim. It is marked
three ways: tag `dev_simulated`, a title starting `சோதனை · TEST:`, and content
starting `... TEST DATA, not AI-generated:`. The session's `extraction_status`
is `"simulated"`. With a real provider, memories tagged `dev_simulated` are
never sent to the model.

### Voice input (push-to-talk, Phase 1)

Voice input is two explicit steps, so nothing the user did not see is ever sent
to Sahaa:

1. `POST /conversations/{id}/transcriptions` with the recording as the raw
   request body and its type in `Content-Type` (`audio/aac`, `audio/wav`,
   `audio/webm`, `audio/mp4`, `audio/ogg`, `audio/mpeg`, `audio/flac`; codec
   parameters such as `;codecs=opus` are accepted). The server returns the text
   and stores **nothing**: no turn, no audio, no transcript, no log of either.
2. The app puts the text in the message box. The user checks or corrects it and
   sends it with `POST /messages` and `"input_mode": "voice"`. The stored user
   turn records `input_mode`, and voice turns ground memory suggestions exactly
   like typed ones (approval is still required).

Validation, in order: type (`415 UNSUPPORTED_AUDIO_TYPE`), size from
`Content-Length` and while reading (`413 AUDIO_TOO_LARGE`, limit
`SAHAA_STT_MAX_AUDIO_BYTES`, default 5 MB), ownership (`404`/`403`), active
session (`409 CONVERSATION_ENDED`), then content: under 64 bytes is
`400 AUDIO_EMPTY`; bytes that do not match the declared format's file signature
are `400 AUDIO_INVALID`.

**Speech-to-text provider.** `SAHAA_STT_PROVIDER=none` (default): every
transcription returns `503 STT_NOT_CONFIGURED`; no transcript is ever invented.
`SAHAA_STT_PROVIDER=gemini` sends the audio inline to the Gemini Developer API
(`SAHAA_GEMINI_API_KEY`; model `SAHAA_STT_MODEL`, or `SAHAA_GEMINI_MODEL`) with
an instruction to transcribe verbatim in the speaker's script without
translating. Errors map to `STT_TIMEOUT`, `STT_RATE_LIMITED`,
`STT_UPSTREAM_ERROR` (`502`, `details.retryable`) and `STT_NO_SPEECH` (`400`).
The Gemini adapter is tested offline only; it has not made a live call.

`GET /speech/capabilities` (auth required) reports
`speech_to_text {available, provider, model, accepted_types, max_audio_bytes,
max_recording_seconds}` and `text_to_speech {server_available: false}`: replies
are read aloud by the device's own text-to-speech engine, not the server.
`SAHAA_VOICE_MAX_RECORDING_SECONDS` (default 60) is the limit the app enforces
while recording.

**Schema.** `turns.input_mode TEXT NOT NULL DEFAULT 'text'` with a CHECK. An
existing `turns` table gains the column on startup with an additive
`ALTER TABLE ... ADD COLUMN`; existing turns read as `text`. Nothing is added
while conversation storage is disabled.

### Running the development server

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\run_dev.ps1 [-SimulatedMemories] [-Lan] [-Port 8001]
```

- Uses SQLite at `backend/data/sahaa_dev.db` (git-ignored) with conversations
  enabled. `backend/data/sahaa.db` is never opened.
- CORS allows the Expo web server on port 8090.
- The AI provider comes from `backend/.env`. `-SimulatedMemories` forces the
  stub with test suggestions.
- `-Lan` listens on all interfaces for a phone on the same Wi-Fi. Development
  sign-in is not secure, so use it only on a trusted network.

### Storage backends

The same contract holds for all three. The API tests (`test_memories.py`, `test_users.py`, `test_memory_contract.py`, `test_supersession.py`, `test_conversations.py`) run against each, and the supersession concurrency and rollback tests drive each backend's real transactions from multiple threads.

| Backend | Setting | Notes |
| :--- | :--- | :--- |
| SQLite file | `SAHAA_STORAGE_BACKEND=sqlite` (default) | One short-lived connection per operation; transactions use `BEGIN IMMEDIATE` so concurrent writers wait instead of failing |
| SQLite `:memory:` | `SAHAA_DATABASE_URL=:memory:` | One shared connection, serialized with a lock; data is lost on shutdown |
| In-memory dicts | `SAHAA_STORAGE_BACKEND=in_memory` | Records validated on write; one shared lock plus snapshot rollback gives exclusive, all-or-nothing transactions; data is lost on shutdown |

## Running the tests

From the repository root:

```powershell
backend\.venv\Scripts\python.exe -B -m pytest backend/tests -p no:cacheprovider
```

The tests use temporary databases under the system temp directory and never open `backend/data/sahaa.db`. The `-B` and `-p no:cacheprovider` flags stop Python and pytest from writing cache folders into the repository.
