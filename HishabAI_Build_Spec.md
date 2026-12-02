# HishabAI engineering specification

**Working baseline | 25 November 2026; environment setup aligned 26 November 2026 | Backend-first, SQLite-first.** The inherited baseline attributes product scope to a full-project v2.3 specification and a subsequent engineering brief; those source documents are not present in this checkout, so completeness against them cannot be independently verified here. The current supplied requirements establish SQLite-first and backend-first delivery. Voice remains excluded. This document defines target behavior. The [Universal Backend Architecture Guide](Universal_Backend_Architecture_Guide_for_Codex.md) defines the simple backend structure; the owner authorized that structure for the environment setup. [Implementation progress](IMPLEMENTATION_PROGRESS.md) records observations and executable evidence. [README](README.md) covers operator setup. [Agent instructions](AGENTS.md) govern changes.

## Evidence and decisions

The owner confirmed a new project, authorized environment setup and subsequently authorized incremental backend development. Complete and test one part, then stop and obtain explicit permission before the next part. Git uses main; the owner authorized committing and pushing the verified environment/health checkpoint while preserving the existing remote history. The root uv manifest and lock remain authoritative, with a generated requirements.txt compatibility export. The active environment is backend/.venv; the earlier init/ environment and greeting-only root main.py are preserved. This canonical filename replaces references to HishabAI_Build_Spec (2).md, which is retained as a historical copy.

The runnable setup contains typed local settings, a FastAPI app exposing built-in documentation/OpenAPI and the two public health probes, shared SQLAlchemy metadata/engine/sessions, a router package, Alembic configuration and setup tests. The health module is implemented; identity/session storage and protected identity routes are now implemented as the first authentication foundation. Accounting/shop tables and routes, public signup/login/recovery, admin, workers and integrations remain unimplemented. Revision `0001_identity` creates the actual identity/session schema. Settings load backend/.env; local database paths resolve relative to backend/. Development and test storage are separate file-backed SQLite databases. See README.md for verified commands.

```text
backend/
  app.py                 FastAPI app and future router registration
  config.py              typed settings
  database.py            shared Base, engine, sessions and get_db()
  table.py               User and AuthSession models
  schemas.py             health, identity and safe error schemas
  auth/auth.py           password hashing, sessions and identity verifier
  routers/identity.py    protected identity and logout routes
  routers/__init__.py
  routers/health.py       public liveness/readiness probes
  alembic.ini
  alembic/env.py
  alembic/script.py.mako
  alembic/versions/       0001_identity
  tests/                 setup and health verification
  .env.example, .gitignore
  .env, .local/, .venv/   ignored local files
```

Keep these responsibilities simple and separate. Do not pre-create service/repository packages, admin modules, workers or external integrations. The lowercase auth/ package now serves the approved authentication foundation. Add a layer only when an implemented feature justifies it and the owner approves structural expansion. Financial transaction boundaries, tenant-scoped data access and one implementation per business rule remain required regardless of file layout. The current session helper does not yet implement financial write reservation/retry semantics.

