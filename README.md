# HishabAI developer guide

The backend supports **signup, Mailpit email verification and resend, login, password recovery, session refresh, identity inspection and logout**, plus public health checks. An authenticated owner can create a single shop and see it in /me. Customer ledger and manual posting are implemented. Entry revisions and dependent correction plans are implemented. Daily and outstanding reports and entry CSV export are implemented. Follow the [Universal Guide](Universal_Backend_Architecture_Guide_for_Codex.md), [Build Spec](HishabAI_Build_Spec.md), [progress tracker](IMPLEMENTATION_PROGRESS.md) and [AGENTS.md](AGENTS.md).

## Current local services

- API / Swagger: http://127.0.0.1:8001/docs
- OpenAPI: http://127.0.0.1:8001/openapi.json
- Mailpit inbox: http://127.0.0.1:8025
- Mailpit SMTP: 127.0.0.1:1025 (local capture only; no forwarding configured)

The local API and worker were started on 18 December 2026. The developer database was backed up and upgraded from `0002_signup` to `0023_customer_writeoffs`. The test suite upgrades isolated SQLite files.

## Try the complete flow

1. Open Swagger and execute `POST /api/v1/auth/signup` with an email address and a new password of 6-8 characters (letters, numbers and symbols are allowed). For local testing, use a synthetic address such as `owner@example.com`. Response: 202, verification pending. No token is returned here.
2. Open Mailpit, select your verification message and click **Verify email**. On the backend confirmation page, press the Bengali verification button. Successful confirmation displays that you can now log in. Merely fetching the link does not verify the account.
3. Execute `POST /api/v1/auth/login` with the same email/password. Copy `access_token` from the 200 response.
4. In Swagger, click **Authorize** and paste only that token (Swagger adds Bearer). Try `GET /api/v1/me`.
5. Execute `POST /api/v1/auth/logout` or `/api/v1/auth/logout-all`. The revoked token will then receive 401.

For another email, execute `POST /api/v1/auth/resend-verification` with `{ "email": "owner@example.com" }`. Signup and resend share a quota. Only the latest verification link works. Links expire after 15 minutes. Expired pending requests can be resent for up to 24 hours after expiry; after that, sign up again. Repeating signup replaces the pending password and link, but never changes a verified account. Verification does not log the user in automatically.

The email link carries its credential in a URL fragment, which is not sent in the GET request. The confirmation page removes that fragment from browser history and sends the token only in a JSON POST after confirmation. Do not paste tokens into URL query parameters, logs or source control. Mailpit is a local development simulator, not proof of control of a real-world inbox; use synthetic accounts only during development.

## Implemented endpoints

| Method | Path | Behavior |
|---|---|---|
| GET | `/health/live` | Public, 200, no DB query. |
| GET | `/health/ready` | Public, 200 when connectivity/FKs/migration heads match; otherwise 503. |
| POST | `/api/v1/auth/signup` | Public JSON email/password; 202 generic response, sends verification if eligible. |
| POST | `/api/v1/auth/resend-verification` | Public JSON email; 202 generic response; rotates pending token without changing password. |
| POST | `/api/v1/auth/verify-email` | Public JSON verification_token; 200 verified, or 400 invalid/expired/used token. |
| POST | `/api/v1/auth/login` | Public JSON email/password; 200 access and refresh credentials, or generic 401. |
| POST | `/api/v1/auth/forgot-password` | Public JSON email; returns a generic 202. |
| POST | `/api/v1/auth/reset-password` | Reset token and new password; 204 and all sessions revoked. |
| POST | `/api/v1/auth/refresh` | Refresh token; returns a rotated access and refresh pair. |
| GET | `/auth/reset-password` | Backend reset document for emailed links; excluded from OpenAPI. |
| GET | `/api/v1/me` | Verified active Bearer session; user_id, own shop or null, capabilities=[]. |
| POST | `/api/v1/shops` | Authenticated JSON name and UUID Idempotency-Key; 201 with shop details. |
| POST | `/api/v1/auth/logout` | Revoke current session; 204. |
| POST | `/api/v1/auth/logout-all` | Revoke own sessions across devices and concurrent issuance; 204. |
| GET | `/auth/verify-email` | Public backend confirmation document for email links; excluded from API OpenAPI. |

