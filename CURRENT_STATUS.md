# Sahaa — Current Status

**Last updated:** 2026-12-08
**Branch:** `chore/initial-app-import`. The 2026-12-08 work is committed locally in two commits (code and tests; documentation). The branch is 5 commits ahead of `origin/master` and has not been pushed.
**Status terms:** as defined in `SAHAA_MASTER_CONTEXT.md` §12.

## Latest session (2026-12-08)

- **Backend hardening.**
  - PATCH contract: an omitted field is unchanged; explicit `null`, unknown and read-only fields are rejected with `400`.
  - Status transition table.
  - `{"error": ...}` envelope for every error, including validation (`400`) and unexpected (`500`) errors.
  - Dev-header auth refuses to start outside `development`/`test`.
  - SQLite `BEGIN IMMEDIATE` transactions.
  - Lock-serialized SQLite `:memory:` connection.
- **Memory supersession.**
  - At most one approved memory per supersession history.
  - Approving a replacement archives older versions atomically and moves the pin.
  - Outdated versions cannot be restored over newer ones.
  - Competing versions are rejected.
- **In-memory storage.** Now has lock-plus-snapshot transactions, so it is atomic like SQLite.
- **Documentation.**
  - `backend/README.md` describes the implemented contract.
  - Stale status sections in `docs/` are corrected.
  - `SAHAA_MASTER_CONTEXT.md` added as the authoritative project context. It now names Claude Code as the primary engineering agent and ChatGPT as technical reviewer; Antigravity is a secondary tool.
  - `CLAUDE.md` added with the project instructions for Claude Code.

## Latest test result

```
backend\.venv\Scripts\python.exe -B -m pytest backend/tests -p no:cacheprovider
288 passed, 1 warning
```

- The warning is `StarletteDeprecationWarning` (`httpx` used with `starlette.testclient`). It existed before this work.
- The API tests run against three storage backends: SQLite file, SQLite `:memory:` and in-memory.

## State by status term

| Area | Status |
|---|---|
| User profile API | Implemented, locally tested |
| Memory lifecycle API and approved-only context | Implemented, locally tested |
| Memory supersession | Implemented, locally tested (including concurrency and rollback tests) |
| SQLite local persistence | Implemented, locally tested |
| Authentication | Development-only `X-Dev-User-Id` header; not production authentication |
| Mobile app | Implemented as a scaffold (one static Home screen); not connected to the backend |
| Gemini / Vertex AI, voice, sessions and transcripts | Planned |
| Firebase Auth, Firestore, embeddings | Planned |
| Family features, notifications | Planned |
| Tamil/Tanglish evaluation | Planned |
| Deployment | Not deployed |

Nothing is verified end to end and nothing is production-ready.

## Implemented routes

All routes are under `/api/v1` unless noted. Every route except `/` and `/health` requires the `X-Dev-User-Id` header. The full contract is in `backend/README.md`.

| Method | Path |
|---|---|
| GET | `/` (outside `/api/v1`) |
| GET | `/health` |
| POST | `/users/bootstrap` |
| GET | `/users/me` |
| PATCH | `/users/me` |
| DELETE | `/users/me` |
| POST | `/memories/candidates` |
| POST | `/memories` |
| GET | `/memories` |
| GET | `/memories/context` |
| POST | `/memories/batch-review` |
| GET | `/memories/{memory_id}` |
| POST | `/memories/{memory_id}/approve` |
| PATCH | `/memories/{memory_id}` |
| DELETE | `/memories/{memory_id}` |

## Blockers and risks

| Issue | Impact |
|---|---|
| Development-only auth: the server trusts any `X-Dev-User-Id` | Blocks any deployment |
| No AI integration | Core product not built |
| Google Cloud access not confirmed (see `SAHAA_MASTER_CONTEXT.md` §13) | Blocks Gemini/Vertex work |
| `POST /memories/candidates` is client-callable with self-reported confidence; no transcripts to ground quotes | Memory grounding is format-only |
| Synchronous SQLite calls inside `async` routes | Will block the event loop once voice/WebSocket work shares the process |
| `GET /memories/context` writes `last_referenced_at` | A read endpoint has side effects |
| SQLite is not suitable for Cloud Run | Blocks deployment until a cloud database is added |
| Mobile contrast and font sizes; accessibility settings not applied | Accessibility pillar not yet met |
| Existing local data is not rewritten: a supersession history that already had two approved versions keeps both until one is archived | Low |

## Decisions

- Supersession is enforced by transactions, not a database constraint. No schema migration was made.
- `OUTPUT_LOG.md` and the repository audit document are local-only files and are not in Git.

## Next exact action

1. User approval to push `chore/initial-app-import` (not yet requested).
2. Then: move the `last_referenced_at` update out of `GET /memories/context`, and switch the blocking routes to plain `def`. Both are small backend fixes that should come before sessions are added.
3. Then: a standalone Gemini/Vertex access check once Google Cloud access is available. This needs approval for credentials and cost.
