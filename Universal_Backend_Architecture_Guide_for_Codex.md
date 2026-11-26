# Universal Backend Architecture Guide for Codex

**Document type:** Reusable backend architecture standard\
**Primary stack:** Python, FastAPI, SQLAlchemy 2.x, and Pydantic\
**Purpose:** Give Codex or another agentic coding tool a consistent,
simple backend architecture that can be reused across different
projects.

> **Scope note:** This guide is reusable across your projects that use
> the Python + FastAPI stack. It is not a universal implementation guide
> for every programming language or framework. If a project uses
> Node.js, PHP/Laravel, Django, or another backend stack, Codex must not
> force this FastAPI structure onto it; it should ask before adapting
> the architecture.

------------------------------------------------------------------------

## 1. Purpose and boundaries

This is a **domain-neutral architecture guide**. It describes how to
organize a Python backend; it does not define what any particular
product does.

Use this guide as the default architecture for projects that use Python
and FastAPI. The actual project specification remains the source of
truth for:

-   Product features and business rules.
-   Database entities, fields, and relationships.
-   API routes and request/response behavior.
-   Whether authentication, user accounts, roles, or an admin area are
    needed.
-   Which database and external services the project requires.

**Never copy business models, fields, routes, or workflows from another
project just because they appeared in an earlier codebase or example.**

This guide intentionally contains no pre-defined business entity such as
an order, transaction, product, customer, booking, or inventory record.
Codex must create only the entities required by the current project's
own specification.

### Priority rules

When working on a project, follow this order:

1.  The user's current project requirements define the product behavior.
2.  This guide defines the default backend structure and engineering
    practices.
3.  The existing repository and data must be inspected before changing
    anything.
4.  If the project requirements conflict with this guide or require a
    major technology change, explain the trade-offs and ask the owner
    before proceeding.
5.  Never invent missing business requirements.

------------------------------------------------------------------------

## 2. Default technology stack

These are the recommended defaults for a Python/FastAPI backend. Some
components are conditional; do not install a tool when the project does
not need its capability.

  -----------------------------------------------------------------------
  Area                    Default technology      When to use it
  ----------------------- ----------------------- -----------------------
  Programming language    Python                  Backend implementation

  API framework           FastAPI                 HTTP API application

  ORM                     SQLAlchemy 2.x          When the project uses a
                                                  relational database

  Data validation         Pydantic                Request, response, and
                                                  data validation

  Configuration           pydantic-settings       Centralized typed
                                                  environment
                                                  configuration

  Environment file        `.env` with             Local development
                          `python-dotenv` support configuration

  Relational migrations   Alembic                 When SQLAlchemy manages
                                                  a relational database
                                                  schema

  Password hashing        pwdlib + Argon2         Only when the
                                                  application manages
                                                  passwords itself

  JWT                     PyJWT                   Only when the chosen
                                                  authentication design
                                                  uses JWT

  Testing                 pytest + HTTPX          Automated backend and
                                                  API tests

  Code quality            Ruff                    Linting and formatting
  -----------------------------------------------------------------------

### Database choice

Choose the database based on the current project's requirements, hosting
environment, data relationships, and expected workload.

-   PostgreSQL is a strong default for production relational
    applications.
-   SQLite can be useful for local development, prototypes, or small
    deployments where its limitations are acceptable.
-   Use another database technology only when the project genuinely
    requires it.

Do not force every project to use both SQLite and PostgreSQL. Do not add
a database driver for a database the project does not use.

If the project uses a relational database with SQLAlchemy, use Alembic
to manage schema changes. If it uses a non-relational database, do not
add SQLAlchemy or Alembic merely to follow this template; first explain
the alternative architecture and get approval.

------------------------------------------------------------------------

## 3. Simple architecture overview

Keep the architecture understandable and avoid unnecessary layers.

