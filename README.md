# HishabAI developer guide

The backend environment and public health module are runnable. **Business features and authentication remain pending.** Use the [Universal Backend Architecture Guide](Universal_Backend_Architecture_Guide_for_Codex.md) for structure, [Build Spec](HishabAI_Build_Spec.md) for product requirements, [AGENTS.md](AGENTS.md) for working rules and [progress tracker](IMPLEMENTATION_PROGRESS.md) for actual results.

## Current scope and structure

The owner authorized one backend part at a time, with testing and explicit permission before the next part. The first part implements the two specified public health endpoints. The owner authorized publishing this verified environment/health checkpoint to origin/main, preserving the existing repository history. The previous `HishabAI_Build_Spec (2).md` is retained as a historical copy; `HishabAI_Build_Spec.md` is now canonical. The original root `main.py` and `init/` environment are preserved but are not the backend startup target or active environment.

```text
backend/
  app.py
  config.py
  database.py
  table.py
  schemas.py
  routers/
    __init__.py
    health.py
  alembic.ini
  alembic/
    env.py
    script.py.mako
    versions/.gitkeep
  tests/
    __init__.py
    conftest.py
    test_setup.py
    test_health.py
  .env.example
  .gitignore
  .env                 local, ignored
  .local/              local databases, ignored
  .venv/               active Python environment, ignored
```

`app.py` exposes `app` and a small application factory. `config.py` validates two database settings. `database.py` owns the shared SQLAlchemy Base, lazy engine, SessionLocal and get_db dependency; sessions close and uncommitted work rolls back. SQLite foreign keys are enabled on every connection. `table.py` contains no business entities. `schemas.py` defines HealthStatus; `routers/health.py` implements the two health probes.

There is no automatic table creation, authentication, admin area, worker or external integration. FastAPI's built-in documentation/OpenAPI and the two public health routes exist. All 60 other listed routes and the authentication lifecycle remain pending. Settings currently allow only local file-backed sqlite+pysqlite URLs; production support is a later approved phase.

## Dependency management

Use **uv only** to manage dependencies. Root `pyproject.toml` and `uv.lock` remain authoritative. Root `requirements.txt` is an existing generated runtime compatibility export, not a second manually maintained manifest. There is no backend-specific competing manifest.

The active environment is `backend/.venv`, running Python 3.11.15. Setup installed the existing lock: FastAPI 0.165.0, Uvicorn 0.54.0, Pydantic 2.14.4, pydantic-settings 2.16.3, SQLAlchemy 2.1.9 and Alembic 1.20.1; verification uses pytest 9.2.0, HTTPX 0.28.1 and Ruff 0.17.6. Existing tzdata 2026.6 and pytest-cov 7.1.0 were retained. python-dotenv 1.2.4 is installed transitively through pydantic-settings. All 33 installed distributions are listed in the progress tracker. No dependency versions were changed for this setup.

SQLite is included with Python. No production credentials, Supabase access, Node/frontend packages, OCR/LLM keys or authentication libraries are needed for this task.

## Install or restore the environment — Windows PowerShell

From the repository root, point uv at the backend environment explicitly:

```powershell
Set-Location 'D:\phitron\Hisab_AI'
$env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) 'backend\.venv'
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
if (-not (Test-Path -LiteralPath 'backend\.venv\Scripts\python.exe')) {
    uv venv backend/.venv --python 3.11
}
uv sync --locked
Set-Location backend
New-Item -ItemType Directory -Force -Path '.local' | Out-Null
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

Never overwrite an existing `.env`. The setup created `backend/.env` only because it was absent. The retained root `.env.example` is historical and is not loaded.

## Local configuration

The active `backend/.env.example` contains:

```dotenv
DATABASE_URL=sqlite+pysqlite:///./.local/hishabai.sqlite3
TEST_DATABASE_URL=sqlite+pysqlite:///./.local/hishabai-test.sqlite3
```

The settings loader reads `backend/.env`; process environment variables override it. Both relative paths resolve against the backend directory even if imported from another working directory. Memory databases, nonlocal database drivers, malformed URLs and identical resolved development/test paths are rejected. Only these two settings are used; provider configuration will be added with its feature.

Tests explicitly select `test_database_url` from synthetic Settings with `_env_file=None`, overriding it with a fresh file per test. They never use the developer's database as test storage. The default test file remains available for deliberate local test connections; automated tests do not reset it. Do not add merchant data during setup.

## Start the backend

From `backend/`, activation permits the exact startup target requested:

```powershell
Set-Location 'D:\phitron\Hisab_AI\backend'
. .\.venv\Scripts\Activate.ps1
python -m uvicorn app:app --reload
```

If PowerShell blocks activation, use the interpreter directly without changing machine policy:

```powershell
Set-Location 'D:\phitron\Hisab_AI\backend'
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000/openapi.json or http://127.0.0.1:8000/docs. OpenAPI currently lists `/health/live` and `/health/ready`. Stop the server with Ctrl+C. The `--reload` server is for local development.

