# HishabAI implementation progress

**Current snapshot: 18 December 2026.** Historical task logs below retain their original dates. Use [the build spec](HishabAI_Build_Spec.md) for requirements, [README](README.md) for setup and [AGENTS.md](AGENTS.md) for work rules.

## Evidence and current state

The owner authorized incremental backend development with a mandatory permission gate after each part. Environment/health, password/session security, and the complete local signup -> Mailpit verification/resend -> login -> identity/logout flow are implemented. The current phase is based on published commit `b13dc13ef9e3048389c57991f4bb953c86c3943b` and remains uncommitted on `feat/verified-signup-login`. The previously uncommitted runtime note was preserved. Local SQLite is now explicitly migrated to `0002_signup` after backup; there are no users in the developer database. Password recovery and session refresh are now implemented on the same branch. Migration `0003_recovery_refresh` was verified on disposable SQLite databases. Shop bootstrap and owner-scoped lookup through /me are implemented. Customer ledger and manual posting are now implemented. Entry revisions and dependent corrections are implemented. Daily and outstanding reports, entry CSV export, product catalog, supplier masters, purchasing, receiving and supplier settlement are implemented.

- [x] Owner explicitly confirmed this is a new project with only a uv environment prepared.
- [x] Read all four supplied documents, the manifest and greeting script; inspected repository files and Git status before edits.
- [x] Git baseline f691a99ec2f4ccb214c6934a468c3ef6a81cd321 preserves initial remote commit 31a2a124d08cd16a84fa62bfd68c3e85a24d4b92. The working tree was clean before this authentication phase. Historical no-commit statements below describe earlier tasks.
- [x] Verified existing init/ environment: Python 3.11.15, SQLite 3.50.4; uv 0.11.8.
- [x] Phase 0 repository inspection. Initially no backend application existed. The environment setup below now supplies app/config/database files, Alembic infrastructure and setup tests; the first subsequent part adds only public health endpoints.
- [~] Phase 1 contract reconciliation. Product invariants are substantial; identity and module-specific contracts remain open below.
- [x] Phase 2 environment setup. Created and verified the flat backend environment, local .venv/.env/.local, shared ORM metadata, Alembic environment and 13 setup tests. This is not feature or full-backend completion.
- [~] Phase 3 backend modules: health, password/session foundation and verified signup/public login, password recovery and refresh, and shop bootstrap, customer ledger and manual posting, revisions and dependent corrections, daily/outstanding reports, entry CSV export, product catalog, suppliers, purchasing, receiving, supplier settlement, itemized sales, returns, invoice corrections and inventory adjustments complete; stock planning, imports, assistant and remaining operations pending. Stop for owner permission before the next part.
- [ ] Phase 4 full SQLite verification; PostgreSQL parity requires its own later isolated environment.
- [ ] Phase 5 backend completion report with actual results.
- [ ] Phase 6 stop and record explicit frontend approval.
- [ ] Phase 7 frontend development after approval.
- [ ] Phase 8 integrated application verification.
- [ ] Phase 9 isolated PostgreSQL rehearsal and approved Supabase cutover.

Status: [x] completed for this setup task, [~] unresolved work, [ ] not started. Earlier documents reported a different review workspace and isolated SQLite probes. Those probes were not rerun here and do not verify this application's behavior. Only the explicitly recorded parts are implemented; no full-backend completion or frontend approval is implied.

## Readiness review — 26 November 2026

The business-contract findings below remain pending except the environment portion of R02, completed by this task. This review predates the Universal Guide setup; the current structure and verification are recorded below.

**Verdict: sufficient to begin a carefully scoped backend foundation; not yet a complete, frozen specification for the whole application.** The four documents serve different purposes: the build spec defines behavior, AGENTS.md defines agent constraints, README defines setup, and this tracker records evidence. None replaces source code, migrations or executable acceptance tests. The older v2.3 plan/engineering brief are absent, so this review cannot certify that their entire original product scope survived into these four files.

### Strong coverage already present

- Product boundaries: Bengali shop workflow, one owner/shop/location, BDT, Asia/Dhaka, multiple devices, text assistance and explicit exclusion of voice.
- Financial authority: integer paisa, exact quantities, immutable original entries, revisions, historical balance validation, idempotent receipts and atomic posting groups.
- Inventory: unit conversion versions, weighted-average valuation, deterministic rounding, original-cost returns, unknown-cost coverage and prohibition of negative sellable stock.
- Security: verified identity, tenant-scoped composite relationships, session revocation, private evidence, safe errors, owner approvals and no AI-authorized posting.
- Import: provenance, duplicate-event resolution, frozen plans, cutover versus replay, resumable dependency batches and audited cancellation.
- Reporting: authoritative services, completeness versus zero, demand eligibility, reorder horizons, alert episodes and report-backed assistant answers.
- Delivery: SQLite first, dialect-specific migration/locking design, security/concurrency/restore tests, explicit frontend gate and a separate production migration gate.

### Gaps and decisions, ordered by dependency

This is a historical readiness review; R01/R02 and the current ledgers below have been updated for the approved authentication foundation. Other items remain open questions or engineering tasks, not newly approved rules. Resolve each before its dependent module; later-provider decisions need not block settings and database foundation work.

| ID / gate | Finding grounded in the supplied spec | Required resolution or evidence |
|---|---|---|
| R01 - identity/shop | App-managed signup, Mailpit verification/resend, public login, identity and device/global logout implemented. | Recovery and refresh are implemented. Shop bootstrap is implemented. Customer ledger and posting are implemented. Revisions and dependent corrections are implemented. Next approval: extracted record review and reconciliation. Real SMTP configuration exists but no production provider was contacted. |
| R02 - foundation | Environment and identity foundation complete, with 0001_identity migration and synthetic-verifier startup protection. | Financial writer/retry adapter and domain constraints remain future work. Auth transaction tests do not establish financial correctness. |
| R03 — ledger | Entry kinds are described in prose; the API exposes a generic kind. Unique active cash/day and explicit zero exist in prose but the daily cash create/revise operation is not precisely defined. | Freeze discriminated entry schemas, customer/category requirements, cash-total replacement/revision semantics and zero exceptions. Verify opening is first/once, including onboarding with zero and a later attempted opening. Obtain approval for financial choices. |
| R04 — ledger/sales | Money bounds exist for normal entries, but invoice totals, aggregate balance bounds, quantity maximums, conversion representability and precision limits are unspecified. SQLite storage is limited to thousandths. | Specify field and aggregate bounds, supported product precision, conversion rounding/rejection rules and overflow checks. Provide integer/decimal boundary fixtures; do not round incompatible quantities silently. |
| R05 — shared mutations | Idempotency applies to an “agreed mutation set,” without enumerating that set. Shop bootstrap happens before a shop-scoped key exists. | Enumerate protected operations, owner-scoped bootstrap keys, concurrent in-flight response, canonical payload rules, failed-operation handling and receipt retention. Keep accepted source-effect uniqueness permanent as specified. |
| R06 — collection/settlement | Supplier payments carry allocations; generic customer collections do not. Later returns depend on invoice-specific unpaid balances. | Define customer allocation policy or explicit allocation schema, including opening/legacy dues, partial settlement and correction reallocation. Owner approval is needed where the choice changes financial outcomes. |
| R07 — purchases/sales | items, payment_split, changes, actions and expected_versions are placeholders, not full schemas. No explicit policy is given for tax, freight, sale price override, excess tender/change or mixed payment methods. | Freeze typed nested fields, limits and enums. Explicitly decide whether these commercial cases are supported or excluded. Define receiving/payment atomicity and allocation of invoice-level charges before posting. |
| R08 — returns | Sale return has condition at both body and line level; prose requires actual refund confirmation but the route lists only refund_method. Supplier credit_or_refund is also underspecified. | Define per-line condition, actual refund amount/confirmation, paid versus unpaid allocation, partial-return discount residuals and original-cost allocation fixtures. Resolve the overlapping condition fields. |
| R09 — receiving/stock | Missing invoice/cost stays under review, while receive can post verified lines with unmatched lines pending. Availability and later resolution of unmatched quantities are not explicit. | Define states and the transition that authorizes stock/payable posting, quarantine versus sellable quantity and approval/retry behavior. Keep rejected/pending lines traceable. |
| R10 — stock/corrections | Inventory adjustments and purchase returns omit expected_business_date although live financial writes require it. Quantity sign and the object protected by expected_version are not explicit. | Reconcile these routes with the common time/version rules; define count, opening, damage and valuation effects. Do not silently change API contracts. |
| R11 — API contracts | Responses such as GroupReceipt, Answer, Coverage and plan structures remain conceptual. Error-code catalogue, state enums and several query filters are absent. MOQ is uppercase despite the snake_case convention; lead_time and lead_time_days are inconsistent. | Define exact request/response schemas, nullability, enums, stable error codes and Bengali messages per module, then generate OpenAPI and compare route-to-test coverage. Resolve naming before freezing the contract. |
| R12 — master-data workflows | Suppliers have create/list/ledger only; purchase orders have create/receive only. Inventory mentions reservations “if enabled” but defines no lifecycle. | Decide whether supplier correction/archive, order inspection/cancel/short-close and stock reservations are needed or explicitly deferred. Do not invent routes or enable stock deductions without a decision. |
| R13 — ingestion/files | Private storage and size limits are required, but accepted formats, byte/page/pixel/row limits, parser resource limits and OCR provider are not selected. | Define format allowlist, safe parsing limits, storage lifecycle, OCR adapter and representative synthetic Bengali fixtures. Decide consent/data sharing before any external document upload. |
| R14 — durable jobs/import | Outbox, leases and resumable batches are specified but exact states, lease durations, retry ceilings, approval invalidation and cancellation races are not modeled yet. | Define state machines and crash/lease/retry tests, plan canonicalization, group boundaries and reconciliation after partial success. Expose truthful accepted/running/partial/failed results. |
| R15 — insights/assistant | Eligibility of 14 complete days in 28 is stated; rolling window details, coverage thresholds, stockout treatment and forecast acceptance thresholds remain incomplete. Assistant quota numbers and timeouts are absent. | Freeze deterministic formulas, units, coverage gates, time-phased inbound examples and quota/fallback policy; validate against held-out fixtures. AI must remain a report selector. |
| R16 — privacy/production | RPO/RTO and cutover sequence exist, but retention periods, deletion/anonymization policy, hosting region, operator access implementation and monitoring thresholds are unresolved. | Obtain owner policy decisions before real merchant data/deployment. Implement backup of DB plus evidence, timed restore, migration rehearsal, role tests and operational alerting. No hosted DB access now. |
| R17 — UI and usability | Planned screens and performance goals exist, but detailed Bengali flows, accessibility, draft/reconnect behavior and failure/empty states are not designed. | Resolve during the explicitly approved frontend phase using finalized API contracts. Multi-device support does not by itself specify offline financial posting. |
| R18 — completion evidence | Endpoint tables are acceptance-test plans, not implemented or tested features. Prior source plans cannot be checked here. | Keep scope traceable by module and route; add executable tests with each implementation. If older plans are later supplied, reconcile differences explicitly rather than treating them as implemented requirements. |

