# HishabAI developer guide

The backend environment and public health module are runnable. **Password/session security is implemented; public signup/login and business features remain pending.** Use the [Universal Backend Architecture Guide](Universal_Backend_Architecture_Guide_for_Codex.md) for structure, [Build Spec](HishabAI_Build_Spec.md) for product requirements, [AGENTS.md](AGENTS.md) for working rules and [progress tracker](IMPLEMENTATION_PROGRESS.md) for actual results.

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
    identity.py
  auth/
    __init__.py
    auth.py
  alembic.ini
  alembic/
    env.py
    script.py.mako
    versions/0001_identity_add_identity_and_revocable_sessions.py
  tests/
    __init__.py
    conftest.py
    test_setup.py
    test_health.py
    test_auth.py
  .env.example
  .gitignore
  .env                 local, ignored
  .local/              local databases, ignored
  .venv/               active Python environment, ignored
```

`app.py` exposes `app` and a small application factory. `config.py` validates two database settings and APP_ENVIRONMENT. `database.py` owns the shared SQLAlchemy Base, lazy engine, SessionLocal and get_db dependency; sessions close and uncommitted work rolls back. SQLite foreign keys are enabled on every connection. `table.py` defines User and AuthSession; no shop/accounting entities exist. `schemas.py` defines health, identity and safe error responses. `auth/auth.py` centralizes password/session security; routers expose health, identity inspection and logout.

There is no automatic table creation, public account provisioning, admin area, worker or external integration. OpenAPI includes two health routes, protected `/api/v1/me`, `/api/v1/auth/logout` and `/api/v1/auth/logout-all`. The other 59 original business routes and public signup/login/recovery/refresh remain pending. Settings currently allow only local file-backed sqlite+pysqlite URLs; production support is a later approved phase.

## Dependency management

Use **uv only** to manage dependencies. Root `pyproject.toml` and `uv.lock` remain authoritative. Root `requirements.txt` is an existing generated runtime compatibility export, not a second manually maintained manifest. There is no backend-specific competing manifest.

The active environment is `backend/.venv`, running Python 3.11.15. Setup installed the existing lock: FastAPI 0.165.0, Uvicorn 0.54.0, Pydantic 2.14.4, pydantic-settings 2.16.3, SQLAlchemy 2.1.9 and Alembic 1.20.1; verification uses pytest 9.2.0, HTTPX 0.28.1 and Ruff 0.17.6. Existing tzdata 2026.6 and pytest-cov 7.1.0 were retained. python-dotenv 1.2.4 is installed transitively through pydantic-settings. All 33 installed distributions are listed in the progress tracker. The historical setup changed no dependency versions. The authentication phase adds pwdlib 0.4.2 with argon2-cffi 25.1.0, argon2-cffi-bindings 26.2.0, cffi 2.1.1 and pycparser 3.12; existing locked versions are preserved. requirements.txt is regenerated from uv.lock with hashes.

SQLite is included with Python. No production credentials, Supabase access, Node/frontend packages, OCR/LLM keys are needed for the current local work. Password hashing uses pwdlib/Argon2; opaque sessions need no JWT secret.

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
APP_ENVIRONMENT=development
```

The settings loader reads `backend/.env`; process environment variables override it. Both relative paths resolve against the backend directory even if imported from another working directory. Memory databases, nonlocal database drivers, malformed URLs and identical resolved development/test paths are rejected. APP_ENVIRONMENT defaults to development; test and production are also valid. Synthetic identity injection is restricted to explicit test mode. Existing .env files need no edit for this phase; no real .env was modified.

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

Open http://127.0.0.1:8000/openapi.json or http://127.0.0.1:8000/docs. OpenAPI lists the two health routes and the three protected identity routes described below. Stop the server with Ctrl+C. The `--reload` server is for local development.

## Public health endpoints

- `GET /health/live`: HTTP 200 with `{"status":"ok"}`. Does not connect to the database or require credentials.
- `GET /health/ready`: HTTP 200 with `{"status":"ready"}` when SQLite responds, foreign keys are enabled and applied Alembic heads exactly match the installed revision files. Otherwise expected database/configuration failures return HTTP 503 with `{"status":"not_ready"}`.
- Both return `Cache-Control: no-store`; responses do not expose paths, SQL or revision details. These routes retain the spec's health-specific `{status}` response.
- Revision `0001_identity` now exists. An unmigrated database returns 503 until an explicit `alembic upgrade head`; migrated synthetic databases return 200 in tests. The developer database was not migrated by this task.
- Probes do not apply migrations, create tables or repair schema. Version matching is not an exhaustive table/column audit.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/live
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

## Authentication foundation (phase 2)

