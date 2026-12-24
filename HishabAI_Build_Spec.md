# HishabAI engineering specification

**Working baseline | 25 November 2026; environment setup aligned 26 November 2026 | Backend-first, SQLite-first.** The inherited baseline attributes product scope to a full-project v2.3 specification and a subsequent engineering brief; those source documents are not present in this checkout, so completeness against them cannot be independently verified here. The current supplied requirements establish SQLite-first and backend-first delivery. Voice remains excluded. This document defines target behavior. The [Universal Backend Architecture Guide](Universal_Backend_Architecture_Guide_for_Codex.md) defines the simple backend structure; the owner authorized that structure for the environment setup. [Implementation progress](IMPLEMENTATION_PROGRESS.md) records observations and executable evidence. [README](README.md) covers operator setup. [Agent instructions](AGENTS.md) govern changes.

## Evidence and decisions

The owner confirmed a new project, authorized environment setup and subsequently authorized incremental backend development. Complete and test one part, then stop and obtain explicit permission before the next part. The environment/health and authentication-foundation checkpoints preserve the existing Git history. The current signup/login phase is task-scoped on feat/verified-signup-login; publication requires an owner request. The root uv manifest and lock remain authoritative, with a generated requirements.txt compatibility export. The active environment is backend/.venv; the earlier init/ environment and greeting-only root main.py are preserved. This canonical filename replaces references to HishabAI_Build_Spec (2).md, which is retained as a historical copy.

The runnable setup contains typed local settings, a FastAPI app exposing built-in documentation/OpenAPI and the two public health probes, shared SQLAlchemy metadata/engine/sessions, a router package, Alembic configuration and setup tests. The health module is implemented; identity/session storage, signup, email verification/resend via configurable SMTP, public login and protected identity/logout routes are implemented. Mailpit is the approved development inbox. Password recovery and session refresh are implemented. Owner-scoped shop bootstrap and discovery through /me are implemented. Customer ledger and manual posting are implemented. Entry revisions and dependent corrections are implemented. Daily and outstanding reports, entry CSV export, product catalog, supplier masters, purchasing, receiving, supplier settlement, itemized sales, returns, source invoice corrections and inventory adjustments and history are implemented. Admin and workers remain pending. Revisions `0001_identity`, `0002_signup` and `0003_recovery_refresh` create the identity/session, pending-signup/throttle and recovery/refresh schemas. Settings load backend/.env; local database paths resolve relative to backend/. Development and test storage are separate file-backed SQLite databases. See README.md for verified commands.

```text
backend/
  app.py                 FastAPI app and future router registration
  config.py              typed settings
  database.py            shared Base, engine, sessions and get_db()
  table.py               User, AuthSession, PendingSignup and AuthRateLimit
  schemas.py             health, identity and safe error schemas
  auth/auth.py           shared password hashing, sessions and identity verifier
  auth/registration.py   signup, verification, resend, login and throttling
  auth/delivery.py       configurable SMTP / Mailpit delivery
  auth/http.py           bounded public auth request bodies
  routers/identity.py    public auth, verification document and protected identity routes
  routers/__init__.py
  routers/health.py       public liveness/readiness probes
  alembic.ini
  alembic/env.py
  alembic/script.py.mako
  alembic/versions/       0001_identity, 0002_signup
  tests/                 setup, health, auth, migration and Mailpit verification
  .env.example, .gitignore
  .env, .local/, .venv/   ignored local files
```

Keep these responsibilities simple and separate. Do not pre-create service/repository packages, admin modules, workers or external integrations. The lowercase auth/ package now serves the approved authentication foundation. Add a layer only when an implemented feature justifies it and the owner approves structural expansion. Financial transaction boundaries, tenant-scoped data access and one implementation per business rule remain required regardless of file layout. The current session helper does not yet implement financial write reservation/retry semantics.