## Public health endpoints

- `GET /health/live`: HTTP 200 with `{"status":"ok"}`. Does not connect to the database or require credentials.
- `GET /health/ready`: HTTP 200 with `{"status":"ready"}` when SQLite responds, foreign keys are enabled and applied Alembic heads exactly match the installed revision files. Otherwise expected database/configuration failures return HTTP 503 with `{"status":"not_ready"}`.
- Both return `Cache-Control: no-store`; responses do not expose paths, SQL or revision details. These routes retain the spec's health-specific `{status}` response.
- Before the first real migration, empty installed/applied revision sets match. This means the current baseline is ready, not that business features exist. Once a revision is introduced, an unmigrated database returns 503.
- Probes do not apply migrations, create tables or repair schema. Version matching is not an exhaustive table/column audit.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/live
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

## Run checks

```powershell
Set-Location 'D:\phitron\Hisab_AI\backend'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic check
```

The tests cover settings, dotenv precedence, OpenAPI startup, separate file-backed storage, foreign keys, session cleanup/rollback, Alembic metadata and health success/failure contracts. Health tests use isolated revision histories and test databases; they verify missing/stale/unknown revisions, connection failure, disabled foreign keys, non-disclosure and liveness independence. HTTP tests use HTTPX ASGITransport with an explicit lifespan context. Setup tests do not establish financial, authentication or worker correctness.

## Migrations

Alembic imports `table.py`, uses `database.Base.metadata` and connects using the same settings/engine as the application. No revision exists because no business schema exists. Empty output from `alembic current` and `alembic heads` is expected; `alembic check` must report no new upgrade operations.

Only after the first real models are approved and implemented:

```powershell
Set-Location 'D:\phitron\Hisab_AI\backend'
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe the actual schema change"
# Review the generated migration before applying it.
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Do not create a placeholder initial revision. Test future migrations against a fresh file and applicable prior schema/data. The current session helper is not yet the financial BEGIN IMMEDIATE transaction adapter; that requires its own implementation and concurrency tests before posting.

## Future work and approval gates

After each completed part, report tests and stop for explicit owner permission before starting another part. Resolve identity ownership before implementing authentication. Add modules incrementally: implement, test, verify, update progress, then request permission to proceed only when dependent checks pass. Keep business rules in one place, scope every query by verified ownership and add layers only when a real requirement justifies them under the Universal Guide.

After complete backend implementation, run the full backend suite, verify API/security/database behavior and deliver a completion report. Obtain explicit owner permission before frontend work. Hosted PostgreSQL parity and production migration require a separate later approval and recovery plan.

## Troubleshooting

| Symptom | Meaning/action |
|---|---|
| Git HEAD does not exist | New repository with no commits; setup does not require a commit. |
| Only health paths in OpenAPI | Expected at this stage; business endpoints are not implemented. |
| SQLite cannot open its file | Ensure backend/.local exists and configured parent paths are writable. Do not reset existing databases. |
| Settings reject unexpected .env fields | This setup supports only DATABASE_URL and TEST_DATABASE_URL; review configuration names without printing secrets. |
| Alembic has no head | Expected before the first real schema migration. |
| uv selects the wrong environment | Set UV_PROJECT_ENVIRONMENT to the absolute backend/.venv path from the install commands. |