``` text
                 Client / Frontend / External Client
                              |
                              v
                       FastAPI Application
                             app.py
                              |
                              v
                     Project API Routers
                          routers/
                              |
                 +------------+-------------+
                 |                          |
                 v                          v
          Shared dependencies       Optional authentication
              get_db()                 Auth/auth.py
                 |                          |
                 |                    Optional permissions
                 |                      Auth/admin.py
                 |                          |
                 +-------------+------------+
                               |
                               v
                         SQLAlchemy ORM
                           table.py
                               |
                               v
                         Configured Database

          config.py supplies validated application settings.
          schemas.py defines validated input and safe output data.
          alembic/ manages relational database schema migrations.
          tests/ verifies expected behavior and security.
```

Authentication and admin authorization are **optional capabilities**,
not mandatory parts of every backend.

------------------------------------------------------------------------

## 4. Recommended project structure

Start with the smallest structure that fits the actual project.

``` text
project-root/
│
├── app.py                  # Creates the FastAPI application
├── config.py               # Central typed settings
├── database.py             # Database engine, Base, sessions, get_db()
├── table.py                # Project-specific SQLAlchemy models
├── schemas.py              # Project-specific Pydantic schemas
│
├── routers/                # API route modules required by this project
│   └── __init__.py
│
├── Auth/                   # Add only if authentication is required
│   ├── __init__.py
│   ├── auth.py             # Authentication and current identity
│   └── admin.py            # Add only if admin authorization is required
│
├── alembic.ini             # Add when using Alembic
├── alembic/                # Database migration files
│   ├── env.py
│   └── versions/
│
├── tests/                  # Automated tests
│   └── __init__.py
│
├── .env                    # Local secrets; never commit
├── .env.example            # Safe configuration template; no real secrets
├── .gitignore
└── requirements.txt
```

### Structure rules

-   Keep the core responsibilities of `app.py`, `database.py`,
    `table.py`, and `schemas.py` separate.
-   Add `config.py` for one centralized settings object.
-   Add `routers/` for the route modules actually required by the
    project. Do not create empty feature modules or invent routes.
-   Add `Auth/` only if the project needs authentication.
-   Add `Auth/admin.py` only if the project has admin-specific
    permissions or operations.
-   Add Alembic files only when using a relational schema managed
    through SQLAlchemy.
-   Keep tests alongside the backend project.
-   Keep the folder name and import capitalization consistent. Prefer
    lowercase folder names for new projects unless an existing
    repository already follows another consistent convention.
-   Do not split files into more packages just to make the structure
    look enterprise-level. Split a file only when its size or
    responsibilities make it genuinely difficult to maintain.

------------------------------------------------------------------------

## 5. Responsibilities of the core files

### A. `app.py` --- Application entry point

Responsibilities:

-   Create the FastAPI application.
-   Configure application-wide middleware and settings.
-   Register only the routers required by the current project.
-   Configure application lifespan/startup behavior when needed.
-   Keep application initialization clear and minimal.

Do not put database model definitions, password hashing, or detailed
business rules in this file.

Do not automatically create or alter production database tables during
application startup. Use explicit migrations for relational schema
changes.

### B. `config.py` --- Central application settings

Responsibilities:

-   Define one typed settings class using `pydantic-settings`.
-   Read configuration from environment variables and the local `.env`
    file.
-   Keep configuration for the database, security, external services,
    and application behavior centralized.
-   Validate required settings and fail clearly when required
    configuration is missing.
-   Avoid logging secrets or exposing them in responses.

Use `SettingsConfigDict` to configure `.env` loading centrally. Do not
scatter direct environment reads or repeated `.env` loading calls
throughout the application.

Only define settings that the current project actually uses. Do not add
unused provider keys or unrelated configuration values.

### C. `database.py` --- Database connection and sessions

When the project uses SQLAlchemy, this file owns the shared database
setup.

Responsibilities:

1.  Read the database URL from the centralized settings.
2.  Create one configured SQLAlchemy engine.
3.  Define the shared SQLAlchemy `DeclarativeBase`.
4.  Create the SQLAlchemy session factory.
5.  Provide a `get_db()` dependency that creates a session, yields it,
    and closes it reliably.
6.  Handle database-specific connection options only when the selected
    database requires them.