Protected endpoints reject missing, invalid, unverified, disabled, expired or revoked identities. No seed/bypass exists. The current capability list is empty. API responses are non-cacheable; errors include a stable code, Bengali message and generated request ID. JSON auth bodies are limited to 8 KiB and reject extra fields. Additional errors: 413 too large, 415 non-JSON, 422 invalid input, 429 with Retry-After, 503 DB/email unavailable, generic 500.

## Architecture and dependencies

`backend/app.py` owns app creation/middleware/error mapping; `config.py` owns settings; `database.py` owns shared SQLAlchemy Base/engine/sessions; `table.py` owns User, AuthSession, PendingSignup and AuthRateLimit. `schemas.py` validates requests and safe responses. `auth/auth.py` remains the shared password/session implementation. `auth/registration.py` owns signup/verification/login transactions and throttling; `auth/delivery.py` implements configurable SMTP; `auth/http.py` bounds public auth request bodies. `routers/identity.py` wires public and protected routes and the small backend verification response. The React and TypeScript frontend lives in `frontend/`. See [frontend setup](frontend/README.md) for the Vite server and local API connection.

Root `pyproject.toml` and `uv.lock` are authoritative. Use uv only. `requirements.txt` is generated with hashes, not hand-maintained. Active Python environment: `backend/.venv`; original `init/` and root greeting-only `main.py` are preserved. New email validation uses email-validator 2.4.0 and dnspython 2.9.2, with deliverability/DNS checks disabled. SMTP uses Python's standard library. Existing locked versions are preserved.

## Install / restore

From the repository root in PowerShell:

```powershell
$env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) 'backend/.venv'
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
uv sync --locked
```

Only if missing, create `backend/.env` from `backend/.env.example`. Never overwrite a real environment file. Only `backend/.env` is loaded; process environment variables take precedence. Database URLs remain local file-backed SQLite, with backend-relative paths and separate development/test files. There is no hosted PostgreSQL connection.

## Mailpit and configuration

