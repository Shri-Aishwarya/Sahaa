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
- `GET /memories/context` returns approved memories only, pinned first, for the caller only.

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

### Storage backends

The same contract holds for all three. The API tests (`test_memories.py`, `test_users.py`, `test_memory_contract.py`, `test_supersession.py`) run against each, and the supersession concurrency and rollback tests drive each backend's real transactions from multiple threads.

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