7.  Keep transaction/session lifecycle predictable.

Do not hardcode database credentials. Do not create separate database
engines for individual features unless the requirements genuinely call
for separate databases.

### D. `table.py` --- Project-specific database models

This file contains only the SQLAlchemy models required by the current
project's own requirements.

Rules:

-   Do not create default business models or copy entities from another
    project.
-   Do not assume that every application needs a user, transaction,
    product, order, customer, or admin table.
-   Add fields only when they are supported by the current project's
    requirements.
-   Define relationships and foreign keys only when the data model
    requires them.
-   Use SQLAlchemy 2.x typed mappings such as `DeclarativeBase`,
    `Mapped[...]`, and `mapped_column()`.
-   Add appropriate primary keys, constraints, indexes, uniqueness
    rules, and deletion behavior based on the actual data requirements.
-   Consider ownership or tenant relationships only when the application
    is multi-user or multi-tenant, and enforce access control on the
    server side.

If the model file becomes genuinely difficult to maintain, propose a
small `models/` package. Do not split it automatically.

**Data precision:** If a project stores money, do not use binary
floating-point values for authoritative financial calculations. Use an
appropriate exact representation, such as `Decimal` with suitable
database precision or integer minor units, based on the project's
currency and requirements. For non-financial measurements, choose types
and precision appropriate to the data.

### E. `schemas.py` --- Pydantic data schemas

This file contains Pydantic models for the current project's input and
output data.

Responsibilities:

-   Validate incoming data.
-   Define safe response shapes.
-   Separate input schemas from output schemas when their fields or
    trust levels differ.
-   Prevent internal fields, credentials, secrets, and password hashes
    from appearing in public responses.
-   Use Pydantic's ORM attribute support when returning
    SQLAlchemy-backed data.
-   Apply clear constraints and validation rules that come from the
    project's requirements.

Do not assume every model needs a matching schema. Create schemas for
actual API or application data boundaries.

If the file becomes too large, propose a small `schemas/` package.

### F. `routers/` --- Project API routes

This folder contains only the API route modules needed by the current
project.

Responsibilities:

-   Define route handlers and connect them to the relevant application
    behavior.
-   Use shared database and security dependencies rather than recreating
    them.
-   Validate input and return the appropriate Pydantic response schema.
-   Keep route handlers readable and focused.
-   Register routers centrally in `app.py`.

Do not invent routes or add endpoints that are not required by the
project specification.

For a very small backend, a separate `routers/` folder may be
unnecessary. Use it when it improves clarity.

### G. `Auth/auth.py` --- Optional authentication

Create this file only if the current project requires
application-managed authentication.

If the application manages passwords itself:

-   Use `pwdlib` with Argon2 for new password hashes.
-   Never store plaintext passwords.
-   Verify passwords using the approved password-hashing library.
-   Keep token creation and verification centralized if JWT is the
    selected token design.
-   Use PyJWT only when JWT is actually required.
-   Keep signing secrets in environment configuration.
-   Validate token signature, expiry, and the expected algorithm.
-   Load or validate the current identity using trusted server-side
    data.
-   Return safe authentication errors without exposing internal
    exceptions.

If the project uses an external identity provider or a different
authentication approach, integrate the selected approach instead of
implementing a second, competing local password system.

Do not add authentication to a project that does not require user
identity or protected access.

### H. `Auth/admin.py` --- Optional admin authorization

Create this file only if the project requirements include an admin role
or admin-only behavior.

Rules:

-   Reuse the shared authentication and authorization dependencies.
-   Keep admin permission checks consistent.
-   Do not duplicate token parsing or password verification.
-   Never allow a public user to grant themselves an elevated role.
-   Check permissions on the server for every protected operation.

If the project has no admin role, do not create this file.

------------------------------------------------------------------------

## 6. Authentication and authorization principles

Authentication is about **who the caller is**. Authorization is about
**what that caller is allowed to do**. Keep those responsibilities
distinct.

Use only the authentication method required by the project.

### If local password authentication is required

