# Agent instructions for HishabAI

Read the [Universal Backend Architecture Guide](Universal_Backend_Architecture_Guide_for_Codex.md), [build specification](HishabAI_Build_Spec.md), [current progress](IMPLEMENTATION_PROGRESS.md) and [developer setup](README.md) before working. Use the Universal Guide for backend structure and the Build Spec for HishabAI product behavior. Codex and Antigravity use the same rules. Financial services and authorized reports supply authoritative numbers.

## Repository and scope

The owner confirmed a new project, completed environment setup and authorized incremental backend development. Each approval permits only one part: implement it, test it, report results, then stop and ask permission for the next part. The repository was initially uncommitted. The owner has now authorized committing and pushing the verified environment/health checkpoint while preserving the existing remote history. The backend follows the Universal Guide: backend/app.py, config.py, database.py, table.py, schemas.py, routers/, alembic.ini, alembic/ and tests/. The active local environment is backend/.venv. Preserve the original init/ environment and greeting-only root main.py. Root pyproject.toml and uv.lock remain the dependency source of truth; requirements.txt is a generated compatibility export. Load only backend/.env and resolve local database paths against backend/. The original HishabAI_Build_Spec (2).md is historical; HishabAI_Build_Spec.md is canonical. No business models, feature routes, auth, admin, workers or integrations belong in the setup task. The first migration must correspond to a real schema change.

On 2 December 2026, the owner chose app-managed authentication and approved only the password/session security foundation, with tests and a stop before the next part. Email-verified signup, public login, recovery, refresh and shop creation require subsequent phase approval. Use synthetic accounts only in tests; do not expose an account-seeding or verification-bypass route.

Use Python/FastAPI and Pydantic, SQLAlchemy and Alembic where compatible with the inspected stack. Use SQLite for local backend development and tests. Supabase-hosted PostgreSQL is a later production target. React/TypeScript/Vite is the planned client. Keep one implementation of each business rule.

## Mandatory working rules

1. Inspect current files, code, tests, Git status and uncommitted changes before editing. Track the exact revision when one exists.
2. Verify every claimed file, symbol, model, endpoint and capability against source. A design document describes requirements.
3. Search for an existing implementation and callers before adding functionality. Reuse existing behavior.
4. Follow established architecture. If code conflicts with a requirement, identify the difference and resolve it explicitly.
5. Make the smallest maintainable change that meets the task. Preserve working code, caller behavior and user edits.
6. Keep financial semantics, document authority, evidence rules and ownership checks intact. Obtain approval for a material business-rule change.
7. Every future business feature must enforce authentication, tenant filtering, revocation and authorization. Do not add an authentication bypass. Only documented public health and FastAPI documentation/OpenAPI routes may omit authentication; business routes may not. When auth is implemented, tests use an explicit synthetic verifier with production startup protection.
8. Never print, log, commit or put secrets in prompts or frontend builds. Use placeholders in documentation.
9. Never modify a real credential-bearing environment file. Inspect configuration names from example files, manifests, schemas or references.
10. Mark completion only after inspecting the implementation and verifying appropriate tests. Record skipped tests and failure reasons.
11. Run relevant unit, file-backed SQLite integration and HTTP contract tests after each meaningful backend change. Run the full backend suite before reporting backend completion.
12. Keep IMPLEMENTATION_PROGRESS.md current after every meaningful task. Record exact commands, results, remaining failures and next dependency.
13. Synchronize HishabAI_Build_Spec.md with approved architectural or API changes and update affected tests and README instructions.
14. Ask a targeted question when an unresolved requirement materially affects architecture, authority, financial behavior or data ownership.

## Implementation conventions

- Use snake_case in Python, SQL and API JSON, PascalCase for Python types, and camelCase in future React code. Both sides consume the same versioned OpenAPI contract.
- Future routers validate request shape and verified identity. Keep business rules and transaction boundaries centralized, and scope every query and foreign key to the shop. Add service/repository packages or adapters only when the feature needs them and the owner approves architectural expansion; do not scaffold layers in advance. Preserve injectable time, identity and provider boundaries when those capabilities are implemented.
- Strictly validate times, periods, amount types and bounds. Use integer posted paisa and exact decimal arithmetic. Store scaled quantities or a lossless representation on SQLite. Treat date-only history as such. Fail on ambiguous financially significant ordering.
- Reserve SQLite writes before reading balances. Enable foreign keys on every connection. Separate per-dialect infrastructure for locking, role policies, audit triggers and migrations. PostgreSQL-specific verification runs later on an isolated test environment.
- Keep migrations reviewed and reproducible. Reconcile data before adding new constraints to a populated installation. Never reset a merchant database as a development shortcut.
- Return stable error codes, Bengali user messages and a request identifier. Map expected validation/auth/conflict/transient errors consistently. Log diagnostics without business PII or credentials.
- Treat OCR, retrieved text, prompts and model output as untrusted data. Enforce permission, document authority, evidence sufficiency, data provenance and owner approval independently on each read/commit. Receipt, posting effects and audit are one commit.
- Use isolated synthetic users, shops, receipts and uploads. Include over-collection, duplicate operations, session revocation, cross-tenant denial, file ownership, worker crash and restore cases. Record PostgreSQL parity separately.
- Keep branches task-scoped, preserve unrelated changes, review the diff and use descriptive commits. Coordinate ownership of shared migrations and OpenAPI changes. Never rewrite another agent's unmerged work or stage secrets.

## Per-task workflow

Before starting, inspect status, read the Universal Guide and three project documents, inspect callers and tests, name dependencies and write a short plan. Implement only the authorized setup or feature. For each future feature, complete its models, migration, schemas, business/data-access logic, API, authorization, errors and tests without requiring a separate package for every responsibility. Fix failures before the next dependent feature. At handoff, inspect the diff, verify secret exclusion, update progress and report exact commands, results, limitations and next dependency. Empty Git history is not a blocker; preserve uncommitted work.

## Approval boundaries

After each completed backend part, stop, report its verification results and ask for explicit permission before beginning the next part. Passing tests alone does not authorize progression. Resolve material missing decisions before implementing the affected part. During initial development, use local SQLite. Do not connect to hosted Supabase PostgreSQL. Do not install frontend packages, create frontend components or edit frontend source. After the complete backend suite and completion report, **stop all development** and ask “Backend implementation and testing are complete. Would you like me to proceed with frontend development?” Record the owner's affirmative answer before continuing. After approval, inspect finalized API contracts, use the real backend and test UI/API integration. If frontend work requires a backend contract change, document it and request approval before changing that contract. Production migration has a separate approval and recovery plan.