### File-by-file assessment

| File | Assessment after this review |
|---|---|
| HishabAI_Build_Spec.md | Canonical spec aligned with the Universal Guide and actual setup; business/API contracts preserved. The (2) file is a historical copy. |
| AGENTS.md | Aligned with the Universal Guide, flat backend, backend/.venv and explicit setup-stop boundary; existing security and product gates retained. |
| README.md | Copyable uv installation plus backend-working-directory startup/test/migration commands. backend/.venv is active; init/ is preserved. |
| IMPLEMENTATION_PROGRESS.md | Reconciled to this new repository. Planned routes marked Not implemented; no inherited test results presented as current application evidence. |

## Database and testing ledger

| Area | Actual evidence | Next verification |
|---|---|---|
| Python / SQLite runtime | Existing init/ interpreter reports Python 3.11.15 and SQLite 3.50.4. | Verify actual application connection setup, constraints and BEGIN IMMEDIATE behavior once implemented. |
| Database infrastructure | Migrations through `0013_durable_extraction` tested on disposable SQLite files, including preservation of existing ledger entries and receipts. The developer SQLite database was last migrated to `0002_signup`. | Apply pending revisions to the developer file before starting the updated backend. |
| PostgreSQL parity / Supabase | No connection or deployment performed. | Later approved isolated parity/rehearsal environment. |
| Backend suite | Full suite with real Mailpit passed 179 tests with zero skips. | PostgreSQL verification remains future work. |
| Frontend / E2E | Not started; approval pending. | Backend completion report, explicit approval, then integration tests. |

## Endpoint tracker