-   Use `pwdlib[argon2]` for new password hashes.
-   Use Passlib/bcrypt only temporarily if the existing project contains
    legacy bcrypt hashes that must remain verifiable.
-   When a legacy password is successfully verified, rehash it with
    Argon2 when safe and appropriate.
-   Never invalidate existing accounts merely because the hashing
    library is being modernized.
-   Apply sensible password validation and protection against repeated
    automated login attempts.

### If JWT authentication is required

-   Use PyJWT for JWT creation and verification.
-   Keep the accepted signing algorithm configured on the server; never
    trust an algorithm selected by an untrusted token.
-   Validate signature and expiry.
-   Validate issuer and audience when the application defines those
    claims.
-   Do not put passwords, secrets, or unnecessary personal data in token
    claims.
-   Consider token revocation, refresh-token handling, and session
    invalidation only when the project's security requirements need
    them.

### If roles or ownership exist

-   Assign privileged roles through trusted server-side processes.
-   Never trust a client-supplied role, owner ID, or tenant ID as proof
    of authorization.
-   For multi-user or multi-tenant data, scope every read and write to
    the authenticated user's permitted records.
-   Check authorization on the server for each protected operation;
    hiding a frontend button is not security.

------------------------------------------------------------------------

## 7. Database migrations and data safety

When SQLAlchemy is used with a relational database, use Alembic for
schema versioning.

Rules:

1.  Configure Alembic to use the same SQLAlchemy metadata and database
    settings as the application.
2.  Create an initial migration based on the actual project models.
3.  Review generated migrations before applying them.
4.  Apply schema changes through explicit migration commands or the
    project's deployment process.
5.  Do not rely on `Base.metadata.create_all()` as the production schema
    migration strategy.
6.  Never drop tables, delete columns, overwrite records, or run
    destructive migrations without explaining the impact and obtaining
    approval.
7.  Test migrations against a clean database and, where applicable, a
    copy of the existing schema/data.
8.  Keep migration history in version control.

Do not invent a database schema before understanding the project's
entities and relationships.

------------------------------------------------------------------------

## 8. Configuration and secrets

Use `pydantic-settings` for typed, centralized configuration.

Recommended configuration behavior:

-   Load local development values from `.env`.
-   Use deployment environment variables or a secrets manager in
    production.
-   Keep `.env` in `.gitignore`.
-   Commit `.env.example` with placeholder values only.
-   Validate required settings at startup.
-   Use separate configuration values for development, testing, and
    production when necessary.
-   Never commit API keys, database passwords, JWT secrets, private
    certificates, or real credentials.
-   Never print secrets in logs, exception messages, or API responses.

Only include configuration variables that the current project actually
needs.

------------------------------------------------------------------------

## 9. Recommended dependencies

Install only what the current project needs. Use compatible stable
versions, verify compatibility, and lock/pin dependencies for
reproducible environments.

### Core dependencies for a FastAPI project using a relational database

``` text
fastapi
uvicorn[standard]
pydantic
pydantic-settings
python-dotenv
SQLAlchemy>=2.0,<3.0
alembic
```

### Database driver --- choose only the required one

``` text
# PostgreSQL, when selected:
psycopg[binary]

# SQLite:
# Python includes sqlite3; no separate package is normally required.
```

### Optional authentication dependencies

``` text
# Local password hashing:
pwdlib[argon2]

# JWT, only when JWT is selected:
PyJWT

# Legacy bcrypt verification, only if existing hashes require it:
passlib[bcrypt]
```

`OAuth2PasswordBearer` and FastAPI's other security helpers are provided
by FastAPI; do not install a separate package for them.

### Development and testing dependencies

``` text
pytest
httpx
ruff
```

Add another dependency only when a current project requirement needs it.
Before adding a new framework, database, authentication provider, or
major package, explain:

-   What requirement it solves.
-   Why the existing tools are insufficient.
-   Its maintenance and security implications.
-   Its effect on the architecture and existing data.

Then ask the project owner before making a major change.

------------------------------------------------------------------------

