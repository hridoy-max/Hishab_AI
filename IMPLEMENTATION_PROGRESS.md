# HishabAI implementation progress

**Current snapshot: 2 December 2026.** Historical task logs below retain their original dates. Use [the build spec](HishabAI_Build_Spec.md) for requirements, [README](README.md) for setup and [AGENTS.md](AGENTS.md) for work rules.

## Evidence and current state

The owner authorized the Universal Guide's flat backend environment and a stop after setup. This supersedes the earlier proposed nested app/services/repositories structure. Setup implementation is complete. The owner subsequently approved incremental backend development with a mandatory permission gate after every part. Public health and the password/session security foundation are implemented. The owner selected app-managed authentication and explicitly deferred email-verified signup to a later approved phase. The committed baseline is f691a99ec2f4ccb214c6934a468c3ef6a81cd321; the authentication foundation is on feat/auth-foundation, now authorized for commit and push (see publication checkpoint below). Shop/accounting features remain pending.

- [x] Owner explicitly confirmed this is a new project with only a uv environment prepared.
- [x] Read all four supplied documents, the manifest and greeting script; inspected repository files and Git status before edits.
- [x] Git baseline f691a99ec2f4ccb214c6934a468c3ef6a81cd321 preserves initial remote commit 31a2a124d08cd16a84fa62bfd68c3e85a24d4b92. The working tree was clean before this authentication phase. Historical no-commit statements below describe earlier tasks.
- [x] Verified existing init/ environment: Python 3.11.15, SQLite 3.50.4; uv 0.11.8.
- [x] Phase 0 repository inspection. Initially no backend application existed. The environment setup below now supplies app/config/database files, Alembic infrastructure and setup tests; the first subsequent part adds only public health endpoints.
- [~] Phase 1 contract reconciliation. Product invariants are substantial; identity and module-specific contracts remain open below.
- [x] Phase 2 environment setup. Created and verified the flat backend environment, local .venv/.env/.local, shared ORM metadata, Alembic environment and 13 setup tests. This is not feature or full-backend completion.
- [~] Phase 3 backend modules: health and password/session foundation complete; verified signup/public login/recovery/refresh, shops, posting, catalog, inventory, imports, assistant, reports and remaining operations pending. Stop for owner permission before the next part.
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
| R01 - identity/shop | Owner chose app-managed authentication on 2 December. Passwords, opaque sessions, /me and device/global logout are implemented and tested. | Email delivery, verified signup, public login throttling, recovery and refresh contracts remain pending the next phase. Shops remain separate future work. |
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
| Database infrastructure | Shared metadata, foreign keys, User/AuthSession and 0001_identity migration verified on isolated SQLite; auth issuance/revocation use writer reservation. Developer database not migrated. | Shop/accounting migrations, financial transaction adapter, audit and idempotency remain pending. |
| PostgreSQL parity / Supabase | No connection or deployment performed. | Later approved isolated parity/rehearsal environment. |
| Setup, health and auth tests | Current full backend suite: 66 passed, zero failures/skips. Includes unit, file-backed SQLite/migration, HTTP/OpenAPI and auth security cases. Coverage was not remeasured; the historical 99% figure does not describe current code. | Public auth lifecycle, shop/business, worker and PostgreSQL suites remain future work. |
| Frontend / E2E | Not started; approval pending. | Backend completion report, explicit approval, then integration tests. |

## Endpoint tracker