**Identity decision - 2 December 2026.** The owner selected app-managed email/password authentication, first approved password/session security, then approved a complete signup/verification/login phase. The owner explicitly chose Mailpit for local email capture, expiring single-use clickable verification links, resend functionality and SMTP configuration that can switch to a real provider. The owner approved the recovery and refresh phase on 17 December 2026. Supabase remains only a later database target. OCR provider, hosting region, retention obligations and whether any local data should reach production need owner inputs at their respective gates. Use synthetic fixtures meanwhile. The [readiness review](IMPLEMENTATION_PROGRESS.md#readiness-review--26-november-2026) identifies incomplete schemas and financial decisions; recording a gap does not approve a new business rule.

## Product, roles and architecture

A Bangladesh grocery owner needs to distinguish a sale, money received and money still owed, even when two customers share a name. The owner also needs to bring paper evidence into the digital ledger without posting a sale twice, and see which goods to reorder using actual sales, costs and supplier dates. One owner, one shop, one inventory location, BDT, Asia/Dhaka and multiple devices. Stable UUIDs identify entities. A product adviser can explain a decision. The owner confirms every financial or commercial action.

| Principal | Authority |
|---|---|
| Anonymous | Liveness/readiness and selected identity entry points. |
| Authenticated owner | Own shop bootstrap, tenant-scoped queries, financial writes, evidence review and approval, export and privacy requests. |
| Worker | Only the job and tenant it claims. Recheck versions and approval before committing. No independent approval authority. |
| Operator | Deployment and recovery. Exceptional read support needs owner request, limited scope, expiry and audit. |
| AI/OCR | Supplies suggestions or an allowed intent. Cannot authorize access, choose a tenant or write transactions. |

**1. Target system boundary.** The completed local backend will include the API and a worker sharing domain logic. This is a target capability diagram; the setup contains neither a worker nor domain services.

```mermaid
flowchart TD
    C["Approved future React client"] --> A["FastAPI"]
    T["API tests and local client"] --> A
    A --> D["SQLAlchemy unit of work"]
    A --> J["Durable jobs"]
    J --> W["Python worker"]
    W --> D
    W --> F["Private source files"]
    D --> S["SQLite locally"]
    D --> P["PostgreSQL after migration"]
```

**2. Logical backend responsibilities.** Domain operations own transaction boundaries; data access takes a verified tenant and session. Provider calls run outside financial locks. The diagram describes responsibilities, not packages to scaffold. Follow the Universal Guide's flat files initially.

```mermaid
flowchart TD
    R["Routes and schemas"] --> I["Identity and shop access"]
    I --> L["Khata and settlement"]
    I --> K["Catalog and inventory"]
    I --> X["Import and reconciliation"]
    I --> Q["Reports and assistant"]
    L --> U["Unit of work"]
    K --> U
    X --> U
    Q --> U
    U --> B["Dialect-specific persistence"]
```

**3. Future frontend integration.** React + TypeScript/Vite uses generated OpenAPI types, React Router and a shop-scoped query cache. Forms normalize Bengali amounts before sending strict integer paisa. Keep a per-user, per-shop draft key for an uncertain save. Display reference time and refetch on reconnect or focus. Purge cached views on logout/account switch. Screens include login/recovery, khata, daily reports, sales, suppliers, inventory, source comparison, exception review, insights and text assistant.

```mermaid
sequenceDiagram
    participant U as Owner
    participant C as React
    participant A as API
    participant D as Database
    U->>C: Confirm a collection
    C->>A: Token and stable draft key
    A->>D: Validate and commit receipt with effects
    alt Response arrives
        A-->>C: Entry and balance
    else Connection interrupted
        C->>A: Retry unchanged draft and key
        A-->>C: Original receipt
    end
    C->>A: Refresh current balance
```

**4. Core relationships.** All tenant relationships carry shop_id on both sides of the foreign key. The diagram shows the posting and evidence spine. Ancillary tables are specified below.

```mermaid
erDiagram
    OWNER ||--o| SHOP : owns
    SHOP ||--o{ CUSTOMER : serves
    CUSTOMER o|--o{ ENTRY : concerns
    POSTING_GROUP ||--o{ ENTRY : posts
    ENTRY ||--o{ REVISION : tracks
    SHOP ||--o{ PRODUCT : stocks
    PRODUCT ||--o{ MOVEMENT : measures
    POSTING_GROUP ||--o{ MOVEMENT : posts
    SUPPLIER ||--o{ PAYABLE_ENTRY : concerns
    POSTING_GROUP ||--o{ PAYABLE_ENTRY : posts
    BUSINESS_EVENT ||--o{ EVIDENCE_LINK : supported_by
    BUSINESS_EVENT o|--o{ POSTING_GROUP : authorizes
```

**5. Authentication and authorization.** Verify identity on every business request. For signed tokens validate signature, algorithm allowlist, issuer, audience and expiry. Apply session revocation for sensitive writes. Proposed bounded cache up to 30 seconds. Fail closed if verification is unavailable. Separate ordinary device logout from global revocation after compromise. Normalize recovery responses, throttle requests and use one-time, expiring reset credentials. If the app manages passwords, use a reviewed adaptive password hashing library and store hashes only.

```mermaid
flowchart TD
    A["Request"] --> B{"Identity valid?"}
    B -->|No| U["401"]
    B -->|Yes| C{"Owns shop and resource?"}
    C -->|No| H["Hidden resource or scope error"]
    C -->|Yes| D{"Sensitive write?"}
    D -->|Yes| E["Check active session and permission"]
    D -->|No| F["Execute scoped read"]
    E --> G["Validate business action"]
```

## Financial and operational contracts

1. **Khata.** Opening and credit sales increase due. Collections decrease it. Controlled debit and credit adjustments also affect due. Opening is the first financial entry, once per customer, never voided. A reasoned amendment to zero must leave all historical balances valid. Only archive a zero-balance customer. Disallow over-collection and unsupported advances. Distinguish missing daily cash totals from confirmed zero. Legacy reported sales equal confirmed cash sales plus new credit. Collections do not add revenue. Record operating expense categories transport, rent, utilities, wages, repairs, supplies or other. Buying resale stock belongs to purchasing.
2. **Money and time.** Normal posted entry amounts are strict integers from 1 to 100,000,000 paisa. Reject bool, float, numeric strings, exponent syntax and excess precision. Explicit cash zero and optional onboarding zero are exceptions. Live writes carry expected business date. Read the clock after acquiring the transaction reservation. Use the last event plus one microsecond where needed for ordering. Block anomalous future timestamps and unexpected day changes. Return the original receipt on replay before checking the new day. Date-only history stores a date, precision and approved order without an invented time. Store posting time separately.
3. **Revision and retry.** Keep immutable original values, actor, reason, version and before/after history. Lock and recheck ownership, versions and archive state before writing. Project corrections through the entire subsequent ordered balance. A dependent correction must be previewed and committed atomically or blocked with the dependencies. Derived invoice entries are corrected through their originating document. On timeout around commit, retry the same normalized payload and operation key. Permanently prevent the same accepted source effect from posting twice.
4. **Sales and suppliers.** A 1,000 taka bill with 400 paid produces 1,000 revenue, 400 money received and 600 receivable. Later collections settle the obligation. A purchase order creates no stock. Receive agreed quantities and verified invoice costs, support partial receipts and track open quantities. Missing invoice/cost stays under review. Supplier payment reduces payable. For goods worth 2,000, payment 700 and eligible return credit 300, payable equals 1,000. Cash, bKash, Nagad and bank are owner-recorded settlement methods unless a verified payment integration is subsequently specified.
5. **Inventory and valuation.** Approved unit conversions are versioned and snapshotted. Keep immutable signed stock movements, forbid negative sellable stock and rebuild projections. Moving weighted average uses total remaining integer value and precise quantity. Allocate rounding residual on the last unit. Two units costing 100 and 101 paisa allocate exactly 201 paisa in total. Use decimal arithmetic and half-up line rounding. Allocate order discounts by largest remainder with a stable tie breaker. Unknown opening cost means unknown/partial profit. Keep historical allocated COGS immutable after activation.
6. **Returns and write-offs.** A return references its original line and cannot exceed remaining eligible quantity. Reduce unpaid due on that invoice first, then record the actual refund. Returning 300 on a fully paid bill gives refund 300 and no negative due. Resalable goods return at original allocated cost. A damaged return has an atomic receipt and disposal with no additional reduction in sellable units. Keep non-cash loss separate. A debt of 1,000 settled by 900 received and 100 forgiven records collection 900. Switch a shop to itemized sales at a reconciled local day boundary. Reject subsequent manual aggregate sale writes, including from old clients.
7. **Old khata.** Preserve original PDF/image/spreadsheet, checksum, page/sheet/cell or bounding box, parser/model version and raw extracted content. Candidate categories include customer, supplier, sales, purchases, payments, stock, expenses, advances, discounts, returns, cash/bank, loans/capital and unknown. Discover and review all categories. Archive or quarantine unsupported meanings. Compare opening + movements with closing balances; distinguish summaries/carry-forwards from detail. Matching totals alone do not establish completeness. Preserve missing-page and ambiguous-order flags.
8. **Approval and identity.** Group source occurrences into owner-confirmed economic events. Same name/date/amount alone cannot merge two real events. Keep many evidence links and one or more typed effects per event. Enforce uniqueness by shop, accepted event, effect role and non-null line identity. Freeze corrected record versions, mappings, conversion versions, target versions, expected effects and source coverage into a server-hashed approval plan. Revalidate under lock. Changes require a new preview and approval. Select either an agreed opening at cutover or full history replay. Never add a replay closing balance as a second opening. Use entity/dependency-sized atomic batches, durable receipts, resumable jobs and audited compensation. Cancellation stops pending batches.
9. **Intelligence.** Track completed open days, closures, unknown coverage and stockouts separately. True zero sales requires complete recording. Cost coverage gates gross profit and margin. Begin with rolling observed demand, hold out later windows to backtest against a baseline, record MAE and coverage. For the initial policy use at least 14 eligible complete open days in the last 28 calendar days. Manual alerts can work earlier. Compute sellable stock less reservations and only count confirmed outstanding PO quantities arriving within the applicable horizon. Horizon = lead time + review interval + post-arrival cover. Add safety stock. Round a positive shortfall to MOQ and pack size. Zero stays zero. Identify a shortage before a late PO separately. One active alert episode per shop/product/type. Separate condition state from read/dismiss/snooze. Claim a new episode after recovery. Dirty/stale projections suppress fresh recommendations.
10. **Text assistance.** Local-first matching selects approved reports for new due, collections, customer/supplier balance, daily sales, expenses, total outstanding, product stock/performance, demand, reorder or migration status. Disambiguate names with a picker. Check period, tenant, document authority and evidence independently after classification. The financial answer comes from the same service as the report and includes a drill-down and as-of/version. Model fallback receives only reconstructed allowlisted tokens, never the original question, raw financial data or unidentified names. Apply per-shop and provider shared quotas atomically before outbound calls. Failure returns a local report selection. No model-generated SQL, arbitrary links, postings, purchase orders or price changes. Voice is excluded.

**6. Two business workflows and their shared posting rule.**

```mermaid
flowchart TD
    I["Import old khata"] --> E["Extract and reconcile"]
    E --> V{"Owner approves frozen plan?"}
    V -->|No| R["Review or archive"]
    V -->|Yes| P["Validated posting group"]
    S["Record itemized sale"] --> T["Check stock and tender split"]
    T --> P
    P --> G["Commit money, stock and due"]
    G --> H["Receipt and reports"]
```

## Backend and database design

Target feature behavior: FastAPI routers authenticate, validate strict schemas and serialize responses. Centralized domain logic implements financial rules and owns commit/rollback; data access takes explicit tenant context. Use database.py for shared database infrastructure, table.py for actual models and schemas.py for actual API schemas. Introduce injectable clock, identity, file, OCR and classifier boundaries with their features; do not create unused layers. A future outbox joins a durable job to the transaction that created it. Lease, heartbeat, bounded retries and unique logical job keys handle worker restarts. Large files remain private, outside the relational DB. Use synthetic local inputs before enabling external processors.

| Logical tables | Keys, relationships and write invariants |
|---|---|
| shops, customers, related identity revisions | Unique owner, indexed normalized name per shop, optional normalized phone, duplicate names allowed. Composite parent keys and restrictive deletions. |
| entries, entry_revisions, posting_groups, write_requests | UUID keys, shop and owner scope, ordered financial version, source document/line, integer amount and immutable originals. Unique active cash/day and opening/customer. Receipt key unique per shop and includes operation/target/payload hash. |
| products, product_units, suppliers | Shop-scoped SKU/barcode if supplied. Quantity precision per base unit. Version conversions, archive used masters. |
| purchases, purchase lines, receipts, sales, sale lines, purchase/sale returns | Foreign keys to matched source lines, quantity/unit/cost snapshots, payment split and stable group. Stock, due and money effects in one transaction. |
| supplier_account_entries, money_movements, payment_allocations | Positive posted magnitude, domain-defined direction, source group, remaining obligation and allocation checks. |
| inventory_movements, cost_state, balance_projections | Source/line/effect uniqueness. Movement sum is authoritative for quantity, integer cost allocation reconciles with book value, projection version is rebuildable. |
| migration_sessions, source_files, runs, records, matches, cases, decisions, plans, batches, batch_items, canonical events and evidence links | Every foreign key shop-scoped. Distinguish immutable raw evidence, versioned edits, owner approvals and actual financial postings. |
| jobs, outbox_events, watermarks, daily metrics, forecast runs, reorder settings, alert episodes/preferences | Unique logical jobs, optimistic versions, one active alert per condition, source/calculation version for derived results. |
| local identity/session storage if selected, privacy_requests, export jobs and access audit | No plaintext credential storage. Time-limited export access and privileged audit separate from shop accounting. |

| Behavior | Local SQLite | Later PostgreSQL |
|---|---|---|
| Identity, JSON | SQLAlchemy portable UUID mapping, application-issued IDs and validated JSON. Canonical hash independent of DB rendering. | Native UUID/JSON types where appropriate. Preserve identity and canonicalization. |
| Money and quantity | Signed 64-bit integer paisa, quantity scaled to thousandths within declared bounds. Preserve high-precision rates as canonical decimal strings reconstructed with Decimal. Do not use REAL for exact amounts. | BIGINT and exact NUMERIC. Validate representability, precision and identical residual allocation with the same fixtures. |
| Timestamp | Normalized UTC instant at microsecond precision, explicit codec, separate local date, precision and event order. Application clock injectable. | TIMESTAMPTZ plus DATE and order. Preserve nullable source times. |
| References | Enable and assert foreign_keys on every connection. Composite shop FK and unique indexes. Test with separate file-backed connections. | Same relational constraints, restricted roles and RLS as defense in depth. |
| Transaction and isolation | Reserve the writer before read/check/write using a tested SQLAlchemy SQLite transaction adapter for BEGIN IMMEDIATE. Bound busy waits and retry the whole operation with the same key. Readers use explicit consistent transactions. | Shop lock first, then receipt/plan, customers, suppliers, documents, products, cost states and entries in stable order. Bind verified identity transaction-locally. Check deadlocks, pool reuse and actual report snapshots. |
| Schema changes | Alembic revisions using SQLite-compatible batch operations where required. Explicitly verify copied constraints, triggers and index predicates after migration. | Run the same revision history on a separate disposable target. Isolate PG-only grants, policies and triggers in dialect branches. |
| Search, audit | Application NFC/name-key normalization and escaped parameterized matches. Enforce append-only protection with SQLite-specific triggers plus atomic service writes. | Equivalent normalization and audit protection. Optional trigram index for performance only. Test denied direct writes using actual runtime role. |

SQLite file access is an operational trust boundary. Anyone who controls the file can bypass the app. Scope every repository call even in local tests. Production privacy requires access controls on DB, storage objects, evidence previews, workers, exports and support. Limit uploads by actual format, decoded size, dimensions/pages and archive expansion. Quarantine malformed or unsupported material, disable executable spreadsheet content, expire private downloads and neutralize formula-active CSV text. Log request ID, status, route template and timings. Keep raw names, notes, questions, amounts, personal identifiers and credentials out of ordinary logs. Back up DB and original files with checksums. Initial recovery targets are RPO 24h and RTO 4h. Validate in a timed restore.

**7. Request lifecycle.**

```mermaid
flowchart TD
    A["Strict request schema"] --> B["Verify principal and scope"]
    B --> C{"Write?"}
    C -->|No| D["Scoped report snapshot"]
    C -->|Yes| E["Reserve writer and idempotency key"]
    E --> F{"Replay?"}
    F -->|Yes| G["Return stored receipt"]
    F -->|No| H["Validate and commit effects"]
    H --> G
```

**8. Backend implementation and approval sequence.**

```mermaid
flowchart TD
    A["Inspect source and reconcile contracts"] --> B["Implement one SQLite module"]
    B --> C{"Service, API and DB tests pass?"}
    C -->|No| B
    C -->|Yes| D{"More modules?"}
    D -->|Yes| B
    D -->|No| E["Full suite and completion report"]
    E --> F{"Explicit frontend approval?"}
    F -->|Pending| G["Stop development"]
    F -->|Approved| H["Frontend and integration"]
```

## Delivery, verification and migration

Environment setup is separate from feature implementation. Each subsequent backend part ends with tests, a report and a stop for explicit owner approval before the next part. Use the phase sequence in IMPLEMENTATION_PROGRESS.md after the owner instructs feature development. Backend dependency order within Phase 3 is identity/shop → posting and customer ledger → revisions/corrections → reports/export → products/suppliers → receiving/stock/cost → sales/settlement/returns → ingestion/jobs → reconciliation/import → metrics/alerts → text assistant → privacy/export/operations. Build backend contracts and tests at each step. Preserve capability boundaries until prerequisites pass. Frontend work follows Phase 6 explicit approval. The final infrastructure migration has its own owner approval. The user may elect to retain synthetic-only local data and start a clean production database.

**9. SQLite to PostgreSQL cutover.**

```mermaid
flowchart TD
    S["Approved SQLite backend"] --> A["Snapshot and integrity checks"]
    A --> M["Alembic on disposable PostgreSQL"]
    M --> D{"Preserve local records?"}
    D -->|Yes| I["Copy in dependency order"]
    D -->|No| C["Clean target plus test fixtures"]
    I --> V["Reconcile and run full backend suite"]
    C --> V
    V --> P{"Owner approves production cutover?"}
    P -->|Yes| L["Switch configuration and smoke test"]
    P -->|No| R["Retain source and resolve differences"]
```

1. Finish the SQLite modules. Record revision head and model relationships. Compare upgrade on a fresh DB with upgrade on a representative legacy snapshot. Run integrity_check and foreign_key_check.
2. Freeze writers and workers for cutover. Take a consistent SQLite backup using its backup API or an offline verified copy accounting for WAL. Copy private files and checksum manifest. Practice restoring both. Retain source read-only.
3. Provision **separate** PostgreSQL test and production configurations when due. Use environment-provided URLs, migration/runtime roles, TLS and least privilege. Grant no direct business-table access to public clients. No hosted connection during initial development.
4. Apply Alembic to an empty test target. Verify UUID, exact quantity/money, JSON, UTC/precision, FK, unique/check, collation and index behavior. Apply RLS policies and grants before real access.
5. If preserving data, load parent identities and shops first, then masters, source docs, business facts, revisions/receipts/evidence and projections. Map auth identities explicitly if provider IDs differ. Preserve stable IDs, dates, event order and idempotency hashes. Register batches and checkpoints for restart. Reset sequences only where needed.
6. Compare row counts and relationship integrity by shop and table. Compare per-customer due, supplier payable, stock per item, inventory value, COGS, active cash per date, revision versions, accepted import effects, allocation totals and object checksums. A matching global total cannot excuse a customer-level discrepancy.
7. Run **every backend test**, CRUD, authorization and contract assertions on isolated PostgreSQL. Include RLS, pooled identity reset, simultaneous collections, sale of the last unit, conflicting approvals, lock timing and reports under concurrent writes. Record coverage when measured. Never exercise a destructive test suite against production.
8. Verify runtime configuration, readiness, connectivity, auth/session behavior, storage credentials and private previews. Rehearse cutover, measure recovery and record operator sign-off. Then apply the approved runbook to production and smoke-test with a designated test shop.
9. Before destination writes, rollback can restore the previous configuration and workers. After new destination writes, stop all writers, preserve the target and reconcile or replay those writes before any failback. Never switch to a stale SQLite backup and discard new sales. Maintain a reversible deployment and owner-visible incident log.

**10. Deployment topology.** Local development uses the first branch. Production is a target topology.

```mermaid
flowchart TD
    A["Local FastAPI and worker"] --> S["Private SQLite file"]
    A --> L["Local private evidence directory"]
    C["Future static React client"] --> H["HTTPS FastAPI service"]
    H --> P["Supabase-hosted PostgreSQL"]
    W["Background worker"] --> P
    W --> O["Private object storage"]
    H --> O
    P --> B["Encrypted recovery bundle"]
    O --> B
```

**Verification matrix.** Exercise each endpoint against normal, malformed, unauthorized, foreign-shop, missing, conflict and transient failure scenarios where applicable. Generate route-to-test coverage from the running OpenAPI inventory. Verify error envelopes, non-disclosure, revocation, allowed CORS origins, file ownership and durable audit behavior. Use synthetic evidence cases including handwritten signs, missing pages, duplicate scans, a same-name pair, disagreement between classifier and authoritative evidence and stale approval. The suggested OCR benchmark is 100 representative pages/500 labeled events, separating held-out accuracy from approved posting accuracy. No silently incorrect or duplicate accepted posting. Low-end Android goals after approval are warm search p95 ≤1 second and save acknowledgment p95 ≤2 seconds with recorded device/network conditions.

**Backend completion report.** Identify commit and module list, route-by-route results, unit/integration/API/security results, actual database and migration statuses, measured coverage or “unmeasured”, unresolved defects and limits, actual tree and local run instructions. Deliver results and stop. Ask the owner exactly: “Backend implementation and testing are complete. Would you like me to proceed with frontend development?” Only after explicit approval may agents install frontend dependencies, create components or change frontend source. Backend contract changes arising during frontend work require documented owner approval.

**Operational references.** [SQLite foreign keys](https://sqlite.org/foreignkeys.html), [SQLite transactions](https://sqlite.org/lang_transaction.html), [Alembic batch migrations](https://alembic.sqlalchemy.org/en/latest/batch.html), [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).

## API contract and endpoint test inventory

Application endpoints use `/api/v1`. Health paths are unprefixed. Every path parameter named id or ending in _id is a UUID. Dates are shop-local ISO dates. GET arguments are query parameters and have no request body. Non-GET arguments are JSON body fields unless marked multipart. A question mark marks an optional field. The table describes planned contracts. The final group names proposed routes for specified business actions whose path v2.3 left open. Check these names against the actual repository before freezing OpenAPI. App-managed signup, confirmation, resend, login and protected local/global logout are implemented below. Refresh and password-reset request/confirmation remain required future routes.

**Authorization and common responses for every row.** Health is public. /me and shop creation require a verified user. All remaining rows require the owner of the addressed shop and resources. Financial mutations, export, approvals and privacy requests also check active session. Body-supplied owner/shop IDs are rejected. A read across tenants returns 404. Missing/invalid credentials return 401, denied permission/feature 403, invalid field or extra input 422, conflicting key/version/day/state 409, bad cursor 400, oversized or unsuitable upload 413/415, throttling 429 with Retry-After, dependency unavailability 503 and unexpected errors a generic 500. Errors are `{error:{code,message_bn,field?,request_id}}`. A job accepted with 202 is pending. No receipt implies completed posting unless its transaction committed.

**Input and response types.** Base financial inputs carry an Idempotency-Key UUID. For the agreed mutation set, persist the canonical method/target/payload fingerprint and first status/body in the same transaction. Replay returns the original response with Idempotent-Replay. Read-only assistant queries use independent quotas. expected_version is a positive integer. reason is 3–200 characters, names 1–100, note ≤200, money uses strict paisa and quantity uses exact decimal strings, cost status is explicit. Client-selected ID arrays are nonempty, bounded and shop-validated. Body and collection size limits apply before heavy work. Lists use Page<T> = items, next_cursor, as_of. Default limit 25, maximum 100. Signed, filter-bound keyset cursors use stable tuples. Financial date ranges validate ordered inclusive dates. Keep a 31-day entries/CSV window distinct from a complete account export. Bind security tests to every route and add the route-specific tests below.

**Nested structures.** Entry carries id, customer_id, kind, original_amount_paisa, amount_paisa, category, note, business_date, occurred_at, version, voided and source relation. EntryReceipt includes entry, balance_paisa (nullable) and as_of. GroupReceipt identifies posting group and related effects. CustomerSummary supplies id, name, label, phone_last4, version, archived and balance. Shop supplies id, name, timezone and currency. DailyReport returns date, mode, counts and totals by kind, nullable recorded sales, later_revision_count and as_of. A purchase/sale item identifies product, entered quantity and unit, applicable money fields and referenced line where applicable. Payment split specifies method, actual paid amount and unpaid amount, with allocations linked to obligations. Return lines identify original_line_id, quantity and condition. SaleReceipt includes source invoice, posting group and amount split. Reports carry unit/period, coverage_status, source version and drill-down. Frozen plans identify evidence versions, cutover, target dependencies, proposed effects, totals, exceptions and server hash. Job/status responses include id, state, counts and safe error_code. Use precise typed discriminated schemas in OpenAPI when binding a source implementation.

### Health

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `GET /health/live` | Process liveness | — | 200 {status} | No DB access | Process responds without keys |
| `GET /health/ready` | Schema readiness | — | 200/503 {status} | Read migration revision and connection readiness | Missing migration gives 503 |

**Implemented health details.** Liveness returns `{"status":"ok"}` without opening a database connection. Readiness returns `{"status":"ready"}` with 200 only when the SQLite connection responds, foreign keys are enabled and applied Alembic heads match the installed revision heads; expected connection/migration-configuration failures or mismatches return `{"status":"not_ready"}` with 503. Both responses are non-cacheable and expose no SQL, paths or revision identifiers. Health uses the explicit `{status}` contract above, separate from business error envelopes. Before the first real schema migration, empty applied/installed heads match; readiness then describes only the pre-feature baseline. The check does not migrate, repair or audit every table/column.

### Authentication foundation - implemented 2 December 2026

The initial foundation supplied password/session security. The subsequent approved signup/login phase below now supplies a usable local verification flow. The recovery and refresh phase is documented below. There is no verification bypass or account seed endpoint. Only tests provision synthetic fixtures directly. Shop bootstrap is documented below. Financial capabilities remain pending.

- `User`: UUID, unique email, Argon2id password hash, UTC creation/verification microseconds, disabled flag and nonnegative auth generation. Public email inputs use the normalization and verification policy below.
- `AuthSession`: UUID, restrictive user foreign key, unique SHA-256 token digest, UTC creation/expiry/revocation microseconds. Raw tokens and passwords are never persisted. Tokens are opaque 32-byte CSPRNG values, sent only in `Authorization: Bearer ...`; no JWT signing secret is needed.
- The original password foundation accepted 15-128 Unicode characters without trimming or composition rules. The current policy is described below. `pwdlib[argon2]` hashes and verifies passwords and upgrades old parameters on successful session issuance.
- The foundation issued access-only sessions with a fixed 30-minute lifetime. The later refresh phase adds rotating credentials to new logins. Every protected request checks current account status, email verification, expiry and revocation directly in SQLite, without a cache. A missing, malformed, unknown, expired or revoked credential returns the same 401.
- Internal issuance requires a correct password and an already verified, enabled account. It runs Argon2 outside the writer lock, then reserves the SQLite writer and rechecks password hash, eligibility and auth generation. The public login route now calls this shared issuer after persistent throttling.
- Logout rechecks the caller under `BEGIN IMMEDIATE`. Global logout invalidates all existing sessions for that user and increments the auth generation, cancelling issuance already in progress. Another user's sessions remain intact. This is an auth-specific transaction boundary, not the future financial transaction adapter.
- All API responses are non-cacheable and carry a generated `X-Request-ID`. Error bodies are `{error:{code,message_bn,request_id}}`. Foundation codes: `AUTH_REQUIRED` (401, Bearer challenge), `INVALID_INPUT` (422), `DEPENDENCY_UNAVAILABLE` (503), `INTERNAL_ERROR` (500). Diagnostics omit credentials, SQL and business data. Health retains its `{status}` contract.
- Synthetic identity verifiers and dependency overrides are accepted only with explicit `APP_ENVIRONMENT=test`; application creation/startup rejects them in development/production. Production code includes no synthetic verifier implementation.

| Method and path | Input / authorization | Result |
|---|---|---|
| `GET /api/v1/me` | Active verified Bearer session | 200 `{user_id,shop:null,capabilities:[]}`; shop/capability behavior expands only with its approved phase. |
| `POST /api/v1/auth/logout` | Active verified Bearer session; absent/null/empty JSON body | 204, revokes the current device session. |
| `POST /api/v1/auth/logout-all` | Active verified Bearer session; absent/null/empty JSON body | 204, revokes the caller's sessions across devices. |

Logout bodies reject extra fields, including owner/shop IDs. Reusing a revoked token returns 401. Schema changes are explicit Alembic operations; startup never creates tables. An unmigrated database now returns 503 from readiness. PostgreSQL parity is untested and requires a later approved phase.

### Verified signup, Mailpit and public login - implemented 2 December 2026

The owner approved this whole flow as one phase: signup -> email proof -> login -> /me -> logout. The recovery and refresh contract is documented in the following section. The shop bootstrap contract is documented below. This phase adds no business route or frontend application. The backend serves one small email-confirmation document because clickable email verification is explicitly required.

**Requests and identity.** All public auth request bodies are JSON, maximum 8192 bytes, forbid unknown fields, and use safe validation errors. New passwords for signup and reset use 6-8 Unicode code points. Letters, numbers and symbols are permitted without a required mix. Login accepts 6-128 characters so passwords under the previous policy remain valid. Email validation uses email-validator with deliverability/DNS queries disabled; accept an ASCII mailbox and IDNA domain, lowercase the normalized address for every identity lookup, preserve plus tags/dots, reject display names and surrounding whitespace. Migration 0002 refuses noncanonical legacy identities for explicit reconciliation; it never renames or merges them silently.

**Pending signup and activation.** Signup hashes the password and stores a PendingSignup keyed by normalized email, with a unique SHA-256 verification-token digest and UTC created/expiry microseconds. No active User or session is created until verification succeeds. A token is a 32-byte cryptographic random opaque value with a 15-minute lifetime. Verification reserves the SQLite writer, resolves the digest, checks expiry and eligibility, creates/activates exactly that identity, and consumes the pending record in one transaction. Concurrent verification has one winner; replay fails. Disabled or already verified accounts cannot be overwritten. Repeated signup replaces an unverified pending password/token. Resend rotates only the pending token, preserves its password hash and extends expiry. Pending requests more than 24 hours past expiry require a new signup; signup prunes those stale records.

**Mail and link.** SMTP delivery occurs after the pending transaction commits and never holds a DB lock. A delivery error returns sanitized 503; the account stays unusable and resend is the explicit recovery. There is no worker or automatic retry claim. Generic signup/resend 202 responses do not return a token or reveal whether an account exists. Mailpit receives real SMTP messages on loopback and captures them locally. Real-provider mode uses certificate-verified STARTTLS or TLS, configurable host/port/sender/credentials and a trusted PUBLIC_BASE_URL. No SMTP password is logged or committed. Mailpit mode is rejected in production and restricts API peers to loopback; real-provider mode requires HTTPS verification origins outside development.

The email points to the configured `/auth/verify-email#token=...` origin, never the request Host header. The fragment is not sent to the server on GET. The document removes it from browser history and submits JSON only after an explicit confirmation click, so mail previews and GET scanners do not verify accounts. It has no-store, no-referrer and restrictive nonce-based CSP headers. User data is not embedded in the document. No token is returned by signup/resend, placed in query parameters, or served via an inbox API. Mailpit itself is a separate local developer tool; it does not establish ownership of a real inbox. Synthetic accounts are required during local testing.

**Throttling.** AuthRateLimit stores digests of action/subject keys, counts and 15-minute windows. BEGIN IMMEDIATE reserves every attempt atomically across processes, before expensive password work. Successful and failed attempts consume quotas. Signup and resend share limits: 3/email, 20/peer, 100 global. Login: 10/email, 50/peer, 300 global. Verification: 10/token, 50/peer, 300 global. Expired counters are pruned, and limited requests return 429 RATE_LIMITED with Retry-After. Peer identity comes from the transport, not forwarded headers; local startup uses --no-proxy-headers. A later proxy deployment must define its trusted-proxy policy explicitly.

| Method and path | Input | Success / rule |
|---|---|---|
| `POST /api/v1/auth/signup` | email, password | 202 `{status:verification_pending,message_bn}`; pending proof only. |
| `POST /api/v1/auth/resend-verification` | email | Same generic 202; rotates eligible pending token without changing password. |
| `POST /api/v1/auth/verify-email` | verification_token | 200 `{status:verified}`; one-time activation, no automatic session issuance. |
| `POST /api/v1/auth/login` | email, password | 200 `{access_token,token_type:bearer,expires_in:1800}` only for a verified enabled account. |
| `GET /auth/verify-email` | Token in browser fragment only | 200 backend confirmation document, excluded from OpenAPI; GET has no account effect. |

Additional safe codes: VERIFICATION_INVALID (400), INVALID_CREDENTIALS (401), LOCAL_DEVELOPMENT_ONLY (403), REQUEST_TOO_LARGE (413), UNSUPPORTED_MEDIA_TYPE (415), INVALID_INPUT (422), RATE_LIMITED (429), DELIVERY_UNAVAILABLE/DEPENDENCY_UNAVAILABLE (503), INTERNAL_ERROR (500). Existing protected Bearer checks and logout ownership rules remain unchanged. The API paths are documented in OpenAPI. The confirmation document is separate. No Supabase/PostgreSQL or real SMTP provider was contacted during this phase.

### Password recovery and session refresh

| Method and path | Input | Success |
|---|---|---|
| `POST /api/v1/auth/forgot-password` | email | Generic 202 `{status:recovery_requested,message_bn}` |
| `POST /api/v1/auth/reset-password` | reset_token, new_password | 204 after password change, proof consumption and device revocation |
| `POST /api/v1/auth/refresh` | refresh_token | 200 with the same credential fields as login |
| `GET /auth/reset-password` | Browser fragment | Backend reset document, excluded from OpenAPI |

Only verified, enabled accounts can receive and redeem reset proofs. Proofs contain 256 bits of randomness, are stored as digests, expire after 15 minutes and are replaced on repeated requests. The link uses the configured public origin and delivers its token in the fragment. The document clears the fragment from browser history and submits the token and password over JSON after explicit user action. Reset atomically changes the password hash, consumes the proof, increments the issuance generation and revokes every device. Invalid, reused and expired proofs return `RESET_INVALID`. SMTP delivery is synchronous after the database write. Missing accounts and delivery failures share the same response status and body, and request timing can vary with SMTP delivery.

Login and refresh return `access_token`, `token_type`, `expires_in`, `refresh_token` and `refresh_expires_in`. Each device has a fixed 30-day refresh expiry. Access credentials expire after at most 30 minutes and cannot outlive the refresh window. Refresh replaces both credentials under the SQLite writer lock. A consumed refresh token presented within that window revokes its device session. Missing, expired, reused or revoked credentials return `AUTH_REQUIRED`. Clients serialize refresh requests and log in again after an uncertain refresh result. Logged-out and reset sessions cannot refresh. Migration `0003_recovery_refresh` preserves existing access-only sessions at their original expiry.

All three POST routes use the existing JSON limits and persistent throttling. Each 15-minute window allows 3 per email, 20 per peer and 100 global for recovery requests, 10 per token, 50 per peer and 300 global for resets, and 30 per token, 120 per peer and 1200 global for refresh.

### Shop and khata

**Shop bootstrap.** A verified owner creates a single shop with `POST /api/v1/shops`, a UUID `Idempotency-Key` header, and a JSON body containing `name`. Names are NFC-normalized, trimmed, limited to 1–100 characters after normalization, and reject control characters. The response is 201 with `id`, `name`, `currency: "BDT"`, and `timezone: "Asia/Dhaka"`. `GET /api/v1/me` returns that shop for its owner and `shop: null` before bootstrap. `capabilities` stays empty until additional routes are approved.

SQLite reserves the writer and rechecks the bearer before accessing the owner's shop or receipt. The shop and original 201 response commit together. The receipt stores a hash of the method, path and canonical body, using the owner as the pre-shop scope. Repeating the same key and canonical name returns the original status and body with `Idempotent-Replay: true`. The same key with a different canonical name returns 409 `KEY_REUSED`. A different key after creation returns 409 `SHOP_EXISTS`. Different owners can use the same key independently. Migration `0004_shop_bootstrap` adds the shop and receipt tables.

**Implemented customer ledger and posting.** Migration `0005_customer_ledger` adds customers, identity revisions, original entries, customer allocations and shop-scoped receipts. The owner approved these policies on 17 December 2026.

- A positive `opening_due_paisa` requires `expected_business_date` and is posted only during customer creation. Omitting it or setting it to zero completes onboarding without an entry. Opening due affects receivables only.
- `POST /entries` accepts `credit_sale`, `collection`, `debit_adjustment`, `credit_adjustment`, `cash_sales` and `expense`. The customer kinds require a customer ID. Adjustments require an explanatory `note` of 3–200 characters. Expenses require a supported category. `cash_sales` and `expense` apply to the shop as a whole.
- `POST /customers/{id}/writeoffs` records a confirmed debt write-off as a credit adjustment with the reason, owner audit and FIFO allocations. Migration `0023_customer_writeoffs` adds the immutable source marker. The route requires current customer version and Dhaka business date, and refuses amounts above the current due. The receipt identifies the entry as its posting group. Entry details and CSV identify the write-off source, and daily reports sum effective write-offs separately from cash collections. Corrections use the existing ledger revision workflow.
- Collections and credit adjustments settle oldest open obligations first by posting order, including openings, credit sales and debit adjustments. Allocation rows record each amount. Credit adjustments reduce due without recording money received. A reduction above the balance returns `AMOUNT_EXCEEDS_DUE`. Posting to an archived customer returns `CUSTOMER_ARCHIVED`.
- One cash sales total is accepted per shop per Dhaka day. An explicit zero creates a record. A new submission for a day with an active cash total returns `CASH_TOTAL_EXISTS`. The correction rules below govern voids and amendments.
- Positive entries are bounded at 100,000,000 paisa. A customer's aggregate due is bounded by the signed 64-bit range. The posting clock is read after the SQLite writer reservation. Entries keep separate original posting time and strictly ordered event time. Unexpected dates return `BUSINESS_DATE_CHANGED`.
- Customer creation and manual entry posting require a UUID `Idempotency-Key`. Receipts are scoped by shop and commit with their writes. A successful replay returns the original 201 before validating the business date again. Failed writes leave the key available. Original entries, allocations, identity revisions and receipts have SQLite append-only protections.
- Customer detail includes the full phone. Lists, posting receipts and customer ledger views expose only the final four digits where applicable. Customer edits use `expected_version`; archiving requires zero balance. List and ledger cursors are signed and bound to the shop and query. Restarting the local backend invalidates its pending cursors.

**Implemented entry revisions and dependent corrections.** Migration `0006_entry_corrections` adds append-only revisions, frozen previews and correction groups. A direct amendment or void carries an expected version and reason. Entries retain their original posting time and value. Entry details show revision history with the actor, reason, before/after state and posting time, plus both original and effective allocations.

- The posting and correction paths share oldest-first allocation. Corrections replay the effective ledger in original posting order. A later sale cannot support an earlier payment. A revision group that would produce an intermediate negative balance or overflow is refused, and the error identifies the blocking entry.
- A direct revision that would change another entry's allocations returns `CORRECTION_PLAN_REQUIRED` with the affected source IDs. A preview can combine several entry changes. It shows before/after entry state, effective allocations and customer balances without posting. A commit confirms the preview hash and versions. It rechecks affected customer histories and ownership under the write reservation and rejects stale previews. Revised values and replacement allocation evidence are saved in one transaction.
- An opening can be amended to zero and stays in the ledger. A cash total amended to zero remains active. A void ends the active cash record so a valid replacement can be posted under the normal date rules. A voided entry cannot be reopened. Restore an archived customer before correcting their entries.
- All three correction POST routes require a shop-scoped UUID `Idempotency-Key`. Repeating a committed request returns its saved 201 or 200 response. Retrying the same plan with a new key after commit returns `PLAN_COMMITTED`. `revised_later` filters entry history by the presence or absence of a revision.

**Implemented daily reports, outstanding balances and CSV export.** The three read endpoints require a verified session and resolve the owner's shop within a SQLite read transaction. They read the current effective ledger over the selected business dates.

- Daily reports default to the current Dhaka business date. `counts_by_kind` and `totals_by_kind_paisa` include all entry kinds and omit voided entries from aggregation. A missing or voided cash total gives null `recorded_cash_sales_paisa` and null `recorded_sales_paisa`. A confirmed zero is a recorded total and allows reported sales to equal the day's credit sales. Collections are shown separately. `later_revision_count` counts revisions posted after the selected Dhaka day to entries originally posted on that day, including voids.
- Outstanding reports total every positive current customer balance before pagination. The service returns the same total and count on each page of a stable result. The signed cursor is bound to the shop and the report's displayed rows. A changed result returns `REPORT_CHANGED`; start again from the first page.
- The entries export uses both endpoints of the requested date range, up to 31 calendar days inclusive. It is a UTF-8 CSV attachment with a BOM, in posting order, with original and effective amounts, version and void status. It excludes customer phone fields and neutralizes spreadsheet formula prefixes in notes.

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `GET /me` | Owner and capabilities | — | 200 {user_id,shop?,capabilities} | Resolve verified subject to optional shop | New owner has shop=null |
| `POST /shops` | Bootstrap shop | name | 201 Shop | Create shop and initial key receipt under unique owner | Same key replay; second distinct shop conflicts |
| `GET /customers` | Find customers | q,archived,cursor,limit | 200 Page<CustomerSummary> | Shop-scoped normalized search and balance aggregates | Two matching names remain distinct |
| `POST /customers` | Create customer and optional opening | name,label?,phone?,opening_due_paisa?,expected_business_date? | 201 CustomerSummary | Create both records and receipt atomically | Zero opening creates no financial entry |
| `GET /customers/{id}` | Read customer details | — | 200 CustomerDetail | Scope lookup; full phone only in owner detail | Foreign ID returns 404 |
| `PATCH /customers/{id}` | Edit or archive customer | expected_version,name?,label?,phone?,archived? | 200 CustomerSummary | Update master plus identity audit; archive only at zero | Stale edit and nonzero archive conflict |
| `GET /customers/{id}/ledger` | Read full due and paged history | cursor,limit | 200 {customer,balance_paisa,items,next_cursor,as_of} | Single scoped snapshot; include revisions and void status | Balance independent of page size |
| `POST /entries` | Book manual financial entry | kind,amount_paisa,expected_business_date,customer_id?,note?,category? | 201 EntryReceipt | Write kind-specific effects, allocation if applicable and receipt | Over-collection blocked; lost response replay |
| `GET /entries` | Filter audit list | date_from,date_to,kind,customer_id,revised_later,cursor,limit | 200 Page<Entry> | Scoped inclusive dates; include void status | Local midnight, filters and signed cursor |
| `GET /entries/{id}` | Trace a posting | — | 200 {entry,revisions,source} | Read immutable original and ordered revisions | Cross-shop detail hidden |
| `POST /entries/{id}/revisions` | Amend or void | expected_version,action,reason,amount_paisa? | 201 EntryReceipt | Validate later balances and append matching revision | Opening void and derived child changes refused |
| `POST /correction-plans` | Preview dependent correction | affected_ids,actions,expected_versions,reason | 201 {plan_id,hash,impact} | Persist reviewed changes and final balances without financial posting | Invalid dependency reports affected IDs |
| `POST /correction-plans/{id}/commit` | Confirm correction group | expected_hash,expected_versions | 200 GroupReceipt | Revalidate owner and frozen plan; commit all or none | Interrupted correction cannot partly post |
| `POST /customers/{id}/writeoffs` | Forgive unpaid debt | Idempotency-Key, amount_paisa, reason, expected_version, expected_business_date, confirmed=true | 201 CustomerWriteoffReceipt | Commit the non-cash adjustment, audit row and receipt together | 900 collected and 100 forgiven clears 1000 |
| `GET /reports/daily` | Daily operating report | date? | 200 DailyReport | Aggregate effective entries or itemized sources under one snapshot | Missing cash vs confirmed zero; later revision count |
| `GET /reports/outstanding` | Total positive dues | cursor,limit | 200 {total_outstanding_paisa,customer_count,items,next_cursor,as_of} | Aggregate before pagination; stable digest detects change | 900+500=1400 at limit 1 |
| `GET /exports/entries.csv` | Download filtered entries | date_from,date_to | 200 UTF-8 CSV with BOM | Read selected shop and dates; neutralize formula-like user text | 31-day window, escaping, no phone |

### Catalog, purchasing and sales

**Implemented catalog and supplier masters.** Migration `0007_catalog_suppliers` adds products, immutable product unit versions, and suppliers. The authenticated owner can browse, inspect, edit and archive products, and create and browse suppliers. These routes manage master data. Purchasing and supplier settlement are documented below. Supplier editing and archival remain future work.

- SKU comparison uses NFC and case folding within the shop. Barcodes are exact strings with leading zeros preserved. Both are optional and unique per shop when present, including for archived products. Searches match product names and SKUs by substring and barcodes by exact value. Supplier search matches names and permits separate suppliers with identical names.
- Product `precision` is an integer from 0 to 3. Recognized piece labels require precision 0. A product's base unit is implicit with factor 1. Each alternate has a `name`, an exact decimal-string `base_quantity` per entered unit, and `confirmed: true`. Factors must be positive and exactly representable at the product's precision. SQLite stores integer thousandths. There may be up to 30 alternates per version, with unique normalized names. The optional selling price is a nonnegative integer in paisa.
- A product PATCH supplies `expected_version` and `changed_fields`. Changing the unit configuration creates a new immutable `unit_version`. Changing only descriptive metadata leaves the unit version intact. When changing the base unit on an unused product that already has alternate conversions, supply the complete replacement list and confirmations. Purchasing must enforce the used-base-unit guard before recording movements. Archived products are hidden from the default browse query and are available with `archived=true`.
- Suppliers accept an optional label, validated phone, terms text and nonnegative integer lead time in days. The authenticated owner can view supplier contact fields in the directory. Both create routes require a shop-scoped UUID `Idempotency-Key` and commit their saved response with the record.

**Implemented purchase orders, receiving and supplier settlement.** Migration `0008_purchasing_receiving` adds purchase orders and lines, supplier invoices, receiving evidence, inventory movements, and supplier payment allocations. All three POST routes use shop-scoped UUID idempotency keys. The receipt, audit evidence and stock/payable effects commit together after rechecking the authenticated owner under the SQLite writer reservation.

- Order items carry `product_id`, `unit_version`, `unit`, an exact decimal-string `quantity`, and optional `estimated_cost_paisa` for the line. Creation checks the current catalog unit version and freezes the conversion. An order records an expectation without a stock or payable effect. A product used by an order retains its base unit and precision. New alternate conversions do not reinterpret existing order lines.
- A receiving request carries the order's `expected_version` and current `expected_business_date`. Each item may specify an `order_line_id`, `invoice_line`, entered `quantity` in the order unit, and verified net `cost_paisa` for that line. Posting requires the supplier invoice reference, `charges_reconciled: true`, and line flags `confirmed: true` and `invoice_line_complete: true`. Verified zero-cost stock is accepted with zero payable. An unmatched, incomplete, unconfirmed, unrepresentable or excessive line stays pending with a `review_id` and reason. Submit it again with that ID and the corrected evidence to preserve the review chain. An invoice reference can be used for distinct invoice lines on one order. Each accepted line is permanently unique within that supplier invoice.
- A receipt's costs establish inventory value and the amount owed for the accepted lines. Order estimates and pending evidence contribute neither. The owner reconciles tax, freight and discounts into confirmed net line costs before posting. The inbound stock journal is append-only. Itemized sales, documented below, supply the outgoing stock movements and original cost allocations.
- A supplier payment records an actual amount, one method (`cash`, `bkash`, `nagad`, or `bank`), and explicit allocations to receipts from that supplier. Partial settlement is allowed and overpayment is rejected. The payment records money out separately from operating expenses. The paginated supplier ledger shows positive-liability receipts, payment amounts, and the current payable across all pages.

**Implemented itemized sales and settlement.** Migration `0009_itemized_sales` adds immutable sales-mode activation, invoices, invoice lines, and tenders. Invoice lines record outgoing stock quantities and original cost allocations. All writes use shop-scoped UUID idempotency keys and the existing authenticated writer reservation.

- The owner schedules a one-way switch with `POST /api/v1/shop/sales-mode/activate`, `expected_version: 1`, `confirmed: true`, and a future Dhaka `effective_business_date`. The saved version is 2. Legacy cash totals and manual credit sales are accepted only before the boundary. Itemized checkout is accepted from that boundary. Legacy revisions keep their original business dates.
- Sale items specify `product_id`, `expected_product_version`, `unit` and an exact decimal-string `quantity`. The current catalog price is per base unit. The service rejects an absent price, archived product or stale product version. It snapshots the conversion and price, rounds line gross half-up, and distributes the invoice discount by largest remainder with invoice line order breaking ties. The invoice gross is at most 100,000,000 paisa and its net total must be positive.
- The payment split lists actual amounts received using distinct methods from cash, bKash, Nagad and bank. It may be empty for a fully unpaid sale. Excess payment is rejected. A positive unpaid amount requires an active customer; the invoice-linked ledger entry records that obligation once and uses existing FIFO allocation for later collections. Direct revisions or a correction plan cannot change the derived due entry. Invoice lookup returns both original due and current remaining due.
- Receiving and checkout share the exact stock position. Checkout rejects quantities above available stock, deducts stock at the remaining-pool moving weighted average, rounds cost half-up, and assigns the final residual when the pool is depleted. Stock, original costs, invoice, tender, customer due and write receipt commit together.
- Daily reports use legacy entries before cutover and invoices from cutover. They expose itemized invoice count, checkout tender total and cost of goods. On an itemized day without invoices or sale changes, recorded sales and cost of goods are zero when the owner confirms an open, completely recorded day. They remain unknown without that confirmation. Invoice-linked dues and later collections do not increase sales totals. Entry CSV labels a derived due with its source invoice ID. Returns and source invoice corrections are documented below.

**Implemented source corrections and returns.** Migration `0010_returns_corrections` adds append-only sale adjustments, sale returns and supplier returns. The three POST routes require source IDs, expected versions, reasons, the current Dhaka business date and shop-scoped idempotency keys. Original invoices, receipts, tender and stock movements remain available for audit.

- Customer returns take a positive decimal quantity in the original sale unit and a condition of `sellable` or `damaged` on each original line. The service allocates both original cost and the effective net sales price cumulatively, so the last portion receives the remaining paisa. The credit settles only open obligations for the original invoice, before any refund. A refund requires the exact amount, method, and owner confirmation, and is capped by actual attributable payments. The ledger rejects historical corrections that would change allocations backing an issued refund.
- Sellable returns replenish stock at original allocated cost. A damaged return records receipt and disposal as paired effects on the same return line, leaves sellable quantity unchanged, and records a separate non-cash loss. Sale returns reverse sales and original cost on the return date.
- Source invoice adjustments accept corrected prices per original line and/or an invoice discount before any return has posted. Repricing does not change stock or original cost. Increases require incremental tender or a linked due for an active customer. Decreases use the same due and refund rules as returns. Changes to product or quantity use a return and a replacement sale. Invoice detail exposes original values, effective total, remaining due, returnable quantities and change history.
- Supplier returns take the original receipt movement ID and quantity in the saved order unit. They cap quantity by the original receipt and currently available stock, reduce stock at the current weighted-average cost, and prorate settlement at the original net receipt value. Credit applies only to the original receipt's payable. Any excess requires an actual confirmed supplier refund. Valuation variance is original settlement value minus carrying cost.

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `GET /products` | Browse catalog | q,cursor,limit | 200 Page<Product> | Scoped product masters and base units | Same barcode in different shops isolated |
| `POST /products` | Add product and units | name,base_unit,precision,units,sku?,barcode?,selling_price_paisa? | 201 Product | Create master and positive confirmed conversions | Reject duplicate shop SKU and fractional pieces |
| `GET /suppliers` | Browse suppliers | q,cursor,limit | 200 Page<Supplier> | Scoped supplier search | Same name distinct IDs |
| `POST /suppliers` | Create supplier | name,label?,phone?,terms?,lead_time_days? | 201 Supplier | Create supplier master | Invalid phone rejected |
| `GET /purchases` | List purchase orders | signed cursor, limit | 200 page of summaries | Newest first, shop-isolated | Read-only |
| `GET /purchases/{id}` | View current order | signed review cursor, review limit | 200 order detail | Current version and quantities, names, latest receipt summary, unresolved review leaves | Read-only |
| `POST /purchases` | Create purchase order | supplier_id,items,expected_receipt_date? | 201 PurchaseOrder | Create header and lines with expected quantities and cost | Order changes neither stock nor payable |
| `POST /purchases/{id}/receive` | Receive against order | items,invoice_ref,expected_version,expected_business_date | 201 ReceiptResult | Post verified received lines, payable and cost in one group; unmatched items pending review | Partial receipt exactly once |
| `POST /supplier-payments` | Settle supplier payable | supplier_id,amount_paisa,method,allocations,expected_business_date | 201 GroupReceipt | Post payment, money movement and allocation | Excess payment blocked; no expense duplication |
| `GET /suppliers/{id}/ledger` | Supplier balance and history | cursor,limit | 200 {payable_paisa,items,next_cursor,as_of} | Supplier account and allocations | Receipt minus eligible payments and returns matches |
| `POST /sales` | Post itemized invoice | items,discount_paisa?,customer_id?,payment_split,expected_business_date | 201 SaleReceipt | Post invoice lines, stock, cost snapshot, tender and due atomically | Last unit cannot sell twice |
| `POST /sales/{id}/returns` | Return sold items | lines with condition, refund?, expected_version, expected_business_date, reason | 201 SaleChangeReceipt | Cap cumulative units, original cost and attributable due; confirm actual refund | Paid invoice return leaves zero due |
| `POST /sales/{id}/adjustments` | Correct source invoice pricing | changes, payment?, refund?, expected_version, expected_business_date, reason | 201 SaleChangeReceipt | Preserve original invoice and stock effects, reconcile tender and due | Child edit rejected; totals reconcile |
| `POST /shop/sales-mode/activate` | Switch recording mode | effective_business_date,expected_version,confirmed | 200 SalesMode | Reconcile boundary and prior mode; persist activation version | Old client cannot double-count sales |
| `GET /inventory/summary` | Read current inventory | product_id?,cursor,limit | 200 InventoryPage | Read stock, reservations if enabled, open orders and freshness | Stale projection clearly marked |
| `GET /inventory/products/{id}/movements` | Trace stock history | cursor,limit | 200 Page<Movement> | Scoped ordered journal and source references | Rebuild equals authoritative quantity |
| `PATCH /products/{id}/reorder-settings` | Set planning assumptions | expected_version, expected_unit_version, lead_time_days, safety_stock, target_cover_days, review_interval_days, minimum_order_quantity, pack_quantity | 200 ReorderSettingsView | Validate exact base-unit quantities and store an owner-attributed revision | Reject zero packs, stale versions and invalid product precision |

### Import and review

**Implemented local evidence staging.** Migration `0012_private_evidence` adds owner-scoped sessions and immutable original-file metadata. Create a session with a purpose, `currency: "BDT"`, and an ordered inclusive `source_period` containing `date_from` and `date_to`. Session creation requires a UUID `Idempotency-Key`. Session status is `staging` and lists its files and byte totals.

Uploads are authorized before multipart parsing and reauthorized before attachment. Accept one file and one optional label per request. The intake checks actual structure for PDF, single-frame PNG and JPEG, UTF-8 CSV and macro-free XLSX. The caps are 10 MiB per file, 25 files and 100 MiB per session, 50 PDF pages, 20 megapixels per image, 100,000 tabular rows and 100 MiB expanded XLSX content. XLSX workbook relationships are checked, and external links, macros and unsafe packages are rejected. Spreadsheet formulas remain inert. Encrypted or malformed originals are rejected.

Identical bytes in one session return the existing file ID with `duplicate: true`. Originals use generated storage names outside SQLite. Download authorization checks the current bearer, shop, session and file. The response verifies file size and SHA-256 and serves an attachment without custom public URLs.

**Implemented durable local extraction.** Migration `0013_durable_extraction` adds shop-scoped jobs, per-file tasks and append-only raw records. The SQLite queue deduplicates requests by session, selected file set and parser version (`local-v1`). A standalone worker checks the original's integrity and extracts CSV rows, XLSX rows with sheet and cell locators, and selectable PDF text with page locators. Spreadsheet formulas are stored as text. Images and PDF pages without selectable text are flagged for OCR. Extraction stays local. A record is capped at 32 KiB and total output per file at 16 MiB.

Workers claim tasks with a two-minute lease and renew it every 30 seconds during parsing. Interrupted or transient work can be claimed again for up to three total attempts. Invalid files fail permanently. A task commits its records and final state together. Cancellation requires the current session version and stops queued and in-flight publication while preserving completed records and originals.

**Implemented customer ledger record review.** Migration `0014_evidence_review` stores append-only owner revisions. The records list returns a record ID, raw content, source locator and current review state. A correction supplies the full candidate with `customer_id`, `mapping_version` (the current customer version), `business_date` within the source period, `kind` and positive integer `amount_paisa`. Supported kinds are `opening`, `credit_sale`, `collection`, `debit_adjustment` and `credit_adjustment`. A correction returns the record to `unreviewed`.

An owner can mark a current candidate eligible or archive a record. Eligibility requires a complete candidate and a current, active customer mapping in the same shop. A decision batch applies atomically. Canceled sessions remain readable and block review writes. A future posting plan must revalidate the current candidate revision, customer mapping, event identity, source coverage, financial rules and owner approval. Review creates no ledger effects. Supplier, inventory and itemized sales review, OCR and posting remain future work.

**Implemented opening-only dry-run plans.** Migration `0015_opening_import_plans` stores immutable, server-hashed previews. The owner confirms source coverage and explicitly groups current eligible record versions that support the same opening. Grouped candidates must agree on customer, customer mapping version, opening amount and source date. The source date must be the last day of the source period, and the cutover date must be later. Different groups for one customer are flagged, even when their amounts match. An existing ledger entry for a customer blocks that customer's opening. Selected records from incomplete extraction and historical transactions are also flagged.

The preview returns its hash, status, effects, total paisa for those effects and any blocking exceptions. A blocked preview can still show effects for groups with no exceptions. Identical evidence and effects produce the same hash. The server freezes source locators, checksums, parser versions, decisions and customer versions. The request carries a UUID `Idempotency-Key`. No ledger amounts change during a dry run. Full transaction replay remains future work.

**Implemented approval of an exact opening plan.** Migration `0016_opening_plan_approvals` records the owner, plan hash and approval time in an immutable row per plan. Approval requires the current owner, matching `expected_hash` and explicit `confirmed: true`. Under the SQLite write lock the server reconstructs the plan from current eligibility, customer mappings, session version, source provenance and ledger history. It also verifies each selected original's bytes against its stored checksum. A blocked or stale plan cannot be approved. Retrying a still-current approval returns the original receipt. Later changes leave the historical receipt intact and require a new preview and approval. Execution is a separate phase and must revalidate the approved snapshot before writing ledger entries.

**Implemented execution of approved customer openings.** Migration `0017_opening_import_batches` stores one durable batch per approved plan and customer. Queue and post only on the approved Dhaka cutover day. If that day passes, an unposted opening needs a new dated preview and approval. The worker verifies the owner, approved snapshot, selected source records and file checksums, cancellation, current customer mapping and absence of live ledger history. It commits the opening and its batch receipt together under the SQLite write reservation. An interruption before commit leaves both recoverable. Temporary storage errors retry after five seconds within the cutover day. Permanent failures have stable error codes. Cancellation closes queued batches and preserves committed entries. Repeat commit requests with the same approved plan and hash expose current batch progress.

**Implemented customer opening reconciliation.** The owner-only report uses one read transaction for session review counts and opening totals. It sums original amounts from ledger entries linked by durable batch receipts and effective amounts after ledger revisions. Later collections do not change the effective opening amount. Per-plan details distinguish planned, approved, queued, posted, failed and canceled openings, with record and file references, blocked preview exceptions, and the difference between approved and originally posted amounts. Session totals count each posted ledger entry once and cover the entire session even when plans are paginated or filtered.

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `POST /migration/sessions` | Start a private import | purpose,currency,source_period | 201 Session | Create staging session owned by shop | Session has no live posting |
| `POST /migration/sessions/{id}/files` | Attach evidence | multipart file and source metadata | 201 SourceFile | Verify file limits/type, private storage, checksum and immutable locator | Repeated file warned; invalid format rejected |
| `POST /migration/sessions/{id}/analyze` | Queue extraction | file_ids, parser_version (optional) | 202 ExtractionJobView | Durable SQLite job and tasks | Equivalent requests return the same job |
| `GET /migration/sessions/{id}` | Poll session progress | — | 200 SessionStatus | Read counts and exceptions by category | Foreign session hidden |
| `GET /migration/sessions/{id}/records` | Inspect extracted evidence and current review | job_id, file_id, cursor, limit (all optional) | 200 Page<ExtractedEvidenceView> | Return raw provenance and latest candidate revision | Foreign records and filters are hidden |
| `PATCH /migration/sessions/{id}/records/{record_id}` | Correct extraction | expected_version, corrected_fields, reason | 200 RecordReviewView | Append correction and clear prior eligibility | Stale version rejected |
| `POST /migration/sessions/{id}/decisions` | Decide eligibility | records with record_id and expected_version, decision, reason | 200 list of RecordReviewView | Append decisions atomically for up to 50 records | Incomplete or stale candidates cannot become eligible |
| `POST /migration/sessions/{id}/plans` | Preview customer openings | Idempotency-Key, expected_session_version, cutover_mode, cutover_business_date, source_coverage_confirmed, decisions with grouped record versions | 201 OpeningImportPlanView | Freeze a canonical preview with source provenance and projected effects | Existing ledger activity, duplicate openings and replay records block the affected opening |
| `POST /migration/plans/{id}/approve` | Approve exact opening plan | expected_hash, confirmed | 200 OpeningPlanApprovalView | Revalidate the plan and original files, then record the actor, hash and approval time | Blocked plans, changed evidence and new ledger activity prevent approval |
| `POST /migration/sessions/{id}/commit` | Queue approved customer openings and inspect progress | plan_id, approved_hash | 202 OpeningImportExecutionView | Post one approved customer opening and receipt per transaction on the Dhaka cutover day | An interruption cannot post an opening twice and cancellation preserves posted entries |
| `GET /migration/sessions/{id}/report` | Reconcile opening import outcomes | plan_id, cursor, limit (optional) | 200 ImportReconciliationReport | Read approved amounts, batch outcomes, ledger originals and effective revisions with evidence references | Preserve posted totals after cancellation, distinguish later revisions and hide foreign plans |

### Analysis, notifications and account data

**Implemented product reorder settings.** Migration `0019_product_reorder_settings` stores owner-attributed setting revisions per product and shop. Supply whole days from 0 through 366 and exact decimal-string quantities in the current base unit. Safety stock and minimum order quantity may be zero. The pack quantity must be positive. Use `expected_version: 0` to create settings and the latest settings version for edits. `expected_unit_version` checks the current catalog units. Product detail exposes the saved settings. Changing the base unit or its precision marks those settings as needing reconfirmation. Saving settings does not generate order recommendations or create purchase orders.

**Implemented shop day coverage.** Migration `0018_shop_day_coverage` stores versioned owner confirmations for completed Dhaka business days. Set `open_status` to `open`, `closed` or `unknown`. An open day can have `complete`, `incomplete` or `unknown` recording status. Use `not_applicable` for a closed day and `unknown` when its open status is unknown. Use `expected_version: 0` for the first confirmation and the latest version for corrections. The daily report includes the current confirmation or version zero when absent. A completely recorded legacy open day can report total sales without an explicit cash entry. A coverage confirmation does not create financial entries or suppress recorded activity.

**Implemented product performance reporting.** Owners can read one product across up to 366 inclusive Dhaka business dates ending no later than today. Itemized sale lines contribute net revenue after discounts and the frozen cost allocation. Price changes contribute the difference from the immediately previous line price on their posting day, and returns deduct the saved return value and reverse the allocated cost on their posting day. Damaged return loss is shown separately. The report exposes recorded amounts, exact base-unit quantities, known costs and unknown-cost quantities. Pre-itemized, incomplete and unknown days remain visible in recording coverage and prevent a complete period gross profit. Unknown sale or return costs also withhold gross profit. Gross margin is rounded to integer basis points and requires positive net revenue and complete gross profit.

**Implemented observed product demand and baseline evaluation.** The report uses the inventory journal and the owner's day coverage to classify each requested Dhaka day. Only complete itemized open days with known positive stock at the start and after every journal event contribute demand observations. Any journal point at zero or below marks stockout exposure. A day starting without stock history has unknown exposure. Positive sales on excluded days remain visible as observations. Demand uses original itemized sold quantities in the product's base unit. Returns do not erase those observations.

The rolling mean ends at `date_to` and requires at least 14 eligible days across the last 28 calendar days. A historical baseline predicts an eligible day using only its preceding 28 calendar days and the same 14-day minimum. The report returns the mean absolute error and number of evaluated days when comparisons exist. Future forecasts and their acceptance thresholds remain subject to a separate decision.

**Implemented product reorder recommendations.** The report uses the exact mean of eligible sales over the 28 completed calendar days before today's Dhaka business date, with at least 14 eligible days. It starts from current sellable stock and credits only the unreceived portion of owner-created purchase orders on their expected arrival dates from today through the horizon. Undated, overdue and later orders are shown separately. A shortage before the earliest arrival of a new order is reported independently. The recommended order covers the lowest projected stock from the new order's arrival through the horizon plus the safety stock target. Positive shortfalls round up to satisfy minimum order and pack size. A zero shortfall stays zero. Missing or stale settings and insufficient evidence withhold the quantity. The report is read-only. The system has no stock reservations and this report does not create orders.

**Implemented in-app stock alerts.** Migration `0020_stock_alert_episodes` stores one unresolved episode per shop, product and condition. A product with stock history at zero triggers `stockout`; a current projection with a shortage before a new order could arrive triggers `projected_shortage`. The existing local worker evaluates products individually and starts a new scan 60 seconds after the previous scan completes. A verified recovery resolves the episode. A recurrence starts a new one. Missing demand evidence or a forecast check older than five minutes or from a prior Dhaka day marks a projected episode uncertain and hides it from the default active view. Unknown evidence does not resolve an episode. Read, dismiss and time-bounded snooze are owner actions separate from condition state. Notifications stay inside the application.

**Implemented local text assistance.** The assistant matches supported Bengali and English phrases to one authorized report or asks for clarification. It accepts at most one explicit entity UUID. Exact local names can select a record, and matches with the same name require owner selection. Date-sensitive reports accept the corresponding Dhaka day or a structured period. Responses contain typed metrics, a fixed drill-down route, the snapshot time and a version where available. Daily new due sums effective credit-sale ledger entries for the selected day, including checkout dues after itemized cutover. The assistant reads from existing report and ledger services, keeps unknown values null and has no outbound model calls or write actions.

**Implemented private shop export.** Migration `0021_account_exports` records export jobs and authorized downloads. An explicitly confirmed owner request is idempotent by shop and key. The worker assembles a ZIP of allowlisted shop business tables as JSON Lines, with revisions, unresolved import records and original evidence. A manifest records the snapshot time, size and SHA-256 of each member. Credentials, session/reset tokens, other shops and operational idempotency receipts are excluded. The worker fences publication by its lease and retries interrupted work up to three attempts. Status and download require active owner authorization. The completed ZIP expires after 24 hours and the continuous worker removes expired and abandoned copies. Request and download audit metadata survive expiry. Original business rows and evidence remain in place.

**Implemented privacy request intake.** Migration `0022_privacy_requests` records a verified shop owner's `access`, `correction` or `erasure` request and optional details up to 500 characters. The case and idempotency receipt commit together. The API returns the case ID, request type, submission time and `pending_review` status, without echoing details. Intake records the request only. Review, response, erasure and retention decisions remain separate. No operator role or external contact is triggered.

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `GET /reports/product-performance` | Revenue, cost and gross margin | product_id, date_from, date_to | 200 ProductPerformanceReport | Aggregate itemized effects by posting date and evaluate shop recording and cost coverage | Price revisions use the prior line price, unknown costs withhold gross profit |
| `GET /reports/demand` | Observed demand and coverage | product_id, date_from, date_to | 200 DemandReport | Classify daily exposure, calculate rolling demand and backtest the prior-window baseline | Closed, missing, stockout and confirmed zero remain distinct |
| `GET /reports/reorder` | Explain reorder quantity | product_id, as_of, cursor, limit (optional) | 200 ReorderReport | Project current stock and dated inbound with evidence-gated demand, safety stock, minimum order and pack | Late inbound cannot erase earlier shortage |
| `GET /notifications` | List in-app alerts | status, cursor, limit (optional) | 200 Page<StockNotificationView> | Read shop-scoped stockout and projected-shortage episodes and interactions | Restock and later depletion form a new episode |
| `PATCH /notifications/{id}` | Read, dismiss or snooze | action, expected_version, until for snooze | 200 StockNotificationView | Update the owner's interaction state with an optimistic version | Dismissal does not resolve the condition |
| `POST /assistant/query` | Answer locally from authorized reports | question, at most one entity UUID, optional period | 200 AssistantAnswer or AssistantClarify | Match an allowlisted intent and read its owner-scoped source | Same-name queries clarify and foreign identifiers are hidden |
| `POST /account/export` | Request private shop export | Idempotency-Key, scope=own_shop, confirmed=true | 202 AccountExportView | Queue the owner-only archive and manifest | Include evidence and revisions, omit credentials and foreign rows |
| `GET /account/export/{id}` | Poll or download export | download (optional) | 200 AccountExportView or ZIP | Check the active owner and expiry; verify the file before streaming and record authorization | Expired, revoked and foreign downloads denied |
| `POST /account/privacy-requests` | Record privacy request for review | Idempotency-Key, request_type, optional details | 201 PrivacyRequestReceipt | Append the verified owner's request and save its receipt | Tenant-scoped replay and unchanged ledger and evidence |

### Required workflows with proposed route names

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `POST /purchase-receipts/{id}/returns` | Return purchased goods | lines, refund?, expected_version, expected_business_date, reason | 201 SupplierReturnReceipt | Remove stock, credit the original payable, confirm any actual supplier refund and record valuation variance | Paid-up supplier return cannot create negative payable |
| `POST /inventory/adjustments` | Open stock, count or register damage | product_id, kind, quantity, unit, unit_version, value_paisa?, reason, expected_version, expected_business_date | 201 InventoryAdjustmentReceipt | Append the observation and stock effects under the shop writer reservation | Unknown initial cost remains unknown |
| `PUT /shop/day-coverage/{date}` | Confirm recording completeness | open_status, recording_status, expected_version | 200 ShopDayCoverageView | Append owner confirmation under the shop and Dhaka business date | Closed, confirmed zero and missing data remain distinct |
| `POST /migration/sessions/{id}/cancel` | Stop pending extraction | Idempotency-Key, expected_version, reason | 200 MigrationSessionView | Cancel pending tasks and fence in-flight workers | Completed records survive and canceled workers cannot publish |
| `GET /migration/sessions/{id}/files/{file_id}` | Inspect original evidence | locator? | 200 PrivatePreview | Authorize shop, session, file and page; bounded private link or stream | Other owner cannot read file bytes |
| `GET /sales/{id}` | Inspect original invoice for return | — | 200 SaleDetail | Read original quantities, net amounts, allocations and returned quantities | Return workflow uses remaining eligible units |
| `GET /products/{id}` | Inspect product and units | — | 200 ProductDetail | Read current version, conversions and source pointers | Foreign product hidden |
| `PATCH /products/{id}` | Edit master data or archive | expected_version,changed_fields | 200 Product | Preserve used base unit; version future conversions | Historical movement unaffected |

**Inventory adjustments and stock history.** Migration `0011_inventory_adjustments` adds an append-only adjustment and observation journal. The owner may open positive stock once before the first stock movement. Physical counts enter the resulting total and can record zero. A matching count records a zero-delta observation. Damage enters a positive quantity removed. Adjustments check the stock version, catalog unit version, and current Dhaka date. A surplus may have a confirmed integer value or an unknown cost. Shortages and damage preserve the known non-cash loss and expose the quantity with an unknown loss value.

Current stock and history use the same signed source effects from receipts, sales, returns and adjustments. Summary includes known and unknown quantities, known carrying value, total carrying value when complete, and unreceived order quantities. Unknown stock is consumed first for sales, count shortages and damage. The known portion uses moving weighted-average cost. Partial customer returns restore the originating known/unknown share cumulatively at the product precision. Supplier returns require enough known-cost stock. Sales and reports preserve the known cost component and show total cost as unknown when a movement includes unknown-cost stock.

**Worked example.** With an authorized owner's customer owing 110000 paisa, POST /api/v1/entries with a new UUID key and `{"kind":"collection","customer_id":"11111111-1111-4111-8111-111111111111","amount_paisa":20000,"expected_business_date":"2026-11-25"}` should return 201 and a balance of 90000 paisa on that booking day. Replay returns the same receipt. Sending another payload with that key returns 409 KEY_REUSED. Tests should supply a controlled clock.

**Scaling.** Start with one API deployment and a durable worker using the same service code. Inspect query plans and p95 latency before changing indices or concurrency granularity. Add worker concurrency with leases and per-tenant fairness. Make file processors independently restartable. A new inventory location or commercial billing feature requires its own approved accounting and permission rules.