Mailpit v1.34.1 was downloaded from the [official release](https://github.com/axllent/mailpit/releases/tag/v1.34.1) to the ignored `.local/mailpit-v1.34.1/` folder. The Windows amd64 archive SHA-256 was verified against the release asset digest: `6a562cb4d37d5806fa024e0614de7513e0b132934d47bd9b249bed1ff31eced3`. On a fresh machine, download/extract that official binary, or use the official Docker image with loopback-only port mappings. [Mailpit installation documentation](https://mailpit.axllent.org/docs/install/).

Start Mailpit from the repository root (it is already running in the current session):

```powershell
.\.local\mailpit-v1.34.1\mailpit.exe --listen 127.0.0.1:8025 --smtp 127.0.0.1:1025 --database .local/mailpit-v1.34.1/messages.sqlite3 --disable-version-check --quiet
```

Never configure SMTP relay, forwarding or webhooks for this local inbox. Its database/messages are private, ignored artifacts. The example file contains safe settings; real SMTP credentials must be set privately by the operator, never pasted into chat or committed.

| Setting | Local default / meaning |
|---|---|
| DATABASE_URL | sqlite+pysqlite:///./.local/hishabai.sqlite3 |
| TEST_DATABASE_URL | sqlite+pysqlite:///./.local/hishabai-test.sqlite3 |
| APP_ENVIRONMENT | development; test is for explicit synthetic fixtures only |
| VERIFICATION_MAIL_MODE | disabled by default; mailpit for local capture; smtp for a real TLS provider |
| SMTP_HOST / SMTP_PORT | 127.0.0.1 / 1025 for Mailpit |
| SMTP_SECURITY | none for local Mailpit; starttls or tls required for real SMTP |
| SMTP_FROM_EMAIL | no-reply@example.com placeholder; set your verified sender for real SMTP |
| SMTP_USERNAME / SMTP_PASSWORD | Optional matching pair; unset for local Mailpit |
| PUBLIC_BASE_URL | http://127.0.0.1:8001 locally; trusted configured HTTPS origin for production |

Mailpit mode is forbidden in production and restricts API requests to loopback peers. Real SMTP requires TLS/STARTTLS with certificate verification; nonlocal verification URLs require HTTPS. Provider availability failures return a safe 503. Delivery occurs outside DB locks. A request committed before failed delivery remains pending; retry with resend. There is no background email worker or automatic retry claim in this phase.

## Run backend with Mailpit

Use a separate PowerShell terminal from `backend/` (current session already has this running):

```powershell
$env:APP_ENVIRONMENT = 'development'
$env:VERIFICATION_MAIL_MODE = 'mailpit'
$env:SMTP_HOST = '127.0.0.1'
$env:SMTP_PORT = '1025'
$env:SMTP_SECURITY = 'none'
$env:PUBLIC_BASE_URL = 'http://127.0.0.1:8001'
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8001 --no-proxy-headers
```

Real `.env` files were not modified; the running process received nonsecret overrides. Do not trust client-supplied forwarding headers. A later reverse-proxy deployment must define an explicit trusted-proxy policy before changing `--no-proxy-headers`.

## Migrations and verification

Alembic manages the schema. `0001_identity` creates identity/session tables, `0002_signup` adds pending signup and rate-limit tables, `0003_recovery_refresh` adds reset proofs and refresh credentials, `0004_shop_bootstrap` adds shops and bootstrap receipts, `0005_customer_ledger` adds customers and ledger storage, `0006_entry_corrections` adds revisions and correction plans, `0007_catalog_suppliers` adds products and supplier masters, `0008_purchasing_receiving` adds purchasing and supplier settlement, `0009_itemized_sales` adds itemized invoices and tenders, `0010_returns_corrections` adds returns and source invoice corrections, and `0011_inventory_adjustments` adds stock adjustments and cost coverage. Reconcile noncanonical legacy emails before applying `0002_signup`. Back up existing data before applying reviewed migrations. Downgrades on real data require separate approval.

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -q --mailpit --basetemp .local/pytest-check
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

`--mailpit` runs the localhost SMTP/API integration test and requires Mailpit on ports 1025/8025. Without it, pytest skips that integration case. Use a disposable directory for `--basetemp`. The purchase-order read checkpoint passed **196 tests with zero skips** in the main worktree. The local API exposes 73 OpenAPI operations.

Password hashes use Argon2id; opaque session and verification tokens are generated with 256 bits of randomness. Only digests are stored in application tables. Session expiry/revocation and ownership checks reuse the foundation. Email comparison uses normalized ASCII/IDNA addresses lowercased consistently, without stripping dots or plus tags. Rate limits persist in SQLite across processes and restarts: per 15 minutes, signup+resend allow 3 per email, 20 per peer, 100 global; login allows 10 per email, 50 per peer, 300 global; verification allows 10 per token, 50 per peer, 300 global. Successful and failed attempts consume limits. Production SMTP and PostgreSQL verification remain pending.

## Recover a password or refresh a session

1. Send an email address to `POST /api/v1/auth/forgot-password`. The API returns a generic 202. In Mailpit, open the reset email for your synthetic verified account and click **Reset password**.
2. Enter a new password of 6-8 characters on the backend reset page and submit it. The 15-minute link works once. A successful reset signs every device out. Log in with the new password.
3. To continue a login session, send its current `refresh_token` to `POST /api/v1/auth/refresh` and replace both credentials with the returned pair. Access tokens last up to 30 minutes and the entire session lasts up to 30 days from login. Serialize refresh calls per device. If a response is lost or a previously used refresh token is sent again, log in to establish a new session.

Apply migration `0003_recovery_refresh` using the upgrade command above before using these endpoints. Existing access-only sessions retain their original expiry and require a new login to get refresh credentials.

## Create your shop

After applying migration `0004_shop_bootstrap`, log in and send `POST /api/v1/shops` with your bearer access token, a UUID in the `Idempotency-Key` header, and a JSON body such as `{"name":"My shop"}`. The response includes the shop ID, name, BDT currency, and Asia/Dhaka time zone. `GET /api/v1/me` shows the shop for that account.

If the request result is uncertain, retry with the same key and name. A successful replay returns the original 201 with `Idempotent-Replay: true`. A different name with the same key returns `KEY_REUSED`. A new key after the shop exists returns `SHOP_EXISTS`.

## Customer ledger and posting

Upgrade to migration `0005_customer_ledger` and sign in as an owner with a shop. Create a customer with `POST /api/v1/customers`. For a positive opening due, supply `opening_due_paisa` and today's Dhaka date in `expected_business_date`. Omit the amount or use zero to create a customer without an opening entry.

Post a credit sale, collection, adjustment, cash sales total or expense through `POST /api/v1/entries`. Use integer paisa and the current Dhaka business date. Customer postings require the customer ID. The two POST routes require a UUID `Idempotency-Key` header. Retry an uncertain submission with the same key and body.

`GET /api/v1/customers/{customer_id}/ledger` returns the customer's full balance plus paginated entries. `GET /api/v1/entries` filters history by date range, kind or customer. A local server restart invalidates page cursors. Refresh the first page to continue.

## Correct a posted entry

Apply migration `0006_entry_corrections` before using these routes. Each POST requires a bearer token and a UUID `Idempotency-Key`.

1. Send `POST /api/v1/entries/{entry_id}/revisions` with `expected_version`, `action` and `reason`. An `amend` also requires `amount_paisa`. A `void` leaves the original entry in the audit history.
2. For a dependent change, send `POST /api/v1/correction-plans` with `affected_ids`, `actions` (each with `entry_id` and the requested change), `expected_versions` keyed by entry ID, and a `reason`. Review the returned entry, allocation, and balance changes.
3. Confirm the plan with `POST /api/v1/correction-plans/{plan_id}/commit`, passing the preview hash as `expected_hash` and the same `expected_versions`. If the plan becomes stale, preview the changes again. For an uncertain result, retry the exact commit with its original key.

## Reports and CSV export

All three endpoints require the owner's bearer token.

- `GET /api/v1/reports/daily?date=YYYY-MM-DD` returns daily totals and counts by entry kind. Omit `date` for the current Dhaka business day. A missing cash total is null, and a recorded zero is 0.
- `GET /api/v1/reports/outstanding` returns all positive dues as a shop-wide total and a paginated customer list. Pass `next_cursor` as `cursor` for the next page. If the report changes between pages, the API returns `REPORT_CHANGED` and the list can be restarted.
- `GET /api/v1/exports/entries.csv?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD` downloads up to 31 inclusive days of entry history with original and effective values and void status.

These endpoints use the ledger from migration `0006_entry_corrections` and require no new migration.

## Product catalog and suppliers

Apply migration `0007_catalog_suppliers` to use the catalog routes. `POST /api/v1/products` takes a UUID `Idempotency-Key`, a product name, a base unit, a precision, and a list of alternate units. For example, a product counted in pieces uses `"base_unit":"piece"`, `"precision":0` and an alternate unit such as `{"name":"box","base_quantity":"12","confirmed":true}`. Use an empty list for a product sold only in its base unit.

- `GET /api/v1/products` searches by name, SKU or barcode. `GET /api/v1/products/{product_id}` returns details.
- `PATCH /api/v1/products/{product_id}` takes `expected_version` and `changed_fields`. Changing conversions creates a new unit version. Set `archived` to true to hide a product from the default list.
- `POST /api/v1/suppliers` takes a UUID `Idempotency-Key` and a name, with optional label, phone, terms and lead time in days. `GET /api/v1/suppliers` lists and searches suppliers.

## Purchasing and supplier payments

Apply migration `0008_purchasing_receiving`. Each POST below requires the owner's bearer token and a UUID `Idempotency-Key`.

1. Send `POST /api/v1/purchases` with the supplier ID and order items. Each item uses the current product `unit_version`, the chosen unit, and a decimal-string quantity in that unit. Save the returned order line IDs and version.
2. Send `POST /api/v1/purchases/{order_id}/receive` with the expected version, current Dhaka business date, invoice reference and matched invoice lines. Supply the confirmed net line costs and the invoice and line confirmation flags described in the build spec. If a line stays pending, submit the corrected evidence with its returned `review_id` and the latest order version. For an uncertain result, replay the original request with its original key.
3. Send `POST /api/v1/supplier-payments` with the actual payment amount in paisa, payment method and allocations to the supplier's receipt IDs. `GET /api/v1/suppliers/{supplier_id}/ledger` shows receipt and payment history and the current payable.

Use `GET /api/v1/purchases` to reopen saved orders, with the returned `next_cursor` for the next page. `GET /api/v1/purchases/{order_id}` returns the current version, remaining quantities, product and supplier names, latest receipt summary and unresolved review lines. Use `next_review_cursor` as `review_cursor` to retrieve more reviews. Only the owner of the shop can read its purchase orders.

## Itemized sales and settlement

Apply migration `0009_itemized_sales`. Schedule a future Dhaka cutover with `POST /api/v1/shop/sales-mode/activate`, passing `effective_business_date`, `expected_version: 1` and `confirmed: true`. On and after that date, use `POST /api/v1/sales` instead of the manual cash and credit-sale entry types.

Each sale line takes a product ID, the current `expected_product_version`, the unit, and a decimal-string quantity. Supply the current Dhaka date, an optional invoice discount in paisa, and the `payment_split` of actual amounts received. Include a customer ID for any amount left unpaid. Both POST routes require a UUID `Idempotency-Key` and the owner's bearer token.

`GET /api/v1/sales/{sale_id}` returns the invoice, original quantities and costs, and the remaining invoice due. The daily report follows the scheduled cutover and shows itemized revenue, checkout tenders, and cost of goods from that date.

## Returns and source invoice corrections

Apply migration `0010_returns_corrections`. Each write requires the owner's bearer token, a UUID `Idempotency-Key`, the current Dhaka business date, a reason and the latest source version.

- `POST /api/v1/sales/{sale_id}/returns` takes original sale line IDs, quantities in the original sale unit, and a `sellable` or `damaged` condition per line. Any refund left after reducing this invoice's due must be confirmed using `refund` with `amount_paisa`, `method` and `confirmed: true`.
- `POST /api/v1/sales/{sale_id}/adjustments` accepts `changes.prices` and/or `changes.discount_paisa` before any return has posted. Each changed price specifies `original_line_id` and `base_unit_price_paisa`. The route accepts confirmed incremental payment or refund when applicable. Invoice detail shows the latest version and audit history.
- `POST /api/v1/purchase-receipts/{receipt_id}/returns` takes original receipt movement IDs in `original_line_id` and quantities in the original order unit. It credits the receipt's unpaid balance and records a confirmed supplier refund for any excess.

## Inventory adjustments and stock history

Apply migration `0011_inventory_adjustments`. Use `GET /api/v1/inventory/summary` for current sellable stock, stock version, cost coverage and remaining ordered quantity. Use `GET /api/v1/inventory/products/{product_id}/movements` for chronological source references and adjustment history, newest first.

`POST /api/v1/inventory/adjustments` accepts `opening`, `count` and `damage`. Supply a UUID `Idempotency-Key`, the product ID, latest `stock_version` as `expected_version`, current `unit_version`, unit, decimal-string quantity, reason, and the current Dhaka `expected_business_date`. A count quantity is the observed total and may be zero. An opening or count surplus may include a confirmed `value_paisa`. Leave the field absent for unknown cost, or enter 0 for confirmed zero.

## Private import and evidence

Apply migration `0017_opening_import_batches`. `EVIDENCE_STORAGE_PATH` defaults to the ignored `backend/.local/evidence` directory. A relative override resolves against `backend/`. Keep this directory private to the backend account and back it up together with SQLite.

1. Send `POST /api/v1/migration/sessions` with an owner bearer token, a UUID `Idempotency-Key`, a purpose, `currency: "BDT"`, and `source_period` with `date_from` and `date_to`.
2. Upload one original to `POST /api/v1/migration/sessions/{session_id}/files` as multipart field `file`, with an optional `label`. Supported formats are PDF, PNG, JPEG, UTF-8 CSV and macro-free XLSX. An identical file in the same session returns the existing file ID.
3. View metadata and files using `GET /api/v1/migration/sessions/{session_id}`. Download an original using `GET /api/v1/migration/sessions/{session_id}/files/{file_id}` with the same shop owner's bearer token.

Use synthetic originals during local development. The database is the index for private downloads. If a process or machine stops during an upload, an uncatalogued local file can remain. The API serves only catalogued files and verifies their bytes before download.

### Local extraction worker

Run the worker from a separate PowerShell terminal with the API's database and storage configuration:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m extraction_worker
```

Use `--once` to process at most one queued customer opening, file extraction or shop export. Send `POST /api/v1/migration/sessions/{session_id}/analyze` with the selected `file_ids`. Poll session status for extraction progress. Read raw evidence through `GET /api/v1/migration/sessions/{session_id}/records`, optionally filtered by `job_id` or `file_id`. The worker extracts CSV and XLSX rows and selectable PDF text. Images and PDF pages with no selectable text are flagged for OCR.

To stop pending extraction, send `POST /api/v1/migration/sessions/{session_id}/cancel` with the current session `expected_version`, a `reason`, and a UUID `Idempotency-Key`. The session closes to additional uploads and extraction, and any previously saved records remain readable. All routes use the shop owner's bearer token.

### Customer ledger evidence review

Use the `record_id` and `version` from the records list to send `PATCH /api/v1/migration/sessions/{session_id}/records/{record_id}`. Provide `expected_version`, a `reason`, and `corrected_fields` containing the customer ID, current customer version as `mapping_version`, source business date, kind and integer amount in paisa.

Send `POST /api/v1/migration/sessions/{session_id}/decisions` with `records` containing each `record_id` and `expected_version`, a `reason`, and `decision` set to `eligible` or `archive`. A correction clears the earlier decision and retains the raw evidence. Review does not post ledger entries.

### Customer opening balance preview

Send `POST /api/v1/migration/sessions/{session_id}/plans` with the owner's bearer token and a UUID `Idempotency-Key`. Supply the current `expected_session_version`, `cutover_mode` set to `opening_only`, a `cutover_business_date` after the source period, and `source_coverage_confirmed: true` after checking the source. Use `decisions` to group current eligible records. Each group has a `records` list, with `record_id` and `expected_version` for each reference.

Group evidence only when it supports the same opening balance at the end of the source period. The response shows projected openings and blocking exceptions. The preview does not post to the ledger.

### Approve a customer opening preview

Send `POST /api/v1/migration/plans/{plan_id}/approve` with the owner's bearer token, the preview hash as `expected_hash`, and `confirmed: true`. The server checks current ledger activity, evidence and file integrity. Repeating approval for a still-current plan returns the original approval time. If the plan has changed, generate and review a new preview. Approval records the owner's decision. Posting remains a separate phase.

### Post approved customer openings

On the approved Dhaka cutover day, send `POST /api/v1/migration/sessions/{session_id}/commit` with the owner's bearer token, `plan_id` and `approved_hash`. Keep the local worker running. Submit the same request to see queued, posted, failed and canceled batches. Posted batches include their ledger entry ID. To stop queued batches, cancel the session. Existing ledger entries remain in place.

If the approved day has passed, prepare and approve a new preview for the remaining unposted openings. The worker flags customers who already have ledger entries.

### Reconcile customer opening imports

Call `GET /api/v1/migration/sessions/{session_id}/report` with the owner's bearer token. Use `plan_id` for one plan or `cursor` and `limit` to page through plans. Session totals cover all posted openings in the session. Each plan shows what was approved, what actually posted, what remains unposted and any later corrections to the posted openings. The report also includes current evidence review counts and references the original records and files.

## Shop day coverage

Send `PUT /api/v1/shop/day-coverage/{date}` with the owner's bearer token for a completed Dhaka business day. Use `open_status: "open"` with `recording_status` set to `complete`, `incomplete`, or `unknown`. Use `closed` with `not_applicable`, or `unknown` with `unknown`. Send `expected_version: 0` for the first confirmation. For corrections, use the version shown in `GET /api/v1/reports/daily?date=YYYY-MM-DD`.

A confirmed complete open day with no recorded sales is reported as zero. An unconfirmed day with no recorded sales remains unknown.

## Product performance

Call `GET /api/v1/reports/product-performance` with the owner's bearer token, a shop product's `product_id` and inclusive `date_from` and `date_to` in `YYYY-MM-DD` format. The range is at most 366 Dhaka business dates and can end today. The report shows itemized revenue after discounts, posted price changes and returns, alongside allocated costs and recording coverage. Gross profit requires complete recording and known costs. Gross margin also requires positive net revenue and is expressed in basis points. Damaged-return loss is shown separately.

## Product demand

Call `GET /api/v1/reports/demand` with the owner's bearer token, `product_id`, and inclusive `date_from` and `date_to`. The range is at most 366 Dhaka business dates and can end today. The report shows observed sales, stock exposure and whether each day is eligible for rolling demand. It publishes the last 28 days' observed mean only when 14 days are eligible. Historical baseline error uses earlier data only and is shown with the count of days evaluated.

## Product reorder settings

Send `PATCH /api/v1/products/{product_id}/reorder-settings` with the owner's bearer token. Provide `lead_time_days`, `target_cover_days` and `review_interval_days` as whole days from 0 through 366. Supply `safety_stock`, `minimum_order_quantity` and positive `pack_quantity` as decimal strings in the product's base unit.

Read current values in `GET /api/v1/products/{product_id}`. Send its current `unit_version` as `expected_unit_version`, and its current reorder settings version as `expected_version`. Use `expected_version: 0` for the first settings. Reconfirm the quantities if product detail marks them as needing reconfirmation after a base-unit or precision change.

## Product reorder recommendations

Call `GET /api/v1/reports/reorder` with the owner's bearer token. Pass `product_id` for one product, or use the signed cursor to page through active products. The optional `as_of` accepts the current Dhaka business date. The report shows the planning rate, dated inbound quantities, early shortages and the suggested order. It withholds a quantity when settings need confirmation or demand evidence is insufficient. It does not place a purchase order.

## In-app stock alerts

Run the local worker in continuous mode to check stock conditions. Use `GET /api/v1/notifications` with the owner's bearer token. The default lists visible active episodes. Other `status` filters are `unread`, `snoozed`, `dismissed`, `resolved` and `all`. Scans capture conditions when observed, so a depletion and recovery that both occur between checks may not produce an episode.

Use `PATCH /api/v1/notifications/{notification_id}` with the current `expected_version` and `action` set to `read`, `dismiss` or `snooze`. A snooze requires a future `until` in ISO 8601 format with a time-zone offset. These actions change presentation. The worker updates the actual stock condition.

## Local text assistant

Send `POST /api/v1/assistant/query` with the owner's bearer token and a Bengali or English `question`, for example `আজ বিক্রি কত` or `customer balance for Synthetic Sam`. If needed, supply one of `customer_id`, `supplier_id`, `product_id` or `session_id`. Use `period` with `date_from` and `date_to` for an explicit Dhaka date or date range. Daily reports use one day. Product performance and demand require a specific day or range.

The response is an answer with metrics and a link to the source report, or a clarification with record options when applicable. This local version uses fixed phrases and does not contact an external service.

## Private shop export

Send `POST /api/v1/account/export` with the owner's bearer token, a UUID `Idempotency-Key` and `{"scope":"own_shop","confirmed":true}`. A repeat key identifies the same job. Run the local worker to generate the archive. Poll `GET /api/v1/account/export/{id}` and use `?download=true` after it reports `ready`. The ZIP includes business records as JSON Lines, original evidence and a SHA-256 manifest. Every request requires the owner's active session.

`ACCOUNT_EXPORT_PATH` defaults to the private, ignored `backend/.local/exports` directory. A relative path resolves against `backend/`. Download access expires 24 hours after completion. The continuous worker cleans up expired ZIPs and abandoned build files. Keep it running for timely physical cleanup.

## Account privacy requests

Send `POST /api/v1/account/privacy-requests` with the owner's active bearer token and a UUID `Idempotency-Key`. Set `request_type` to `access`, `correction` or `erasure`. Optional `details` can contain up to 500 characters. Save the returned case ID. Submissions remain `pending_review` and do not change or erase records.

## Customer debt write-offs

Send `POST /api/v1/customers/{customer_id}/writeoffs` with the owner's active bearer token and a UUID `Idempotency-Key`. Provide `amount_paisa`, `reason`, the latest customer `expected_version`, the current Dhaka `expected_business_date` and `confirmed: true`. The write-off reduces unpaid debt oldest first. The ledger receipt and daily report keep the amount separate from cash collections.

## Next approval gate

The owner approved the local frontend setup. Production database migration requires separate owner approval.