**Identity decision - 2 December 2026.** The owner selected app-managed email/password authentication and explicitly limited this phase to password/session security. The application owns password hashes and revocable sessions; email-verified signup, public login, recovery and refresh remain later approved work. Email delivery and the remaining lifecycle contracts must be resolved before those routes are implemented. Supabase remains only a later database target. OCR provider, hosting region, retention obligations and whether any local data should reach production need owner inputs at their respective gates. Use synthetic fixtures meanwhile. The [readiness review](IMPLEMENTATION_PROGRESS.md#readiness-review--26-november-2026) identifies incomplete schemas and financial decisions; recording a gap does not approve a new business rule.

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

Application endpoints use `/api/v1`. Health paths are unprefixed. Every path parameter named id or ending in _id is a UUID. Dates are shop-local ISO dates. GET arguments are query parameters and have no request body. Non-GET arguments are JSON body fields unless marked multipart. A question mark marks an optional field. The table describes planned contracts. The final group names proposed routes for specified business actions whose path v2.3 left open. Check these names against the actual repository before freezing OpenAPI. App-managed signup, confirmation, login, refresh and password-reset request/confirmation remain required future routes. Protected local/global logout are implemented in the foundation contract below.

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

The approved phase is a security foundation, not a usable signup/login flow. It exposes no public issuer, verification bypass, account seed, refresh or recovery endpoint. Only tests provision synthetic verified accounts. This phase does not create shops or grant business capabilities.

- `User`: UUID, unique email, Argon2id password hash, UTC creation/verification microseconds, disabled flag and nonnegative auth generation. Email normalization and delivery contracts belong to the signup phase; no public email input is accepted here.
- `AuthSession`: UUID, restrictive user foreign key, unique SHA-256 token digest, UTC creation/expiry/revocation microseconds. Raw tokens and passwords are never persisted. Tokens are opaque 32-byte CSPRNG values, sent only in `Authorization: Bearer ...`; no JWT signing secret is needed.
- Password foundation accepts 15-128 Unicode characters without trimming or composition rules. `pwdlib[argon2]` hashes and verifies passwords and upgrades old parameters on successful session issuance.
- Sessions have a fixed 30-minute absolute lifetime; no renewal or refresh is implemented. Every protected request checks current account status, email verification, expiry and revocation directly in SQLite, without a cache. A missing, malformed, unknown, expired or revoked credential returns the same 401.
- Internal issuance requires a correct password and an already verified, enabled account. It runs Argon2 outside the writer lock, then reserves the SQLite writer and rechecks password hash, eligibility and auth generation. It must not be exposed until verified signup and login throttling are implemented.
- Logout rechecks the caller under `BEGIN IMMEDIATE`. Global logout invalidates all existing sessions for that user and increments the auth generation, cancelling issuance already in progress. Another user's sessions remain intact. This is an auth-specific transaction boundary, not the future financial transaction adapter.
- All API responses are non-cacheable and carry a generated `X-Request-ID`. Error bodies are `{error:{code,message_bn,request_id}}`. Foundation codes: `AUTH_REQUIRED` (401, Bearer challenge), `INVALID_INPUT` (422), `DEPENDENCY_UNAVAILABLE` (503), `INTERNAL_ERROR` (500). Diagnostics omit credentials, SQL and business data. Health retains its `{status}` contract.
- Synthetic identity verifiers and dependency overrides are accepted only with explicit `APP_ENVIRONMENT=test`; application creation/startup rejects them in development/production. Production code includes no synthetic verifier implementation.

| Method and path | Input / authorization | Result |
|---|---|---|
| `GET /api/v1/me` | Active verified Bearer session | 200 `{user_id,shop:null,capabilities:[]}`; shop/capability behavior expands only with its approved phase. |
| `POST /api/v1/auth/logout` | Active verified Bearer session; absent/null/empty JSON body | 204, revokes the current device session. |
| `POST /api/v1/auth/logout-all` | Active verified Bearer session; absent/null/empty JSON body | 204, revokes the caller's sessions across devices. |

Logout bodies reject extra fields, including owner/shop IDs. Reusing a revoked token returns 401. Schema changes are explicit Alembic operations; startup never creates tables. An unmigrated database now returns 503 from readiness. PostgreSQL parity is untested and requires a later approved phase.

### Shop and khata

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
| `POST /customers/{id}/writeoffs` | Forgive part of unpaid debt | amount_paisa,reason,expected_version,confirmed | 201 GroupReceipt | Credit adjustment, no money movement | 900 collected + 100 forgiven clears 1000 |
| `GET /reports/daily` | Daily operating report | date? | 200 DailyReport | Aggregate effective entries or itemized sources under one snapshot | Missing cash vs confirmed zero; later revision count |
| `GET /reports/outstanding` | Total positive dues | cursor,limit | 200 {total_outstanding_paisa,customer_count,items,next_cursor,as_of} | Aggregate before pagination; stable digest detects change | 900+500=1400 at limit 1 |
| `GET /exports/entries.csv` | Download filtered entries | date_from,date_to | 200 UTF-8 CSV with BOM | Read selected shop and dates; neutralize formula-like user text | 31-day window, escaping, no phone |

### Catalog, purchasing and sales

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `GET /products` | Browse catalog | q,cursor,limit | 200 Page<Product> | Scoped product masters and base units | Same barcode in different shops isolated |
| `POST /products` | Add product and units | name,base_unit,precision,units,sku?,barcode?,selling_price_paisa? | 201 Product | Create master and positive confirmed conversions | Reject duplicate shop SKU and fractional pieces |
| `GET /suppliers` | Browse suppliers | q,cursor,limit | 200 Page<Supplier> | Scoped supplier search | Same name distinct IDs |
| `POST /suppliers` | Create supplier | name,label?,phone?,terms?,lead_time_days? | 201 Supplier | Create supplier master | Invalid phone rejected |
| `POST /purchases` | Create purchase order | supplier_id,items,expected_receipt_date? | 201 PurchaseOrder | Create header and lines with expected quantities and cost | Order changes neither stock nor payable |
| `POST /purchases/{id}/receive` | Receive against order | items,invoice_ref,expected_version,expected_business_date | 201 ReceiptResult | Post verified received lines, payable and cost in one group; unmatched items pending review | Partial receipt exactly once |
| `POST /supplier-payments` | Settle supplier payable | supplier_id,amount_paisa,method,allocations,expected_business_date | 201 GroupReceipt | Post payment, money movement and allocation | Excess payment blocked; no expense duplication |
| `GET /suppliers/{id}/ledger` | Supplier balance and history | cursor,limit | 200 {payable_paisa,items,next_cursor,as_of} | Supplier account and allocations | Receipt minus eligible payments and returns matches |
| `POST /sales` | Post itemized invoice | items,discount_paisa?,customer_id?,payment_split,expected_business_date | 201 SaleReceipt | Post invoice lines, stock, cost snapshot, tender and due atomically | Last unit cannot sell twice |
| `POST /sales/{id}/returns` | Return sold items | lines,condition,refund_method?,expected_version,expected_business_date | 201 ReturnReceipt | Cap cumulative units, original cost and attributable due; confirm actual refund | Paid invoice return leaves zero due |
| `POST /sales/{id}/adjustments` | Correct source invoice | changes,expected_version,reason | 201 GroupReceipt | Validate or reject dependent stock and financial effects as a group | Child edit rejected; totals reconcile |
| `POST /shop/sales-mode/activate` | Switch recording mode | effective_business_date,expected_version,confirmed | 200 SalesMode | Reconcile boundary and prior mode; persist activation version | Old client cannot double-count sales |
| `GET /inventory/summary` | Read current inventory | product_id?,cursor,limit | 200 InventoryPage | Read stock, reservations if enabled, open orders and freshness | Stale projection clearly marked |
| `GET /inventory/products/{id}/movements` | Trace stock history | cursor,limit | 200 Page<Movement> | Scoped ordered journal and source references | Rebuild equals authoritative quantity |
| `PATCH /products/{id}/reorder-settings` | Set planning assumptions | expected_version,lead_time,safety_stock,target_cover,review_interval,MOQ,pack | 200 ReorderSettings | Validate units, pack>0 and version; invalidate metrics | Zero order remains zero |

### Import and review

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `POST /migration/sessions` | Start a private import | purpose,currency,source_period | 201 Session | Create staging session owned by shop | Session has no live posting |
| `POST /migration/sessions/{id}/files` | Attach evidence | multipart file and source metadata | 201 SourceFile | Verify file limits/type, private storage, checksum and immutable locator | Repeated file warned; invalid format rejected |
| `POST /migration/sessions/{id}/analyze` | Queue extraction | file_ids,parser_version? | 202 JobRef | Outbox and logical job identity; preserve prior run | Duplicate delivery produces one result |
| `GET /migration/sessions/{id}` | Poll session progress | — | 200 SessionStatus | Read counts and exceptions by category | Foreign session hidden |
| `GET /migration/sessions/{id}/records` | Inspect extracted candidates | filters,cursor,limit | 200 Page<ExtractedRecord> | Join raw locator, candidate and reconciliation state | Conflicting signs stay under review |
| `PATCH /migration/sessions/{id}/records/{record_id}` | Correct extraction | expected_version,corrected_fields,reason | 200 CorrectedRecord | Append correction; preserve raw and invalidate affected approval | Stale version rejected |
| `POST /migration/sessions/{id}/decisions` | Decide eligibility | record_ids,decision,mapping_version,reason | 200 DecisionSummary | Version decision per eligible record; critical exceptions block approval | Archive has no financial effect |
| `POST /migration/sessions/{id}/plans` | Calculate dry run | decisions,cutover_mode,entity_mappings | 201 {plan_id,hash,effects,exceptions} | Build server-canonical plan with expected versions and totals | Replay and opening overlap blocked |
| `POST /migration/plans/{id}/approve` | Approve exact plan | expected_hash,confirmed | 200 ApprovalReceipt | Record actor and immutable plan version after review | Changed mapping invalidates approval |
| `POST /migration/sessions/{id}/commit` | Apply approved plan | plan_id,approved_hash | 202 BatchRef | Revalidate versions, post dependency groups and links, retain durable receipts | One invoice in three sources counted once |
| `GET /migration/sessions/{id}/report` | Reconcile import outcome | — | 200 ImportReport | Read section totals, differences, partial groups and evidence | Separate committed, failed, pending and archived |

### Analysis, notifications and account data

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `GET /reports/product-performance` | Revenue, cost and gross margin | product_id,date_from,date_to | 200 PerformanceReport | Aggregate sales and allocated costs with coverage | Unknown cost does not imply zero profit |
| `GET /reports/demand` | Demand and coverage | product_id,date_from,date_to | 200 DemandReport | Use completed valid exposures, forecasts and baseline errors | Closed, missing, stockout, true zero separated |
| `GET /reports/reorder` | Explain reorder quantity | product_id?,as_of? | 200 ReorderReport | Time-phase eligible inbound, lead time, MOQ and pack | Late order cannot clear earlier shortage |
| `GET /notifications` | List in-app alerts | status?,cursor,limit | 200 Page<Alert> | Read scoped episodes and interaction state | Restock and new depletion form new episode |
| `PATCH /notifications/{id}` | Read/dismiss/snooze | action,until?,expected_version | 200 Alert | Update owner interaction separately from condition | Dismiss does not resolve stockout |
| `POST /assistant/query` | Answer from authorized reports | question,customer_id?,supplier_id?,product_id?,session_id?,period? | 200 Answer or Clarify | Allowlisted routed read with independent scope and evidence checks; quota separate | Same-name query clarifies; no unauthorized evidence |
| `POST /account/export` | Request complete data export | scope=own_shop,confirmed | 202 JobRef | Queue full owner-only archive and checksum manifest | Include evidence, revisions and unresolved imports |
| `GET /account/export/{id}` | Poll or retrieve export | — | 200 ExportStatus | Authorize each retrieval; short-lived private download when ready | Expired or foreign download denied |
| `POST /account/privacy-requests` | Record data request | request_type,details? | 201 CaseRef | Track verification, limited disclosure and audited resolution | Erase only eligible fields under approved policy |

### Required workflows with proposed route names

| Method and path | Purpose | Inputs | Success | DB operation and business rule | Specific acceptance test |
|---|---|---|---|---|---|
| `POST /purchase-receipts/{id}/returns` | Return purchased goods | lines,credit_or_refund,expected_version,reason | 201 ReturnReceipt | Reduce stock; credit eligible payable or record actual supplier refund; record valuation variance | Paid-up supplier return cannot create negative payable |
| `POST /inventory/adjustments` | Open stock, count or register damage | product_id,kind,quantity,unit,value_paisa?,reason,expected_version | 201 GroupReceipt | Controlled movement and valuation with source/actor; no direct balance edit | Unknown initial cost remains unknown |
| `PUT /shop/day-coverage/{date}` | Confirm recording completeness | open_status,recording_status,expected_version | 200 Coverage | Persist owner confirmation and dirty affected metrics | Closed vs true zero vs missing distinguished |
| `POST /migration/sessions/{id}/cancel` | Stop pending work | expected_version,reason | 200 SessionStatus | Mark cancellation, stop future groups and retain completed effects | Partial commit remains traceable |
| `GET /migration/sessions/{id}/files/{file_id}` | Inspect original evidence | locator? | 200 PrivatePreview | Authorize shop, session, file and page; bounded private link or stream | Other owner cannot read file bytes |
| `GET /sales/{id}` | Inspect original invoice for return | — | 200 SaleDetail | Read original quantities, net amounts, allocations and returned quantities | Return workflow uses remaining eligible units |
| `GET /products/{id}` | Inspect product and units | — | 200 ProductDetail | Read current version, conversions and source pointers | Foreign product hidden |
| `PATCH /products/{id}` | Edit master data or archive | expected_version,changed_fields | 200 Product | Preserve used base unit; version future conversions | Historical movement unaffected |

**Worked example.** With an authorized owner's customer owing 110000 paisa, POST /api/v1/entries with a new UUID key and `{"kind":"collection","customer_id":"11111111-1111-4111-8111-111111111111","amount_paisa":20000,"expected_business_date":"2026-11-25"}` should return 201 and a balance of 90000 paisa on that booking day. Replay returns the same receipt. Sending another payload with that key returns 409 KEY_REUSED. Tests should supply a controlled clock.

**Scaling.** Start with one API deployment and a durable worker using the same service code. Inspect query plans and p95 latency before changing indices or concurrency granularity. Add worker concurrency with leases and per-tenant fairness. Make file processors independently restartable. A new inventory location or commercial billing feature requires its own approved accounting and permission rules.