## 10. Testing and quality standards

Every backend implementation should include tests appropriate to its
actual features.

At minimum, consider:

-   Application startup and configuration validation.
-   Database connection and session cleanup.
-   Model constraints and relationships.
-   Input validation and safe response serialization.
-   Authentication tests, if authentication exists.
-   Authorization and access-isolation tests, if protected or multi-user
    data exists.
-   Migration tests, if Alembic is used.
-   Error handling and invalid input behavior.
-   Regression tests for existing functionality.

Use a separate test database or isolated test setup. Tests must not
accidentally modify production or real user data.

Run the relevant tests after each meaningful implementation step. Report
the actual test results; never claim tests passed if they were not run.

------------------------------------------------------------------------

## 11. Rules for Codex and other agentic coding tools

Follow these rules on every project:

1.  Read this guide and the current project's own specification before
    implementation.
2.  Inspect the repository before creating, deleting, renaming, or
    replacing files.
3.  Report the current architecture, installed dependencies, and any
    existing database/authentication implementation.
4.  Reuse working code and preserve existing data. Do not rewrite the
    project without a clear reason.
5.  Keep the simple architecture described in this guide unless the
    project requirements justify a change.
6.  Do not create business entities, fields, relationships, endpoints,
    or workflows from examples or assumptions.
7.  Add authentication, admin authorization, database migrations, and
    external integrations only when the project needs them.
8.  Use the approved default tools where they fit the requirements. Do
    not add duplicate libraries for the same responsibility.
9.  Do not introduce controller/service/repository layers,
    microservices, message queues, caching systems, or other complexity
    unless a real requirement justifies them and the owner approves.
10. Do not change the database, authentication method, or major
    dependencies without explaining the impact and obtaining approval.
11. Keep frontend implementation out of backend work unless the owner
    explicitly requests it.
12. Work incrementally: inspect, plan, implement a small part, test it,
    and continue.
13. Keep documentation aligned with the actual code. Do not claim a
    feature, route, migration, or test exists unless it does.
14. At the end of a task, summarize changed files, dependencies added or
    removed, migrations created, tests run, and any remaining decisions.

------------------------------------------------------------------------

## 12. Initial instruction to give Codex

Use this prompt together with this guide and the current project's own
requirements:

> Read `Universal_Backend_Architecture_Guide_for_Codex.md` and the
> current project's specification carefully.
>
> Treat the guide as the reusable backend architecture standard, not as
> a business requirements document. The current project's specification
> is the only source for its business features, entities, fields,
> relationships, routes, and workflows.
>
> First inspect the repository. Report its existing structure,
> framework, dependencies, database setup, authentication approach, and
> tests. Identify what already matches the guide and what genuinely
> needs to change.
>
> Preserve the simple FastAPI architecture: `app.py` for application
> creation and router registration; `config.py` for centralized
> settings; `database.py` for SQLAlchemy engine, shared Base, and
> sessions when a relational database is used; `table.py` for only the
> current project's actual models; `schemas.py` for Pydantic schemas;
> `routers/` for only the required API modules; and `Auth/` only if
> authentication or admin authorization is required.
>
> Use SQLAlchemy 2.x and Alembic when the project uses a relational
> database. Use pydantic-settings for centralized configuration. Use
> pwdlib with Argon2 only if the application manages passwords itself.
> Use PyJWT only if JWT is the chosen authentication method. Do not add
> optional tools when their capabilities are not needed.
>
> Do not copy models, fields, routes, or business rules from another
> project. Do not invent endpoints. Do not assume every project needs
> users, transactions, admin roles, JWT, or a particular database.
>
> Do not introduce unnecessary architectural layers or replace working
> technology without a clear reason. Ask me before a major architecture,
> database, authentication, or dependency change.
>
> Implement only what the current project's specification requires. Work
> incrementally, preserve existing data, test each meaningful change,
> and report actual results. Do not start frontend work unless I
> explicitly request it.

------------------------------------------------------------------------

**End of Universal Backend Architecture Guide.**
