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