The owner approved password/session security only. Public signup, login, email verification, recovery and refresh are not implemented. No real accounts are created; tests alone insert synthetic verified accounts. Do not manually mark an account verified to bypass onboarding. `/api/v1/shops` and shop capabilities are not available.

- `GET /api/v1/me`: active verified Bearer session required; returns `user_id`, `shop: null`, and `capabilities: []`.
- `POST /api/v1/auth/logout`: revokes the caller's current device session; 204.
- `POST /api/v1/auth/logout-all`: revokes that user's existing sessions, including concurrent issuance already in progress; 204. Other users are unaffected.
- Logout accepts no body, null or `{}`; extra fields are rejected. A revoked token returns 401 on subsequent use.
- Passwords use Argon2id; opaque tokens have 256 bits of randomness and only SHA-256 digests are stored. Sessions expire after 30 minutes and are rechecked against database state on each request. No signing secret or refresh token is configured.
- Errors include a stable code, Bengali message and request ID. Authentication responses are non-cacheable. Database failure returns 503 without SQL or credentials.
- Test fixtures select `APP_ENVIRONMENT=test` explicitly. Never deploy in test mode. Development/production startup rejects synthetic identity injection and dependency overrides.

See the [authentication contract](HishabAI_Build_Spec.md#authentication-foundation--implemented-2-december-2026) and the progress tracker for verification and remaining gates. Password hashing follows the [pwdlib documentation](https://frankie567.github.io/pwdlib/reference/pwdlib/); session design follows [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

## Run checks

```powershell
Set-Location 'D:\phitron\Hisab_AI\backend'
.\.venv\Scripts\python.exe -m pytest -q --basetemp .local/pytest-check
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic check
```

The tests cover settings, dotenv precedence, OpenAPI startup, separate file-backed storage, foreign keys, session cleanup/rollback, Alembic metadata and health success/failure contracts. Health tests use isolated revision histories and test databases; they verify missing/stale/unknown revisions, connection failure, disabled foreign keys, non-disclosure and liveness independence. HTTP tests use HTTPX ASGITransport with an explicit lifespan context. Authentication tests additionally cover password hashes, migration constraints, session expiry/revocation, owner isolation, concurrent logout, rollback and synthetic-verifier startup protection. Financial, shop, worker and PostgreSQL behavior remains unimplemented. The --basetemp path is disposable test-only storage; do not point it at a data directory.

## Migrations

Alembic imports `table.py`, uses `database.Base.metadata` and connects using the same settings/engine as the application. Revision `0001_identity` creates users and auth_sessions with constraints. Migration tests use isolated files; no developer database was migrated or reset. Before deployment of a schema change, review the migration and back up existing data. Downgrade removes identity/session tables and requires explicit approval on a real installation.

To apply the reviewed authentication schema to your local development database:

```powershell
Set-Location 'D:\phitron\Hisab_AI\backend'
.\.venv\Scripts\python.exe -m alembic upgrade head
```

After migration, `alembic current` and `alembic heads` should both report `0001_identity`; `alembic check` should report no new operations. An unmigrated database will fail that check until upgraded. Do not create placeholder revisions. Test future migrations against a fresh file and applicable prior schema/data. The current session helper is not yet the financial BEGIN IMMEDIATE transaction adapter; that requires its own implementation and concurrency tests before posting.

## Future work and approval gates

After each completed part, report tests and stop for explicit owner permission before starting another part. The owner selected app-managed authentication and approved only the password/session foundation. Email-verified signup and the public login/recovery lifecycle are the next dependency and need new phase approval. Add modules incrementally: implement, test, verify, update progress, then request permission to proceed only when dependent checks pass. Keep business rules in one place, scope every query by verified ownership and add layers only when a real requirement justifies them under the Universal Guide.

After complete backend implementation, run the full backend suite, verify API/security/database behavior and deliver a completion report. Obtain explicit owner permission before frontend work. Hosted PostgreSQL parity and production migration require a separate later approval and recovery plan.

## Troubleshooting

| Symptom | Meaning/action |
|---|---|
| Git HEAD does not exist | New repository with no commits; setup does not require a commit. |
| No public login/signup route | Expected: only the password/session foundation is implemented; no manual verification bypass is provided. |
| SQLite cannot open its file | Ensure backend/.local exists and configured parent paths are writable. Do not reset existing databases. |
| Settings reject unexpected .env fields | Supported names are DATABASE_URL, TEST_DATABASE_URL and APP_ENVIRONMENT; review names without printing secrets. |
| Readiness returns 503 on the old database | Apply the reviewed `0001_identity` migration explicitly; do not reset the database. |
| uv selects the wrong environment | Set UV_PROJECT_ENVIRONMENT to the absolute backend/.venv path from the install commands. |