Each row corresponds to the planned inventory. Paths are relative to /api/v1 except /health/*. App-managed authentication is selected; additional public authentication lifecycle endpoints await their approved phase. Retain both expected and observed routes on audit and record discrepancies.

| Method | Endpoint | Purpose | Implementation | Test Status |
|---|---|---|---|---|
| GET | `/health/live` | Process liveness | Implemented | Passed |
| GET | `/health/ready` | Schema readiness | Implemented | Passed |
| GET | `/me` | Verified identity; shop=null, capabilities=[] until shop phase | Implemented | Passed |
| POST | `/auth/logout` | Revoke current device session | Implemented | Passed |
| POST | `/auth/logout-all` | Revoke current owner sessions | Implemented | Passed |
| POST | `/shops` | Bootstrap shop | Not implemented | Not run |
| GET | `/customers` | Find customers | Not implemented | Not run |
| POST | `/customers` | Create customer and optional opening | Not implemented | Not run |
| GET | `/customers/{id}` | Read customer details | Not implemented | Not run |
| PATCH | `/customers/{id}` | Edit or archive customer | Not implemented | Not run |
| GET | `/customers/{id}/ledger` | Read full due and paged history | Not implemented | Not run |
| POST | `/entries` | Book manual financial entry | Not implemented | Not run |
| GET | `/entries` | Filter audit list | Not implemented | Not run |
| GET | `/entries/{id}` | Trace a posting | Not implemented | Not run |
| POST | `/entries/{id}/revisions` | Amend or void | Not implemented | Not run |
| POST | `/correction-plans` | Preview dependent correction | Not implemented | Not run |
| POST | `/correction-plans/{id}/commit` | Confirm correction group | Not implemented | Not run |
| POST | `/customers/{id}/writeoffs` | Forgive part of unpaid debt | Not implemented | Not run |
| GET | `/reports/daily` | Daily operating report | Not implemented | Not run |
| GET | `/reports/outstanding` | Total positive dues | Not implemented | Not run |
| GET | `/exports/entries.csv` | Download filtered entries | Not implemented | Not run |
| GET | `/products` | Browse catalog | Not implemented | Not run |
| POST | `/products` | Add product and units | Not implemented | Not run |
| GET | `/suppliers` | Browse suppliers | Not implemented | Not run |
| POST | `/suppliers` | Create supplier | Not implemented | Not run |
| POST | `/purchases` | Create purchase order | Not implemented | Not run |
| POST | `/purchases/{id}/receive` | Receive against order | Not implemented | Not run |
| POST | `/supplier-payments` | Settle supplier payable | Not implemented | Not run |
| GET | `/suppliers/{id}/ledger` | Supplier balance and history | Not implemented | Not run |
| POST | `/sales` | Post itemized invoice | Not implemented | Not run |
| POST | `/sales/{id}/returns` | Return sold items | Not implemented | Not run |
| POST | `/sales/{id}/adjustments` | Correct source invoice | Not implemented | Not run |
| POST | `/shop/sales-mode/activate` | Switch recording mode | Not implemented | Not run |
| GET | `/inventory/summary` | Read current inventory | Not implemented | Not run |
| GET | `/inventory/products/{id}/movements` | Trace stock history | Not implemented | Not run |
| PATCH | `/products/{id}/reorder-settings` | Set planning assumptions | Not implemented | Not run |
| POST | `/migration/sessions` | Start a private import | Not implemented | Not run |
| POST | `/migration/sessions/{id}/files` | Attach evidence | Not implemented | Not run |
| POST | `/migration/sessions/{id}/analyze` | Queue extraction | Not implemented | Not run |
| GET | `/migration/sessions/{id}` | Poll session progress | Not implemented | Not run |
| GET | `/migration/sessions/{id}/records` | Inspect extracted candidates | Not implemented | Not run |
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
| POST | `/purchase-receipts/{id}/returns` | Return purchased goods | Not implemented | Not run |
| POST | `/inventory/adjustments` | Open stock, count or register damage | Not implemented | Not run |
| PUT | `/shop/day-coverage/{date}` | Confirm recording completeness | Not implemented | Not run |
| POST | `/migration/sessions/{id}/cancel` | Stop pending work | Not implemented | Not run |
| GET | `/migration/sessions/{id}/files/{file_id}` | Inspect original evidence | Not implemented | Not run |
| GET | `/sales/{id}` | Inspect original invoice for return | Not implemented | Not run |
| GET | `/products/{id}` | Inspect product and units | Not implemented | Not run |
| PATCH | `/products/{id}` | Edit master data or archive | Not implemented | Not run |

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

1. Stop now and ask the owner for permission for the next backend phase.
2. Proposed next phase: email-verified signup and public login. Resolve email delivery and define verification/token delivery and login throttling before exposing these routes. Plan recovery/refresh lifecycle explicitly; no external identity provider is needed.
3. Shop creation and actual business capabilities remain a later approved part; no accounting feature can run without verified identity and ownership enforcement.
4. Preserve full-backend completion, frontend approval and separate PostgreSQL migration gates. Password/session foundation is not complete authentication or backend completion.