Each row corresponds to the planned inventory. Paths are relative to /api/v1 except /health/*. App-managed signup, verification, resend, login, logout, recovery and refresh are implemented. The backend confirmation document is unprefixed `/auth/verify-email` and excluded from OpenAPI. Retain both expected and observed routes on audit and record discrepancies.

| Method | Endpoint | Purpose | Implementation | Test Status |
|---|---|---|---|---|
| GET | `/health/live` | Process liveness | Implemented | Passed |
| GET | `/health/ready` | Schema readiness | Implemented | Passed |
| GET | `/me` | Verified identity; own shop or null, capabilities=[] | Implemented | Passed |
| POST | `/auth/logout` | Revoke current device session | Implemented | Passed |
| POST | `/auth/logout-all` | Revoke current owner sessions | Implemented | Passed |
| POST | `/auth/signup` | Pending signup and verification email | Implemented | Passed |
| POST | `/auth/resend-verification` | Rotate and resend eligible pending verification | Implemented | Passed |
| POST | `/auth/verify-email` | Consume single-use email proof | Implemented | Passed |
| POST | `/auth/login` | Verified password login with throttling | Implemented | Passed |
| POST | `/auth/forgot-password` | Request a password reset email | Implemented | Passed |
| POST | `/auth/reset-password` | Reset password and revoke all devices | Implemented | Passed |
| POST | `/auth/refresh` | Rotate session credentials | Implemented | Passed |
| POST | `/shops` | Bootstrap shop | Implemented | Passed |
| GET | `/customers` | Find customers | Implemented | Passed |
| POST | `/customers` | Create customer and optional opening | Implemented | Passed |
| GET | `/customers/{id}` | Read customer details | Implemented | Passed |
| PATCH | `/customers/{id}` | Edit or archive customer | Implemented | Passed |
| GET | `/customers/{id}/ledger` | Read full due and paged history | Implemented | Passed |
| POST | `/entries` | Book manual financial entry | Implemented | Passed |
| GET | `/entries` | Filter audit list | Implemented | Passed |
| GET | `/entries/{id}` | Trace a posting | Implemented | Passed |
| POST | `/entries/{id}/revisions` | Amend or void | Implemented | Passed |
| POST | `/correction-plans` | Preview dependent correction | Implemented | Passed |
| POST | `/correction-plans/{id}/commit` | Confirm correction group | Implemented | Passed |
| POST | `/customers/{id}/writeoffs` | Forgive part of unpaid debt | Not implemented | Not run |
| GET | `/reports/daily` | Daily operating report | Implemented | Passed |
| GET | `/reports/outstanding` | Total positive dues | Implemented | Passed |
| GET | `/exports/entries.csv` | Download filtered entries | Implemented | Passed |
| GET | `/products` | Browse catalog | Implemented | Passed |
| POST | `/products` | Add product and units | Implemented | Passed |
| GET | `/suppliers` | Browse suppliers | Implemented | Passed |
| POST | `/suppliers` | Create supplier | Implemented | Passed |
| POST | `/purchases` | Create purchase order | Implemented | Passed |
| POST | `/purchases/{id}/receive` | Receive against order | Implemented | Passed |
| POST | `/supplier-payments` | Settle supplier payable | Implemented | Passed |
| GET | `/suppliers/{id}/ledger` | Supplier balance and history | Implemented | Passed |
| POST | `/sales` | Post itemized invoice | Implemented | Passed |
| POST | `/sales/{id}/returns` | Return sold items | Implemented | Passed |
| POST | `/sales/{id}/adjustments` | Correct source invoice | Implemented | Passed |
| POST | `/shop/sales-mode/activate` | Switch recording mode | Implemented | Passed |
| GET | `/inventory/summary` | Read current inventory | Implemented | Passed |
| GET | `/inventory/products/{id}/movements` | Trace stock history | Implemented | Passed |
| PATCH | `/products/{id}/reorder-settings` | Set planning assumptions | Not implemented | Not run |
| POST | `/migration/sessions` | Start a private import | Implemented | Passed |
| POST | `/migration/sessions/{id}/files` | Attach evidence | Implemented | Passed |
| POST | `/migration/sessions/{id}/analyze` | Queue extraction | Implemented | Passed |
| GET | `/migration/sessions/{id}` | Poll session progress | Implemented | Passed |
| GET | `/migration/sessions/{id}/records` | Inspect raw extracted evidence | Implemented | Passed |
| PATCH | `/migration/sessions/{id}/records/{record_id}` | Correct extraction | Not implemented | Not run |
| POST | `/migration/sessions/{id}/decisions` | Decide eligibility | Not implemented | Not run |
| POST | `/migration/sessions/{id}/plans` | Calculate dry run | Not implemented | Not run |
| POST | `/migration/plans/{id}/approve` | Approve exact plan | Not implemented | Not run |
| POST | `/migration/sessions/{id}/commit` | Apply approved plan | Not implemented | Not run |
| GET | `/migration/sessions/{id}/report` | Reconcile import outcome | Not implemented | Not run |
| GET | `/reports/product-performance` | Revenue, cost and gross margin | Not implemented | Not run |
| GET | `/reports/demand` | Demand and coverage | Not implemented | Not run |
| GET | `/reports/reorder` | Explain reorder quantity | Not implemented | Not run |
| GET | `/notifications` | List in-app alerts | Not implemented | Not run |
| PATCH | `/notifications/{id}` | Read/dismiss/snooze | Not implemented | Not run |
| POST | `/assistant/query` | Answer from authorized reports | Not implemented | Not run |
| POST | `/account/export` | Request complete data export | Not implemented | Not run |
| GET | `/account/export/{id}` | Poll or retrieve export | Not implemented | Not run |
| POST | `/account/privacy-requests` | Record data request | Not implemented | Not run |
| POST | `/purchase-receipts/{id}/returns` | Return purchased goods | Implemented | Passed |
| POST | `/inventory/adjustments` | Open stock, count or register damage | Implemented | Passed |
| PUT | `/shop/day-coverage/{date}` | Confirm recording completeness | Not implemented | Not run |
| POST | `/migration/sessions/{id}/cancel` | Stop pending extraction | Implemented | Passed |
| GET | `/migration/sessions/{id}/files/{file_id}` | Inspect original evidence | Implemented | Passed |
| GET | `/sales/{id}` | Inspect original invoice for return | Implemented | Passed |
| GET | `/products/{id}` | Inspect product and units | Implemented | Passed |
| PATCH | `/products/{id}` | Edit master data or archive | Implemented | Passed |

## Historical dependency-only setup verification — 26 November 2026

This section records the earlier preparation task before the Universal Guide arrived. Its init/ environment and absent-application statements are historical; the current runnable setup and results follow.

Files changed: AGENTS.md, README.md, this tracker, the build spec's workspace/setup context and pyproject.toml. Files added: .gitignore, .env.example, uv.lock and generated requirements.txt. Existing main.py, .python-version and the init/ environment location were preserved. No real .env was created or edited, no hosted service was connected, and no financial/API rule was changed.

This task does not satisfy the backend completion gate. All commands ran from the repository root. Commands using uv used a workspace-local `.uv-cache`; synchronization set `UV_PROJECT_ENVIRONMENT=init` to preserve the existing environment location.

| Command / check | Observed result |
|---|---|
| `git status --short --branch`; `git rev-parse HEAD`; `git log -1 --oneline` | Repository on main, no commits. HEAD/log fail because the first commit does not exist. Initial files untracked; no commit created by this task. |
| `uv --version`; `./init/Scripts/python.exe -c 'import sys, sqlite3; print(sys.version); print(sqlite3.sqlite_version)'` | uv 0.11.8, Python 3.11.15, SQLite 3.50.4. |
| `uv lock --python './init/Scripts/python.exe' --cache-dir .uv-cache --no-python-downloads` | Initial sandbox network failure (socket error 10013). Approved retry succeeded; resolved 34 packages including the root project. |
| `$env:UV_PROJECT_ENVIRONMENT = 'init'` then `uv sync --locked --inexact --cache-dir .uv-cache --no-python-downloads` | Initial sandbox download failure. Approved retry succeeded; installed 33 packages. Extra packages would be preserved by --inexact. |
| `uv export --locked --no-dev --no-emit-project --format requirements.txt --output-file requirements.txt --cache-dir .uv-cache --offline --quiet` | Passed; generated runtime-only requirements with pinned versions and hashes. |
| `uv lock --check --offline --cache-dir .uv-cache --no-python-downloads` | Passed; manifest and lock agree. |
| `uv pip check --python './init/Scripts/python.exe' --cache-dir .uv-cache` | Passed; all 33 installed packages compatible. |
| `./init/Scripts/python.exe .local/setup_review_check.py` | Passed: dependency imports, timezone data, disposable FastAPI/HTTPX response and SQLAlchemy file-backed SQLite query, TOML/template validation, 14 local document links, 62 unique routes matching both tables, ignore rules, whitespace/conflicts and before/after comparisons. This is a local setup probe, not a committed application test suite. |
| `./init/Scripts/ruff.exe check .`; `./init/Scripts/ruff.exe format --check .`; focused checks on `main.py` | Passed. The greeting script remains unchanged. |
| `./init/Scripts/python.exe -m pytest --collect-only -q` | No tests collected, actual pytest exit code 5. No application tests exist; unit/integration/HTTP/full-suite execution and coverage are unavailable, not passed. |
| `git check-ignore` for private paths and setup artifacts; `git diff --check` | Private paths ignored; example/manifest/lock/export trackable. Git diff is empty because files are untracked, so local pre-edit copies were compared separately. Git warns that the user-level ignore file is inaccessible; repository-local exclusions were verified. |

One inline import probe initially failed because PowerShell stripped nested quotes; the script-based rerun above passed. The disposable FastAPI TestClient probe emitted a Starlette warning that its HTTPX integration is deprecated in favor of HTTPX2, but the request passed. This is a non-blocking tooling warning to resolve when choosing the actual HTTP test fixtures; no application test framework compatibility is claimed. No remaining failing setup assertion was observed. The full backend suite, migrations, worker crash/restore cases, frontend checks and PostgreSQL checks were not run because their implementations/environments do not exist.

The business/API sections were compared with the pre-edit build spec and are identical except that the delivery sequence now refers to this available tracker instead of the absent brief. No credentials appeared in the new configuration template or dependency URLs. Review snapshots and the temporary setup probe remain under ignored `.local/`; they contain only this task's document/configuration copies and synthetic checks.

## Runnable backend environment verification — 26 November 2026

Authorization: the owner's latest request explicitly selected the Universal Guide structure, local SQLite, environment setup only and a stop before feature development. Preserved the original main.py, init/ environment, dependency versions and prior documents. Created canonical HishabAI_Build_Spec.md and marked the supplied (2) copy historical. No six reference Python files were needed. No Git commit, hosted service connection, provider key or frontend package was used.

Implemented files: backend/app.py, config.py, database.py, table.py, schemas.py, routers/__init__.py, alembic.ini, alembic/env.py, alembic/script.py.mako, versions/.gitkeep, tests/__init__.py, tests/conftest.py, tests/test_setup.py, .env.example and .gitignore. Created backend/.env from its template only because absent, plus backend/.local and backend/.venv. Root pyproject.toml gained pytest discovery/import paths; the root .env.example is labeled historical and not loaded.

At the end of the historical setup-only task, the application exposed only FastAPI built-in OpenAPI/docs and all 62 planned routes were pending. The current endpoint tracker reflects the subsequent health part below. Empty Base.metadata and no revision are intentional; the first migration belongs to the first real schema change. Financial writer reservations, authentication, admin, workers, integrations, business tables and APIs remain outside this setup.

### Installed distributions

Python 3.11.15; SQLite 3.50.4. Installed from the existing uv.lock into backend/.venv; 33 distributions, no new dependency/version choices:

```text
alembic 1.20.1; annotated-doc 0.0.7; annotated-types 0.8.0; anyio 4.16.0
certifi 2026.11.20; click 8.5.1; colorama 0.4.6; coverage 7.17.5
fastapi 0.165.0; h11 0.16.0; httpcore 1.0.9; httpx 0.28.1
idna 3.20; iniconfig 2.3.1; mako 1.4.3; markupsafe 3.0.4
opentelemetry-api 1.45.2; packaging 26.4; pluggy 1.7.0; pydantic 2.14.4
pydantic-core 2.50.5; pydantic-settings 2.16.3; pygments 2.21.0; pytest 9.2.0
pytest-cov 7.1.0; python-dotenv 1.2.4; ruff 0.17.6; sqlalchemy 2.1.9
starlette 1.10.0; typing-extensions 4.16.0; typing-inspection 0.4.5
tzdata 2026.6; uvicorn 0.54.0
```

### Commands and results

| Working directory / command | Result |
|---|---|
| Root: `uv venv backend/.venv --python './init/Scripts/python.exe' --cache-dir .uv-cache --offline --no-python-downloads` | Created backend environment without altering init/. |
| Root: `$env:UV_PROJECT_ENVIRONMENT = 'backend/.venv'`, then `uv sync --locked --cache-dir .uv-cache --offline --no-python-downloads` | Installed all 33 packages from cache; no network request needed. |
| Root: conditional `Copy-Item backend/.env.example backend/.env` | Created missing backend/.env with only local SQLite values; no existing environment file was overwritten. |
| Root: `./backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | 13 passed on initial run and after lint fixes. |
| Root: `./backend/.venv/Scripts/python.exe -m ruff check backend --fix`, then `-m ruff format backend` | Initial lint found import ordering, a redundant alias and nested context formatting. Fixed; no remaining issue from that run. |
| Backend: `./.venv/Scripts/python.exe ../.local/verify_backend_runtime.py` | Opened distinct configured development/test files; foreign_keys=1, no application tables. Spawned real Uvicorn app:app, received HTTP 200 from /openapi.json with paths={}, then stopped server. |
| Backend: `./.venv/Scripts/python.exe -m alembic current`; `-m alembic heads`; `-m alembic check` | Passed: no revision/head, and no new upgrade operations detected. |
| Backend: final `./.venv/Scripts/python.exe -m pytest -q`; `-m ruff check .`; `-m ruff format --check .` | Passed: 13 tests in 2.95 seconds, zero failures/skips; all Ruff checks passed; 10 Python files already formatted. |
| Root: `uv pip check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache` | All 33 installed packages compatible. |
| Root: `uv lock --check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache --offline --no-python-downloads` | Passed; existing lock matches the manifest. |
| Root: `./backend/.venv/Scripts/python.exe .local/verify_environment_docs.py` | Passed: preserved original financial/data invariants, API contracts and acceptance criteria; valid active-document links; all 62 feature routes pending; no dummy revision; unchanged dependency requirements; private paths ignored and source/example files trackable. |

Tests explicitly select synthetic Settings.test_database_url with a fresh file per test and verify that the separate development sentinel is not created. Constraint/rollback probes exist only in disposable test databases, not application models. Alembic's test captures its actual target_metadata and verifies identity with database.Base.metadata and table.Base. The HTTP test uses ASGITransport and explicit lifespan, avoiding the earlier deprecated TestClient path.

The live runtime script, document verification script and pre-edit document copies are under ignored root .local/. They are review helpers, not application features. No business acceptance, authentication, worker, financial concurrency, production migration or frontend test is claimed. Git's inaccessible user-level ignore-file warning is environmental; repository-local private-path exclusions passed. No setup blocker remains. The verification server was stopped, no commit was made, and development stops here pending the owner's next instruction.

## Backend part 1: public health probes — 26 November 2026

Authorization: the owner said to proceed one part at a time, test it and ask for permission before the next part. Public health was selected as an independent first part because the Build Spec defines it without requiring the unresolved identity decision. No auth/business scope was inferred.

Changed code: backend/routers/health.py (new), backend/schemas.py (HealthStatus), backend/app.py (router registration), backend/tests/test_health.py (new) and the existing setup OpenAPI assertion. Dependencies and business models are unchanged; no migration or environment edit was needed. Updated AGENTS.md to preserve the owner's permission gate, README startup/current scope, this tracker and the Build Spec's health details. The business API inventory remains unchanged.

Verified behavior: liveness has no DB dependency; readiness compares actual applied/installed Alembic head sets, checks connectivity and SQLite FK state, returns safe 200/503 status bodies, releases sessions and does not create schema. Missing, empty, behind, unknown and extra applied revisions are covered using temporary files. A real failed SQLite connection returns 503 while liveness still succeeds. Public probes require no credentials and remaining business routes return 404.

Checks run from backend/:
- `./.venv/Scripts/python.exe -m ruff check . --fix`: passed.
- `./.venv/Scripts/python.exe -m ruff format .`: one new test file formatted.
- `./.venv/Scripts/python.exe -m pytest tests/test_health.py tests/test_setup.py -q`: 26 passed in 5.87 seconds; zero failures/skips.
- `./.venv/Scripts/python.exe -m pytest -q`: complete current backend suite, 26 passed in 4.14 seconds; zero failures/skips.
- `./.venv/Scripts/python.exe -m ruff check .`: all checks passed.
- `./.venv/Scripts/python.exe -m ruff format --check .`: all 12 Python files already formatted.
- `./.venv/Scripts/python.exe -m alembic check`: no new upgrade operations detected.
- Root: `git check-ignore backend/.env backend/.venv/Scripts/python.exe backend/.local/hishabai.sqlite3`: private paths excluded. `git status --short --branch` still reports no commits; user-level ignore-file access warning persists. `git diff --check` is empty because source remains untracked; pre-edit snapshots were compared separately.
- Root: inline Python review verified unchanged financial rules and route inventory, 62 planned routes with exactly 2 implemented/60 pending, valid document links, clean authored whitespace and no schema revision. New router/tests and changed application/schema/setup-test code were inspected directly.

Limits: readiness is a version/connectivity check, not exhaustive schema inspection. Empty revision sets match only the current no-schema baseline; no dummy revision was added. No authentication, business transaction, worker, frontend or PostgreSQL guarantee is claimed. Coverage is unmeasured. Git has no HEAD; pre-edit copies under ignored .local/health-before support diff review. This part is complete with no known failing check; work stops for the owner's next-part permission.

## Current-state verification audit - 26 November 2026

Scope: owner requested analysis and all available tests for the implemented part. Reviewed the guide, specification, instructions, setup documentation, source and tests. No new feature or application-code change, dependency installation, credential edit, commit or push was performed. Git remains on main without commits; origin points to https://github.com/hridoy-max/Hishab_AI.git. Existing untracked work was preserved.

| Working directory / command | Actual result |
|---|---|
| Backend: `./.venv/Scripts/python.exe -m pytest -q --cov=app --cov=config --cov=database --cov=table --cov=schemas --cov=routers --cov-report=term-missing` | 26 passed in 6.34 seconds; zero failures/skips. Statement coverage: 105/106 (99% rounded). The uncaptured line is config.py:62, the cached default settings loader. This was exercised separately by the live runtime probe, outside coverage measurement. |
| Root: `./backend/.venv/Scripts/python.exe -m ruff check .` | All checks passed. |
| Root: `./backend/.venv/Scripts/python.exe -m ruff format --check .` | 19 files already formatted. |
| Root: `uv pip check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache` | All 33 installed packages compatible. |
| Root: `uv lock --check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache --offline --no-python-downloads` | Passed; manifest and lock agree. |
| Backend: `./.venv/Scripts/python.exe -m alembic current`; `-m alembic heads`; `-m alembic check` | Passed: no current/head revision, no new upgrade operations detected. versions/ contains only .gitkeep, as expected before business models. |
| Backend: `./.venv/Scripts/python.exe ../.local/audit_current_backend.py` | Passed actual settings, distinct existing development/test files, PRAGMA quick_check=ok and foreign_keys=1 for both databases; no business tables. Real Uvicorn served HTTP 200 from /openapi.json, /health/live and /health/ready, with expected bodies and health cache headers. Server stopped afterward. |
| Root: `git check-ignore backend/.env backend/.venv/Scripts/python.exe backend/.local/hishabai.sqlite3 backend/.local/hishabai-test.sqlite3 backend/.coverage .local/audit_current_backend.py`; `git remote -v`; `git diff --check` | All private/generated paths excluded; correct origin. No tracked diff whitespace errors, but source is untracked, so this is not a source-diff verification. |

Result: no failing check or blocker found in the implemented environment/health scope. Existing tests also cover failed DB connections, disabled foreign keys, missing/stale/unknown migration revisions, safe 503 responses, liveness independence and session rollback/cleanup. Metadata identity is verified by the Alembic test. The ignored audit helper performs read-only database checks and temporary server startup; it does not reset data or apply migrations.

Limitations: coverage is statement coverage of the selected existing application modules, not whole-product coverage or proof of production readiness. No business schema, authentication, ledger, inventory, reports, import/worker, frontend or PostgreSQL implementation exists to certify. The user-level Git ignore file remains inaccessible in this environment; repository-local exclusions pass. Identity ownership and the other previously recorded contract decisions remain open. The old setup-only runtime helper is historical and expects an empty OpenAPI path map; the current audit helper above verifies the two implemented health routes.

This audit updates only this progress document and adds an ignored local verification helper. Development remains stopped pending explicit permission for the next part.

## Git publication checkpoint - 26 November 2026

The owner explicitly authorized committing and pushing the verified environment/health part. Earlier no-commit statements above describe the original local workspace and historical verification tasks. Remote inspection found an existing initial commit, `31a2a124d08cd16a84fa62bfd68c3e85a24d4b92`, containing README.md and the Apache-2.0 LICENSE. The local main branch now uses that commit as its parent without overwriting local project files. The remote LICENSE was restored unchanged; the project developer README replaces the initial brief description, which remains in history.

Application code and dependencies are unchanged since the successful 26-test audit above, so its verification evidence remains applicable. Updated current Git wording in AGENTS.md, README.md and the build specification. This checkpoint is limited to documentation, backend environment, health module, tests and dependency/configuration manifests. Real .env files, environments, databases, caches and ignored audit helpers remain excluded. Publication uses a normal push; no history rewrite or force push is authorized. The final commit identifier and remote verification are reported at handoff rather than embedded in their own commit.

This publication authorization does not authorize the next backend feature. Authentication design and all business work remain pending.

## Backend part 2: password and session security foundation - 2 December 2026

Authorization: the owner selected app-managed authentication, said to implement/test one phase and ask before the next, then explicitly chose only the password/session security foundation now and email-verified signup in a later approved phase. No permission for the entire backend, frontend or hosted database is inferred.

Inspected AGENTS.md, the Universal Guide, Build Spec, README, this tracker, all existing source/test callers and clean Git state. Starting revision: `f691a99ec2f4ccb214c6934a468c3ef6a81cd321`. Work branch: `feat/auth-foundation`. Plan/dependencies: use the guide's pwdlib/Argon2 hashing; implement identity/session storage and its first real migration; add the shared verifier and protected identity/logout contracts; verify synthetic file-backed SQLite and HTTP behavior; update docs and stop. No agent delegation was used.

Implemented:
- User/AuthSession models and reviewed migration `0001_identity`, with UUIDs, restrictive user FK, unique email/token digest, timestamp/expiry checks and auth-generation constraint. No shops or accounting schema.
- `auth/auth.py`: Argon2id hashing/verification and hash upgrades; internal password-checked issuance for already verified, enabled users; opaque random 256-bit tokens stored only as SHA-256 digests; 30-minute expiry; database-backed verification without a revocation cache; device/global revocation. Global logout also cancels issuance already in progress using an account generation checked under the writer lock.
- Protected `/api/v1/me`, `/api/v1/auth/logout`, `/api/v1/auth/logout-all`. Owner identity has `shop:null` and no capabilities in this phase. No signup, public login/token issuer, refresh, verification bypass or seed endpoint exists.
- Bengali safe errors, generated request IDs, no-store responses, Bearer challenge, non-sensitive diagnostics. Logout rejects extra body fields. Disabled/unverified/expired/revoked/unknown identities fail closed; unavailable identity storage returns 503.
- Explicit test-only synthetic verifier injection with startup protection in development/production. Existing health behavior is preserved except that actual migration heads now require a migrated database for readiness.
- Updated architecture/API/setup documentation, endpoint tracker and credential-free .env.example. Real .env files, original init/, root main.py and existing developer databases are unchanged.

Dependencies: `pwdlib[argon2]>=0.3,<1` resolved to pwdlib 0.4.2, argon2-cffi 25.1.0, argon2-cffi-bindings 26.2.0, cffi 2.1.1 and pycparser 3.12. Existing locked dependencies were preserved. Root pyproject.toml/uv.lock remain authoritative; requirements.txt was regenerated with hashes. Referenced primary guidance: https://frankie567.github.io/pwdlib/reference/pwdlib/ and https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html.

### Commands and actual results (repository root)

| Command | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q` (before edits) | All 26 assertions passed, but pytest exited 1 during cleanup of an inaccessible Windows temp symlink. This was an environment failure, not reported as a successful baseline. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --basetemp .local/pytest-auth-baseline` | Clean baseline: 26 passed in 4.76s, exit 0. |
| `git switch -c feat/auth-foundation` | Created task branch; required sandbox escalation for writing Git refs. |
| `$env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) 'backend/.venv'; uv add 'pwdlib[argon2]>=0.3,<1' --cache-dir .uv-cache` | Installed five auth-related distributions. Initial restricted-network attempt failed; approved escalation succeeded. No auto-review rejection occurred. |
| Alembic API `command.revision(..., rev_id='0001_identity', autogenerate=True)` using an isolated empty `.local/auth-migration-<uuid>.sqlite3` | Generated the actual identity schema; reviewed and added the auth-generation race guard before final verification. No developer DB connection/migration. |
| `./backend/.venv/Scripts/python.exe -m ruff check backend --fix`; `... -m ruff format backend` | Corrected generated migration import/style issues; subsequent checks clean. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --basetemp .local/pytest-auth-first` | Initial implementation: 59 passed in 11.90s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --basetemp .local/pytest-auth-second` | Final implementation: **66 passed in 13.96s**, zero failures/skips, exit 0. Includes migration upgrade/check/roundtrip, pre-existing sentinel preservation, constraints, Argon2 salt/Unicode/bounds/rehash, atomic rollback, session timing, disabled/unverified users, owner isolation, concurrent/global logout, in-flight issuance invalidation, safe 401/422/500/503, OpenAPI and startup protection. |
| `uv export --locked --no-dev --no-emit-project --format requirements.txt --output-file requirements.txt --cache-dir .uv-cache --offline` | Runtime compatibility export regenerated with hashes. An intermediate no-hash export was replaced with the established format before handoff. |
| `./backend/.venv/Scripts/python.exe -m ruff check backend` | All checks passed. |
| `./backend/.venv/Scripts/python.exe -m ruff format --check backend` | All 17 Python files formatted. |
| `uv pip check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache` | All 38 installed packages compatible. |
| `uv lock --check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache --offline --no-python-downloads` | Passed; lock and manifest agree. |
| `git diff --check`; `git status --short --branch`; `git check-ignore backend/.env backend/.venv/Scripts/python.exe backend/.local/hishabai.sqlite3 .local/pytest-auth-second` | Whitespace clean; only scoped source/docs/dependency changes; secrets/environments/databases/test artifacts excluded. Existing user-level Git ignore access warning persists. No commit/push performed. |

Source, migration, tests and tracked/untracked diff were reviewed. No remaining failing test is known. This completes only the approved foundation. HTTP contracts were tested through ASGI with lifespan; no live Uvicorn or browser run was performed this phase. Statement coverage was not remeasured. No PostgreSQL, email-delivery, public login/throttling, refresh/recovery, shop/business, financial concurrency, worker/restore or frontend behavior is claimed. Migration downgrade was tested only on disposable synthetic storage. Production rollout and real-data downgrade require their own approval/recovery plan.

The developer database remains unmigrated: readiness returns 503 until the reviewed migration is explicitly applied using README's `alembic upgrade head` command. No developer data was reset or real account provisioned. Do not mark a real account verified manually to work around the deferred signup flow.

## Authentication foundation publication checkpoint - 2 December 2026

The owner explicitly requested committing and pushing the completed changes. Scope: publish the reviewed authentication foundation on `feat/auth-foundation` to the existing `origin` repository, preserving history. This does not authorize the next backend phase or a merge into main. Starting parent remains `f691a99ec2f4ccb214c6934a468c3ef6a81cd321`.

Pre-publication checks from the repository root:
- `./backend/.venv/Scripts/python.exe -m pytest -q --basetemp .local/pytest-auth-publication`: 66 passed in 6.30s; no failures/skips.
- `./backend/.venv/Scripts/python.exe -m ruff check backend` and `./backend/.venv/Scripts/python.exe -m ruff format --check backend`: results verified before commit.
- `git diff --check`, source/migration/test review and staged-path/secret checks: required before commit. Real .env files, virtual environments, databases and caches stay excluded.

Documentation-only cleanup corrects three encoding artifacts in the auth contract and reconciles the current R01/R02 rows with the implemented phase. No application code or real database change is made for publication. Commit/push use a normal branch push with upstream tracking; final commit ID and remote equality verification are reported at handoff rather than embedded in their own commit. The next dependency remains owner approval and email delivery/lifecycle decisions for verified signup and public login.

## Next actionable work

1. Request explicit approval for extracted record review and reconciliation. Confirm candidate fields, how corrections preserve raw evidence, and which review decisions are required before a posting plan can be prepared.
2. Preserve the full-backend completion, frontend approval and PostgreSQL migration gates.

## Local endpoint inspection server - 2 December 2026

The owner requested running the backend to inspect endpoints. Starting revision: `b13dc13ef9e3048389c57991f4bb953c86c3943b`, clean `feat/auth-foundation` branch. Started the backend interpreter with `-m uvicorn app:app --host 127.0.0.1 --port 8001` from `backend/`, using PowerShell `Start-Process -WindowStyle Hidden` and ignored stdout/stderr files under `backend/.local/`. The first attempt on port 8000 failed with a bind conflict; the existing unrelated application was left running. The HishabAI server is left running on port 8001 for the owner.

Live urllib HTTP checks: `/docs` and `/openapi.json` return 200, OpenAPI title is HishabAI and lists exactly the five implemented endpoints; `/health/live` returns 200 with status ok; `/health/ready` returns 503 with status not_ready because the local database remains unmigrated; `/api/v1/me` and POSTs to both logout routes return the expected 401 without credentials. No migration, real account, auth bypass, environment edit or application-code change was performed. The existing 66-test verification remains applicable; the unit suite was not repeated for server startup. This runtime note is a local documentation change after the published commit; no additional commit/push was requested.

## Backend part 3: verified signup, Mailpit and usable login - 2 December 2026

Authorization: the owner requested a plan followed by implementation of the next phase. The agreed scope was signup -> email verification -> login -> /me -> logout. The owner then explicitly selected Mailpit for development, expiring single-use tokens, clickable verification links, resend, blocking unverified users, configurable real SMTP later, reuse of the existing auth architecture, incremental tests and a stop before any next phase. The temporary local-file email approach was replaced before completion by the explicitly requested Mailpit SMTP integration.

Starting revision: `b13dc13ef9e3048389c57991f4bb953c86c3943b`. Branch: `feat/verified-signup-login`. Preserved the pre-existing uncommitted runtime progress note. Read the guide, spec, instructions, README, tracker, callers and tests. Reused the foundation's password/session issuer, verifier, revocation, error envelopes and database infrastructure. No agents were delegated and no new service/repository package, frontend project, hosted database or real email provider was introduced.

### Implemented contract and files

- `schemas.py`: shared normalized email policy, strict signup/login/verification/resend shapes, masked input secrets and safe responses. Added email-validator 2.4.0 and dnspython 2.9.2 through uv; no DNS deliverability queries. Runtime requirements export regenerated with hashes; existing lock versions preserved.
- `table.py` and migration `0002_signup`: PendingSignup (email, Argon2 password hash, unique verification digest and timestamps) and AuthRateLimit (digest keys/counts/windows). The new migration preserves existing identities, refuses noncanonical legacy email values for explicit reconciliation, and creates no fake data.
- `auth/registration.py`: atomic pending signup, single-use verification, token rotation/resend, and public login using the existing issuer. No user/session becomes active before email proof. Verified/disabled accounts cannot be replaced by repeated signup. Resend preserves pending password. SMTP runs outside database locks. Persistent, atomic per-identifier/per-peer/global throttling applies before expensive password work.
- `auth/delivery.py`: standard-library SMTP, Mailpit/local configuration, TLS/STARTTLS certificate verification for real providers, safe timeout/failure handling and test-only injection. Trusted public origin builds links; request Host is never trusted. Defaults keep delivery disabled until configured. No SMTP credential-bearing environment file was read for display or edited.
- `auth/http.py`, app and router integration: 8 KiB auth JSON limit, safe 400/401/403/413/415/422/429/500/503 errors, Retry-After, protected existing routes, public signup/verify/resend/login. The small backend `/auth/verify-email` confirmation document uses a token fragment, clears it from browser history, and performs an explicit POST on confirmation under nonce CSP/no-referrer/no-store. It is not a frontend application or financial feature.
- README, Build Spec, AGENTS and current tracker updated to match this approved phase. Existing health/session assertions updated for the actual new routes and schema. Password recovery, refresh and all shop/business APIs remain unimplemented.

### Commands and actual verification

Commands below run from the repository root unless stated otherwise.

| Command / check | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q --basetemp .local/pytest-signup-baseline` | Existing baseline: 66 passed in 9.12s. |
| `git switch -c feat/verified-signup-login` | Created task branch while preserving the runtime note. |
| `$env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) 'backend/.venv'; uv add 'email-validator>=2,<3' --cache-dir .uv-cache` | Added the two email-validation distributions; existing versions preserved. Network/Git operations used approved sandbox escalation. |
| Alembic `command.upgrade(..., '0001_identity')`, then `command.revision(..., rev_id='0002_signup', autogenerate=True)` on a fresh ignored SQLite probe | Generated the actual schema change; reviewed and added legacy-email preflight before final verification. |
| `./backend/.venv/Scripts/python.exe -m pytest backend/tests/test_registration.py -q --basetemp .local/pytest-registration-core` | Initial registration-core slice: 19 passed in 5.23s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --basetemp .local/pytest-signup-first` | Initial transport-independent iteration: 102 passed in 13.83s. Superseded by final Mailpit/link/resend verification below. |
| Mailpit adapter iteration (`--basetemp .local/pytest-signup-mailpit-adapter`) | 41 failures / 59 passed from a stale LocalMailboxDelivery name during adapter replacement. Fixed the middleware reference and removed obsolete test cases; final runs below pass. No such class remains in the final source. |
| `docker version --format '{{.Server.Version}}'` | Docker daemon unavailable. Used the official standalone Windows binary instead; no Docker installation/configuration changes. |
| Official Mailpit release lookup/download | GitHub API lookup hit a public rate limit; release HTML supplied v1.34.1 and the Windows amd64 SHA-256. Downloaded/extracted under ignored `.local/mailpit-v1.34.1`; SHA-256 matched `6a562cb4d37d5806fa024e0614de7513e0b132934d47bd9b249bed1ff31eced3`. An initial `--version` probe was unsupported; it did not affect installation. |
| Mailpit executable with `--listen 127.0.0.1:8025 --smtp 127.0.0.1:1025 --database <ignored local file> --disable-version-check --quiet` via `Start-Process -WindowStyle Hidden` | Running; readiness 200. Removed inherited MP_* settings from only the launch process to avoid accidental forwarding/relay configuration. No external email sent. |
| `./backend/.venv/Scripts/python.exe -m pytest backend/tests/test_signup_http.py backend/tests/test_mail_delivery.py -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-mailpit-flow` | 31 passed in 14.18s, including actual Mailpit SMTP/API round trip, resend invalidation, verification, login and logout. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-signup-final` | **117 passed in 32.93s**, zero failures/skips. Includes all previous foundation tests, migration preservation/reconciliation, token expiry/replay/concurrency/rollback, resend, login failures/throttling, body limits, SMTP security/failure, production guards, and HTTP/OpenAPI. |
| `uv export --locked --no-dev --no-emit-project --format requirements.txt --output-file requirements.txt --cache-dir .uv-cache --offline` | Runtime export regenerated with hashes. |
| `./backend/.venv/Scripts/python.exe -m ruff check backend`; `... -m ruff format --check backend` | All checks passed; 25 Python files formatted. Earlier generated import/style issues were fixed before the final run. |
| `uv pip check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache` | All 40 installed packages compatible. |
| `uv lock --check --python backend/.venv/Scripts/python.exe --cache-dir .uv-cache --offline --no-python-downloads` | Passed; manifest/lock agree. |

### Browser and running developer environment

An isolated synthetic SQLite database and backend on port 8002 were used for the browser probe. Actual signup sent an email through Mailpit. Chrome opened the received link, the fragment disappeared from the URL, and clicking the Bengali confirmation button showed successful email verification. Live HTTP then confirmed login -> /me -> logout, with no access token present in the server log. The test server was stopped afterward; no synthetic account was inserted into the development database.

Before enabling the new routes on the developer server, inspected its database: only an empty Alembic version table, quick_check=ok. Created and verified backup `backend/.local/before-signup-4520f8f222a643b7a67ce0554a09b3a3.sqlite3` using SQLite's backup API. Explicit Alembic upgrade/check applied `0001_identity` and `0002_signup`; no new upgrade operations remained, integrity=ok, foreign_keys=1 and user count=0. No reset/downgrade or business-data rewrite occurred.

Restarted only this project's earlier server and stopped the isolated probe. Current Uvicorn command from backend/: `./.venv/Scripts/python.exe -m uvicorn app:app --host 127.0.0.1 --port 8001 --no-proxy-headers`. Nonsecret process environment selects development + Mailpit 127.0.0.1:1025 + PUBLIC_BASE_URL=http://127.0.0.1:8001; real .env unchanged. Mailpit remains at http://127.0.0.1:8025. The unrelated port-8000 application was preserved. Live checks: /health/live=200, /health/ready=200, /openapi.json=200 with nine API paths, /auth/verify-email=200, Mailpit readiness=200. Browser was returned to the current Swagger docs.

### Handoff limits and next dependency

This completes only the approved signup/email-verification/login phase. No production SMTP delivery, PostgreSQL parity, recovery/refresh, financial behavior, worker durability or full-product completion is claimed. Production TLS behavior is unit-tested with a fake SMTP client; actual email integration uses Mailpit only. Coverage was not remeasured. Running the default suite without `--mailpit` explicitly skips the one optional local-SMTP integration case; the final full run used `--mailpit` and skipped none.

Next: stop and request permission for the recovery/refresh phase, then resolve reset-token revocation and refresh rotation/reuse contracts. Shop creation and business capabilities remain a later approved part. No commit/push was performed for this phase. Source/migration/tests/docs diff and exclusion of real .env files, databases, Mailpit binaries/messages and ignored test artifacts are checked before final handoff.

## Backend part 4: password recovery and session refresh — 17 December 2026

The owner approved this phase. Added the backend password reset email and document, a 15-minute single-use reset proof, password change with all-device revocation, and rotating refresh credentials with a 30-day absolute expiry. Reuse of a rotated refresh token revokes the affected device session. New login responses carry both credentials. Migration `0003_recovery_refresh` preserves existing access-only sessions and adds the password reset and refresh digest tables.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-recovery-final` | **126 passed in 40.22s**, zero failures/skips. Covers the real Mailpit recovery email and HTTP flow, schema upgrade and roundtrip, digest storage, concurrency, expiry, rotation, logout and reuse. |
| `./backend/.venv/Scripts/ruff.exe check backend` | All checks passed. |
| `git diff --check` | Passed. Git reported Windows line-ending notices. |

The first run found a missing UUID import, which was fixed. The subsequent run passed 124 tests before the SMTP failure and legacy-session migration checks were added. The new revision was tested on disposable files. The developer SQLite database remains at its previously recorded revision and requires the new migration before serving the updated app. The reset page was checked through HTTP. Its JavaScript interaction, real-provider delivery and PostgreSQL were outside this verification. Recovery responses use a common status and body, while synchronous SMTP can introduce timing differences. Changes remain uncommitted on `feat/verified-signup-login`; real environment files and local test/Mailpit artifacts are ignored.

Next dependency: explicit owner approval for shop bootstrap and its owner-scoped idempotency contract.

## Backend part 5: shop bootstrap — 17 December 2026

The owner approved shop bootstrap. Added `POST /api/v1/shops` and own-shop discovery through `GET /api/v1/me`. Migration `0004_shop_bootstrap` adds one shop per owner and its owner-scoped bootstrap receipt. Same-key canonical retries replay the saved 201. Reusing the key with a different name returns `KEY_REUSED`, and a different key after bootstrap returns `SHOP_EXISTS`. The service rechecks session validity under the SQLite write reservation. The shop and receipt commit together.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_shops.py backend/tests/test_setup.py --basetemp .local/pytest-shop-targeted` | **19 passed in 6.66s**. Covers owner isolation, validation, concurrency, retry, rollback, revocation and schema metadata. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-shop-verified` | **132 passed in 56.34s** with zero skips. |
| `./backend/.venv/Scripts/ruff.exe check backend` and `./backend/.venv/Scripts/ruff.exe format --check backend` | Passed. |
| `git diff --check` | Passed. Git reported Windows line-ending notices. |

The first full run found a synthetic verifier test that called `/me` without a migrated database. The fixture now uses disposable migrated SQLite. Neither the developer database nor its environment file was modified. The new migration is verified on disposable SQLite only. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: explicit approval for customer ledger and posting and resolution of the financial contract decisions in the readiness review.

## Customer ledger and posting contract review — 17 December 2026

The owner approved starting this phase. Reviewed the existing shop ownership and bootstrap receipt, the ledger API inventory, and R03 through R06. The source has no customer ledger or posting implementation. The rules below are proposed where the specification leaves a financial decision open. Obtain owner approval before implementing writes.

| Area | Proposed rule for approval |
|---|---|
| Opening due | Allow a positive opening only during customer creation. Omitted or explicit zero creates no entry and closes the opening opportunity. Opening increases receivable only. |
| Collection allocation | Settle the customer's oldest open obligation first, including opening due, then credit sales and approved debit adjustments, in posting order. Allocate partial payments across obligations. Apply a credit adjustment in the same obligation order and keep it separate from money received. Reject excess collection and any reduction that would create negative due. |
| Daily cash sales | Allow one initial aggregate total per shop and Dhaka business date, including an explicit zero. A distinct second submission conflicts. Any correction uses the later approved revision workflow. |
| Amount bounds | Use existing strict 1–100,000,000 paisa per-entry limits and documented zero exceptions. Keep aggregate balances within signed 64-bit integer range and reject overflow before writing. |
| Idempotency | Require a shop-scoped UUID key on customer creation and entry posting. Commit the saved receipt with the successful write. Replay success before checking the current business date. Failed writes do not consume the key. |

No backend source or schema was changed in this review. The previous 132-test result remains the latest executable verification.

## Backend part 6: customer ledger and manual posting — 17 December 2026

The owner approved the proposed posting rules. Implemented customer creation with one optional opening due, customer search/detail/edit/archive, paged ledger and entry history, and the approved typed posting kinds. FIFO allocations link collections and credits to their obligations. The persisted cash sales total distinguishes explicit zero from absence. Migration `0005_customer_ledger` enforces tenant references, cash/day and opening/customer uniqueness, and append-only storage for originals, allocations, identity revisions and receipts. Successful posting and receipt creation are atomic. Signed cursors use process-local signing keys and expire when the backend restarts.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_ledger.py backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-ledger-second` | 32 passed in 14.84s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-ledger-final` | **139 passed in 77.10s**, zero failures or skips. Includes migration metadata/roundtrip, isolation, strict money and dates, FIFO and partial allocation, simultaneous collections, same-key retry, cash zero, transaction rollback and append-only checks. |
| `./backend/.venv/Scripts/ruff.exe check backend` | Passed. |
| `./backend/.venv/Scripts/ruff.exe format --check backend` | Passed, 36 files. |
| `git diff --check` | Passed. Git reported Windows line-ending notices. |

An initial date-change test advanced beyond the access token's expiry. The test now logs in again after advancing the clock and verifies that authenticated replay still returns the original receipt. Migration testing used disposable SQLite, including an upgrade from the shop revision. The developer database and credential-bearing environment files were left untouched. PostgreSQL and future revisions and reports were outside this verification. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: owner approval to begin entry revisions and dependent corrections, including reallocation and historical balance rules.

## Entry revision and dependent correction contract review — 17 December 2026

The owner approved starting this phase. Reviewed the append-only entries and allocation model, ledger read paths, correction endpoint inventory and full-history validation requirement. Current balances use original obligation amounts and original allocation rows. Revisions will need a shared effective ledger calculation for reads, new posts and correction previews.

Proposed rules for owner approval:

1. Recalculate affected customer balances and allocations in original posting order. Each collection or debt credit settles the oldest remaining obligation available at that point. A later sale cannot cover an earlier collection. Reject any proposed group that leaves an intermediate negative balance or exceeds the signed 64-bit balance limit. Report the blocking entry IDs.
2. A direct revision can amend or void an eligible entry if following entries keep their allocations. If a later allocation would change, require the preview and commit workflow even when the final due is unchanged. Preview the before/after allocations and balances. Freeze the proposed changes and affected history, including new posts since preview, and revalidate them in the commit transaction. Keep original allocations for audit and record the effective replacements separately.
3. Opening due may be amended down to zero and cannot be voided. A voided cash total ends the active record for its original day, returning that day to missing until another valid total exists. A confirmed zero remains an active total. Changes for an archived customer require the owner to restore the customer before committing.

Example: a 600-paisa opening followed by a 500-paisa collection cannot be reduced to 400 on its own. A single correction plan may reduce the opening to 400 and the collection to 400 if the owner confirms both corrections. A subsequent credit sale cannot make the unrevised 500-paisa collection valid at the time it was recorded.

No backend files or migration were changed during this review. The previous full suite result remains 139 passed.

## Backend part 7: entry revisions and dependent corrections — 17 December 2026

The owner approved the historical balance, allocation and correction rules. Added direct revisions, correction previews and atomic group commits. An account's effective history drives customer balances, allocations and subsequent postings. This calculates balances from ordered history on demand. Correction groups preserve before/after amounts and allocation changes, and the original entries and allocations remain in the audit trail. Migration `0006_entry_corrections` adds append-only revision and plan storage, swaps cash uniqueness to an effective-state trigger, and extends durable receipts to store commit responses.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_ledger.py backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-corrections-initial` | 34 passed in 15.72s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_corrections.py --maxfail=1 --tb=short --basetemp .local/pytest-corrections-contract` | 4 passed in 11.66s before adding the populated migration check. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-corrections-full` | **144 passed in 73.64s**, zero failures/skips. Covers intermediate negative balances, allocation changes, stale plans, scope isolation, concurrent replay, cash replacement, atomic rollback, and populated SQLite migration with integrity checks. |
| `./backend/.venv/Scripts/ruff.exe check backend` and `./backend/.venv/Scripts/ruff.exe format --check backend` | Passed, 39 files formatted. |
| `git diff --check` | Passed. Git reported Windows line-ending notices. |

The new schema was applied only to disposable SQLite databases. The developer database and credential-bearing environment files were left untouched. PostgreSQL parity and large-ledger performance were outside verification. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: owner approval for reports and CSV export using the effective ledger.

## Backend part 8: daily and outstanding reports and CSV export — 18 December 2026

The owner approved the three read routes. Daily totals use effective ledger values, distinguish missing cash from recorded zero, and count revisions posted after the original Dhaka business day. The outstanding report calculates the shop-wide balance and customer count before pagination and rejects a cursor when the result changes. The audit CSV covers at most 31 inclusive business days and carries the original and corrected amounts, effective version and void status. It uses UTF-8 with BOM and escapes spreadsheet formula prefixes in free text.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_reports.py backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-reports-targeted` | 32 passed in 16.08s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-reports-full` | **149 passed in 136.04s**, zero failures/skips. Includes inclusive date ranges, corrections and voids, pagination and stale cursors, tenant isolation, revoked sessions, and CSV escaping and format. |
| `./backend/.venv/Scripts/ruff.exe check backend` and `./backend/.venv/Scripts/ruff.exe format --check backend` | Passed, 42 files formatted. |
| `git diff --check` | Passed. Git reported Windows line-ending notices. |

The endpoints reuse the current SQLite schema. The developer database and real environment files were left untouched. Verification uses disposable SQLite and Mailpit. Large-ledger performance and PostgreSQL parity were outside scope. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: owner approval for product catalog and suppliers.

## Backend part 9: product catalog and suppliers — 18 December 2026

The owner approved product and supplier master data. Products support browse, create, detail, optimistic edits and archival, with SKU and barcode uniqueness scoped to the shop. Confirmed alternate conversions use exact decimal strings stored as integer thousandths and are retained in immutable unit versions. Suppliers support create and owner-scoped browse. The create routes reuse the shop's idempotency receipts. Migration `0007_catalog_suppliers` adds the four catalog tables and guards against mutation or extension of completed unit versions.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-catalog-schema` | 27 passed in 7.54s, including Alembic metadata checks. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_catalog.py --maxfail=1 --tb=short --basetemp .local/pytest-catalog-contract` | 5 passed in 11.55s before adding the maximum-quantity assertion. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-catalog-full` | **154 passed in 144.41s**, zero failures/skips. Covers shop isolation, code conflicts, concurrent creates, receipt rollback, exact conversion limits, archival and supplier validation. |
| `./backend/.venv/Scripts/ruff.exe check backend` and `./backend/.venv/Scripts/ruff.exe format --check backend` | Passed, 46 files formatted. |
| `git diff --check` | Passed. Git reported Windows line-ending notices. |

The development database and real environment files were left untouched. Migration verification used disposable SQLite. Supplier editing/archive, purchasing, inventory and payable postings are separate work. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: owner approval for purchasing and stock receiving, including quantity, invoice matching, cost and payable contracts.

## Purchasing and stock receiving contract review — 18 December 2026

The owner approved starting this phase. Reviewed the catalog conversion versions, supplier master, transaction and receipt mechanisms, purchasing contract and readiness findings R04, R05, R07, R09 and R12. The repository has no purchase orders, stock movements, purchase receipts, supplier liabilities or supplier payment routes. Approval of the policies below is needed before implementing financial and stock effects.

1. **Order and receipt quantities.** An order reserves neither stock nor payables. Freeze the selected product unit version per order line and convert quantities to exact base-unit thousandths. Allow partial receipts. Post up to the remaining ordered quantity only. Out-of-order, excessive or unrepresentable quantities stay under review.
2. **Invoice matching and review.** The owner confirms the supplier invoice reference, invoice line and matching order line. Distinct confirmed lines can post even when other lines in the delivery are pending. Missing, unmatched or unconfirmed lines remain traceable under review and affect neither sellable stock nor payables until approved. Within this phase, one supplier invoice reference belongs to one order, and one invoice line posts once. Multiple deliveries under that invoice can post distinct invoice lines. A single invoice line split across deliveries stays under review until matched in full.
3. **Cost and liability.** Use the confirmed net line total in integer paisa as receipt cost and supplier liability. Order estimates do not authorize costs. No automatic allocation of invoice-wide freight, tax or discounts. Invoices with unreconciled charges remain under review until the owner confirms the final line amounts. Stock movement, cost, payable, audit and receipt commit together.
4. **Supplier payments.** Record an actual payment separately with a single method and explicit allocations to open receipts for the same supplier. Allow partial settlement. Reject amounts above the remaining payable, and require the allocations to sum to the payment. Record money movement without recording an operating expense. Supplier returns and order cancellation remain separate work.

Proposed write operations use shop-scoped idempotency keys, with permanent uniqueness for accepted supplier invoice lines. No backend files or migration changed during this review. The previous full-suite result remains 154 passed.

## Backend part 10: purchasing, receiving and supplier payments — 18 December 2026

The owner approved the purchase order, invoice matching, cost and supplier payment rules. Added purchase order creation, partial receiving with review resubmission, supplier payments and a paginated supplier liability ledger. The order API requires the product unit version observed by the caller, and the saved order preserves that conversion. Owner-confirmed invoice lines post stock and cost, which are also the source of receipt liabilities. Confirmed zero-cost lines increase stock with zero liability. Payment rows represent recorded money out and allocate to specific receipts. They do not create operating expenses. Migration `0008_purchasing_receiving` adds append-only records and unique accepted invoice-line effects.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_purchasing.py backend/tests/test_catalog.py backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-purchasing-targeted` | 36 passed in 8.73s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-purchasing-final` | **158 passed in 63.79s**, zero failures/skips. Includes mixed and partial receipts, unresolved evidence, exact units, stale catalog snapshots, foreign supplier denial, duplicate invoice effects, retry/rollback, racing payments, and schema checks. |
| `./backend/.venv/Scripts/ruff.exe check backend`, `./backend/.venv/Scripts/ruff.exe format --check backend`, and `git diff --check` | Passed. |

Verified on disposable SQLite. The developer database and real environment files were left untouched. Invoice confirmation is an authenticated owner action. Invoice file ingestion, supplier returns, order cancellation, inventory issues and cost-of-goods posting remain future work. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: approval for itemized sales and settlement, including tender, discounts, stock relief and receivable rules.

## Itemized sales and settlement contract review — 18 December 2026

The owner approved starting this phase. Reviewed purchase receipts and the stock journal, catalog price and unit versions, the customer FIFO ledger, daily reports and the build specification. No itemized sale, stock issue, invoice tender or sales-mode activation currently exists. The following proposed rules affect financial behavior and need owner approval.

1. **Pricing and discount.** Treat the configured catalog price as paisa per base unit and snapshot it on the invoice. Reject missing prices and stale product versions. Calculate exact quantity times price, round each line half-up to integer paisa, then distribute the invoice discount proportionally by largest remainder using invoice line order to break ties. Require a positive final invoice total. Price overrides, separate tax/freight and zero-total invoices are outside the initial contract.
2. **Payment and receivable.** Allow one or more distinct owner-recorded methods from cash, bKash, Nagad and bank. Record actual net amounts received, with no excess tender, cash change or advances. The remainder becomes an invoice-linked obligation and requires an active customer. Later collections use the existing oldest-first allocation, including legacy opening dues. The sale recognizes full net revenue once. Its invoice-linked due and later collections do not add revenue again.
3. **Stock and cost.** Use exact base-unit quantities and reject sales above available stock. Deduct stock and allocate cost at the current moving weighted average, rounded half-up to paisa. Allocate the remaining cost on depletion and preserve the resulting invoice cost snapshot. Invoice, stock issue, payment and customer due commit atomically. Returns and invoice corrections keep their own approval gate.
4. **Dhaka cutover.** Require owner confirmation and a future Dhaka business date for the one-way switch to itemized sales. From that date the manual cash-total and manual credit-sale posting routes reject new sales. Reports use aggregate sources before cutover and itemized invoices from cutover. Legacy sale corrections remain tied to their original dates.

No backend files or migration changed during this review. The latest executable verification remains 158 passed.

## Backend part 11: itemized sales and settlement — 18 December 2026

The owner approved catalog pricing and discounts, mixed tenders, FIFO allocation, weighted-average valuation and the Dhaka cutover. Added cutover scheduling, invoice checkout and invoice detail. The sale commits its invoice, stock issue and original costs, tender, invoice-linked customer receivable and saved response together. Checkout validates the product version and available stock. Daily reports switch from aggregate entries to invoice revenue on the activation date. Ledger entry detail and CSV identify invoice-linked dues by source.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_setup.py backend/tests/test_health.py backend/tests/test_purchasing.py backend/tests/test_reports.py --maxfail=1 --tb=short --basetemp .local/pytest-sales-regression` | 36 passed in 43.45s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_sales.py backend/tests/test_reports.py --maxfail=1 --tb=short --basetemp .local/pytest-sales-report-join` | 9 passed in 28.51s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-sales-final` | **162 passed in 199.18s**, zero failures/skips. Includes Dhaka cutover, stock and cost depletion, discounts, mixed payment, FIFO due, rollback, last-unit concurrency, and reporting/export. |
| `./backend/.venv/Scripts/ruff.exe check backend`, `./backend/.venv/Scripts/ruff.exe format --check backend`, and `git diff --check` | Passed. |

The first full run exposed an ambiguous report join after adding CSV source IDs. The explicit ledger join fixed the failure, and both the focused and final full runs passed. Migration `0009_itemized_sales` was verified on disposable SQLite. The developer database and real environment files were left untouched. Returns, source invoice corrections and PostgreSQL verification remain pending. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: owner approval for returns and source invoice corrections, including refund, stock condition, allocation and original-cost rules.

## Returns and source invoice corrections contract review — 18 December 2026

The owner approved starting this phase. Reviewed the sales invoices and tender records, the FIFO customer ledger, receipt liabilities, stock position and readiness issues R08 and R10. The existing code preserves original invoice and stock costs but has no return or source invoice adjustment routes. The following material posting rules need approval.

1. **Customer returns.** Reference the original sale line and specify quantity and condition per returned line. Use original sale units and cumulative net value after discount; the last portion receives any remaining paisa. Reduce only the unpaid balance on that invoice first. Record an actual refund for the remainder, with an explicit amount, payment method and owner confirmation. No store credit or reduction of another invoice's debt.
2. **Returned stock.** Return sellable goods to stock at the original allocated cost, prorated with the same cumulative rounding rule. For damaged goods, record receipt and disposal atomically, leave sellable stock unchanged, and record the original allocated cost as a separate non-cash loss. Cap total returns at original sold quantities and reject duplicate or excessive claims.
3. **Supplier returns.** Reference an accepted purchase receipt line and cap returned quantity by the original line and currently available stock. Use the original net receipt value for settlement. Credit that receipt's remaining payable first, then require confirmation of any actual supplier refund. Remove stock at current moving-average cost and record the difference between carrying cost and supplier credit/refund separately as valuation variance.
4. **Invoice corrections.** Allow source-invoice price and discount changes while no return has posted against that invoice. Preserve original invoice rows and stock issues. A decrease follows the same invoice-only due reduction and verified refund rule. An increase requires actual incremental tender or a named active customer's linked due. To change products or quantities, use a return and a replacement sale. All writes require the current Dhaka date, expected source version, a reason and a shop-scoped idempotency key.

No backend files or migration changed during this review. The latest executable verification remains 162 passed.

## Backend part 12: returns and source invoice corrections — 18 December 2026

The owner approved customer and supplier returns and source invoice corrections. The customer return applies to the original invoice's open dues first and records only a confirmed refund backed by actual payment. Partial returns allocate original cost and net price cumulatively. Sellable stock is restored at original cost, and damaged receipt and disposal are recorded together with a separate loss. Supplier returns credit the original receipt, record confirmed incoming refunds and measure variance against current weighted-average cost. Source price and discount adjustments retain the original invoice and stock issue. Invoice detail shows changes, and daily reports include sale revenue/cost reversals and refunds on their posting dates. Historical ledger corrections that would alter collection allocations backing a refund are blocked.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_setup.py backend/tests/test_health.py backend/tests/test_sales.py backend/tests/test_purchasing.py backend/tests/test_corrections.py --maxfail=1 --tb=short --basetemp .local/pytest-returns-regression` | 40 passed in 42.11s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_returns.py --maxfail=1 --tb=short --basetemp .local/pytest-returns-contract-final` | 5 passed in 17.32s before the final audit and fully paid receipt assertions. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-returns-final` | **167 passed in 168.36s**, zero failures/skips. Includes partial return rounding, stock condition, supplier variance, source corrections, historical allocation dependency, concurrency, rollback, and migration checks. |
| `./backend/.venv/Scripts/ruff.exe check backend`, `./backend/.venv/Scripts/ruff.exe format --check backend`, and `git diff --check` | Passed. |

An early targeted run found missing test fixture imports. They were corrected before the passing targeted and full runs. Migration `0010_returns_corrections` was verified on disposable SQLite. The developer database and credential-bearing environment files were left untouched. Refunds and incrementally collected amounts are owner-confirmed records. No payment provider was called. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: owner approval for inventory adjustments and stock history, including opening stock, counting, damage and unknown valuation rules.

## Inventory adjustments and stock history contract review — 18 December 2026

The owner approved starting this phase. The current stock position combines purchase receipts, sales, customer returns and supplier returns. It assumes known carrying cost, and the three inventory API routes are pending. The following posting rules need approval before changing quantities or valuation.

1. **Opening stock.** Allow one positive opening quantity per product before any stock movement. Record the confirmed total value in paisa when known. Omitted value means unknown, while explicit zero means confirmed zero value.
2. **Physical counts.** The entered quantity is the physical stock observed, including an explicit zero. Use the current stock version and Dhaka business date to reject stale submissions. Record the difference and its reason. A matching count records the observation without a quantity movement. Surpluses use a confirmed value when available and otherwise have unknown cost. Shortages reduce stock and record a separate non-cash loss at carrying cost where known.
3. **Damage.** Record the positive quantity removed and the reason. Refuse removal above sellable stock. Damage carries a separate non-cash loss, with unknown valuation shown as incomplete.
4. **Mixed valuation.** Keep known-cost and unknown-cost quantities separate. For unassigned sales, count shortages and damage, consume the unknown-cost quantity first and report cost as partial whenever the movement includes unknown stock. Use moving weighted-average cost for the known portion. Customer returns restore the original known/unknown mix. A supplier return linked to a verified-cost receipt requires enough known-cost stock, so the valuation variance can be calculated.

The read endpoints will show current quantities, cost coverage, remaining purchase orders and source-linked movement history. No backend code or schema changed. The most recent executable verification remains 167 passed.

## Backend part 13: inventory adjustments and stock history — 18 December 2026

The owner approved opening stock, physical counts, damage and the treatment of unknown costs. Added current stock summary, source-linked movement history and append-only inventory adjustments. Summary and receiving, checkout and returns use the same signed stock history. Positive adjustments preserve known value or unknown quantity. Unassigned issues use unknown-cost quantities first, while supplier returns require known-cost stock. Returns restore the historical cost mix cumulatively at the product precision. Reports expose the known component and leave total cost incomplete where unknown stock participates.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_setup.py backend/tests/test_sales.py backend/tests/test_returns.py --maxfail=1 --tb=short --basetemp .local/pytest-stock-regression` | 22 passed in 27.41s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_inventory.py --maxfail=1 --tb=short --basetemp .local/pytest-stock-contract` | 3 passed in 3.49s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-stock-full` | **170 passed in 63.04s**, zero failures or skips. |
| `./backend/.venv/Scripts/ruff.exe check backend`, `./backend/.venv/Scripts/ruff.exe format --check backend`, and `git diff --check` | Passed. |

Migration `0011_inventory_adjustments` was verified on disposable SQLite. Existing cost snapshots are treated as known because earlier sale routes accepted only known-cost receipts. Stock summaries rebuild from the journal in the current snapshot. Large-journal performance and PostgreSQL parity were outside verification. The developer database and real environment files were left untouched. Changes remain uncommitted on `feat/verified-signup-login`.

Next dependency: approval for private import and evidence ingestion and decisions on allowed formats, size, storage and access.

## Private import and evidence ingestion contract review — 18 December 2026

The owner approved starting the phase. Reviewed R13/R14, the import contracts, and existing authentication and shop isolation. No import storage or upload handlers currently exist. The proposal below defines the local intake and access policy for owner approval.

1. Accept PDF, PNG, JPEG, UTF-8 CSV and macro-free XLSX. Validate the actual format and reject malformed or encrypted files and spreadsheets containing macros or external links. Treat formulas as inert evidence. Limit one file to 10 MiB. Limit documents to 50 PDF pages or 20 megapixels per image, and tabular files to 100,000 rows. Cap XLSX expanded content at 100 MiB. A session can hold up to 25 files and 100 MiB.
2. Store originals outside SQLite in a private local directory with generated names. Record checksums and evidence metadata in SQLite. Within the same session, identify an identical upload and return its existing file reference. Authorize every status and download request against the owner's shop and import session. Provide downloads as attachments without public links or inline rendering.
3. This phase creates and reads staging sessions, attaches originals, and allows authenticated retrieval. No financial or stock postings, extraction workers, OCR providers or external transfers. Use synthetic files locally. Production retention, deletion, regional storage, and OCR consent remain separate decisions.

No backend code or schema changed in this contract review. The latest full-suite result remains 170 passed.

## Backend part 14: private import and evidence staging — 18 December 2026

The owner approved the local intake and access policy. Added session creation and status, multipart upload and authenticated original download. Originals use generated paths in private storage and immutable SQLite metadata. Intake validates formats and resource limits. The service deduplicates an identical file within its own session, checks downloads against the saved SHA-256 and rechecks owner authorization. Session and file staging have no financial effects.

| Command from the repository root | Result |
|---|---|
| `uv add 'python-multipart>=0.0.22,<1' 'pillow>=12,<13' 'pypdf>=6,<8' 'defusedxml>=0.7,<1'` with `UV_PROJECT_ENVIRONMENT=backend/.venv` | Resolved and installed four locked dependencies after sandboxed network access failed and authorized PyPI access succeeded. |
| `uv export --locked --no-dev --no-emit-project --format requirements.txt --output-file requirements.txt --offline` and `uv lock --check --offline` with `UV_CACHE_DIR=.local/uv-cache` | Passed. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_evidence.py backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-evidence-targeted` | 31 passed in 13.26s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-evidence-final` | **174 passed in 158.89s**, zero failures or skips. The previous full run stopped with Mailpit offline. Restarting Mailpit on loopback resolved it. |
| `./backend/.venv/Scripts/ruff.exe check backend`, `./backend/.venv/Scripts/ruff.exe format --check backend`, and `git diff --check` | Passed. |

Migration `0012_private_evidence` was verified on disposable SQLite. The developer database and credential-bearing environment files were untouched. Abrupt termination before SQLite commit can leave an uncatalogued file on disk. No API route can retrieve it. Extraction, OCR, financial posting and production storage verification remain pending. Changes are uncommitted.

Next dependency: approval for durable extraction jobs and worker recovery, including the parser and OCR policy.

## Durable extraction and worker recovery contract review — 18 December 2026

The owner approved starting the phase. Reviewed the private original store, authenticated session routes and readiness items R13/R14. No extraction worker or job table exists. The following parser and lifecycle policies need owner approval before implementation.

1. Extract CSV and XLSX rows and selectable PDF text locally. Preserve row, sheet or page locators and parser version. Treat formulas and extracted text as inert evidence. Images and scanned pages without usable text remain marked as needing OCR. No external transfer or OCR provider is included.
2. Enqueue one task per file in SQLite. A repeated request for the same session, file set and parser version returns the existing job. Commit each file's output and terminal state together. A two-minute lease renewed every 30 seconds allows another worker to recover interrupted work. Permit three total attempts for transient failures or expired leases. Invalid evidence fails without retries.
3. Owner cancellation stops queued work and blocks in-flight work from publishing after cancellation commits. Completed file results remain available for later review. The worker records extraction evidence only, with no financial or stock posting.

No backend code or schema changed in this review. The latest full-suite result remains 174 passed.

Final publication-scope review: repository-configured `git diff --check` passed; 26 modified/new source/docs files inspected for whitespace and high-confidence credential patterns, and existing locked package versions preserved. `git check-ignore` confirms real .env, environments, database/backup files, Mailpit binary/messages and test artifacts are excluded. An earlier command-local `core.autocrlf=false` override misclassified Windows CRLF as trailing whitespace; the normal repository configuration passes and no Git configuration was changed. No remaining failing check is known.

## Durable local extraction and worker recovery — 18 December 2026

The owner approved the local parser, lease and cancellation policies. Added three owner-authenticated operations (analyze, cancel and read raw records), a durable SQLite queue and a standalone worker. CSV, XLSX and selectable PDF content retain source locators. Images and textless PDF pages are flagged for OCR. File output and terminal task state commit together. Synthetic tests cover worker recovery, stale leases, cancellation and retry after a failed transaction. The endpoint tracker has 53 implemented and 18 pending operations.

| Command from the repository root | Result |
|---|---|
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_evidence.py backend/tests/test_setup.py backend/tests/test_health.py --maxfail=1 --tb=short --basetemp .local/pytest-extraction-schema` | 31 passed in 15.54s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q backend/tests/test_extraction.py --maxfail=1 --tb=short --basetemp .local/pytest-extraction-confirm` | 5 passed in 15.13s. |
| `./backend/.venv/Scripts/python.exe -m pytest -q --mailpit --maxfail=1 --tb=short --basetemp .local/pytest-extraction-full` | **179 passed in 186.31s**, zero failures or skips. |
| `./backend/.venv/Scripts/ruff.exe check backend`, `./backend/.venv/Scripts/ruff.exe format --check backend` and `git diff --check` | Passed. |

Verified migration `0013_durable_extraction` on disposable SQLite files. The developer database and credential-bearing environment files were untouched. The worker saves evidence only. OCR and financial imports are pending. PostgreSQL parity remains unverified. Changes are uncommitted on `feat/verified-signup-login` at `b13dc13ef9e3048389c57991f4bb953c86c3943b`.

Next dependency: explicit approval for extracted record review and reconciliation.

## Extracted record review contract — 18 December 2026

The owner authorized the next backend part and waived a separate start confirmation. Reviewed the extraction record model, list endpoint, worker tests and import requirements. The backend currently stores immutable raw records identified internally by task and ordinal. The list returns source provenance and raw content. The planned correction and decision endpoints have no implementation.

The specification defines versioned corrections and eligibility decisions. The allowed corrections and the decision that makes a record eligible for planning still need a product rule. For a first release, the proposed contract is to preserve the original content, append owner corrections to a versioned candidate, and require an explicit owner decision before the candidate can enter a posting plan. Archive would exclude the candidate. A later correction would clear its eligibility until the owner reviews the new version. Approval, balance changes and posting would remain separate operations.

Before implementing, confirm whether the first release should review customer-ledger candidates only or include supplier, inventory and sales candidates. Implement the agreed candidate schema and versioned correction and decision routes, extend the existing record list, then verify stale versions, tenant isolation and correction after a decision on SQLite. No source code, migration or test change was made during this contract review. The verified baseline remains 179 tests passed.
