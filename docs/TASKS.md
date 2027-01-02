# TASKS

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 2.76
**Status:** Draft
**Last updated:** 2027-01-02

> This document answers **what to do now and what is still open**: the complete build plan from an empty `server_side/` to launch, in small tasks with one idea each.
> Each task names the documents to read; the rules themselves are not repeated here. How to work on a task (including the explanations before and after): RULES §1, §1.1a · Branches, commits, pull requests: RULES §11 · Decisions and open checks: MEMORY.md

---

## 1. How to Use This File

| Rule | Detail |
|---|---|
| Order | Work through the milestones in order and inside a milestone from top to bottom, unless "Depends on" allows otherwise. One task or one package at a time (RULES §1.1) |
| Package | 2 to 4 small tasks that touch the same files or the same idea. They share one branch and one pull request; each task keeps its id, its entry, its tick and its Note (MEMORY D-320). Finished packages are in the change log (§4) |
| Basic pages | A frontend task for a page without an approved design builds a basic page, together with its backend, feature by feature (SCREENS §2.4) |
| Size | One task = **one idea** = one pull request, or a part of the pull request of its package, readable in about 30–60 minutes, usually under ~150 changed lines including tests. If a task turns out bigger, the AI coding assistant proposes to split it (RULES §1.2) |
| Learning flow | Before coding, the assistant explains the idea and its plan; after coding, it explains what changed, the reading order and how to test by hand (RULES §1.1a) |
| Status | `[ ]` open · `[x]` done · `[-]` cancelled (the entry stays with a Note why; the id is never reused). The assistant asks the developer before ticking a box or changing this file (RULES §1.2); ticking happens in the pull request of the task or its package |
| Kinds | No mark = the assistant writes code. **[Developer]** = only the developer can do it (accounts, secrets, payments, lawyer); the assistant reminds and may prepare step-by-step instructions. **[Check K-xx]** = an open check from MEMORY §3.1; the assistant researches current documentation, the developer confirms, the result goes into MEMORY.md (with approval) |
| New tasks | A finding does not become a task by itself: it is fixed in the same pull request when it blocks the work, else it gets one line in MEMORY §3.2, and that list is reviewed at the end of each milestone (RULES §1.1). A new task is proposed to the developer, then added with the next free id at the right place and always with its Part line. Ids are never reused or renumbered (the renumberings in versions 0.3 and 0.4 happened before any task was started) |
| Done | "Done when" plus the general definition of done (RULES §1.4: tests, checks, docstrings, documents) |
| Fields | **Part** – directly under the title, one of three values: `frontend` (app pages, components, UI texts, frontend tests), `backend` (API, database, auth, server, worker, backend tests) or `other` (docs, design, CI, repository tooling, deployment, legal, accounts). A task with two parts gets the one with most of the work. The progress view [TASK.md](TASK.md) is built from it (RULES §11.4, MEMORY D-160) · **Done when** – the visible result · **Depends on** – tasks that must be done first · **Read** – document sections with the rules · **Learn** – the main idea the developer learns in this task |

Starting point: repository root with Git, `docs/`, `client_side/` created with create-next-app, empty `server_side/`.

## 2. Milestones

| Milestone | Tasks | Result |
|---|---|---|
| M00 Repository and Tooling | T-001 – T-013, T-383 – T-387 (18) | Clean repository, Python project, checks, hooks, frontend test setup |
| M01 Backend Skeleton | T-014 – T-031 (18) | FastAPI app with `/health`, settings, logging, Problem Details, Docker |
| M02 Database Foundation | T-032 – T-046, T-388 (16) | Local Supabase, Alembic, test database, encryption and time helpers |
| M03 Frontend Foundation | T-047 – T-060, T-395, T-423 – T-431, T-433 – T-457, T-460 (50) | Layout, translations, API client, generated types, auth client, PWA shell, Playwright E2E of the M03 screens |
| M04 Continuous Integration | T-061 – T-069 (9) | Every pull request is checked automatically |
| M05 Users and Authentication | T-070 – T-108, T-390 – T-393, T-396, T-398 – T-402, T-432, T-463, T-464, T-467, T-468 (54) | Register, verify, log in, profile; manual reference numbers removed |
| M06 Admin Basics and Authorities | T-109 – T-119 (11) | Admin role with 2FA, audit log, authorities with other names, seed of the six launch authorities |
| M07 Background Worker | T-120 – T-127, T-389, T-469, T-470 (11) | Celery worker with event-loop thread, Beat, retries |
| M08 Files | T-128 – T-140 (13) | Storage, upload checks, malware scan, one-time downloads |
| M09 LLM Integration | T-141 – T-166, T-465 (27) | Model adapters, fallback, prompts, token accounting, tool calling (registry, loop, tool-call log) |
| M10 Knowledge Ingestion and Retrieval | T-167 – T-201 (35) | Admin adds sources; chunks, embeddings, hybrid search, search tool, seed sources of all launch authorities |
| M11 Plans, Trial and Limits | T-202 – T-211 (10) | Plans, trial start, read-only, monthly limits |
| M12 Letters and Explanation | T-212 – T-244, T-403 – T-415, T-458, T-461, T-462 (49) | Upload a letter, the AI recognises the authority, header box with versions, cases and contact history, Bengali translation and explanation (honest when nothing is found) |
| M13 Reply | T-245 – T-283, T-416 – T-422, T-466 (47) | Bengali preview, letter chat and reply chat with tools, German letter PDF from the current header, versions, email, authority change, new letters without upload, dashboard lookup |
| M14 MCP Server | T-284 – T-300 (17) | MCP server at `/mcp` and as a local command, access tokens, protection, MCP tests |
| M15 Payments | T-301 – T-313 (13) | Stripe Checkout, Portal, webhooks, invoices |
| M16 Notifications | T-314 – T-324 (11) | Account emails, email and push reminders |
| M17 Admin Overviews | T-325 – T-336, T-397 (13) | Transactions, statistics (including recognition, tools and MCP), users, invoices, audit log, plans, help path for a blocked registration |
| M18 Data Rights and Retention | T-337 – T-351 (15) | Account deletion, data export, inactivity, purge, key rotation, retention jobs |
| M19 RAG Evaluation | T-352 – T-356 (5) | Evaluation dataset for all launch authorities and chat questions, metrics, calibration |
| M20 End-to-End and Hardening | T-357 – T-371 (15) | Playwright scenarios, Sentry, security headers, security tests |
| M21 Deployment | T-372 – T-378 (7) | Production on Render and Netlify through GitHub Actions |
| M22 Legal and Launch | T-379 – T-382, T-394, T-459 (6) | Landing page, legal pages, legal checks, launch checklist, private repository |

Total: 470 tasks.

## 3. Tasks

### M00 Repository and Tooling

- [x] **T-001** · Root files: `.gitignore`, `.gitattributes`, `README.md`
  - Part: other
  - Done when: `.gitignore` covers `.idea/`, `.venv/`, `node_modules/`, `.next/`, `.env*` (except `.env.example`), `allure-results/` and coverage output; `.gitattributes` forces LF; `README.md` has a short description and links to `docs/`
  - Depends on: —
  - Read: ARCHITECTURE §2; SECURITY §13
  - Learn: What Git ignores, and why line endings matter between Windows and Linux

- [x] **T-002** · Project instructions for the AI coding assistant
  - Part: other
  - Done when: The project instructions file gives a short project summary, says which document answers which question, points to RULES.md and TASKS.md, and repeats no rule from another document
  - Depends on: T-001
  - Read: Purpose lines of all documents; RULES §1
  - Learn: How the assistant uses project instruction files
  - Note: Since T-383 the file is local only and no longer committed (MEMORY D-036)

- [x] **T-003** **[Check K-29]** · AI coding assistant settings
  - Part: other
  - Done when: The current format of the permission settings file is confirmed (K-29); the assistant proposes the project permissions (for example: never read `.env` files, allow the check commands), the developer approves, and the file is committed
  - Depends on: T-002
  - Read: RULES §1.6, §1.5; MEMORY D-035
  - Learn: How the assistant's permissions protect secrets and save confirmations
  - Note: Since T-383 the file is local only and no longer committed (MEMORY D-036)

- [x] **T-004** **[Developer]** **[Check K-21]** · GitHub repository and branch protection
  - Part: other
  - Done when: The repository is on GitHub; `main` is protected (pull request required, no force push); secret scanning and push protection are on if available; K-21 result in MEMORY.md
  - Depends on: T-001
  - Read: RULES §11.1; SECURITY §12
  - Learn: Branch protection and secret scanning

- [x] **T-005** **[Check K-03]** · Python version for Celery
  - Part: backend
  - Done when: It is confirmed whether Celery supports Python 3.15; the chosen version (3.15 or 3.14) is in MEMORY.md
  - Depends on: —
  - Read: ARCHITECTURE §13.5
  - Learn: Checking library compatibility before choosing a runtime

- [x] **T-006** · `server_side/` project with uv
  - Part: backend
  - Done when: `uv init` done; `pyproject.toml` with the chosen Python version and the runtime dependencies of ARCHITECTURE §3 that the skeleton needs; `app/` package and the folders of ARCHITECTURE §4 with empty modules that have a docstring; `uv run python -c "import app"` works
  - Depends on: T-005
  - Read: ARCHITECTURE §3–§4
  - Learn: uv projects, virtual environments and `pyproject.toml`

- [x] **T-007** · Ruff configuration
  - Part: other
  - Done when: Ruff lint (incl. Google docstring rules, datetime rules, missing-docstring rule ignored for test functions) and Ruff format are configured; `uv run ruff check .` and `uv run ruff format --check .` pass
  - Depends on: T-006
  - Read: RULES §3.2, §4.5, §1.5
  - Learn: Linting and formatting with Ruff

- [x] **T-008** · mypy in strict mode
  - Part: other
  - Done when: mypy strict is configured for `app` and `tests`; `uv run mypy app tests` passes
  - Depends on: T-006
  - Read: RULES §4.6
  - Learn: Static type checking in Python

- [x] **T-009** · pytest configuration
  - Part: backend
  - Done when: pytest with pytest-asyncio, pytest-cov (80 % threshold) and allure-pytest is configured; one trivial test passes with `uv run pytest --cov=app --alluredir=allure-results`
  - Depends on: T-006
  - Read: RULES §10; ARCHITECTURE §9
  - Learn: How pytest finds and runs tests; coverage

- [x] **T-010** · Pre-commit hooks
  - Part: other
  - Done when: `.pre-commit-config.yaml` runs `ruff check`, `ruff format`, `mypy`, a block for `.env` files and a large-file check; a commit with a lint error is blocked
  - Depends on: T-007, T-008
  - Read: RULES §11.3
  - Learn: How Git hooks stop bad commits

- [x] **T-011** · Clean up `client_side/`
  - Part: frontend
  - Done when: create-next-app boilerplate removed; TypeScript strict on; `npm run lint` and `npx tsc --noEmit` pass
  - Depends on: T-001
  - Read: ARCHITECTURE §6; RULES §5
  - Learn: What create-next-app generates and what each file does

- [x] **T-012** · Frontend folder structure
  - Part: frontend
  - Done when: The folders of ARCHITECTURE §6 exist (`app/`, `features/`, `components/ui/`, `lib/`, `messages/`) with placeholder files that have a JSDoc comment
  - Depends on: T-011
  - Read: ARCHITECTURE §6
  - Learn: Next.js App Router folder conventions

- [x] **T-013** · Vitest and React Testing Library
  - Part: frontend
  - Done when: Vitest with React Testing Library and V8 coverage (70 % threshold) is configured; one sample component test passes with `npm run test -- --coverage`
  - Depends on: T-012
  - Read: ARCHITECTURE §9.3; RULES §10
  - Learn: Component tests and coverage in the frontend

- [x] **T-383** · Keep the AI assistant's files local
  - Part: other
  - Done when: The assistant's project instructions and permission settings are no longer tracked by Git but stay on the developer's computer and are excluded in `.git/info/exclude`; `.mcp.json` is excluded in `.gitignore`; RULES, ARCHITECTURE, MEMORY and TASKS no longer say these files are committed (MEMORY D-036)
  - Depends on: T-003
  - Read: RULES §1.6; MEMORY D-036
  - Learn: The difference between `.gitignore` and `.git/info/exclude`, and why `git rm --cached` does not change older commits

- [x] **T-384** · Neutral name for the coding assistant in the documents
  - Part: other
  - Done when: No document names the coding assistant's product; it is called "the AI coding assistant"; examples of external MCP clients are neutral; names of the product's own AI models stay (MEMORY D-101)
  - Depends on: T-383
  - Read: MEMORY D-036, D-101
  - Learn: Keeping documents consistent when one term changes in many places

- [x] **T-385** · Rename the API design document
  - Part: other
  - Done when: The API design document is `docs/API_DESIGN.md` (renamed with `git mv`) with a matching title line; every reference says `API_DESIGN.md` or `API_DESIGN §`; a search finds no old reference (MEMORY D-105)
  - Depends on: —
  - Read: MEMORY D-105
  - Learn: How `git mv` keeps a file's history, and how to rename a document safely in many places

- [x] **T-386** · Docstrings only where needed, a comment before each block
  - Part: backend
  - Done when: RULES §3 and MEMORY D-108 describe the new rule for Python and TypeScript; Ruff ignores D105 and D107; all existing code in `server_side/` follows it without any change in behaviour; all backend checks pass
  - Depends on: —
  - Read: RULES §3; MEMORY D-108
  - Learn: When a docstring helps and when a comment inside the function helps more

- [x] **T-387** · Apply the JSDoc and comment rules to the frontend code
  - Part: frontend
  - Done when: All existing code in `client_side/` follows RULES §3.3 (JSDoc only on exported code, a comment before each logical block) without any change in behaviour; `npm run lint`, `npx tsc --noEmit` and `npm run test -- --coverage` pass
  - Depends on: T-386
  - Read: RULES §3.3; MEMORY D-108
  - Learn: JSDoc for exported code, and comments inside React components


### M01 Backend Skeleton

- [x] **T-014** · Settings class
  - Part: backend
  - Done when: `core/config.py` reads `APP_ENV` and `LOG_LEVEL` with pydantic-settings; `server_side/.env.example` exists; a missing required value stops the app with a clear message; unit tests
  - Depends on: T-006, T-009
  - Read: ARCHITECTURE §11; RULES §4.1; SECURITY §13
  - Learn: Configuration from environment variables

- [x] **T-015** · App factory
  - Part: backend
  - Done when: `app/main.py` has `create_app()`; `uv run uvicorn app.main:app --reload` starts the app locally
  - Depends on: T-014
  - Read: ARCHITECTURE §4
  - Learn: How a FastAPI app is created and started with Uvicorn

- [x] **T-016** · `GET /health` and the first API test
  - Part: backend
  - Done when: `GET /health` returns `200 {"status": "ok"}`; an API test with httpx `AsyncClient` passes
  - Depends on: T-015
  - Read: API_DESIGN §1.1
  - Learn: Routers, path operations and API tests

- [x] **T-017** · API documentation only outside production
  - Part: backend
  - Done when: `/docs` and `/openapi.json` work locally and return 404 when `APP_ENV=production`; tests
  - Depends on: T-016
  - Read: SECURITY §12; API_DESIGN §1.11
  - Learn: OpenAPI and Swagger UI in FastAPI

- [x] **T-018** · Logging setup
  - Part: backend
  - Done when: `core/logging.py` writes JSON lines in production and readable text locally, with time, level, logger and message; unit tests
  - Depends on: T-014
  - Read: RULES §8; SECURITY §15
  - Learn: Python logging and structured logs

- [x] **T-019** · Request id in every log line
  - Part: backend
  - Done when: A middleware creates a request id per request and adds it to log lines; the token part of `/api/v1/downloads/…` is masked in access logs; tests
  - Depends on: T-018, T-016
  - Read: RULES §8; SECURITY §15
  - Learn: Middleware and context variables

- [x] **T-020** · `AppException` and the Problem Details response
  - Part: backend
  - Done when: `core/exceptions.py` has `AppException` (code, status, title) and a handler that returns `application/problem+json` as in API_DESIGN §3.1; API test with a sample exception
  - Depends on: T-016
  - Read: API_DESIGN §3.1–§3.2; RULES §7
  - Learn: Central error handling and RFC 9457

- [x] **T-021** · Validation and HTTP errors as Problem Details
  - Part: backend
  - Done when: Pydantic validation errors return `422 validation_failed` with the `errors` list (JSON pointers); `HTTPException` and unknown routes also return Problem Details; tests
  - Depends on: T-020
  - Read: API_DESIGN §3.1, §3.3
  - Learn: How FastAPI validates requests

- [x] **T-022** · Unexpected errors and common error codes
  - Part: backend
  - Done when: Unexpected exceptions return `500 internal_error` without internal details; the common error codes of API_DESIGN §3.3 exist as an enum; tests
  - Depends on: T-021
  - Read: API_DESIGN §3.2–§3.3, §3.5
  - Learn: Never leaking internals in error responses

- [x] **T-023** · `Cache-Control: no-store` and security headers
  - Part: backend
  - Done when: Every API response has `Cache-Control: no-store` and the security headers of SECURITY §12; tests
  - Depends on: T-016
  - Read: SECURITY §12; API_DESIGN §1.3
  - Learn: HTTP security headers

- [x] **T-024** · CORS
  - Part: backend
  - Done when: Only `CORS_ALLOWED_ORIGINS` may call the API from a browser; tests for allowed and blocked origins
  - Depends on: T-023
  - Read: SECURITY §12
  - Learn: What CORS protects and what it does not

- [x] **T-025** · Request size limit
  - Part: backend
  - Done when: Requests larger than `MAX_UPLOAD_REQUEST_MB` (30) return `413 request_too_large`; test
  - Depends on: T-022
  - Read: API_DESIGN §1.8
  - Learn: Protecting a server from very large requests

- [x] **T-026** · Pagination helper
  - Part: backend
  - Done when: A generic `PaginatedResponse` schema and a query helper for `page` / `page_size` (limits, empty page beyond the last); unit tests
  - Depends on: T-022
  - Read: API_DESIGN §1.6
  - Learn: Generic Pydantic models and offset pagination

- [x] **T-027** · Developer command module
  - Part: backend
  - Done when: `python -m app.command_line` lists the available commands and runs one by name; test
  - Depends on: T-015
  - Read: ARCHITECTURE §12.2
  - Learn: Command-line entry points in Python

- [x] **T-028** · Command `export_openapi_schema`
  - Part: backend
  - Done when: The command writes `client_side/lib/api/openapi.json` without starting the server; test
  - Depends on: T-027, T-017
  - Read: RULES §5; ARCHITECTURE §12.2
  - Learn: The OpenAPI document as a contract

- [x] **T-029** · Server Dockerfile
  - Part: backend
  - Done when: Multi-stage slim image with a non-root user and the Uvicorn start command; `.dockerignore`; `docker build` succeeds and `docker run` answers `/health`
  - Depends on: T-016
  - Read: ARCHITECTURE §12.2
  - Learn: Images, layers, multi-stage builds and non-root containers

- [x] **T-030** · Docker Compose with Redis
  - Part: backend
  - Done when: `docker-compose.yml` with the `redis` service and a healthcheck; `docker compose up redis` works and `redis-cli ping` answers
  - Depends on: T-029
  - Read: ARCHITECTURE §12.3
  - Learn: Compose services and healthchecks

- [x] **T-031** · Server in Docker Compose
  - Part: backend
  - Done when: `server` service with `env_file`, source mounted for reload, healthcheck on `/health`, `depends_on` Redis; `docker compose up` shows the API on port 8000
  - Depends on: T-030
  - Read: ARCHITECTURE §12.3–§12.4
  - Learn: Volumes, environment files and service dependencies


### M02 Database Foundation

- [x] **T-032** **[Developer]** **[Check K-10]** · Supabase development project
  - Part: other
  - Done when: A Supabase project in an EU region (MEMORY D-037); URL, secret API key and Session pooler connection string (MEMORY D-038) in `server_side/.env`; Supabase region part of K-10 in MEMORY.md
  - Depends on: T-014
  - Read: ARCHITECTURE §3, §11
  - Learn: Supabase project settings and keys
  - Note: Replaced by the local setup (MEMORY D-039, T-388); the cloud project stays unused until T-374 makes it the production project (MEMORY D-054)

- [x] **T-388** **[Check K-39]** · Local Supabase with the Supabase CLI
  - Part: backend
  - Done when: The Supabase CLI is installed with Scoop (version in the README); `supabase/config.toml` (TOML) has `project_id = "behoerdenbrief_assistant_webapp"` and the Postgres major version of new Supabase cloud projects; `supabase start` runs; local URL, keys and `DATABASE_URL` are in `server_side/.env`; the `server` container reaches the local Supabase; K-39 result in MEMORY.md
  - Depends on: T-031
  - Read: ARCHITECTURE §12; MEMORY D-039, D-117
  - Learn: Running Supabase locally with Docker

- [x] **T-033** · Local test database
  - Part: backend
  - Done when: `behoerdenbrief_assistant_webapp_testdb` exists in the local Supabase with pgvector available; the command that creates it is in the README; `TEST_DATABASE_URL` is set in `server_side/.env`
  - Depends on: T-388
  - Read: ARCHITECTURE §9.2, §12.4; MEMORY D-039
  - Learn: Why tests need their own database

- [x] **T-034** · Async database engine
  - Part: backend
  - Done when: `core/database.py` creates the async engine (asyncpg), the session factory and `Base`; settings for the database URLs; a connection test against the test database
  - Depends on: T-033
  - Read: ARCHITECTURE §4; RULES §4.2
  - Learn: SQLAlchemy 2 async engine and sessions

- [x] **T-035** · `get_database_session` with commit and rollback
  - Part: backend
  - Done when: The dependency commits on success and rolls back on any exception; tests for both cases
  - Depends on: T-034
  - Read: RULES §4.2
  - Learn: Database transactions and FastAPI dependencies with `yield`

- [x] **T-036** · After-commit hook
  - Part: backend
  - Done when: A helper runs registered callbacks only after a successful commit (for enqueuing tasks later); tests
  - Depends on: T-035
  - Read: RULES §4.2
  - Learn: Why background work starts only after commit

- [x] **T-037** · Alembic setup
  - Part: backend
  - Done when: Alembic with the async template reads the database URL from settings; an empty migration runs up and down on the test database
  - Depends on: T-034
  - Read: DATA_MODEL §9; RULES §9
  - Learn: What migrations are and why they are versioned

- [x] **T-038** · Base migration
  - Part: backend
  - Done when: The first migration enables pgvector and creates `set_updated_at()`; downgrade removes them
  - Depends on: T-037
  - Read: DATA_MODEL §1, §6, §9
  - Learn: Database extensions and trigger functions
  - Note: Decide `auto_expose_new_tables` in `supabase/config.toml` (default true: new tables in `public` are open to the roles `anon` and `authenticated`). `false` would be a second lock next to the revoked rights of DATA_MODEL §8. Done: decided in MEMORY D-058.

- [x] **T-039** · Test database fixtures
  - Part: backend
  - Done when: `tests/conftest.py` runs migrations on the test database, gives each test a session and empties tables between tests; `tests/factories/` exists
  - Depends on: T-038, T-009
  - Read: ARCHITECTURE §9.2; RULES §10.2
  - Learn: pytest fixtures and test isolation

- [x] **T-040** · Migration round-trip test
  - Part: backend
  - Done when: A test runs all migrations up, down and up again; Allure labels `feature` and `story` are used in it as the example for later tests
  - Depends on: T-039
  - Read: RULES §9, §10.3
  - Learn: Testing migrations and labelling tests for Allure

- [x] **T-041** · AES-256-GCM encryption
  - Part: backend
  - Done when: `core/encryption.py` encrypts and decrypts bytes with a random nonce and associated data; a changed byte or wrong associated data fails; unit tests
  - Depends on: T-014
  - Read: SECURITY §5.2
  - Learn: Authenticated encryption

- [x] **T-042** · Encryption key versions
  - Part: backend
  - Done when: `ENCRYPTION_KEYS` and `ENCRYPTION_KEY_CURRENT_VERSION` are read; the stored value starts with the key version; old versions can still decrypt; unit tests
  - Depends on: T-041
  - Read: SECURITY §5.2–§5.3
  - Learn: Key rotation

- [x] **T-043** · Encrypting column values and files
  - Part: backend
  - Done when: Helpers for text and JSON column values (associated data = table, column, row id) and for files (associated data = bucket and storage path, MEMORY D-122); unit tests
  - Depends on: T-042
  - Read: SECURITY §5.2
  - Learn: Binding encrypted data to its place

- [x] **T-044** · Name normalisation
  - Part: backend
  - Done when: Normalisation of first name, last name and date of birth (case, spaces, ü/ue, ß/ss) as in ARCHITECTURE §7.8; unit tests with umlaut variants
  - Depends on: T-006
  - Read: ARCHITECTURE §7.8
  - Learn: Comparing names reliably

- [x] **T-045** · Identity hash
  - Part: backend
  - Done when: HMAC-SHA256 of the normalised identity with `IDENTITY_HASH_KEY`; unit tests
  - Depends on: T-044, T-014
  - Read: SECURITY §5.4
  - Learn: Keyed hashes (HMAC)

- [x] **T-046** · Time helpers
  - Part: backend
  - Done when: One module gives "now" in UTC through an injectable clock and converts to the Europe/Berlin calendar day and month; unit tests around midnight and daylight-saving changes
  - Depends on: T-006
  - Read: RULES §4.5; DATA_MODEL §1
  - Learn: Timezone-aware datetimes and testable time


### M03 Frontend Foundation

- [x] **T-047** · Root layout with Tailwind
  - Part: frontend
  - Done when: Tailwind configured; root layout with a simple header and main area; renders on phone and desktop widths
  - Depends on: T-013
  - Read: ARCHITECTURE §6; RULES §5; UI_DESIGN §3–§7
  - Learn: Layouts in the App Router and Tailwind basics

- [x] **T-048** · Basic UI components
  - Part: frontend
  - Done when: `components/ui/` has Button, Card, Input and Alert from shadcn/ui (UI_DESIGN §9) with JSDoc; component tests
  - Depends on: T-047
  - Read: RULES §3.3, §5; UI_DESIGN §9, §12
  - Learn: Reusable components and props

- [x] **T-049** · Translations with next-intl
  - Part: frontend
  - Done when: `messages/en.json` and `messages/bn.json`; the layout text comes from them
  - Depends on: T-047
  - Read: RULES §5; PRD §4
  - Learn: Internationalisation in Next.js

- [x] **T-050** · Language switch and key check
  - Part: frontend
  - Done when: A language switch in the header; a test fails when the two message files have different keys
  - Depends on: T-049, T-048
  - Read: RULES §5; UI_DESIGN §7, §14
  - Learn: Keeping translations complete

- [x] **T-051** · TanStack Query provider
  - Part: frontend
  - Done when: `lib/query-client.ts` and a provider in the root layout; a sample query in a test
  - Depends on: T-047
  - Read: ARCHITECTURE §6
  - Learn: Server state and caching with TanStack Query

- [x] **T-052** · API client
  - Part: frontend
  - Done when: `lib/api/client.ts` sends requests to `NEXT_PUBLIC_API_BASE_URL`, adds the Bearer token when given, and turns Problem Details into one error type with `code`; unit tests with a mocked fetch
  - Depends on: T-051
  - Read: API_DESIGN §3; RULES §5
  - Learn: A typed fetch wrapper

- [x] **T-053** · Error texts by code
  - Part: frontend
  - Done when: Error messages come from `errors.<code>` in both message files, with a generic fallback; unit tests
  - Depends on: T-052, T-050
  - Read: API_DESIGN §3.5
  - Learn: Translating API errors

- [x] **T-054** · Generated API types
  - Part: frontend
  - Done when: `npm run generate:api-types` runs `export_openapi_schema` and openapi-typescript; `openapi.json` and `schema.d.ts` are committed; `client.ts` uses the generated types
  - Depends on: T-028, T-052
  - Read: RULES §5; ARCHITECTURE §10
  - Learn: Keeping frontend and backend types in sync

- [x] **T-055** · Supabase auth client
  - Part: frontend
  - Done when: `lib/supabase.ts` (auth only) with `NEXT_PUBLIC_SUPABASE_URL` and the publishable key (`NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, MEMORY D-052)
  - Depends on: T-052
  - Read: API_DESIGN §2.1; ARCHITECTURE §7.7
  - Learn: Client-side authentication

- [x] **T-056** · Session hook
  - Part: frontend
  - Done when: A hook gives the current session and access token to the API client and reacts to token refresh and logout; unit tests with a mocked client
  - Depends on: T-055
  - Read: API_DESIGN §2.1
  - Learn: React context and hooks for auth state
  - Note: On logout, empty the TanStack Query cache with `queryClient.clear()`. The cache can hold personal data, such as letter text, and the next user of the same browser must not see it (MEMORY D-141).
  - Note: Call `getSupabaseAuthClient()` only in an effect or an event handler, never during render; Supabase types such as `Session` are re-exported from `lib/supabase.ts`, because ESLint blocks `@supabase/*` imports everywhere else (MEMORY D-145).

- [x] **T-057** · Polling hook
  - Part: frontend
  - Done when: A hook polls a query every `NEXT_PUBLIC_POLL_INTERVAL_MS` and stops at `ready` or `failed`; unit tests
  - Depends on: T-051
  - Read: API_DESIGN §1.7; ARCHITECTURE §6
  - Learn: Polling with `refetchInterval`
  - Note: The hook stops when no status of the data is `queued`, `pending` or `processing`, not only at `ready` or `failed`, because knowledge sources end in `indexed`, data exports can be `expired`, and a reply state holds many statuses (MEMORY D-147).

- [x] **T-058** · Web app manifest
  - Part: frontend
  - Done when: `manifest.ts` and icons; Chrome offers to install the app
  - Depends on: T-047
  - Read: PRD P-01–P-02; UI_DESIGN §18.1
  - Learn: What makes a website installable
  - Note: Hand test on 2026-12-02 in Google Chrome with `npm start`: Chrome offered install through the install icon in the address bar without a service worker. Application → Manifest showed the right name, short name, start URL, colours and three icons, with no installability errors; the maskable mark stayed inside the safe area; the favicon showed in the tab; the app opened in its own window with the right name and icon; uninstall worked. The service worker of T-059 therefore stays push only, without a `fetch` handler (MEMORY D-148).

- [x] **T-059** · Service worker shell
  - Part: frontend
  - Done when: A registered service worker that handles only push events and never caches API requests
  - Depends on: T-058
  - Read: PRD P-03; RULES §5; API_DESIGN §1.3
  - Learn: Service workers and their lifecycle
  - Note: Hand test on 2026-12-02 in Google Chrome with `npm start`: registered with scope `/`, no request through the worker and empty Cache storage; push with JSON and with broken data (fallback) shown; the click focused the open tab or opened a new one; a foreign URL opened `/`; a changed worker was taken on the first page load. Details in MEMORY D-149.

- [x] **T-060** · Client in Docker Compose
  - Part: frontend
  - Done when: `client_side/Dockerfile` (development) and the `client` service; `docker compose up` shows the frontend on port 3000
  - Depends on: T-031, T-047
  - Read: ARCHITECTURE §12.2–§12.3
  - Learn: Running Next.js in a container
  - Note: Hand test on 2026-12-02 with `docker compose up -d`: `redis`, `server` and `client` healthy; `http://127.0.0.1:3000/` answered 200; the container runs as `node` (uid 1000); the image holds only the two package files, `node_modules` and an empty `.next`. In Google Chrome the landing page loaded, the language switch worked, the service worker was active for `http://localhost:3000/` and the console had no errors. Without polling, a saved change in `messages/en.json` did not appear, not even after a reload; with `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS=1000` it appeared by itself within 1–2 seconds and went back after undo. Details in MEMORY D-126.

- [x] **T-395** · Exact client dev versions and a supported ESLint
  - Part: other
  - Done when: The five range entries in `client_side/package.json` (`eslint`, `@types/node`, `@types/react`, `@types/react-dom`, `typescript`) have exact versions; ESLint runs on a supported major version; `.github/dependabot.yml` ignores major updates of `typescript` and `@types/node`, with a comment; lint, `tsc`, tests with coverage and build pass
  - Depends on: T-060, T-068
  - Read: ARCHITECTURE §3.2; MEMORY K-41, D-153
  - Learn: Exact versions, peer dependencies, and how to prove that lint plugins still work after a major update
  - Note: Proofs on 2026-12-04: `eslint` 10.15.0, not 10.16.0, because 10.16.0 was less than 7 days old (cooldown idea of D-153). Installed with `npm install --save-exact --before 2026-11-27`, after a lock-only check in an empty scratch folder: no ERESOLVE error, only three peer warnings (`eslint-plugin-react`, `eslint-plugin-import` and `eslint-plugin-jsx-a11y` list `eslint` only up to 9), `npm audit` found 0 vulnerabilities. `npm ci`, lint, `next typegen`, `tsc`, 262 tests (lines 98.86 %) and `next build` passed. Rule-firing check through `eslint --stdin`: `react/jsx-key`, `react-hooks/rules-of-hooks`, `jsx-a11y/aria-props`, `import/no-anonymous-default-export` and `@next/next/no-img-element` each reported their probe; a clean control reported nothing. PR #90 is closed by hand; PR #89 is expected to close by itself after the merge; if it does not, it is closed by hand. Details in MEMORY D-155.

- [x] **T-423** · Frontend: Design System v1.1 tokens
  - Part: frontend
  - Done when: The changed and new tokens of `spec.md` §5 (colour, type h1–h3, radius, shadow, motion) are in `app/globals.css` with the Tailwind utilities; existing components keep working; all checks pass
  - Depends on: T-048
  - Read: DESIGN_HANDOFF §3, §8, §9; `docs/design/design-system/v1.1/`
  - Learn: Turning an approved design into design tokens and reusable components
  - Note: Done on 2026-12-18. `app/globals.css` holds the tokens of Design System v1.1 (first v1.0, then v1.1 after the developer's first look in the app): the colours, h1–h3 from 768 px, radius, shadow and ease in a plain `@theme`, the durations in `:root`. The brand colours follow the tokens (`app/icon.svg`, `lib/brand/app-mark.tsx`, manifest test). 10 token tests in `tests/unit/app/globals-css.test.ts` (values, Tailwind links, WCAG 2.2 AA contrast of the text pairs) with the helper `tests/support/colour-contrast.ts`; all 713 client tests passed. Each of the mutations M1–M7 (v1.0), then M3′, M4′ and M8 (v1.1), failed its target test. No new dependency. Decisions in MEMORY D-244.

- [x] **T-424** · Frontend: Design System v1.1 components
  - Part: frontend
  - Done when: The 8 existing components in `components/ui/` (Button, Input, Label, Checkbox, Alert, Card, Dropdown Menu, Language switch) match their states in `design.html` (Button variants with pressed and loading, Input with the focus halo, Card with the floating variant). All checks pass. The hand QA at the four widths is done (DESIGN_HANDOFF §9 steps 4–5). The DESIGN_HANDOFF §6 row "Design System" says "Partly implemented v1.1 (T-424; T-425 open)"
  - Depends on: T-423
  - Read: DESIGN_HANDOFF §3, §8, §9; `docs/design/design-system/v1.1/`
  - Learn: Turning an approved design into design tokens and reusable components
  - Note: Done on 2026-12-18. The 8 components use the v1.1 tokens (radius, sizes of `spec.md` §5.7, pressed colours, motion tokens); inputs show a 2 px `--ring` border plus the `--focus-halo`; the language switch has 10 px corners and a spinner while saving. `lib/class-name-merge.ts` builds `cn` with `createCn` and the radius, shadow and font-size tokens; an ESLint `no-restricted-syntax` rule allows the `cn` package only there. `CardAction` and the button size `lg` removed (no use; closes the `card.tsx` coverage gap). No toast; the first task that needs one builds it with Base UI Toast (MEMORY D-245). All 739 client tests passed with 100 % coverage; all 10 type 1 mutations killed (M1–M8, MC, M3 again). No new dependency. Decisions in MEMORY D-245 – D-247.

- [x] **T-425** · Frontend: Design System v1.1 new components
  - Part: frontend
  - Done when: `components/ui/` has ErrorSummary (2 px `--destructive` border, `rounded-alert`, focus ring), Badge (deadline, success, info, destructive; icon and text, `rounded-pill`), MidnightPanel (`--midnight` with the orbit rings as decoration), Skeleton (stands still with reduce motion) and LoadingText (`role="status"`, spinner and text), each with every state of `design.html`. All checks pass. The hand QA at the four widths is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "Design System" says "Implemented v1.1"
  - Depends on: T-424
  - Read: DESIGN_HANDOFF §3, §8, §9; `docs/design/design-system/v1.1/`; MEMORY D-246, D-247
  - Learn: Building new shared components from an approved design
  - Note: Done on 2026-12-19. Split from T-424 (MEMORY D-247). `components/ui/` has ErrorSummary, LoadingText, Badge, MidnightPanel and Skeleton, written by hand (no shadcn CLI); the 8 forms use the one shared ErrorSummary with their own focus logic, and the 3 loading texts use LoadingText. Badge, MidnightPanel and Skeleton are not placed on pages yet. No toast (MEMORY D-245). All 763 client tests passed with 100 % coverage; 5 of 5 type 1 mutations killed. No new dependency. Decision in MEMORY D-248.

- [x] **T-426** · Frontend: Site header v1.0
  - Part: frontend
  - Done when: SiteHeader, LanguageSwitch and the Logout button match every state of `design.html` at 1440, 1024, 768 and 375 px, in English and Bengali. Behaviour, focus and texts do not change (DESIGN_HANDOFF §5). All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "Site header" says "Implemented v1.0"
  - Depends on: T-425 (DESIGN_HANDOFF §9: Design System first)
  - Read: DESIGN_HANDOFF §5, §7.1, §9; `docs/design/site-header/v1.0/`; MEMORY D-246, D-247
  - Learn: Building a page part from an approved design on top of the Design System
  - Note: Done on 2026-12-19. SiteHeader stays a Server Component with the v1.0 sizes (56 px high, app name 15 px and 16 px from 768 px with `lang="de"`, gaps 4 and 12 px); the button order Logout → language switch is kept (DESIGN_HANDOFF §5). A new client LogoutArea shares one `useLogOut` with LogoutButton and shows the logout error as a compact error Alert under the header, aligned right; it clears the error when no user is logged in. The language switch gets the saving look (enabled, `--border`, `--muted-foreground`); the menu keeps 220 px. No `finalFocus` change: the reported focus loss after Esc did not reproduce in the browser. All 776 client tests passed with 100 % coverage; 4 of 4 type 1 mutations killed. No new dependency. Decision in MEMORY D-249.

- [x] **T-427** · Frontend: Playwright E2E setup, site header and logout tests
  - Part: frontend
  - Done when: `npm run test:e2e` runs Playwright in Chromium against `next build` plus `next start` on port 3100 with invented public values; `page.route` mocks answer Supabase Auth and the API, and a guard fails every unmocked request; the site header and logout hand tests of T-426 pass, logged out and logged in, with axe on the login page; the `frontend` CI job runs them
  - Depends on: T-426
  - Read: ARCHITECTURE §9.3, §13.3; RULES §10.2; MEMORY D-158
  - Learn: Browser tests with mocked services
  - Note: Done on 2026-12-19. 36 tests, with a guard self-test and two probes (mocked session, pointer coarse); two local runs and one with `CI=1` without a failure; 4 of 4 type 1 mutations killed. New dev packages `@playwright/test` 1.66.0 and `@axe-core/playwright` 4.14.1. Decision in MEMORY D-158.

- [x] **T-428** · Frontend: E2E of the design tokens and components
  - Part: frontend
  - Done when: The T-423 and T-424 hand tests run in Playwright with mocked services: page colours, focus ring with offset on buttons and links, favicon and app icon, h1–h3 sizes on phones and from 768 px, Bengali not cut at 375 px; buttons 40 px with 10 px corners and 14 px text, darker when pressed, no shrink with reduced motion, Bengali wrap at 375 px; input focus with 2 px border and halo, a red input stays red on focus; links underlined; checkbox 6 px corners and 2 px red border on error; login error alert 12 px corners, no border, red text; profile cards 16 px corners, no shadow, 16 px card text under the h2; the language menu aligned to the end of the trigger; the app name with −0.01 em letter spacing; 44 px touch sizes
  - Depends on: T-427
  - Read: UI_DESIGN §3–§5, §9, §12, §13; MEMORY D-158
  - Learn: Checking a design system in the browser
  - Note: Done on 2026-12-19. `design-system.spec.ts`: 21 tests (25 runs) with mocked services; h3 checked as token values through a probe element (no page uses `text-h3`); links underlined and the 44 px header sizes stay in the login-page, register-page and site-header specs; 28 of 30 type 1 mutations killed. Two are equivalent: M18 (remove `aria-invalid:focus-visible:border-destructive` from `input.tsx`), because in the built CSS the `aria-invalid:border-destructive` rule comes after `focus-visible:border-ring` and shares one selector list with the removed class; M21 (`align="start"` in `LanguageSwitch`), because the trigger sits at the right end of the header and a start-aligned 220 px menu would end past the screen (1461 px at 1440, 496 px at 375), so Base UI flips it to `data-align="end"`. Possible later cleanup: `aria-invalid:focus-visible:border-destructive` and `data-invalid:focus-visible:border-destructive` in `input.tsx` look redundant (the CSS order was checked only for the first). No new dependency.

- [x] **T-429** · Frontend: E2E of forms, loading states, axe and zoom
  - Part: frontend
  - Done when: On all 8 forms (login, register, verify code, reset request, new password, complete profile, personal data, password change) the error summary takes the focus and every link moves the focus to its field, also in Bengali at 375 px; the three loading texts show the spinner and muted text with slow mocked answers, and reduced motion stops the spinner; axe finds no WCAG 2.2 AA violation on all 8 pages in English and Bengali; no page scrolls sideways at 320 px CSS width
  - Depends on: T-427
  - Read: UI_DESIGN §11, §12; SCREENS; MEMORY D-158
  - Learn: Testing forms and accessibility on every page
  - Note: Done on 2026-12-19. `form-pages.spec.ts`: 38 tests (summary focus and field links at 375 px, axe with the summary shown, no sideways scroll at 320 px, on the 6 forms without E2E so far in English and Bengali, and on login and register in Bengali); `loading-texts.spec.ts`: 6 tests (spinner, muted text, reduced motion of the three loading texts with held mocked answers); 16 of 16 type 1 mutations killed. No new dependency.

- [x] **T-430** · Frontend: S-03 Login and the auth frame v1.0
  - Part: frontend
  - Done when: `/login` and the auth frame match every state of `docs/design/S-03/v1.0/design.html` at 1440, 1024, 768 and 375 px, in English and Bengali: the card with MidnightPanel (a band below 1024 px, a 320 / 360 px column from 1024 px), the numbered points in place of the check icons, the form, and the legal links under the card. Fields, texts, routes, validation, behaviour and focus do not change (DESIGN_HANDOFF §5). New Playwright tests with mocked services, in the spirit of T-427, cover the S-03 states: form, error summary (focus and field links), wrong login, session ended, password changed, account deleted with the reactivate link, submitting, checking the login, the card width at the four widths, and axe in English and Bengali. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, DESIGN_HANDOFF §6 row "S-03 Login" says "Implemented v1.0", and §3.5 and §7.2 describe the new auth frame
  - Depends on: T-426, T-427
  - Read: DESIGN_HANDOFF §3.5, §5, §7.2, §7.3, §7.4, §9; `docs/design/S-03/v1.0/`; MEMORY D-247, D-248, D-249
  - Learn: Building a shared page frame from an approved design
  - Note: Conflicts with the design, each kept as built (the approved design stays unchanged; MEMORY D-247, D-249, D-290): (1) the submit spinner sits after the text, not before it as in `spec.md` §3.2; (2) the header stays site header v1.0 as built (trigger enabled while saving, menu at least 220 px), not v1.1 with a disabled saving trigger and a 200 px menu; (3) a wrong login does not move the focus, as `spec.md` §3.3 says, although a `design.html` comment says the alert takes it; (4) MidnightPanel keeps its 3 orbit rings, not the 5 of `design.html`; (5) the info panel stays a `div`, not an `aside`; (6) the title and the links stay outside the `<form>`; (7) the point numbers and texts are 14 px below 1024 px, not 13 px (DESIGN_HANDOFF §4); (8) a button with an end icon keeps the Button rule `has-data-[icon=inline-end]:pr-3`, not the design's `px-4`. The auth frame is shared by S-04 to S-06 (`spec.md` §3.1), so their frame changes too; their own page designs come later.

- [x] **T-431** · Frontend: S-04 Register v1.0
  - Part: frontend
  - Done when: `/register` matches every state of `docs/design/S-04/v1.0/design.html` at 1440, 1024, 768 and 375 px, in English and Bengali, inside the auth frame built in T-430: 16 px between blocks and 6 px from label to field; the disclaimer as an indented block with `chevron-right` and a `--muted` box with paragraphs; the `external-link` icon after the privacy link; the `arrow-right` icon after the submit text, hidden while loading as on login; the link colour in the existing-account alert; the 14 / 22 px checkbox label. Fields, texts, routes, validation, behaviour and focus do not change (DESIGN_HANDOFF §5). New Playwright tests with mocked services, in the spirit of T-427 and T-430, cover every S-04 state: checking the login, form, disclaimer open and closed, error summary (focus and field links, also for the two checkboxes), submitting, possible existing account (focus, both links), deleted account (focus, reactivate link), general error, the name fields in one row from 768 px and in two rows at 375 px, and axe in English and Bengali. Every hand check is automated in the new spec. All checks pass. After the merge, DESIGN_HANDOFF §6 row "S-04 Register" says "Implemented v1.0"
  - Depends on: T-430, T-427
  - Read: DESIGN_HANDOFF §3.5, §5, §7.2, §7.3, §7.5, §9; `docs/design/S-04/v1.0/`; MEMORY D-247, D-248, D-249, D-290
  - Learn: Building a long form into a shared page frame
  - Note: Conflicts with the design, each kept as built (the approved design stays unchanged; MEMORY D-247, D-249, D-290): (1) site header v1.0 as built, not v1.1 (D-290 C2); (2) MidnightPanel keeps its 3 orbit rings, not the 5 of `design.html` (C4); (3) the info panel stays a `div`, not an `aside` (C5); (4) the title and the log-in line stay outside the `<form>` (C6); (5) the point numbers and texts are 14 px below 1024 px, not 13 px (C7); (6) the submit button keeps the Button rule `has-data-[icon=inline-end]:pr-3`, not `px-4` (C8); (7) the points list keeps the built margins, not `mt-2.5 lg:mt-7`, so S-03 stays unchanged; (8) the date of birth field gets no `inputmode="numeric"` and no `autocomplete="bday"`, because a numeric keypad often has no "." key; (9) the privacy link keeps `rel="noopener noreferrer"`, not `noopener`; (10) "Reactivate account" stays a link to `/reactivate`, styled as a secondary button at size sm. After T-431, T-428 and T-429 do not wait for the S-05, S-06 or S-08 designs.

- [x] **T-433** · Frontend: Design System v2.1: tokens, fonts and theme switch
  - Part: frontend
  - Done when: `app/globals.css` holds the Design System v2.1 tokens for the light theme (`:root, .light`) and the dark theme (`.dark`), linked to Tailwind in `@theme inline` (`docs/design/design-system/v2.1/spec.md` §5.1; of §5.2 only the surface tokens `--card-glass` and `--glass`; §5.4; §5.6); §5.5 has no tokens and stays with T-434; the retired tokens `--midnight`, `--midnight-foreground`, `--midnight-muted` and `--glow` are gone and their uses take the replacements of §5.6; both theme blocks hold `--theme-shadow-menu` and `--theme-shadow-float`, and `shadow-menu` and `shadow-float` read them; the brand background follows `--background`. Tests cover the tokens of both themes, their contrast pairs, the Tailwind links and the shadows. All checks pass. After the merge, DESIGN_HANDOFF §3 describes the v2.1 tokens as built, and the §6 row "Design System" says "Partly implemented v2.1 (T-433; T-436, T-437, T-434, T-435 open)"
  - Depends on: none open
  - Read: DESIGN_HANDOFF §3, §5, §7.1, §9; `docs/design/design-system/v2.1/`; MEMORY D-153, D-244, D-247, D-248, D-294
  - Learn: Theme tokens for light and dark, and a theme switch without a flash
  - Note: The theme is stored per browser (MEMORY D-294 Q3); `spec.md` §3.1 says "stored per user", and storage per account stays open as a later backend and frontend task, not created now. Open item until the design team fixes the spec: the v2.1 Bengali values below 1.6 (`spec.md` lines 141 – 143 and 146). MidnightPanel uses `--midnight` and `--glow` today; this task plans its look after the retirement.
  - Note (2026-12-20): Split at task start (MEMORY D-297): T-433 builds the tokens, T-436 the fonts and the type scale, T-437 the theme switch. MidnightPanel stays dark navy in both themes (class `dark` on the panel) until the S-03 v2.1 design. The brand background is `#F5F6FA` with `--background`, and the manifest test keeps brand = token. Both theme blocks hold the shadows as `--theme-shadow-menu` and `--theme-shadow-float`, linked in `@theme inline`, so `shadow-menu` and `shadow-float` follow the theme. The dark tokens have no theme switch until T-437; until then only MidnightPanel uses them.

- [x] **T-436** · Frontend: Design System v2.1: fonts and type scale
  - Part: frontend
  - Done when: `next/font/google` loads Geist (300, 400, 500, 600), Geist Mono (400, 500), Instrument Serif (400, normal and italic), Noto Sans Bengali (300, 400, 500) and Tiro Bangla (400 italic), with no npm package; Noto Sans (Latin) is removed; the type scale of `docs/design/design-system/v2.1/spec.md` §5.3 is in place for English and Bengali, and no Bengali text style goes below line height 1.6 (MEMORY D-294): display 46/74 and 32/52, h1 32/52 and 26/42, h2 22/36 and 20/32, body 14/23 px. Tests cover the font setup and the line heights (unit tests, and Playwright at 375 and 1440 px). All checks pass
  - Depends on: T-433
  - Read: DESIGN_HANDOFF §3.3, §3.4, §3.6, §5; `docs/design/design-system/v2.1/spec.md` §5.3, §6; MEMORY D-294
  - Learn: Self-hosted fonts with `next/font` and line heights for Bengali script
  - Note (2026-12-20): Built as planned (MEMORY D-298). The title font family and the eyebrow case are plain rules in `@layer utilities`, because a `text-*` token cannot set a font family; the body element reads `text-body` (14 px, weight 300); `text-display`, `text-button` and `text-eyebrow` are defined, and Button keeps 14 px until T-434. `text-small` is now 13/18 px, so the error summary links are `inline-block leading-6` to keep the 24 px target size. `findAxeViolations` waits for a non-empty document title before axe runs (MEMORY K-74). The radius list of `cn` knows `menu-item` and `chip`.

- [x] **T-437** · Frontend: Design System v2.1: theme switch
  - Part: frontend
  - Done when: the theme switch (Light, Dark, System; default System; `spec.md` §3.1, §3.2) sits in the site header after the language switch, built with an own script (`public/theme-preference.js`, loaded by a blocking `<script src>`; next-themes 0.4.6 failed the check below, MEMORY D-299), stored per browser, with the theme class on `<html>` before the first paint; the `themeSwitch.*` keys are in both message files (DESIGN_HANDOFF §7.1). The task first reads the installed next-themes code and checks for the React script warning in development and for the `<html>` class after a Strict Mode remount; if either fails, it stops and proposes the own-script option of `spec.md` §6. Tests: unit and component tests; Playwright for both themes on the built pages, no theme flash on reload, axe contrast in light and dark, the menu by keyboard, and reduce motion. All checks pass. The hand QA is done in the light and the dark theme (DESIGN_HANDOFF §9 steps 4–5)
  - Depends on: T-436
  - Read: DESIGN_HANDOFF §3.1, §5, §7.1, §9; `docs/design/design-system/v2.1/spec.md` §3.1, §3.2, §4, §6; MEMORY D-153, D-294
  - Learn: A theme switch without a flash before hydration
  - Note (2026-12-20): next-themes 0.4.6 failed the development check (React logged "Encountered a script tag while rendering React component"), so the own-script option of `spec.md` §6 was built (MEMORY D-299). `lib/ThemePreferenceProvider.tsx` inserts the script tag once through `useServerInsertedHTML`, reads the choice and the system setting with `useSyncExternalStore`, and sets the class again in a layout effect after the Strict Mode remount. The PWA service worker caches nothing, so a changed script reaches the user at the next load. A menu opened by keyboard still focuses its first item, not the checked one (MEMORY K-75, for T-434). The site header tab order now has the theme switch after the language switch; four E2E tab-order tests were updated, and the input focus test focuses the email field by Shift+Tab. Hand QA in the light and the dark theme is the developer's step before the merge.

- [x] **T-434** · Frontend: Design System v2.1: component looks
  - Part: frontend
  - Done when: every component in `components/ui/` and the own shared components match their looks and states in `spec.md` §3.4 and `design.html` (sections 7 and 8), in light and dark, in English and Bengali; the focus behaviour follows §3.2; the new Button size `lg` (44 px, the full-width main button on auth pages, §3.5); the Badge variants neutral and deadline; the site header is 64 px (§3.5, §5.5) with the header controls of §3.4. Fields, texts, routes, validation and behaviour do not change (DESIGN_HANDOFF §5). Tests cover the new variants and sizes. All checks pass. The hand QA is done in the light and the dark theme (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "Design System" says "Partly implemented v2.1 (T-433, T-436, T-437, T-434; T-435 open)"
  - Depends on: T-437
  - Read: DESIGN_HANDOFF §3, §5, §7, §9; `docs/design/design-system/v2.1/`; MEMORY D-247, D-248, D-249, D-294, D-299, K-75
  - Learn: Moving a component library to a new design system
  - Note (2026-12-20): Replace font-semibold in Bengali text with the v2.1 weights (MEMORY D-298 Q9).
  - Note (2026-12-20): For the site header, T-434 builds only the 64 px height and the header controls; the site header v2.0 design with the logo mark is T-439 (MEMORY D-303 Q5).

- [x] **T-435** · Frontend: Design System v2.1: form structure changes
  - Part: frontend
  - Done when: the form changes of `spec.md` §3.5 are built: the hint sits under the input, and the input keeps `aria-describedby` for the error and the hint; fields that share a row use CSS grid with `subgrid`, so the inputs stay on one line; on auth pages the form title is the page `h1` and the tagline a paragraph. The Playwright specs that find headings change with it (`admin-layout`, `two-factor`, `design-system`, `register-page`, `login-page`, `logout`). DESIGN_HANDOFF §7.2, §7.5, §7.9 and §7.11 describe the new structure. All checks pass. The hand QA is done in the light and the dark theme (DESIGN_HANDOFF §9 steps 4–5). After the merge, the built state in the DESIGN_HANDOFF §6 row "Design System" says "Implemented v2.1"; the Design System v2.2 changes follow in T-448 (MEMORY D-305)
  - Depends on: T-434
  - Read: DESIGN_HANDOFF §5, §7, §9; `docs/design/design-system/v2.1/spec.md` §3.4, §3.5; MEMORY D-290, D-291, D-294
  - Learn: An accessible field structure with subgrid and `aria-describedby`

- [x] **T-438** · Frontend: logo v1.0 as favicon and app icons
  - Part: frontend
  - Done when: the favicon, the Apple touch icon and the web app manifest icons come from the logo v1.0 files (`spec.md` §6: `favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, the app icons 192 and 512 px, the maskable icon with `purpose: "maskable"`), copied from `docs/design/logo/v1.0/` (the design folder stays unchanged); the generated placeholder icons (`app/icon.tsx`, `app/apple-icon.tsx`, `app/icon.svg`) are replaced; the brand tokens of `spec.md` §5 exist in light and dark. Tests check the icon links and the manifest icons. All checks pass. After the merge, the DESIGN_HANDOFF §6 row "Logo" says "Partly implemented v1.0 (T-438; T-439 open)"
  - Depends on: T-450
  - Read: DESIGN_HANDOFF §5, §6, §9; `docs/design/logo/v1.0/`; `docs/design/design-system/v2.2/spec.md` §3.7; MEMORY D-297, D-303, D-305
  - Learn: App icons, maskable icons and the web app manifest
  - Note: the app files are copies of the approved files without their C2PA provenance block: `app/icon.svg` without the `<metadata>` element and the then-unused `xmlns:c2pa` attribute, the four PNGs without their `caBX` chunk (every other chunk byte for byte); `app/favicon.ico` is a byte copy. The manifest uses the dark tiles at the old `/icons/` addresses. The brand tokens are linked as Tailwind colours now, unused until T-439 (MEMORY D-310)

- [x] **T-439** · Frontend: site header v2.1
  - Part: frontend
  - Done when: the site header matches `docs/design/site-header/v2.1/` (`design.html`, `spec.md`; not v2.0) in light and dark, in English and Bengali, at the four widths, with the logo mark of logo v1.0 next to the app name (`aria-hidden="true"`, no loop in the header; logo `spec.md` §4). The buttons, their order, texts and behaviour do not change (DESIGN_HANDOFF §5, §7.1). Tests cover the new parts. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 rows "Site header" and "Logo" say "Implemented v2.1" and "Implemented v1.0"
  - Depends on: T-438
  - Read: DESIGN_HANDOFF §5, §7.1, §9; `docs/design/site-header/v2.1/`; `docs/design/logo/v1.0/spec.md` §4; MEMORY D-249, D-299, D-303, D-304, D-305
  - Learn: Building a shared layout part from an approved design
  - Note (2026-12-21): The site header design wins over MEMORY D-304 Q2 B (reviewer decision, 2026-12-21): the language and theme triggers lose the 1 px `--border-strong` ring and follow site-header v2.1 exactly (logo mark, serif word mark with the italic "Assistant", header background and bottom line, borderless controls). Log out shows only its icon below 768 px, with its label as the accessible name (developer decision, 2026-12-20; site-header v2.1 `spec.md` §2); this replaces the 640 px rule of MEMORY D-299. The menus use `--popover`, as in site-header v2.1 (MEMORY D-305 Q3). The T-439 docs commit records the first two in MEMORY and DESIGN_HANDOFF §7.1.
  - Note: built on the plain `--background`; the aurora field is T-451. The header, the logout alert and the page content share 1180 px with 16 / 24 / 40 px padding. The mark is copied from the inline SVG of `design.html` (the logo files carry a C2PA block). The hairline is its own element with the alpha in its gradient colours, and the round flags are cut by an SVG clip path: both had changed the screenshots from load to load. All baselines were made again; 216 of 224 changed, the 8 focus clips did not (MEMORY D-311)

- [x] **T-440** · Frontend: S-03 Login v2.1
  - Part: frontend
  - Done when: `/login` and the auth page shared by S-04 to S-06 match `docs/design/S-03/v2.1/` (not v2.0) in light and dark, in English and Bengali, at the four widths; the MidnightPanel goes away, and the tagline and the points sit in the left column from 1024 px and above the card below 1024 px (S-03 v2.1 `spec.md` §2; MEMORY D-297). The page title wraps its last word in `<em>` (DESIGN_HANDOFF §5 "Rules to come"). Fields, texts, routes, validation and behaviour do not change (DESIGN_HANDOFF §5, §7.2 – §7.4). The 2FA step keeps its design-independent look (not in S-03 v2.1; MEMORY D-292). Tests and E2E specs follow the new structure. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-03 Login" says "Implemented v2.1"
  - Depends on: T-439
  - Read: DESIGN_HANDOFF §5, §7.2 – §7.4, §9; `docs/design/S-03/v2.1/`; MEMORY D-290, D-292, D-303, D-305
  - Learn: Turning an approved page design into components
  - Note: The contrast on `--glass` is now given (Design System v2.3 `spec.md` §3.8 item 4): `--subtle-foreground` 5.8 (light) and 5.7 (dark), `--destructive` 6.4 and 7.6, so hints, meta texts and field errors may sit on the glass card (MEMORY D-308)
  - Note: built on the plain `--background`; the aurora field is T-451. Two columns 1.1fr / .9fr from 1024 px, one centred column of at most 480 px below, with the tagline and the points above the card; the orbit rings from 768 px (`aria-hidden`). The MidnightPanel, its test and its theme E2E test are gone. The accent word (`accent-word`, with `line-height: 1`, because the Bengali font of the `<em>` made the Bengali title line 2 px taller) wraps the last title word and the tagline text after its last comma (`lib/accent-text-split.ts`; no accent without a space). The submit button light sweep runs once and stops with reduced motion; the show/hide button is 32 px, 44 px on touch, with `aria-controls` and no `aria-pressed`; the help and legal links are 44 px high on touch. The page unit tests find the frame by `authLayout.pointBengaliHelp`. 120 of 224 baselines changed (the 5 auth pages, 4 states and the 8 focus clips). The hand QA was done by the developer (MEMORY D-312; known issues K-80, K-81, K-82; follow-up T-452)

- [x] **T-441** · Frontend: S-04 Register v2.1
  - Part: frontend
  - Done when: `/register` matches `docs/design/S-04/v2.1/` (not v2.0) in light and dark, in English and Bengali, at the four widths, on the auth page of T-440, with the title rule and the 44 px error summary links on touch of DESIGN_HANDOFF §5 "Rules to come". Fields and their order, texts, validation and behaviour do not change (DESIGN_HANDOFF §5, §7.5). Tests and E2E specs follow the new structure. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-04 Register" says "Implemented v2.1"
  - Depends on: T-440
  - Read: DESIGN_HANDOFF §5, §7.2, §7.3, §7.5, §9; `docs/design/S-04/v2.1/`; MEMORY D-291, D-303, D-305
  - Learn: Reusing a page frame across pages
  - Note: built in `RegistrationForm.tsx` on the T-440 auth frame; fields, order, texts and validation unchanged. The title wraps its last word in `<em>`; the consent labels are 13/20 px (Bengali 21 px) with weight 300; the 409, privacy and login links are 44 px on touch (`pointer-coarse:min-w-11`, not the shared `tap-target`); the error summary keeps its 44 px links; the submit light sweep runs once; the show/hide button is 32 px, 44 px on touch, with `aria-controls`. 24 register baselines changed. The hand QA was done by the developer (MEMORY D-313; known issues K-81, K-83; open design questions G1 and G2 in DESIGN_HANDOFF §6)

- [x] **T-442** · Frontend: S-05 Verification code v1.1
  - Part: frontend
  - Done when: `/verify-code` matches `docs/design/S-05/v1.1/` (not v1.0) in light and dark, in English and Bengali, at the four widths, on the auth page of T-440. After "Send code again" the focus goes to the code field, and the neutral note (`role="status"`) announces the new code (DESIGN_HANDOFF §5 "Rules to come"); the page title follows the title rule there. Otherwise fields, texts and behaviour do not change (DESIGN_HANDOFF §5, §7.6). The reactivation mode is not in S-05 v1.1 and is not built here. Tests and E2E specs follow the new structure, with a test for the new focus. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-05 Verification code" says "Implemented v1.1"
  - Depends on: T-440
  - Read: DESIGN_HANDOFF §5, §7.2, §7.3, §7.6, §9; `docs/design/S-05/v1.1/`; MEMORY D-303, D-305
  - Learn: A code input with a resend countdown
  - Note: built in `VerificationCodeForm.tsx` on the T-440 auth frame; fields, texts and validation unchanged. The title wraps its last word in `<em>`; the lead text is muted with the email set apart through the `<emailAddress>` tag in the existing `sentToText` values; the summary, the alerts and the note sit above the form, and the status region is always in the page without adding space (margins); the code field is 200 px, mono 18 px; both buttons are in the form, the submit with the sweep and the arrow; after "Send code again" the focus goes to the code field. 16 verify-code baselines changed. The hand QA was done by the developer (MEMORY D-314; known issue K-81; open design questions G1–G4 in DESIGN_HANDOFF §6)

- [x] **T-443** · Frontend: S-06 Reset password v1.1
  - Part: frontend
  - Done when: the three steps of `/reset-password` match `docs/design/S-06/v1.1/` (not v1.0) in light and dark, in English and Bengali, at the four widths, on the auth page of T-440, with the title rule of DESIGN_HANDOFF §5 "Rules to come". Fields, texts and behaviour do not change (DESIGN_HANDOFF §5, §7.7). Tests and E2E specs follow the new structure. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-06 Reset password" says "Implemented v1.1"
  - Depends on: T-440
  - Read: DESIGN_HANDOFF §5, §7.2, §7.3, §7.7, §9; `docs/design/S-06/v1.1/`; MEMORY D-303, D-305
  - Learn: One route with several steps and their focus
  - Note: built in `PasswordResetFlow.tsx`, `PasswordResetRequestForm.tsx` and `NewPasswordForm.tsx` on the T-440 auth frame; fields, texts and validation unchanged. Each step title wraps its last word in `<em>`; the blocks are 20 px apart and the alerts 16 px; a link problem alert sits first in the request form's alert group; both submits have the sweep and the arrow; the "request sent" info alert keeps `role="status"`, has `tabindex="-1"` and takes the focus; the link problem alerts keep `role="alert"` without a tabindex; show/hide keeps the changing label and `aria-controls`; "Back to login" is 44 px on touch. The QA items that Playwright can check are E2E tests in `reset-password-page.spec.ts`; the clip test runs with reduced motion. 32 reset baselines changed. S-06 v1.2 needs no app change. The hand QA was done by the developer (MEMORY D-315; known issue K-81; design answers G1–G3 in DESIGN_HANDOFF §6)

- [x] **T-444** · Frontend: S-08 Complete profile v1.3
  - Part: frontend
  - Done when: `/complete-profile` and the shared user page states (account check) match `docs/design/S-08/v1.3/` (not an older version) in light and dark, in English and Bengali, at the four widths: the wide user page and the page head of S-13 v2.3 (initials avatar, decorative), the identity line before the intro text, the address sheet, and the account check in one glass status sheet over the full content width. The rules of DESIGN_HANDOFF §5 "Rules to come" are built: the full content width, the postal code field gets `maxlength="5"` (it already has `inputmode="numeric"`), "Try again" is Button `secondary` size `sm`, the title rule, and `lang="de"` on the German words inside the Bengali labels through a rich-text tag in `bn.json`. The street field keeps `autocomplete="address-line1"` (MEMORY D-316 Q9). Otherwise fields and their order, texts, validation and behaviour do not change (DESIGN_HANDOFF §5, §7.8, §7.9). Tests and E2E specs follow the new structure; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-08 Complete profile" says "Implemented v1.3"
  - Depends on: T-439, T-451, T-454
  - Read: DESIGN_HANDOFF §5, §7.3, §7.8, §7.9, §9; `docs/design/S-08/v1.3/`; `docs/design/S-13/v2.3/spec.md` §2; MEMORY D-303, D-305, D-316
  - Learn: Shared loading and error states for user pages
  - Note: Done on 2026-12-22. The shared parts `UserPage`, `PageHead` and `StatusSheet`, the initials and the marked address labels are built once for S-13 (MEMORY D-322). The account check in its glass sheet also shows on `/profile` and the admin pages; "Try again" stays in the page, busy and with the focus, while the account loads again. 24 baselines changed (complete profile 16, account check 8) and 8 are new (account error). Hand QA by the developer: S-08 compared by its screenshots with `design.html`, not in the running app, because the page opens only for an account without an address. Found: K-86

- [x] **T-445** · Frontend: S-09 Home v2.2
  - Part: frontend
  - Done when: `/dashboard` matches `docs/design/S-09/v2.2/` (not an older version) in light and dark, in English and Bengali, at the four widths: the wide user page and the account check sheet of T-444 (shared with S-13 v2.3), the title and the profile link as a link card in the link grid. Only the built part; the planned cards are not built. Texts, routes and behaviour do not change (DESIGN_HANDOFF §5, §7.8, §7.10); the title follows the title rule of §5 "Rules to come". Tests and E2E specs follow the new structure; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-09 Home" says "Implemented v2.2"
  - Depends on: T-444
  - Read: DESIGN_HANDOFF §5, §7.8, §7.10, §9; `docs/design/S-09/v2.2/`; `docs/design/S-13/v2.3/spec.md` §2; MEMORY D-303, D-305, D-316
  - Learn: A whole-card link that stays a plain link
  - Note: Done on 2026-12-22. The title and one link card to the profile on the wide user page (MEMORY D-322); the planned cards are not built. 16 dashboard baselines changed. Hand QA by the developer in the running app passed

- [x] **T-446** · Frontend: S-13 Profile v2.3, without the Security section
  - Part: frontend
  - Done when: `/profile` matches `docs/design/S-13/v2.3/` (not an older version) in light and dark, in English and Bengali, at the four widths, on the wide user page of T-444: the profile head with the initials avatar (decorative, no picture), the settings sheet with the Account and Personal data sections, and the edit form with its field grid. The rules of DESIGN_HANDOFF §5 "Rules to come" are built: the full content width, first name and last name as two values (`registration.firstNameLabel`, `registration.lastNameLabel`), the email in the head and in Account, the Edit button hidden (not removed) while the form is open, the status text under the Edit button in the status region that is always in the page, the title rule, and `lang="de"` on the German words inside the Bengali labels; `profile.nameLabel` is removed from both message files (MEMORY D-305 Q8). The Security section comes in T-456, in the same pull request (package 3, §1). Between the two tasks the built Security card with the 2FA settings stays on the page under the sheet, with its built look and behaviour (DESIGN_HANDOFF §7.11); this state is not released and gets no baselines of its own. Only the built part; the planned sections are not built. The street field keeps `autocomplete="address-line1"` and the disabled outline button its built text colour (MEMORY D-316 Q9). Otherwise fields and their order, texts, validation and behaviour do not change (DESIGN_HANDOFF §5, §7.8, §7.11). Tests and E2E specs follow the new structure; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). The DESIGN_HANDOFF §6 row "S-13 Profile" changes with T-456, after the merge of the package
  - Depends on: T-445
  - Read: DESIGN_HANDOFF §5, §7.3, §7.8, §7.11, §9; `docs/design/S-13/v2.3/`; MEMORY D-303, D-305, D-316
  - Learn: A field grid whose inputs stay on one line
  - Note: Done on 2026-12-22. The page head and one glass sheet with a title column and a content column from 1024 px (MEMORY D-323). The edit form has one, two (from 768 px) or three (from 1280 px) columns, and the postal code field has `maxlength="5"` as on S-08. `profile.nameLabel` is removed. The baselines and the hand QA are those of the package (T-456)

- [x] **T-447** · Frontend: S-25 Not found v2.1
  - Part: frontend
  - Done when: the 404 page matches `docs/design/S-25/v2.1/` (not v2.0) in light and dark, in English and Bengali, at the four widths, logged in and logged out. The rules of DESIGN_HANDOFF §5 "Rules to come" are built: "Go to the start page" goes to `/dashboard` when the session is known as logged in, else to `/login`; the title wraps the last word of `notFound.title` in `<em>` (no new key); the decorative "404" and the picture are hidden from screen readers. The motion rule of §5 is built: with "reduce motion" the picture stands still, and its loops stop by themselves after 5 s (MEMORY D-305 Q4). Otherwise texts and behaviour do not change (DESIGN_HANDOFF §5, §7.12). The general error page and the offline banner are not built. The page stands between the site header v2.2 and the site footer v1.0, which win over the older header lines of the S-25 v2.1 `spec.md`. Tests and E2E specs follow the new structure, with tests for both link targets; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-25 Not found" says "Implemented v2.1"
  - Depends on: T-439, T-449
  - Read: DESIGN_HANDOFF §5, §7.12, §9; `docs/design/S-25/v2.1/`; MEMORY D-303, D-305, D-316
  - Learn: An accent word in a translated title
  - Note: Done on 2026-12-23 (MEMORY D-324). The picture moves once for 4.8 s and comes to rest, in place of loops that stop after 5 s. Next.js sends this page with every route, which adds about 1.5 KB compressed to the HTML of `/login`. Found and fixed in the same pull request: Bengali vowel signs of the accent word were cut on the 404 and the profile title; 100 Bengali baselines changed, only inside the accent word. 16 not-found baselines changed. Hand QA by the developer in the running app passed, with the Bengali titles and the motion

- [x] **T-448** · Frontend: Design System v2.2 changes
  - Part: frontend
  - Done when: the changes of Design System v2.2 over v2.1 (`docs/design/design-system/v2.2/spec.md` §3.6, §5.6, §7) are built in `components/ui/` and the own shared components, in light and dark, in English and Bengali: the dark `--accent` `#242B44`; 2 px between menu items; the menu close (`menu-out`, 150 ms, `--ease-exit`, opacity 1 → 0 and 4 px up, the focus back on the trigger at once, no animation with "reduce motion"; K-76); Button ghost pressed (`--foreground` 10 %, scale .98); the disabled link (text with `aria-disabled="true"`, not focusable); the checked and disabled checkbox (K-77); the invalid field with focus (2 px `--destructive` border plus the normal focus halo); badges with an icon and the text (success `circle-check`, info `info`, in progress `loader-circle`, error `circle-alert`, deadline `clock`), the turning icon standing still with "reduce motion" (DESIGN_HANDOFF §5); the glass card padding 24 px (32 px from 768 px) and its light shadow. The admin navigation bar and focus ring come in T-449 (MEMORY D-305 Q12). Fields, texts, routes, validation and behaviour do not change (DESIGN_HANDOFF §5). Tests cover the new states. All checks pass. The hand QA is done in the light and the dark theme (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "Design System" says "Implemented v2.2", and MEMORY K-76 and K-77 are done
  - Depends on: T-435
  - Read: DESIGN_HANDOFF §5, §6, §9; `docs/design/design-system/v2.2/`; MEMORY D-304, D-305, K-76, K-77
  - Learn: Closing animations that do not delay the focus

- [x] **T-449** · Frontend: S-16 Admin access gate v1.3
  - Part: frontend
  - Done when: the admin frame, the admin check states, the 2FA gate and "Log in again" match `docs/design/S-16/v1.3/` (not an older version) in light and dark, in English and Bengali, at the four widths: the navigation rail with the Admin badge, the navigation link of Design System v2.3 (the current-page bar, the focus ring inside the item, the icons `building` and `arrow-left`), the checks and the session ended view in one glass status sheet over the full content width, and the 2FA gate over the full content width with the head of S-13 v2.3 (the 2FA mark in place of the avatar) and the shared 2FA settings of T-456 in a glass card with an `h2` title. Only the built admin links; links of later admin pages come with those pages. The disabled outline button keeps its built text colour (MEMORY D-316 Q9). Routes, texts and behaviour do not change (DESIGN_HANDOFF §5, §7.13). Tests and E2E specs follow the new structure; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-16 Admin access gate" says "Implemented v1.3"
  - Depends on: T-444, T-456
  - Read: DESIGN_HANDOFF §5, §7.8, §7.11, §7.13, §9; `docs/design/S-16/v1.3/`; MEMORY D-293, D-300, D-305, D-316
  - Learn: A navigation rail with a current-page mark
  - Note: Done on 2026-12-23 (MEMORY D-324). The rail, the check states, the 2FA gate and "Log in again" have the look of S-16 v1.3; who may see an admin page, the redirects and the requests did not change. "Try again" stays in the page, busy and with the focus, with the logic shared with the account check. S-17 keeps its basic look in the new grid. The Authorities icon is `building-2`, as drawn in `design.html`. Four mutations of the guard were each caught by the tests. 32 baselines changed (admin gate, authorities) and 16 are new (admin check error, ended admin session). Hand QA by the developer in the running app passed, with a real authenticator app

- [x] **T-450** · Frontend: visual regression with Playwright screenshot comparison
  - Part: frontend
  - Done when: Playwright screenshot tests compare the built pages and the Design System states that built pages show with stored baselines, in light and dark, in English and Bengali, at the four widths of DESIGN_HANDOFF §8.1; the motion is off for the screenshots ("reduce motion"); the baselines are stored in the repository and checked in CI; a short guide says how a task updates a baseline after an approved design change. All checks pass
  - Depends on: T-448
  - Read: DESIGN_HANDOFF §8.1, §9; MEMORY D-304, D-305
  - Learn: Visual regression tests with screenshot baselines

- [x] **T-451** · Frontend: aurora background behind the site header
  - Part: frontend
  - Done when: the aurora field of `docs/design/site-header/v2.2/spec.md` §2 shows behind the site header and the top of the page, in light and dark, in English and Bengali, at the four widths; the site footer has no background of its own, so the field shows through where it reaches the footer (site-footer v1.0 `spec.md` §2); the texts on it keep the contrast of DESIGN_HANDOFF §5; it is decorative (hidden from screen readers). Only the screenshots it reaches change, and they stay stable from load to load (RULES §10.4). Tests cover it; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5)
  - Depends on: T-439, T-454
  - Read: DESIGN_HANDOFF §5, §7.1, §9; `docs/design/site-header/v2.2/`; `docs/design/site-footer/v1.0/spec.md` §2; `docs/design/design-system/v2.3/`; RULES §10.4; MEMORY D-305, D-311, D-316, D-320
  - Learn: A decorative background layer that keeps text readable
  - Note: Built after T-454 in package 1 (§1), before the page tasks, so the field also shows behind the pages that still have their old layout. The contrast numbers in the page `spec.md` files are given without the aurora glows: this task measures the text that sits directly on the field on every built page, and each later page task measures the text it moves or adds. The baselines of T-454 and T-451 are renewed once, after both
  - Note: Done on 2026-12-22. The hand QA (DESIGN_HANDOFF §9 steps 4–5) by the developer passed, in both themes and both languages. The field is its own layer in the root layout behind every page, one window high plus a part that fades out, so the page length never changes it (MEMORY D-321). The measuring found only the footer texts below 4.5:1; they use `--muted-foreground` now. The contrast test (`tests/e2e/aurora-field.spec.ts`) covers every page in `support/built-pages.ts`; a later page task adds its page there. All 224 baselines were renewed

- [x] **T-452** · Frontend: stable screenshots of the admin, complete-profile, dashboard, profile and reset password pages and the language menu
  - Part: frontend
  - Done when: the screenshots `admin-gate-dark-bn-375`, `admin-gate-light-en-375`, `admin-gate-light-bn-375`, `admin-gate-light-bn-768`, `admin-authorities-dark-bn-768`, `admin-authorities-dark-en-768`, `complete-profile-dark-bn-768`, `complete-profile-light-en-375`, `dashboard-light-bn-375`, `dashboard-light-en-375`, `profile-light-bn-375`, `profile-light-en-375`, `reset-new-password-light-en-768`, `language-menu-light-en-1440` and `login-light-en-1024` (CI: 748 changed pixels, colour step 1, MEMORY K-81) are measured from load to load: it is proven whether the change already happens on `main`, and the cause is found by removing one property at a time on clean copies. The proven cause, the partial redraw of the browser, is turned off in the test browser, the same locally and in CI, never with a higher pixel cap (RULES §10.4, MEMORY D-318). `login-light-en-1024` and `language-menu-light-en-1440` are never noisy locally, so their cause is not proven and they stay open in MEMORY K-81. After the new baselines, a second update with `--update-snapshots=all` changes no file, and several clean full runs pass. The private `getVerticalGap` copies in `tests/e2e/register-page.spec.ts` and `tests/e2e/field-structure.spec.ts` move to the shared helper in `tests/e2e/support/layout-helpers.ts` (MEMORY D-178, D-314). It is done before T-455, so the next page tasks build on stable tests (MEMORY D-317 P14), and before T-454, because the site footer renews every page baseline and an unstable screenshot could then not be told from a real change (MEMORY D-316 Q8). All checks pass
  - Depends on: T-440, T-453
  - Read: RULES §10.4; MEMORY D-311, D-312, D-313, D-314, D-315, D-316, D-317, K-81
  - Learn: Finding the source of screenshot noise
  - Note: Done on 2026-12-22. The noise was already on `main`: 13 of the 15 shots and seven others had two pictures in 20 loads. Cause: after a late change the browser redraws only a part of a tile, and its edges come out differently. The app does not change; `tests/visual/support/start-browser-server.sh` starts the test browser with `--disable-partial-raster`, locally and in CI. 24 of 224 baselines changed (at most 9 pixels, step 25), none of the focus clips; a second update changed no file, three full runs passed (66 tests each), and 20 loads of 66 shots gave one picture each. A colour token changed by one step still failed all 33 light tests. Open: the cause for `login-light-en-1024` and `language-menu-light-en-1440` is not proven (MEMORY K-81). The private `getVerticalGap` copies are gone. Decisions Q1 – Q5 in MEMORY D-318

- [x] **T-453** · Frontend: site header v2.2 home link
  - Part: frontend
  - Done when: the logo and the app name in the site header are one link, as in `docs/design/site-header/v2.2/` (`spec.md` §3): it opens `/dashboard` when the session is known as logged in, else `/` (an empty page until S-01 is built, MEMORY K-84); its accessible name is `layout.appName` and the logo stays hidden from screen readers; `aria-current="page"` on the page it opens; the 2 px `--ring` focus outline, no hover change, pressed scale .98 (no scale with "reduce motion"), at least 44 px high on touch screens; it is first in the focus order. It uses `next/link`, because the UI language is in a cookie and not in the URL (MEMORY D-316 Q9). The look at rest does not change, so no screenshot changes. The other header controls keep their order, texts and behaviour (DESIGN_HANDOFF §5, §7.1), with one fix: while one of the header menus is open, a press on another header control only closes that menu and gives the focus to its trigger, as Design System v2.3 asks (MEMORY D-307, D-317 P1 A). Tests cover both targets, `aria-current` and the focus order; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "Site header" says "Implemented v2.2"
  - Depends on: T-439
  - Read: DESIGN_HANDOFF §5, §7.1, §9; `docs/design/site-header/v2.2/`; MEMORY D-249, D-311, D-316, K-84
  - Learn: A home link whose target follows the login state
  - Note: Build order of the open page tasks (MEMORY D-316, D-317 P14): T-453, T-452, T-455, T-454, T-444, T-445, T-446, T-456, T-449, T-447, T-451. Replaced on 2026-12-22 for the tasks after T-455 by the four packages of §1 (MEMORY D-320)
  - Note: Done on 2026-12-22. The hand QA (DESIGN_HANDOFF §9 steps 4–5) by the developer passed: the by-eye compare with site-header v2.2 `design.html` (logged out and logged in, light and dark), the focus ring, no hover change, both targets (`/` and `/dashboard`), and a click on Log out with an open menu that only closed the menu. The home link is `SiteHeaderHomeLink` with `next/link`. While a header menu is open, the header lets every press through to the menu's click blocker and only the open trigger takes presses (`closes-open-menu-on-click`); the focus after a press outside a menu now waits for the end of the same kind of press, which fixes a lost focus after a touch tap on the main code. No screenshot changed. Decisions P1 – P17 in MEMORY D-317. The four unstable closing-menu tests were removed and the developer checks the close motion by hand (MEMORY K-85, D-317 P17); two new tests prove the focus after a close by a choice and by a click outside. The login shot noise is in K-81; T-452 did not find its cause, so it stays open there

- [x] **T-454** · Frontend: site footer v1.0
  - Part: frontend
  - Done when: every page, logged in or out (user, auth and admin pages and the 404 page), ends with the one footer of `docs/design/site-footer/v1.0/` in light and dark, in English and Bengali, at the four widths; on a page shorter than the window it sits at the bottom of the window. It holds the still 20 px logo mark (hidden from screen readers), the copyright line and the links Impressum, Datenschutz and AGB (`lang="de"`, same targets and same tab as today) in a `nav` landmark; it comes last in the focus order. The centred legal links of the auth pages go away. The texts are in the new group `siteFooter` in both message files, and the four `authLayout.footer*` keys are removed (MEMORY D-316 Q4). New text: "© {year} Behördenbrief Assistant. All rights reserved." / "© {year} Behördenbrief Assistant. সর্বস্বত্ব সংরক্ষিত।", with the app name in `lang="de"`. The year is the current year; a unit test proves it. Only the visual test helper sets a fixed year (MEMORY D-316 Q5). Every page baseline is renewed (RULES §10.4), once, together with T-451 (package 1, §1). UI_DESIGN §7 and SCREENS §4 name the footer in place of the links under the card. Tests and E2E specs follow the new structure; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "Site footer" says "Implemented v1.0"
  - Depends on: T-452, T-453, T-455
  - Read: DESIGN_HANDOFF §5, §7.1, §7.2, §9; `docs/design/site-footer/v1.0/`; `docs/design/logo/v1.0/spec.md`; RULES §10.4; MEMORY D-309, D-311, D-312, D-316
  - Learn: One footer in the root layout, and a date that stays stable in screenshots
  - Note: Done on 2026-12-22. The hand QA (DESIGN_HANDOFF §9 steps 4–5) by the developer passed, in both themes and both languages. The footer sits in the root layout after `<main>`. The server keeps the year for up to one hour and the browser clock corrects it; the visual tests stay the same when the server is in another year. The text colour differs from `design.html` on purpose (T-451, MEMORY D-321)

- [x] **T-455** · Frontend: S-03 v2.2, S-04 v2.2 and S-05 v1.2 follow-up
  - Part: frontend
  - Done when: the built auth pages follow `docs/design/S-03/v2.2/`, `docs/design/S-04/v2.2/` and `docs/design/S-05/v1.2/`. S-04: the consent labels are `text-small` 13/18 px at weight 400 and the open disclaimer text is `text-small` 13/18 px at weight 300 (both Bengali 13/21 px); "Rechtsberatung" has `lang="de"` through a rich-text tag inside the existing values of both message files (the words and the key stay). S-05: the code digits have weight 400. The focused info and success alerts have `role="status"`: S-05 the success alert; S-03 session ended, password changed and account deleted; S-04 the two account alerts (MEMORY D-316 Q1). A wrong login on S-03 still moves no focus (MEMORY D-312 P2 A, D-316 Q2). Nothing else changes: fields, texts, validation and behaviour stay (DESIGN_HANDOFF §5, §7.4 – §7.6). Tests cover each change; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 rows say "Implemented v2.2" (S-03, S-04) and "Implemented v1.2" (S-05)
  - Depends on: T-440, T-441, T-442, T-452, T-453
  - Read: DESIGN_HANDOFF §5, §7.4, §7.5, §7.6, §9; `docs/design/S-03/v2.2/`; `docs/design/S-04/v2.2/`; `docs/design/S-05/v1.2/`; MEMORY D-312, D-313, D-314, D-316
  - Learn: Status roles on alerts that take the focus
  - Note: Done on 2026-12-22. The hand QA of S-04 (DESIGN_HANDOFF §9 steps 4–5) by the developer passed: the consent labels and the open disclaimer next to S-04 v2.2 `design.html`, English dark and Bengali light, at desktop width and 375 px. "Rechtsberatung" is marked with the rich-text tag `<german>`; the six alerts get `role="status"` at the call sites. On the old code 11 unit tests and 15 E2E tests failed on their own assert; the mutations failed only their traced tests. 24 register baselines changed (the older plan expected 32), no S-03 or S-05 shot; a second update changed no file. Unit 1220 passed with 100 % coverage, full E2E 565 passed, visual 66 passed. The CI job `visual` now prints the browser container log after a successful start too. The S-03 gap questions G1 – G3 stay open for the design team. Decisions Q1 – Q4 in MEMORY D-319

- [x] **T-456** · Frontend: S-13 v2.3 Security section and the shared 2FA settings
  - Part: frontend
  - Done when: the Security section of `/profile` matches `docs/design/S-13/v2.3/` in light and dark, in English and Bengali, at the four widths, as the third section of the settings sheet of T-446: the password change form (the "Change password" button is hidden, not removed, while it is open) and every state of the 2FA settings, with loading, load error and setup in the look of `docs/design/S-16/v1.3/` §2.4 (S-13 v2.3 does not draw them). The submit "Turn off 2FA" is the filled red button of S-13 v2.3 as a new button variant; its name is decided in this task, and the outline `destructive` variant of the Design System stays (MEMORY D-316 Q6). The show/hide buttons keep their changing label and get `aria-controls`, no `aria-pressed` (DESIGN_HANDOFF §5). The 2FA settings stay one shared component, so the admin 2FA gate shows the new look inside its built page until T-449. Fields and their order, texts, validation and behaviour do not change (DESIGN_HANDOFF §5, §7.11). Tests and E2E specs follow the new structure; every QA item that Playwright can check is an E2E test. All checks pass. The hand QA is done (DESIGN_HANDOFF §9 steps 4–5). After the merge, the DESIGN_HANDOFF §6 row "S-13 Profile" says "Implemented v2.3"
  - Depends on: T-446
  - Read: DESIGN_HANDOFF §5, §7.3, §7.11, §7.13, §9; `docs/design/S-13/v2.3/`; `docs/design/S-16/v1.3/spec.md` §2.4; MEMORY D-292, D-300, D-316
  - Learn: One shared settings component on two pages
  - Note: Done on 2026-12-22 (MEMORY D-323). The new button variant is `destructive-filled`. The shared 2FA settings already have their glass card on the admin gate; the rest of the gate comes in T-449. Found by the tests and fixed: the password form did not follow a change of the 2FA state, and K-86 (a lost press on the submit button). 32 baselines changed (profile 16, admin gate 16) and 24 are new (personal data form, password form with 2FA, Turn off 2FA). Hand QA by the developer: `/profile` in the running app next to `design.html`, in both themes and in Bengali, with a real authenticator app and real codes, passed. The admin 2FA gate was not part of it; the tests and a picture comparison cover the gate. No screen reader was used. The API part of the 2FA check stays in T-432 (K-71)

- [ ] **T-457** · Frontend: cause of the noise in the visual tests of CI
  - Part: frontend
  - Done when: It is proven why the same code sometimes gives a few other pixels in the CI job `visual` (MEMORY K-81: `login-light-en-1024`, `language-menu-light-en-1440`, `theme-menu-light-en-1440`, `register-light-en-1024`), and the cause is fixed, never with a higher pixel cap, a new baseline or a retry that only hides it (RULES §10.4)
  - Depends on: T-450, T-452
  - Read: RULES §10.4; MEMORY D-318, K-81
  - Learn: Finding a cause that is only on another computer
  - Note: First step built on 2026-12-24, together with T-175 and T-176: the job `visual` prints the processor model and whether it has `avx2` and `avx512f`, before the tests. Next: compare these lines of green and red runs. That the processor is the cause is only a guess until then. Second idea since 2026-12-25, also not proven: compare the names and sizes of the font files of old red and green runs, because Google can give a build another font file (MEMORY K-114)
  - Note: Since T-460 every build has the same font files, so another file from Google is excluded for all later runs. This does not prove that the fonts were the cause of the old noise. If the noise comes back, the fonts are not the cause (MEMORY K-81)
  - Note: Count on 2026-12-29: 72 runs of `visual` since T-460, 1 red by noise (2026-12-27, `login-dark-en-768`), then 26 green in a row; numbers by processor in MEMORY K-81. So the noise came back with fixed font files, and the cause is still not proven. This task is done only with a proven cause. It may be cancelled, with the developer's yes, after 215 runs in a row without noise (with 1 in 72 the chance for that is below 5 %). A new red run by noise starts the count again

- [x] **T-460** · Frontend: font files in the repository
  - Part: frontend
  - Done when: No build needs Google: the font files are in the repository and are loaded with `next/font/local`. They are the files that the baselines were made with, proven by their hashes, with their OFL licence files. The weights, subsets, unicode ranges, preload, fallback fonts and CSS variables stay the same. No baseline changes. No new package
  - Depends on: T-450
  - Read: UI_DESIGN §4, §16; DESIGN_HANDOFF §3.4; RULES §10.4; MEMORY K-114
  - Learn: Builds that always give the same result
  - Note: The first work of the next frontend package. The Noto Sans Bengali file of the baselines has 107,884 bytes; its hash is in MEMORY K-114
  - Note: Done on 2026-12-25 (MEMORY D-329): 21 files, their hashes in UI_DESIGN §16. A build without any network access passes, the old code fails the same test; no baseline changed


### M04 Continuous Integration

- [ ] **T-061** **[Developer]** · GitHub secrets for CI
  - Part: other
  - Done when: The CI secrets of ARCHITECTURE §11.3 needed for E2E (Stripe test mode) are set in GitHub; backend tests need no secret (MEMORY D-116)
  - Depends on: T-004
  - Read: ARCHITECTURE §11; SECURITY §13
  - Learn: Secrets in GitHub Actions
  - Note: Partial status: `STRIPE_TEST_SECRET_KEY` (Stripe sandbox, `sk_test_…`) set on 2026-12-03; `STRIPE_TEST_WEBHOOK_SECRET` open, see MEMORY K-43 (decided in T-377).

- [x] **T-062** · CI: backend lint and types
  - Part: other
  - Done when: `ci.yml` job runs `uv sync --locked`, `ruff check`, `ruff format --check` and `mypy` on every pull request
  - Depends on: T-004, T-010
  - Read: ARCHITECTURE §13; RULES §1.5
  - Learn: Workflows, jobs, steps and runners
  - Note: `.github/workflows/ci.yml`, job `backend` on `ubuntu-26.04` in `server_side/`, 10-minute timeout: `pull_request` and `push` to `main`, `permissions: contents: read`, checkout without stored credentials, a new run cancels the older one except on `main`; `actions/checkout` v7.0.1 and `astral-sh/setup-uv` v10.4.1 pinned to commit SHAs; uv 0.13.6 and Python 3.14.10 as in `server_side/Dockerfile`; uv cache keyed on `server_side/uv.lock`. Failure proof: a mypy error made in the GitHub web editor on a throwaway branch turned the job red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47020641733) (MEMORY D-127).

- [x] **T-063** · CI: backend tests
  - Part: other
  - Done when: The job starts the database with `supabase/setup-cli` (pinned version) and `supabase db start`, creates the TestDB, runs pytest against it with coverage ≥ 80 % and uploads the Allure results as an artifact (MEMORY D-116)
  - Depends on: T-062, T-040
  - Read: ARCHITECTURE §13; RULES §10
  - Learn: Secrets, artifacts and test reports in CI
  - Note: Job `backend` in `ci.yml`, timeout 15 minutes (25 since 2026-12-28; since D-163 three shards with 15 minutes each): `supabase/setup-cli` v3.2.0 pinned to its commit SHA with Supabase CLI 3.4.0 (as in the README); `supabase db start` from the repository root (38–63 s in CI); TestDB created with the README `docker exec … psql` command; one pytest run with `--cov=app --cov-fail-under=80 --alluredir=allure-results`, `TEST_DATABASE_URL` (public local default, not a secret) only on that step; `actions/upload-artifact` v7.0.2 pinned to its commit SHA, `if: always()`, kept 14 days. Failure proof on the throwaway PR #73 (closed without merging), both changes made in the GitHub web editor: a failing test turned the test step red (run #6, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47028150981; the Allure results were still uploaded), and running only one test file turned it red on the coverage gate alone (run #8, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47029760061; 39.68 %) (MEMORY D-128).

- [x] **T-064** · CI: Python dependency audit
  - Part: other
  - Done when: `pip-audit` runs in the backend job
  - Depends on: T-062
  - Read: SECURITY §12; ARCHITECTURE §13
  - Learn: Known vulnerabilities in dependencies
  - Note: Step "Audit dependencies (pip-audit)" in job `backend`, right after `uv sync --locked`: `pip-audit` 2.10.1 (dev dependency) checks all packages of `uv.lock` (main and dev, exported with `uv export --quiet --locked`) against OSV with `--require-hashes --disable-pip --strict --aliases on`; any known vulnerability fails the step. Failure proof on the throwaway PR #76 (closed without merging): a `flask==2.2.4` line added in the GitHub web editor turned the audit step red with GHSA-m2qf-hxjv-5gpq and GHSA-68rp-wp8r-4726 (run #13, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47044950088) (MEMORY D-129).

- [x] **T-065** · CI: frontend checks
  - Part: other
  - Done when: A frontend job runs `npm ci`, ESLint, `tsc --noEmit` and Vitest with coverage ≥ 70 %
  - Depends on: T-062, T-013
  - Read: ARCHITECTURE §13
  - Learn: Running Node.js jobs in CI
  - Note: Job `frontend` in `ci.yml` on `ubuntu-26.04` in `client_side/`, 10-minute timeout, in parallel with `backend`: `actions/setup-node` v7.2.0 pinned to its commit SHA with Node.js 26.14.0 as in `client_side/Dockerfile`, npm cache keyed on `client_side/package-lock.json`; `npm ci` → `npm run lint` → `npx next typegen` → `npx tsc --noEmit` → `npm run test -- --coverage` (fails below 70 % line coverage). `next typegen` is needed because Next.js generates `LayoutProps` into `.next/`, which a clean checkout does not have; without it, `tsc` failed with TS2304 in a clean clone. Green run on PR #77 (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47049550456). Failure proofs on the throwaway PR #78 (closed without merging), one isolated change per run, each first checked locally in a clean clone in the `node:26.14.0-trixie-slim` container: (A) a restricted Supabase import turned the lint step red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47050254809); (B) a wrong argument type turned the tsc step red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47050930587); (C) a wrong expected value turned the test step red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47051597117); (D) running only one test file turned it red on the coverage gate alone, 3.77 % with all 16 tests passing (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47053596740) (MEMORY D-150).

- [x] **T-066** · CI: frontend build, audit and type check
  - Part: other
  - Done when: The job runs `npm audit`, `next build` and fails if `schema.d.ts` changes after `generate:api-types`
  - Depends on: T-065, T-054
  - Read: ARCHITECTURE §10, §13
  - Learn: Contract checks between frontend and backend
  - Note: New steps in job `frontend` (timeout stays 10 minutes): `npm audit --audit-level=high` right after `npm ci` (all packages of `package-lock.json`, dev packages too); `npm run build` after the tests, with `NEXT_TELEMETRY_DISABLED=1` and no `NEXT_PUBLIC_*` values; then `astral-sh/setup-uv` v10.4.1 (same SHA as the backend job) with uv 0.13.6 and Python 3.14.10, `uv sync --locked` in `server_side/`, `npm run generate:api-types` with the invented public test values of `server_side/tests/conftest.py` on that step only, and `git diff --exit-code` on `lib/api/openapi.json` and `lib/api/schema.d.ts` only (`next-env.d.ts` is ignored). The first green run took 63 s (the proof runs, which stopped at their red step, took 22–55 s). Green run on PR #80 (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47099365573). Threshold proven lock-only: lodash 4.17.20 (rated high) exits 0 with `--audit-level=critical` and 1 with `--audit-level=high`. Failure proofs on the throwaway PR #79 (closed without merging), one isolated change per run, each first checked locally in a clean clone in the `node:26.14.0-trixie-slim` container: (A) lodash 4.17.20 turned the audit step red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47065440560); (B) `new Date()` in a Server Component turned the build step red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47094617737); (C1) a backend docstring change without new API types turned the API types check red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47096374344); (C2) a hand edit of `schema.d.ts` turned the API types check red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47098075950) (MEMORY D-151).

- [x] **T-067** · CI: Docker build
  - Part: other
  - Done when: A job builds the server image
  - Depends on: T-062, T-029
  - Read: ARCHITECTURE §13
  - Learn: Building images in CI
  - Note: Job `docker` in `ci.yml` on `ubuntu-26.04` in `server_side/`, 10-minute timeout, in parallel with `backend` and `frontend`: checkout as in the other jobs (same SHA, no stored credentials), then plain `docker build --tag behoerdenbrief-server:ci .` (the runner's Docker uses BuildKit, so no new action), then a smoke test: the container starts with `APP_ENV=production` and the invented public test values of `server_side/tests/conftest.py` (on that step only, passed with `--env NAME`), and the step waits up to 30 s for `GET /health`; if it does not answer, the step prints the container log and fails. Nothing is pushed: no registry, no login, no secret; `permissions: contents: read` stays. Green run on PR #82 (run 32, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47118379932). Failure proofs on the throwaway PR #81 (closed without merging), one isolated change per run, each first checked locally in a clean clone with Docker Desktop: (P1) the Dockerfile copies a folder that does not exist, and only the build step turned red (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47106646658); (P2) `app/main.py` imports the dev-only package `pytest`: the build passed, and only the smoke test turned red with `ModuleNotFoundError` (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47107030674) (MEMORY D-152).

- [x] **T-068** · Dependabot
  - Part: other
  - Done when: `.github/dependabot.yml` for uv, npm, GitHub Actions, Docker and Docker Compose
  - Depends on: T-062
  - Read: SECURITY §12
  - Learn: Automatic dependency updates
  - Note: `.github/dependabot.yml` (version 2) with five entries: `uv` in `/server_side`, `npm` in `/client_side`, `github-actions` in `/`, `docker` in `/server_side` and `/client_side`, `docker-compose` in `/`. All run weekly on Monday at 06:00 Europe/Berlin and wait 7 days after a release (`cooldown`). For uv, npm and GitHub Actions, minor and patch updates come in one grouped pull request per ecosystem; each major update gets its own. Docker ignores Python minor and major updates and Node.js major updates. Prefixes follow RULES §11.2: `build(server)`, `build(client)`, `ci(ci)`, `build(docker)`. Dependabot alerts and security updates are turned on in the repository settings by the developer. Before the commit, `check-jsonschema` 0.40.0 with `--builtin-schema vendor.dependabot` passed (MEMORY D-153).
  - Note: Check on 2026-12-03 after the merge of PR #83 (commit 108a80a): `.github/dependabot.yml` is on `main`; Dependabot alerts and security updates are on, with no open alert. There was no Dependabot pull request and no version update job yet: the dependency graph still showed commit 4d5ea6d, and the Dependabot tab said "Dependabot version updates aren't configured yet", with no error. Most likely GitHub had not processed the push yet; re-check in MEMORY K-44.

- [x] **T-069** **[Developer]** · Required CI checks on `main`
  - Part: other
  - Done when: Branch protection requires all CI jobs to pass before merge
  - Depends on: T-063, T-066, T-067
  - Read: RULES §11.1
  - Learn: Merge gates
  - Note: Set by the developer on 2026-12-03 in the repository settings: branch ruleset `main` (id 28689719), active on the default branch, empty bypass list: restrict deletions, block force pushes, require linear history, require a pull request (0 approvals, squash only), and require the checks `backend`, `frontend` and `docker` from GitHub Actions (app id 15368) with the branch up to date. The repository allows only squash merging and deletes head branches after merge. The ruleset replaces `protect-main` (MEMORY D-051), which the developer deleted. Proven with the read-only REST endpoints for the rulesets, the rules of `main` and the repository settings. Failure proof on the throwaway PR #84 (closed without merging, no merge tried): a wrong expected value in `manifest.test.ts` turned only `frontend` red, and the pull request showed `mergeStateStatus` `BLOCKED` (https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47192299757). Secret scanning and push protection were found off and are on again (MEMORY D-154).


### M05 Users and Authentication

- [x] **T-070** **[Developer]** **[Check K-08]** · Supabase Auth settings
  - Part: backend
  - Done when: Email signup with code, 30-day user sessions and TOTP MFA are configured in `supabase/config.toml` (MEMORY D-039); the leaked-password check of the production plan is checked; K-08 result in MEMORY.md
  - Depends on: T-388
  - Read: SECURITY §4.1–§4.2
  - Learn: Auth provider settings

- [x] **T-071** **[Check K-04]** · Supabase token verification and claims
  - Part: backend
  - Done when: The claim names for MFA level and authentication time are confirmed (the verification method is decided in MEMORY D-053), and whether the authentication time stays the same when the token is refreshed (needed for T-393); result in MEMORY.md
  - Depends on: T-070
  - Read: SECURITY §4.2–§4.3; API_DESIGN §2.4
  - Learn: JWT structure, signature and claims
  - Note: Checked on 2026-12-04 with a check script outside the repository against the local Supabase, with one test user that the developer deleted afterwards: email code, password login, two refreshes, TOTP step, two refreshes, second password login. All 8 access tokens have `alg` ES256, the `kid` of the local JWKS key, a valid signature and `aud` `authenticated`. MFA level: `aal`; authentication time: `amr` (`{method, timestamp}`); no `auth_time` claim. A refresh keeps the `amr` timestamps, `session_id` and `aal`, also after TOTP; only `iat` and `exp` change. 46 checks passed; each of the 18 failure variants failed exactly its target checks. Result in MEMORY K-04 and D-172.

- [x] **T-072** **[Check K-05]** · Signup verification code
  - Part: backend
  - Done when: It is tested in the local Supabase (emails in Mailpit) whether "Confirm signup" can send a 6-digit code and how the backend checks it; the chosen way is in MEMORY.md
  - Depends on: T-070
  - Read: ARCHITECTURE §7.8, §13.5; API_DESIGN §4.2
  - Learn: Email one-time-code flows
  - Note: Checked on 2026-12-04 with a check script outside the repository against the local Supabase (emails in Mailpit), with four test users that the developer deleted afterwards: sign-up, password login before confirming, wrong, right and used code, logout of the returned session, refresh and user call after the logout, password login after confirming, resend after 61 seconds, `type` `email`, and a code tried after 10432 seconds. The "Confirm signup" email sends a 6-digit code; `POST /auth/v1/verify` confirms it (`200`); wrong, used and expired codes get `403 otp_expired`; after a resend only the new code works; `type` `signup` and `email` both work. 41 checks passed; each of the 41 failure variants failed only its check. Result in MEMORY K-05 and D-173; new open checks K-47 and K-48.

- [x] **T-073** · Table `users`
  - Part: backend
  - Done when: Migration and model with all columns, checks, indexes, RLS deny-all and the `updated_at` trigger; downgrade works; integration test
  - Depends on: T-040
  - Read: DATA_MODEL `users`, §1, §7, §8
  - Learn: Mapping a table with SQLAlchemy and writing its migration
  - Note: Done on 2026-12-05. Migration `702f98213465_add_users_table` (after `36e00defc17a`) creates the customer number sequence, the table with 9 CHECKs, 4 unique constraints, the foreign key with `RESTRICT` and 3 indexes, enables RLS without policies, revokes the rights on the table and the sequence, and attaches `set_updated_at_on_users`; the downgrade drops the table and the owned sequence. Model `User`; `AccountStatus` and `UserRole` in `constants.py`. 52 test cases in `tests/integration/features/users/test_users_table.py`, including the `compare_metadata` test; all 485 tests passed with 100% coverage. Each of the 24 failure variants failed its target test. The file was made with `alembic revision -m`, because autogenerate could not connect from Windows (MEMORY K-49). Decisions in MEMORY D-174.

- [x] **T-074** · Table `authorities`
  - Part: backend
  - Done when: Migration and model; integration test
  - Depends on: T-073
  - Read: DATA_MODEL `authorities`
  - Learn: Reference tables
  - Note: Done on 2026-12-05. Migration `5e93c88baaae_add_authorities_table` (after `702f98213465`) creates the helper function `text_array_values_are_trimmed_with_length_between`, the table with 6 CHECKs and the unique index on `lower(display_name)`, enables RLS without policies, revokes the rights on the table and `EXECUTE` on the function (also from `PUBLIC`), and attaches `set_updated_at_on_authorities`; the downgrade drops the table and the function. Model `Authority`; `app/database_models.py` imports every feature's `models.py` for `migrations/env.py`. 44 test cases in `tests/integration/features/authorities/test_authorities_table.py`; the `compare_metadata` test of T-073 became the `alembic check` test in `tests/integration/test_database_models.py`; all 529 tests passed with 100% coverage. Each of the 25 failure variants failed its target test. The file was made with `alembic revision -m` (MEMORY K-49). Decisions in MEMORY D-175.

- [x] **T-075** · Token verification
  - Part: backend
  - Done when: `core/security.py` verifies a Supabase access token with the JWKS public keys (signature, expiry, audience) and reads user id, role, MFA level and authentication time; unit tests with test tokens
  - Depends on: T-071, T-014
  - Read: SECURITY §4.3
  - Learn: Verifying JWTs on the server
  - Note: Done on 2026-12-05. `core/security.py` has `SupabaseJsonWebKeySetCache` (keys from `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`, kept 10 minutes, fetch for an unknown `kid` at most every 30 seconds, 30-second wait after a failed fetch, timeout 3 seconds, no retry, one lock) and `SupabaseAccessTokenVerifier` (`verify_access_token` returns `VerifiedAccessToken`; `InvalidTokenError` gives `401 invalid_token`, `TokenVerificationUnavailableError` gives `503 service_unavailable`; the client gets only the general title, the reason only goes into the log). New required setting `SUPABASE_JWT_ISSUER` and new checks for `SUPABASE_URL` in `core/config.py`, with `.env.example`, CI and README "Local development" step 6. Test helper `tests/support/manual_clock.py`. 86 tests in `tests/unit/core/test_security.py` with test tokens signed by a key made in the test, without network; 4 new tests (24 cases) in `test_config.py`; 4 `ManualClock` tests in `test_date_and_time.py`; all 648 tests passed with 100% coverage. Each of the 30 failure variants failed its target test. `pyjwt[crypto]` added and `httpx` moved to the main dependencies in a separate commit. Decisions in MEMORY D-176.

- [x] **T-076** · Current user
  - Part: backend
  - Done when: `get_current_user` loads the user for the token; missing or invalid token → 401; deleted or purged → `403 account_deleted`; API tests
  - Depends on: T-075, T-073, T-035
  - Read: API_DESIGN §2.2, §3.3
  - Learn: FastAPI dependencies for authentication
  - Note: Done on 2026-12-05. `get_current_user` in `core/dependencies.py` reads the Bearer header with `HTTPBearer(auto_error=False)`, checks the token with the one `SupabaseAccessTokenVerifier` in `app.state`, and loads the account with `get_user_by_id` in `features/users/repository.py`. No Bearer token → `401 authentication_required`; invalid token, no `users` row or status `registered` → `401 invalid_token`; `deleted` or `purged` → `403 account_deleted`. Both `401` answers send `WWW-Authenticate: Bearer` through the new `AppException.headers`. It returns `AuthenticatedUser` (type `CurrentUser`). `create_app` stores one `SystemClock` and one verifier in `app.state`; `get_clock` and `get_access_token_verifier` read them. The token test helpers moved to `tests/support/access_tokens.py`; `test_security.py` still has 86 tests. 23 API test cases in `tests/api/test_current_user.py` on the TestDB with a test-only route that exists only in the fixture, 2 repository integration tests, and new tests in `test_dependencies.py`, `test_main.py` and `test_problem_details.py`; all 680 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 22 failure variants failed its target test. No new dependency. Decisions in MEMORY D-177.

- [x] **T-077** · Access levels Active user and Plan user
  - Part: backend
  - Done when: Dependencies for Active user (`profile_incomplete`) and Plan user (`account_read_only`, a placeholder that always allows until M11); API tests
  - Depends on: T-076
  - Read: API_DESIGN §2.2
  - Learn: Layered authorisation
  - Note: Done on 2026-12-06. `get_active_user` in `core/dependencies.py` takes `CurrentUser` and lets only `active` pass; any other status (today `verified`) gets `403 profile_incomplete` and one INFO log line without ids. `get_plan_user` takes `ActiveUser`, so a `verified` account also gets `403 profile_incomplete` there; until T-206 adds the subscription check, it lets every active user pass. Routes use the types `ActiveUser` and `PlanUser`. `ProfileIncompleteError` and `AccountReadOnlyError` (both `403`, no `WWW-Authenticate`) are in `core/security.py`; nothing raises `AccountReadOnlyError` before T-206. The shared fixtures of the API tests moved to `tests/api/conftest.py`, and the shared values and helpers to `tests/support/authenticated_requests.py`; all 23 cases of `test_current_user.py` still pass. 15 API test cases in `tests/api/test_access_levels.py`; all 695 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 8 failure variants failed its target tests. No new dependency. Decisions in MEMORY D-178.

- [x] **T-078** · Last activity
  - Part: backend
  - Done when: An authenticated request sets `last_login_at` when it is older than one day; tests with the injected clock
  - Depends on: T-076, T-046
  - Read: API_DESIGN §2.5
  - Learn: Cheap writes on frequently used code paths
  - Note: Done on 2026-12-06. `get_current_user` in `core/dependencies.py` takes the clock from `get_clock` and, after all status checks, writes `last_login_at` when it is empty or older than 24 hours (`LAST_ACTIVITY_UPDATE_INTERVAL` in `features/users/constants.py`); a value exactly 24 hours old is kept. A fresh value sends no query; an outdated one is written with one conditional `UPDATE` by `update_last_login_at` in `features/users/repository.py`. The write is part of the request's transaction, so a request that fails later (for example `403 profile_incomplete`) keeps the old value. `save_user` got `last_login_at`, and the new `read_last_activity` in `tests/support/authenticated_requests.py` reads the row with a new session. 14 API test cases in `tests/api/test_last_activity.py`, including a check that a fresh value sends no `UPDATE`, and 4 repository integration tests; all 713 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 7 failure variants failed its target tests on their own assertions. No new dependency. Decisions in MEMORY D-179.

- [x] **T-393** · 30-day user session limit
  - Part: backend
  - Done when: `get_current_user` rejects a token whose session started 30 days or more ago with `401 session_expired` and revokes that Supabase session; the session start comes from the claim confirmed in T-071; tests with the injected clock one second before, at and after 30 days, with mutation checks
  - Depends on: T-076, T-071, T-046, T-082
  - Read: SECURITY §4.2; API_DESIGN §2.2, §3.3; MEMORY D-170
  - Learn: Enforcing session lifetime on the server
  - Note: Done on 2026-12-10. `get_current_user` in `core/dependencies.py` checks the session start (`session_started_at`, the smallest `amr` time) after the token check and the general limit per user, before the account is read. 30 days or more (`USER_SESSION_LIFETIME` in `core/security.py`) → `401 session_expired` (`SessionExpiredError`, with `WWW-Authenticate: Bearer`), one INFO line without ids, and the current Supabase session is ended with `revoke_sessions`; a failed end keeps the answer, with one WARNING line with only the error type. `create_app` stores one `SupabaseAuthenticationAdapter` in `app.state`; `get_authentication_adapter` reads it, and the API tests use the fake. 9 API test cases in `tests/api/test_session_limit.py` and new tests in `test_dependencies.py`, `test_main.py` and `test_exceptions.py`; all 1022 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 17 failure variants failed its target tests. No new dependency. K-56 done. Decisions in MEMORY D-184.

- [x] **T-079** · Rate limiter
  - Part: backend
  - Done when: `core/rate_limit.py` counts requests in Redis per key and window; exceeded → `429 rate_limited` with `Retry-After`; tests
  - Depends on: T-022, T-030
  - Read: SECURITY §11; API_DESIGN §1.9
  - Learn: Rate limiting with Redis counters
  - Note: Done on 2026-12-09. `core/rate_limit.py` has `RateLimit` (name, limit, window in seconds and the required switch `allow_requests_when_store_unavailable`) and `RateLimiter.check_rate_limit(rate_limit, identifier)`. It counts in fixed windows: the window number comes from the injected clock, and one Redis transaction (`INCR` and `EXPIRE … NX`) changes the counter with the key `rate_limit:<name>:<window>:<identifier>`. Over the limit → `429 rate_limited` with `Retry-After` (seconds until the window ends, rounded up); for this, `AppException` got `get_response_headers()`. If Redis cannot be reached or does not answer within 1 second, the switch of the limit decides: the request passes, or the answer is `503 service_unavailable`; one WARNING line without the identifier. `create_app` stores the limiter in `app.state` (`get_rate_limiter` in `core/dependencies.py`) and closes the Redis client when the app stops. New settings `REDIS_URL` (required) and `TEST_REDIS_URL` (database 1 to 15, never the same as `REDIS_URL`). Only the Redis tests use a real Redis (`docker compose up -d redis` locally, a service container in CI); all other tests use an in-memory counter store. 788 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 26 failure variants failed its target tests, each with at least one failure on its own assertion or `pytest.raises`. New dependency `redis` 8.2.0 (uploaded 2026-11-23). No route uses the limiter yet; T-080 adds the groups. Decisions in MEMORY D-180.

- [x] **T-080** · Rate limit groups
  - Part: backend
  - Done when: The groups general, authentication, upload, chat and export with the values of SECURITY §11 can be attached to routes; tests
  - Depends on: T-079, T-076
  - Read: SECURITY §11
  - Learn: Limits per user and per IP address
  - Note: Done on 2026-12-09. `core/rate_limit_groups.py` has the six groups (`general_ip`, `general_user`, `authentication`, `upload`, `chat`, `export`). Each has its SECURITY §11 value from an optional setting, a fixed window (export: one day from 00:00 UTC) and a Redis-down rule (the two general groups fail open, the others fail closed). `core/client_ip_address.py` finds the client IP address with the new setting `TRUSTED_PROXY_COUNT` (default 0: the direct connection) and builds an HMAC-SHA256 identifier with the new required secret `RATE_LIMIT_IP_HASH_KEY` (IPv6 per /64). Without an address, the identifier is `unknown`, with one WARNING line. `GeneralRateLimitMiddleware` counts every request except `/health` per IP address; it runs inside CORS, so preflights are not counted. `get_current_user` counts per user after the token check. `core/dependencies.py` has `check_authentication_rate_limit`, `check_upload_rate_limit`, `check_chat_rate_limit` and `check_export_rate_limit` for the routes; no route uses them yet. Uvicorn starts with `--no-proxy-headers` in the Dockerfile and in `docker-compose.yml`. Every test uses an in-memory counter store unless it is marked `real_rate_limit_store`. 893 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 28 failure variants failed its target tests, each with at least one failure on its own assertion or `pytest.raises`. No new dependency. The production value of `TRUSTED_PROXY_COUNT` is checked in MEMORY K-54. Decisions in MEMORY D-181.

- [x] **T-081** · Auth adapter interface and fake
  - Part: backend
  - Done when: An interface for creating unconfirmed users, checking codes, sending reset emails, setting a user's password, enabling and disabling users and revoking sessions; a fake for tests
  - Depends on: T-072
  - Read: ARCHITECTURE §8; API_DESIGN §2.1
  - Learn: Adapters and fakes
  - Note: Done on 2026-12-10. `app/integrations/authentication/base.py` has `AuthenticationAdapter`, a `@runtime_checkable` protocol with eight async methods: create an unconfirmed user, check and resend the signup code, send the reset email, set a password, disable and enable a user, and revoke sessions with `SessionRevocationScope`. It also has six errors with the base `AuthenticationAdapterError`. `fake.py` has `FakeAuthenticationAdapter`, which keeps everything in memory. Passwords and access tokens are `SecretStr`; the code check ends its session inside the adapter (MEMORY D-173). No app wiring and no new setting. 43 tests in `tests/unit/integrations/authentication/test_fake_authentication_adapter.py`; all 936 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 23 failure variants failed its target tests on their own assertion or `pytest.raises`; for two of them (the returned user id and the first code), other tests also failed, which counts as extra only. No new dependency. Decisions in MEMORY D-182.

- [x] **T-082** · Supabase auth adapter
  - Part: backend
  - Done when: The real adapter with httpx and the secret API key (`SUPABASE_SECRET_KEY`, `apikey` header); a manual check against the local Supabase works
  - Depends on: T-081
  - Read: ARCHITECTURE §8; SECURITY §13
  - Learn: Calling an admin API safely
  - Note: Done on 2026-12-10. `app/integrations/authentication/supabase.py` has `SupabaseAuthenticationAdapter`, which implements the eight methods of T-081 with a new `httpx.AsyncClient` per call (10 seconds, no retry). The public Auth calls (sign-up, code check, new code, reset email, logout) use the new required setting `SUPABASE_PUBLISHABLE_KEY`; the admin calls send `SUPABASE_SECRET_KEY` only in the `apikey` header. Both keys must start with `sb_publishable_` or `sb_secret_`. The answers of Supabase Auth become the T-081 errors; a `429` on resend or reset email and an already ended session count as done, with one INFO line. A manual check against the local Supabase ran in two phases: 28 raw requests first, then 15 steps with the real adapter; every step matched. 67 test cases in `tests/unit/integrations/authentication/test_supabase_authentication_adapter.py` and 6 in `tests/unit/core/test_config.py`; all 1009 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 33 failure variants failed its target tests on their own assertion or `pytest.raises`. No app wiring and no new dependency. Open checks for T-084 (MEMORY K-55) and T-393 (MEMORY K-56). Decisions in MEMORY D-183.

- [x] **T-083** · Users repository
  - Part: backend
  - Done when: Create, read and update users; names, date of birth and address are encrypted on write and decrypted on read; integration tests
  - Depends on: T-073, T-043, T-045
  - Read: RULES §4.1; DATA_MODEL `users`
  - Learn: The repository pattern with encryption
  - Note: Done on 2026-12-10. `features/users/repository.py` has `create_user`, `get_decrypted_user_by_id`, `update_user_identity` and `update_user_address`, with the frozen data classes `NewUser`, `UserIdentity`, `UserAddress` and `DecryptedUser`. First name, last name, date of birth (as ISO text) and the three address columns are encrypted with `core/encryption.py` and bound to the table `users`, the column and the row id; the row id is `NewUser.id`, the Supabase Auth user id that the caller gets from the adapter. The keys are passed in as `EncryptionKeys`; no app wiring yet. A write builds its result from the plain values it was given and decrypts only the columns it did not change; a purged account or a missing address gives `None`. The caller computes the identity hash, and database errors are not caught. `get_user_by_id` and `update_last_login_at` are unchanged. 11 integration tests in `tests/integration/features/users/test_users_repository.py` check the stored values with the expected table, column and row id; all 1033 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 30 failure variants failed its target tests on their own assertion. No new dependency. Decisions in MEMORY D-185.

- [x] **T-084** · Registration rules
  - Part: backend
  - Done when: `users.service` decides for a registration: new account, `possible_existing_account`, `reactivation_available`, or new account without trial after purge; unit tests for every case with fake repositories
  - Depends on: T-083, T-081
  - Read: ARCHITECTURE §7.8; DATA_MODEL §5; PRD A-07, A-10
  - Learn: Business rules in a service
  - Note: Done on 2026-12-11. `decide_registration` in `features/users/service.py` normalises the names and the date of birth, builds the identity hash and looks it up with the new `get_user_by_identity_hash` in `features/users/repository.py`. A match with a `deleted` account → `409 reactivation_available` (`ReactivationAvailableError`); a match with any other status except `purged` → `409 possible_existing_account` (`PossibleExistingAccountError`); a `purged` match gives its id as `previous_user_id`. Then the lowercase email is checked with the new `get_user_by_email`; a used email → `409 possible_existing_account`. An allowed registration returns `RegistrationDecision` (lowercase email, identity hash, `previous_user_id`); nothing is written and Supabase is not called (T-396 creates the account). Each refusal writes one INFO line with only `refusal_reason`. The service gets the repository as the protocol `UsersRepository`: the real caller passes the module, and the tests pass `FakeUsersRepository` from `tests/support/`. 19 unit tests in `tests/unit/features/users/test_registration_service.py` and 4 repository integration tests; all 1056 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 21 failure variants failed its target tests on their own assertion or with "DID NOT RAISE". No new dependency. Decisions in MEMORY D-186.

- [x] **T-396** · Create the account at registration
  - Part: backend
  - Done when: `users.service` creates the account after the decision of T-084: first the unconfirmed Supabase Auth user through the auth adapter, then the `users` row with status `registered`; after a purge, the purged row's `identity_hash` is cleared and the new row gets the hash and `previous_user_id`, in one database transaction; the adapter errors become `409 possible_existing_account`, `422 password_rejected` and `503 service_unavailable`; unit tests with the fake repository and the fake adapter, repository integration tests, with mutation checks
  - Depends on: T-084, T-081
  - Read: ARCHITECTURE §7.8; DATA_MODEL §5; API_DESIGN §4.2; MEMORY D-183, D-185, K-55
  - Learn: Keeping two systems in step (Supabase Auth and our database)
  - Note: Done on 2026-12-11. `register_user` in `features/users/service.py` runs `decide_registration`, then `create_unconfirmed_user` with the lowercase email, then (after a purge) the new `clear_identity_hash_of_purged_user` in `features/users/repository.py`, then `create_user` with status `registered`, the Supabase user id as row id and one clock time for both consents. The adapter errors become `409 possible_existing_account` (one INFO line with `email_is_registered_in_authentication`), `422 password_rejected` (`PasswordRejectedError`) and `503 service_unavailable` (`RegistrationServiceUnavailableError`). If the insert fails, the request rolls back and the unconfirmed Supabase user stays; the K-55 probe showed that a second sign-up of the same unconfirmed email after 65 seconds returns `200` with the same user id, so a new try heals it. `UsersRepository` and `FakeUsersRepository` have the two new write methods. 19 unit test cases in `tests/unit/features/users/test_account_creation_service.py` and 3 repository integration tests; all 1078 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 21 failure variants failed its target test on its own assertion, with only the planned extras (M14's extras corrected during the run). No new dependency. Decisions in MEMORY D-187.

- [x] **T-390** · Leaked-password check
  - Part: backend
  - Done when: `integrations/leaked_passwords/` has an interface, an adapter for the Have I Been Pwned range API and a fake; only the first 5 characters of the SHA-1 hash leave the server (k-anonymity), with the header `Add-Padding: true`; a password counts as leaked when its hash suffix appears with a count of at least 1; timeout and outage behaviour as in MEMORY D-170; unit tests with `httpx.MockTransport` for found, not found, padding lines, timeout and error status, with mutation checks
  - Depends on: T-014
  - Read: SECURITY §4.1; ARCHITECTURE §8; MEMORY D-170
  - Learn: k-anonymity and calling a public API safely
  - Note: Done on 2026-12-11. `integrations/leaked_passwords/` has `base.py` (`LeakedPasswordChecker` with `is_password_leaked`), `have_i_been_pwned.py` (`HaveIBeenPwnedLeakedPasswordChecker`: only the 5-character SHA-1 prefix is sent, with `Add-Padding: true`; leaked at a count of 1 or more; 3-second whole-call timeout, no retry; fails open with one WARNING without password data) and `fake.py` (`FakeLeakedPasswordChecker` with a leaked set and a check counter). No app wiring and no new setting; T-085 adds them. 38 unit test cases with `httpx.MockTransport`; all 1116 tests passed with 100% coverage. Each of the 28 failure variants failed its target tests on its own assertion, and pip-audit found no known vulnerabilities. No new dependency. Decisions in MEMORY D-188.

- [x] **T-085** · `POST /registrations`
  - Part: backend
  - Done when: Validation (field limits, allowed name characters, age ≥ 18, consents), leaked-password check with T-390 (`422 password_rejected`), authentication rate limit, responses and error codes of API_DESIGN §4.2; API tests
  - Depends on: T-084, T-396, T-080, T-390
  - Read: API_DESIGN §1.12, §4.2
  - Learn: Request schemas and validation
  - Note: Done on 2026-12-11. `POST /api/v1/registrations` in `features/users/router.py` with `RegistrationRequest` in `features/users/schemas.py` (`extra="forbid"`). Names allow only Latin letters, the space, the hyphens and apostrophes of D-123 and the period, with at least one Latin letter; the period now becomes a space in `normalise_name` (D-123 step 5). Email is checked with `email-validator` (no DNS, no SMTPUTF8), the password has 12 characters to 72 bytes, and the age check uses today's date in Berlin in the router. The leaked-password check runs after the decision and before Supabase Auth. `create_app` stores the checker and the keys in `app.state`, and new getters in `core/dependencies.py` read them. The same name check applies to the name change in T-092 and to the frontend Zod schema. All 1241 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 40 failure variants (M1 to M38, M39a, M39b) failed its target tests on its own assertion or with "DID NOT RAISE", with only the extras recorded before the run. The M38 API run crashed on the database check `ck_users_email_lowercase`, so M38 was proved with a unit test. New dependency `email-validator` 2.4.0 (with `dnspython` 2.9.2). The open question about a help path moved to T-397. Decisions in MEMORY D-189.

- [x] **T-086** · `POST /registrations/verify`
  - Part: backend
  - Done when: A correct code sets `account_status = verified`; wrong, expired or used → `invalid_verification_code`; API tests
  - Depends on: T-085
  - Read: API_DESIGN §4.2
  - Learn: Status changes through an endpoint
  - Note: Done on 2026-12-11. `POST /api/v1/registrations/verify` in `features/users/router.py` (authentication rate limit) calls `verify_registration` in `features/users/service.py`: the lowercase email is read with `get_user_by_email`; the new `update_account_status` in `features/users/repository.py` changes `registered` to `verified` in the request's transaction; then the code is checked with Supabase Auth. No row, another status, or a wrong, expired or used code → `400 invalid_verification_code`, and a refused code rolls the change back; a code that is not exactly 6 ASCII digits → `422 validation_failed`; Supabase Auth down → `503 service_unavailable`. Each refusal writes one INFO line with only `refusal_reason`. The shared API fixtures moved to `tests/api/conftest.py`, and the Problem Details helpers to `tests/support/problem_details.py`. 3 repository integration tests, 11 unit test cases and 21 API test cases; all 1276 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 19 failure variants failed its target test on its own assertion or with "DID NOT RAISE", with only the planned extras. The generated client API types were updated. No new dependency. Open check K-57; protection per email in T-398. Decisions in MEMORY D-190.

- [x] **T-398** · Per-email protection against guessing the signup code
  - Part: backend
  - Done when: Code checks for one email are limited across all IP addresses (for example a counter per email hash in Redis that fails closed); the answer at the limit is decided and documented; API tests, with mutation checks
  - Depends on: T-086
  - Read: API_DESIGN §4.2; SECURITY §11; MEMORY D-173, D-181, D-190, K-48
  - Learn: Rate limits per account, not only per IP address
  - Note: Done on 2026-12-11. `verify_registration` in `features/users/service.py` checks a limit per email right after the email is lowercased and before `get_user_by_email`: the new group `verification_code_email` (5 per 15 minutes, setting `RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL`, fails closed) counts the HMAC-SHA256 of `email:` and the lowercase email with `RATE_LIMIT_IP_HASH_KEY` (new `core/email_rate_limit_identifier.py` and the getter `get_rate_limit_hash_key`). Every request for every email is counted, so `429 rate_limited` with `Retry-After` shows nothing about an account; Redis down → `503 service_unavailable`. The limit per IP address stays. 19 new test cases; all 1295 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 15 failure variants failed its target test on its own assertion or with "DID NOT RAISE"; M1 had one extra that the first trace missed, accepted with the corrected list. The generated client API types were updated (description only). No new dependency. K-48 done; the Supabase Auth limit `token_verifications` per server IP address is the open check K-58. Decisions in MEMORY D-191.

- [x] **T-087** · `POST /registrations/verification-code`
  - Part: backend
  - Done when: Always 202; a code is sent only for an unverified account; API tests
  - Depends on: T-086
  - Read: API_DESIGN §4.2
  - Learn: Responses that do not reveal accounts
  - Note: Done on 2026-12-12. `POST /api/v1/registrations/verification-code` in `features/users/router.py` (authentication rate limit) calls `resend_registration_verification_code` in `features/users/service.py`. It always answers an empty `202`; a new code is sent only for an account with status `registered`. A limit per email is checked before the account is read: the new group `verification_code_resend_email` (3 per 15 minutes, setting `RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL`, fails closed) uses the same HMAC identifier as T-398 with its own counter. Every request for every email is counted, so `429 rate_limited` with `Retry-After` shows nothing about an account; Redis down → `503 service_unavailable`. Supabase Auth down → still `202`, nothing sent, one WARNING line without the email. Each skip writes one INFO line with only `skip_reason`. The longer answer for a `registered` account is accepted. The test helpers `build_expected_email_counter_key`, `open_client_from_address` and `build_expected_retry_after` moved to `tests/support/`. 29 new test cases (14 unit, 15 API); all 1327 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 19 failure variants failed its target test on its own assertion or with "DID NOT RAISE", with only the planned extras (the extras of M18 were corrected before the run). The generated client API types were updated. No new dependency. Decisions in MEMORY D-192.

- [x] **T-088** · `POST /password-resets`
  - Part: backend
  - Done when: Always 202; the adapter sends the reset email; rate limited; API test
  - Depends on: T-081, T-080
  - Read: API_DESIGN §4.2; SECURITY §4.1
  - Learn: Safe password reset requests
  - Note: Done on 2026-12-12. `POST /api/v1/password-resets` in `features/users/router.py` (authentication rate limit) calls `request_password_reset` in `features/users/service.py`. It answers an empty `202` for every email that passes the checks; a reset email is sent only for an account with status `verified` or `active` (an allow list). A limit per email is checked before the account is read: the new group `password_reset_email` (3 per 15 minutes, setting `RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL`, fails closed) uses the same HMAC identifier as T-398 with its own counter. Every request for every email is counted, so `429 rate_limited` with `Retry-After` shows nothing about an account; Redis down → `503 service_unavailable`. Supabase Auth down → still `202`, nothing sent, one WARNING line without the email. Each skip writes one INFO line with only `skip_reason`. The longer answer for a `verified` or `active` account is accepted. The endpoint sets no password (T-391). The test helper `create_login_and_account_row` moved to `tests/support/account_rows.py`. 38 new test cases (17 unit, 18 API, 3 config); all 1365 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 24 failure variants failed its target test on its own assertion or with "DID NOT RAISE", with only the planned extras. The generated client API types were updated. No new dependency. Decisions in MEMORY D-193.

- [x] **T-391** · `POST /me/password`
  - Part: backend
  - Done when: An authenticated request (normal session or Supabase recovery session) with a new password: length check and leaked-password check (T-390, `422 password_rejected`); the backend sets the password through the Auth adapter and revokes all other sessions (SECURITY §4.2); from a normal session it needs a login within the last 5 minutes (`403 recent_login_required`); authentication rate limit; API tests
  - Depends on: T-390, T-076, T-080, T-082
  - Read: API_DESIGN §2.1, §2.4; SECURITY §4.1–§4.2
  - Learn: Moving a security check from the browser to the server
  - Note: Done on 2026-12-12. `POST /api/v1/me/password` in `features/users/router.py` (authentication rate limit, access User) calls `change_password` in `features/users/service.py` and answers an empty `204`. It needs a `password` or `otp` entry in `amr` under 5 minutes old, else `403 recent_login_required` (new common code); the password reset link gives an `otp` entry, not `recovery` (hand test). Then the leaked-password check (`422 password_rejected`), `set_user_password` and `revoke_sessions` for the other sessions; the current session stays (SECURITY §4.2 fixed). A missing Supabase user → `401 invalid_token`; Supabase Auth down → `503 service_unavailable`, after a set password with one WARNING line with only the error type. Each refusal writes one INFO line with only `refusal_reason`. `AuthenticatedUser` got `raw_access_token`. The test helper `sign_token_with_authentications` moved to `tests/support/authenticated_requests.py`. 31 new test cases (17 unit, 14 API); all 1396 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 18 failure variants failed its target test on its own assertion or with "DID NOT RAISE", with only the planned extras. The generated client API types were updated. No new dependency. Decisions in MEMORY D-194; open check K-59.

- [x] **T-399** · Reactivation code storage
  - Part: backend
  - Done when: Table `reactivation_codes` (one row per user: `user_id` unique → `users.id`, `code_hash`, `expires_at`, `used_at`, `failed_attempt_count`, `created_at`) with model, migration (working downgrade, RLS on) and repository; the code hash is an HMAC-SHA-256 with the new secret `REACTIVATION_CODE_HASH_KEY` (32 bytes, not equal to any other key); integration and unit tests
  - Depends on: T-073
  - Read: DATA_MODEL §3.1, §9; MEMORY D-195
  - Learn: Storing one-time codes as keyed hashes
  - Note: Done on 2026-12-13. `core/config.py`: required setting `REACTIVATION_CODE_HASH_KEY` (32 bytes after base64 decoding; must not equal `IDENTITY_HASH_KEY`, `RATE_LIMIT_IP_HASH_KEY` or any key in `ENCRYPTION_KEYS`). `core/encryption.py`: `build_reactivation_code_hash` (HMAC-SHA-256 of `reactivation:<user_id>:<code>`, lowercase hex). `features/users/models.py`: model `ReactivationCode`. Migration `4319e282d8ab`: table `reactivation_codes` (unique `user_id` → `users.id` with `ON DELETE CASCADE`, CHECKs `code_hash_format`, `failed_attempt_count_not_negative`, `expires_after_created`, RLS on and not forced, rights revoked from `anon`, `authenticated` and `service_role`, trigger `set_updated_at_on_reactivation_codes`; the downgrade drops the table). `features/users/repository.py`: `replace_reactivation_code` (INSERT … ON CONFLICT (user_id) DO UPDATE; resets `used_at` and `failed_attempt_count`) and `get_reactivation_code_by_user_id`. Shared test helpers: the fixture `alembic_configuration_at_head` moved to `tests/integration/conftest.py`; `open_default_rights_at_revision` and `read_relation_exists` in `tests/support/migrations.py`; `read_table_rights` in `tests/support/default_rights.py`; the authorities and users table tests use them, with no copies left. New factory `tests/factories/reactivation_codes.py`; CI sets the public test key in both env blocks and the smoke-test `--env` list. 31 new test cases (11 unit, 20 integration); all 1427 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Each of the 16 failure variants (3 key-equality checks, the length check, the hash prefix, the user id in the hashed text, the REVOKE, RLS, CASCADE, the trigger, the two CHECKs, the unique `user_id`, and the repository's two resets and its user filter) failed its target test on its own assertion or with "DID NOT RAISE", with only the planned extras. No new dependency. Decisions in MEMORY D-196.

- [ ] **T-089** · `POST /reactivations`
  - Part: backend
  - Done when: Always 202; a code is sent only for a deleted account; API tests
  - Depends on: T-086, T-399, T-270
  - Read: API_DESIGN §4.2; MEMORY D-195
  - Learn: Recovering deleted accounts
  - Note: Two real people can have the same name and date of birth, and so the same `identity_hash` (T-397, MEMORY D-375). Find the account by its email, never by name and date of birth alone. The account of one person is never offered to the other one, and no answer or email tells that the other one exists

- [ ] **T-090** · `POST /reactivations/verify`
  - Part: backend
  - Done when: A correct code enables the Auth user and sets `verified`; no trial; API tests
  - Depends on: T-089
  - Read: API_DESIGN §4.2; DATA_MODEL §11; MEMORY D-195
  - Learn: Status transitions as rules
  - Note: From T-337 (MEMORY D-373). In one transaction: lock the row of the user with `lock_account(…, is_shared=False)`, enable the user in Supabase Auth first, then set `verified` and empty `login_disabled_at` (a CHECK refuses an open account with a value there). The lock stays until the commit, so the job `disable_logins_of_deleted_accounts` skips this row and can never disable the user again. Sessions that could not be ended at the deletion must end here too. A trial that was running can be used until its old end; no new trial (PRD A-10).
  - Note: Empty `identity_data_retained_until` in the same UPDATE that sets `verified`. A CHECK refuses the date on an account that is not `deleted` or `purged`, so a forgotten column ends in an error and not in a later purge (MEMORY D-381)
  - Note: From T-397 (MEMORY D-375). The code opens only the account of the email it was sent to. Test it with two deleted accounts that have the same `identity_hash`: each code opens only its own account, and `identity_distinguisher` stays
  - Note: From T-338 (MEMORY D-385). Empty `payments_ended_at` and `payment_end_next_attempt_at` in the same UPDATE that sets `verified`; a CHECK refuses both on an open account. This UPDATE also stops a run of `end_payments_of_deleted_accounts` that works at this moment: it checks the account directly before each change at Stripe. At most the one call that is already on its way still happens, and it only touches something that was listed while the account was deleted. So nothing that the user starts after the reactivation is ended. Test a reactivation in the middle of a run. The old subscription and the saved payment methods do not come back; the user subscribes again

- [x] **T-091** · `GET /me`
  - Part: backend
  - Done when: Returns the account with decrypted values as in API_DESIGN §4.3; API test
  - Depends on: T-076, T-083
  - Read: API_DESIGN §4.3
  - Learn: Response schemas
  - Note: Done on 2026-12-13. `features/users/schemas.py`: `OwnAccountResponse` with `UserAddressResponse` and `NotificationSettingsResponse` (no `is_read_only` before T-206). `features/users/service.py`: `get_own_account` reads the row again with `get_decrypted_user_by_id` (the last-activity UPDATE of `CurrentUser` expires the `updated_at` of the loaded row), returns the dataclass `OwnAccount` (`is_profile_complete` from `account_status = active`, `address` only when all three parts are set) and guards the identity values with `require_account_value`; protocol `OwnAccountRepository`. `features/users/router.py`: `GET /api/v1/me` (operation `get_own_account`, access level User) builds the response with `model_validate(…, from_attributes=True)`. Shared test helper: `build_user_with_encrypted_values`, the test key and the first invented person and address moved to `tests/support/encrypted_account_rows.py`; the repository tests use it, with no copies left. Client API types regenerated. 6 new test cases (1 unit, 5 API); all 1433 tests passed with 100% coverage, pip-audit found no known vulnerabilities, and client lint, test, tsc and build passed. Each of the 6 failure variants (the `is_profile_complete` rule, the address, the name order, the missing-value guard, the access level and an extra `is_read_only` field) failed its target test on its own assertion or with "DID NOT RAISE", with no extras. No new dependency. Decisions in MEMORY D-197.

- [x] **T-092** · `PATCH /me`: name and date of birth
  - Part: backend
  - Done when: Changing name or date of birth repeats the duplicate check (`possible_existing_account`); API tests
  - Depends on: T-091, T-084
  - Read: API_DESIGN §4.3; DATA_MODEL §5
  - Learn: Partial updates with PATCH
  - Note: Done on 2026-12-13. `features/users/schemas.py`: `OwnIdentityChangeRequest` with `first_name`, `last_name` and `date_of_birth`, all optional, `extra="forbid"` (the address comes with T-093); a sent `null` is refused with `invalid_format`. `features/users/router.py`: `PATCH /api/v1/me` (operation `update_own_account`, access level User); the 18-year check of the registration moved to `_require_minimum_age` and runs only for a sent date of birth. `features/users/service.py`: `change_own_identity` reads the row again, returns without a write for an empty body, merges the sent and the stored values, builds the hash with `_build_identity_hash_of_identity` (shared with the registration), refuses a match with any other account with `409 possible_existing_account` and one INFO line with only `refusal_reason` (`ProfileChangeRefusalReason`), and otherwise writes with `update_user_identity`, also when only the spelling changes; `_build_own_account` builds the answer of `GET /me` and `PATCH /me`; protocol `OwnIdentityChangeRepository`. Shared test helpers in `tests/support/`: `identity_hashes.py` (own HMAC oracle), `own_account_requests.py` (moved from the T-091 test file, plus `request_own_account_change`) and `service_log_records.py` (moved from the registration service tests); `FakeUsersRepository` got decrypted rows and `update_user_identity`. Client API types regenerated. 26 new test cases (13 unit, 13 API); all 1459 tests passed with 100% coverage, pip-audit found no known vulnerabilities, and client lint, test, tsc and build passed. Each of the 17 failure variants (the own-row exception, the refusal, the three merges, the empty-body return, the log level, the name order and the normalisation of both names in the hash, the address and `is_profile_complete` in the shared answer, the age limit and its call, the `null` refusal, `extra="forbid"` and the passed last name) failed its target test on its own assertion or with "DID NOT RAISE", with only the traced extras. No new dependency. Decisions in MEMORY D-198; open checks K-60, K-61.

- [x] **T-093** · `PATCH /me`: address and profile completion
  - Part: backend
  - Done when: The three address fields only together; the first complete address sets `profile_completed_at` and `active` and calls an empty trial hook (filled in T-205); API tests
  - Depends on: T-092
  - Read: API_DESIGN §4.3; PRD A-04, A-09
  - Learn: Side effects of an update
  - Note: Done on 2026-12-13. `features/users/schemas.py`: `OwnIdentityChangeRequest` renamed to `OwnAccountChangeRequest`, with `address_line` (1–100 characters), `postal_code` (5 digits `[0-9]`, not `\d`) and `city` (1–50 characters); a sent `null` is refused with `invalid_format` (tested for `address_line`). `features/users/router.py`: `_require_complete_address` gives the field error `required` on each missing address field when only part of the address is sent; the age check runs first. `features/users/service.py`: `change_own_account` runs the unchanged `change_own_identity` first, then the address; a `verified` account is completed with `complete_user_profile`, any other account only gets `update_user_address`; the trial hook runs only when this request changed the row and `profile_completed_at` was empty; protocols `OwnAccountChangeRepository` and `TrialStarter`. `features/users/repository.py`: `complete_user_profile` with one conditional UPDATE (`account_status = verified`) that writes the address, `active` and `profile_completed_at` (an existing value is kept), then loads the row for the answer. New `features/billing/service.py` with the empty hook `start_trial_if_eligible` (filled in T-205). Test helpers: `FakeUsersRepository` got `update_user_address`, `complete_user_profile` and a lost-race switch; the account helper in `tests/support/own_account_requests.py` takes `profile_completed_at`. The T-092 API test of a refused address was replaced by a test that the `409` comes before the address is written. Client API types regenerated. 25 new test cases (8 unit, 4 integration, 13 API); all 1484 tests passed with 100% coverage, pip-audit found no known vulnerabilities, and client lint, test, tsc and build passed. Each of the 13 failure variants (the status condition, the kept completion time and the new status in the UPDATE, the completion check before the hook, the status check in the service, the hook call, the partial-address check, its lower bound and its place after the age check, the digit pattern, the two length limits and the `null` refusal of the address line) failed its target test on its own assertion, with only the traced extras; a 14th variant (removing `populate_existing`) had no effect with the session's default sync, so the option was removed. No new dependency. Decisions in MEMORY D-199.

- [x] **T-094** · Table `user_authority_reference_numbers`
  - Part: backend
  - Done when: Migration and model with the unique index per user and authority; integration test
  - Depends on: T-074
  - Read: DATA_MODEL `user_authority_reference_numbers`, §7
  - Learn: Unique constraints for business rules
  - Note: Done on 2026-12-13. `features/users/models.py`: new model `UserAuthorityReferenceNumber` with the unique pair `(user_id, authority_id)` under the explicit name `uq_user_authority_reference_numbers_user_id_authority_id`, an own index on `authority_id`, two CHECKs on `reference_label` (1–50 characters, trimmed) and `updated_at` from the database. New migration `ffb515687ccf`: the table with `CASCADE` for the user and `RESTRICT` for the authority, RLS enabled, rights revoked from `anon`, `authenticated` and `service_role`, and the trigger `set_updated_at_on_user_authority_reference_numbers`; the downgrade drops the table. No CHECK on `reference_number_encrypted`, because `core/encryption.py` owns its format. Test helpers: new `tests/support/database_rows.py` with `add_and_flush` and `add_new_user`, now used by the users, authorities and reactivation codes table tests instead of their private copies; new factory `tests/factories/user_authority_reference_numbers.py`. 18 new test functions (22 test runs) in `test_user_authority_reference_numbers_table.py`; all 1506 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Client checks were skipped: no client file changed, and the API types are unchanged. Each of the 12 failure variants (the unique pair, its second column, the `authority_id` index, the two delete actions, both length limits, the trimmed CHECK in the migration and in the model, RLS, the `service_role` revoke and the trigger) failed its target test, 5 with "DID NOT RAISE" and 7 on their own assertion, with only the traced extras; a 13th variant (an empty downgrade) was dropped, because it leaves the TestDB stuck below head with the table still present. No new dependency. Decisions in MEMORY D-200.
  - Superseded: on 2026-12-17 by the letter-header plan (MEMORY D-250); removed by T-401.

- [x] **T-095** · Reference numbers: list and create
  - Part: backend
  - Done when: `GET` and `POST /me/reference-numbers` with `reference_number_exists` and `authority_not_found`; API tests
  - Depends on: T-094, T-091
  - Read: API_DESIGN §4.3
  - Learn: Nested resources
  - Note: Done on 2026-12-13. `GET` and `POST /api/v1/me/reference-numbers` in `features/users/router.py`, with the service functions `list_own_reference_numbers` and `create_own_reference_number` and the repository functions `list_decrypted_reference_numbers_by_user_id` and `create_reference_number` (row id from `uuid4()`; a savepoint, and the named unique pair gives `409 reference_number_exists`). New `features/authorities/service.py` with `require_active_authority_by_id` (`422 authority_not_found`) and `get_authority_summaries_by_ids`, plus its repository, constants and exceptions. Numbers of inactive authorities are listed; the order is the authority name with `casefold()`, then the authority id. New test helpers `tests/support/fake_reference_number_repository.py`, `fake_authority_directory.py` and `reference_number_rows.py`; `build_fresh_login_header` in `tests/support/own_account_requests.py` is now public. New tests: 6 repository, 5 authorities service and 5 users service tests, and 13 API test functions (15 test runs); all 1537 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. The API types were regenerated; client lint, tests, tsc and build passed. Each of the 13 failure variants failed its target test, 3 with "DID NOT RAISE" and 10 on their own assertion, with only the traced extras; M2 first crashed, so the 201 and 409 API tests now use a client that returns the 500 response. The en and bn texts of the two new codes are left to a frontend task. No new dependency. Decisions in MEMORY D-201.
  - Superseded: on 2026-12-17 by the letter-header plan (MEMORY D-250); removed by T-401.

- [x] **T-096** · Reference numbers: update and delete
  - Part: backend
  - Done when: `PATCH` and `DELETE /me/reference-numbers/{id}`; another user's id → 404; API tests
  - Depends on: T-095
  - Read: API_DESIGN §2.3, §4.3
  - Learn: Ownership checks
  - Note: Done on 2026-12-14. `PATCH` and `DELETE /api/v1/me/reference-numbers/{reference_number_id}` in `features/users/router.py`, with the service functions `change_own_reference_number` and `delete_own_reference_number` and the repository functions `get_decrypted_reference_number_by_id`, `update_reference_number` and `delete_reference_number` (one WHERE on `id` and `user_id`, so another user's number or an unknown id gets `404 not_found`). New `ReferenceNumberNotFoundError`, `ReferenceNumberChangeRequest` and the shared `refuse_null_value`. An empty body only reads the number; a sent number is encrypted again with the row id. Numbers of inactive authorities can be changed and deleted. `FakeReferenceNumberRepository` got the three new methods. New tests: 7 repository, 4 users service tests, and 17 API test functions (20 test runs); all 1568 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. The API types were regenerated; client lint, tests, tsc and build passed. Of the 16 failure variants, 14 failed their target test on their own assertion and 1 with "DID NOT RAISE", with only the traced extras; M10 (without `populate_existing`) is equivalent, shown by a probe. No new dependency. Decisions in MEMORY D-202.
  - Superseded: on 2026-12-17 by the letter-header plan (MEMORY D-250); removed by T-401.

- [x] **T-097** · Frontend: registration form
  - Part: frontend
  - Done when: Registration page with React Hook Form and Zod using the field limits; consents and disclaimer text; component tests
  - Depends on: T-054, T-053, T-085
  - Read: PRD A-01, A-06, §10; API_DESIGN §1.12; SCREENS S-04
  - Learn: Forms with React Hook Form and Zod
  - Note: Done on 2026-12-15. Register page `/register` inside the shared auth layout `app/(auth)/layout.tsx`. `features/users/` holds the Zod schema `registration-form-schema.ts`, the hook `useCreateRegistration` and the component `RegistrationForm`. New packages `react-hook-form` 7.93.0, `zod` 4.6.7 and `@hookform/resolvers` 7.0.12. All 305 tests passed, with 100% coverage on every new file; 23/23 mutations killed. Decisions in MEMORY D-230. PR #144.

- [x] **T-098** · Frontend: registration results
  - Part: frontend
  - Done when: Success leads to the code page; `possible_existing_account` and `reactivation_available` show the right messages; component tests
  - Depends on: T-097
  - Read: PRD A-07, A-10; API_DESIGN §4.2; SCREENS S-04
  - Learn: Handling API errors in forms
  - Note: Done on 2026-12-15. A `201` keeps the email in the module store `features/users/registration-email-store.ts` (memory only, never in the URL or browser storage) and opens `/verify-code` with `router.push` (page in T-099). `409 possible_existing_account` and `409 reactivation_available` show info alerts that take the focus, with links to `/login`, `/reset-password` and `/reactivate`; no email is shown. `422 validation_failed` field errors are mapped by JSON pointer in `getRegistrationFieldErrors` (`features/users/registration-api-errors.ts`) and shown at the fields and in the error summary, which takes the focus; a code without a text shows the `invalid_format` text, and an unknown pointer shows the general alert. `422 password_rejected` shows under the password. New texts `fieldErrors.too_short` and `fieldErrors.password_rejected`. `register-page.test.tsx` got a fake App Router. All 335 tests passed, with 100% coverage on every new or changed file; 18/18 mutations killed (M8 after one added assert). No new dependency. Decisions in MEMORY D-231.

- [x] **T-099** · Frontend: verification code page
  - Part: frontend
  - Done when: Enter code, resend code; success leads to login; component tests
  - Depends on: T-098, T-087
  - Read: PRD A-08; SCREENS S-05
  - Learn: Small focused pages
  - Note: Done on 2026-12-15. `/verify-code` (`VerificationCodeForm`, `features/users/`) shows "We sent a code to <email>" with the email from `registration-email-store.ts`, or an email field when none is in memory (reload, direct visit); the code is one numeric field (`inputMode="numeric"`, `autocomplete="one-time-code"`, 6 digits). `200` forgets the email and shows "Email confirmed" with the focus and a link to `/login`; `400 invalid_verification_code` and every other error show one alert; `422` field errors are mapped by JSON pointer in `getVerificationFieldErrors` (`invalid_format` at `/code` shows `fieldErrors.six_digits_required`) with the error summary and focus. "Send code again" shows a neutral notice in a `role="status"` area and waits 60 s; each action hides the answer of the other. `lib/api/client.ts` now gives `undefined` for a `202` without a body (type and run time); a `202` with a body is still read as JSON. The email rule is shared as `emailSchema`. All 375 tests passed, with 100% coverage on every new or changed file; 20/20 mutations killed. No new dependency. Decisions in MEMORY D-232; Retry-After is open check K-62.

- [x] **T-100** · Frontend: login
  - Part: frontend
  - Done when: Login with Supabase Auth; one general error message; component tests
  - Depends on: T-056, T-099
  - Read: API_DESIGN §2.1; SECURITY §4.1; SCREENS S-03
  - Learn: Login flows in the browser
  - Note: Done on 2026-12-15. `/login` (`LoginForm`, `features/users/`) logs in with `signInWithPassword` of Supabase Auth in the browser; the session stays in `localStorage` (SECURITY §4.2). Every refused login (4xx except 429, also `email_not_confirmed` and `user_banned`) shows one general message; `429` shows `errors.rate_limited`, status 0 `errors.network_error`, any other error `errors.service_unavailable`. After the login, `GET /me` picks the page: `/complete-profile` for a `verified` account without a complete profile, else the `next` path (`getSafeNextPath`: exactly one leading `/`, same origin after `new URL`, never `/login`) or `/dashboard`, with `router.replace`. A failed `GET /me` signs out with scope `local`; `403 account_deleted` shows an info alert with the focus and a link to `/reactivate`. Links to `/reset-password`, `/register` and `/verify-code`. All 423 tests passed, with 100% coverage on every new file; 28/28 mutations killed (M5 by the expected tsc error). No new dependency. Decisions in MEMORY D-233.

- [x] **T-101** · Frontend: logout and expired sessions
  - Part: frontend
  - Done when: Logout button; an expired or revoked session, or `401 session_expired` from the API, signs the user out and leads to the login page; component tests
  - Depends on: T-100, T-393
  - Read: SECURITY §4.2; SCREENS §1.1, §2.3
  - Learn: Session lifecycle
  - Note: Done on 2026-12-16. A Logout button (`LogoutButton`, `features/users/`) shows in the site header while a user is logged in; it calls `signOut({ scope: "local" })`, which removes the session from the browser before the server call, so an `error` in the answer is not shown; only a thrown error shows `logout.errorText`. `ExpiredSessionHandler` (`lib/`, mounted once in the root layout) signs out with scope `local` on every API `401` of a query or a mutation, except on `/login`. When the status changes from `authenticated` to `unauthenticated` (Logout, logout in another tab, a refused token refresh, or the 401), it calls `router.replace`: `/login` after the Logout button, else `/login?next=<path>&reason=session_ended`; the login page then shows the info "Please log in again" with the focus. New text `errors.session_expired`. All 458 tests passed, with 100% coverage on every new and changed file; 22/22 mutations killed. No new dependency. Decisions in MEMORY D-234.

- [x] **T-400** · Frontend: own not-found page
  - Part: frontend
  - Done when: `app/not-found.tsx` shows "Page not found", a short text and a link to the start page in the UI language, inside the root layout, with its own page title; the built-in Next.js not-found page and its dark-mode body style are no longer used (MEMORY K-64); component tests
  - Depends on: T-101
  - Read: SCREENS S-25, §1.1; UI_DESIGN §7.4, §12, §14; MEMORY K-64
  - Learn: Special files of the App Router
  - Note: Done on 2026-12-16. `app/not-found.tsx` (Server Component) shows "Page not found", one sentence and a link styled as a button to `/` ("Go to the start page") in the UI language, inside the root layout with the site header, so a logged-in user still sees the Logout button. `generateMetadata` sets the page title from `notFound.title`. The Turbopack build points `/_not-found` and the root not-found boundary to `app/not-found.tsx`; the built-in not-found page is gone from that route (K-64). New texts `notFound.title`, `notFound.text` and `notFound.startPageLink`. All 463 tests passed, with 100% coverage on the new file; 8/8 mutations killed. No new dependency. Decisions in MEMORY D-235.

- [x] **T-102** · Frontend: password reset
  - Part: frontend
  - Done when: Request page and new-password page (Supabase recovery link); the new password is sent to `POST /me/password` (T-391), not set with Supabase Auth in the browser; component tests
  - Depends on: T-100, T-088, T-391
  - Read: API_DESIGN §4.2; SCREENS S-06
  - Learn: Password reset flows
  - Note: Done on 2026-12-16. `/reset-password` (`PasswordResetFlow`, `features/users/components/`) has three steps on one route. Without a link, `PasswordResetRequestForm` sends `POST /password-resets` and always shows the same notice, which never shows the email. The reset email (own template `supabase/templates/recovery.html`) links to `/reset-password?token_hash=…&type=recovery`; the page reads the token hash once, removes it from the URL with `window.history.replaceState`, and checks it once with `verifyOtp` (type `recovery`) in the browser; `detectSessionInUrl` stays `false`. Then `NewPasswordForm` (new password and repeat, each with its own show/hide button) sends the password to `POST /me/password` with the token of the recovery session and ends this browser's session with scope `local`; the login page shows "Password changed". A link that does not work, or a password sent more than 5 minutes after the link was opened (`403 recent_login_required`), leads back to the request form with a message. `supabase/config.toml`: `site_url` `http://localhost:3000` and the recovery template. The password rule is shared as `newPasswordSchema`. New texts: group `passwordReset`, `fieldErrors.passwords_do_not_match`, `login.passwordChangedTitle`, `login.passwordChangedText`. All 518 tests passed, with 100% coverage on every new and changed file; 20/20 mutations killed. No new dependency. Decisions in MEMORY D-236; open check K-65.

- [ ] **T-103** · Frontend: reactivation
  - Part: frontend
  - Done when: Request and code pages, reached from `reactivation_available`; component tests
  - Depends on: T-100, T-090
  - Read: PRD A-10; SCREENS S-05, S-07
  - Learn: Guiding users through an error state
  - Note: `reactivation_available` can also come when only the name and the date of birth match, so the deleted account can belong to another person (T-397, MEMORY D-375). The page asks for the email of the old account and never says that the account is the one of this person. It also needs a way for a person who never had an account (the contact address of T-379)

- [x] **T-104** · Frontend: route protection
  - Part: frontend
  - Done when: Logged-out users are sent to login; users with incomplete profile are sent to profile completion; component tests
  - Depends on: T-101, T-091
  - Read: API_DESIGN §2.2; SCREENS §1.1
  - Learn: Guards in the App Router
  - Note: Done on 2026-12-16. `app/(user)/layout.tsx` wraps every user page in `UserRouteGuard` (Client Component, `features/users/components/`), because the session is in `localStorage` (D-145). The guard reads the path with `usePathname` and decides with `getUserRouteDecision` (`features/users/user-route-guard.ts`): while the status loads it shows "Loading your account …"; a user who was never logged in on this page goes to `/login?next=<path, query, hash>`; an ending session stays with `ExpiredSessionHandler` (D-234). `GET /me` runs through `useOwnAccount` (query key `["users","me"]`); a `verified` account with an incomplete profile goes to `/complete-profile`, an `active` account on `/complete-profile` goes to `/dashboard`; another `GET /me` error hides the page and shows an error alert with "Try again". `LoggedInUserRedirect` on `/`, `/login` and `/register` sends a logged-in user to `/dashboard` only when the first known status is logged in, so a login on the page keeps its own redirect. K-63: every `403 account_deleted` signs out this browser (scope `local`, not on `/login`) and leads to `/login?reason=account_deleted`, where the "account deleted" info shows with the focus. `/login` and `/register` show their form only after the browser knows that the user is not logged in ("Checking your login …" until then); the two user pages export `instant = false`. New minimal pages `/dashboard` (h1 "Home") and `/complete-profile` (h1 only; T-105 fills it). The test builder `buildOwnAccount` moved to `tests/support/own-account.ts`. New texts: group `userRouteGuard`, `dashboard.title`, `completeProfile.title`, `loggedInUserRedirect.loadingText`. Every session end loads the login page as a new page, so no hidden page keeps the old login state; the auth pages render their frame through `AuthFrame`. All 562 tests passed, with 100% coverage on every new and changed file; 38/38 mutations killed. No new dependency. Decisions in MEMORY D-237; K-63 done.

- [x] **T-105** · Frontend: profile completion
  - Part: frontend
  - Done when: Address form; after saving, the app continues to the main page; component tests
  - Depends on: T-104, T-093
  - Read: PRD A-04, A-09; SCREENS S-08
  - Learn: Multi-step onboarding
  - Note: Done on 2026-12-17. `/complete-profile` shows `ProfileCompletionForm` (`features/profile/`; schema `profile-completion-form-schema.ts`, helper `profile-completion-api-errors.ts`, hook `useCompleteProfile`): name and date of birth from `GET /me` (DD.MM.YYYY by `lib/german-date.ts`), street and number, postal code and city with the rules of API_DESIGN §1.12 (lengths in code points, postal code `[0-9]{5}`). `PATCH /me` sends only the three trimmed fields; the answer goes into the `["users","me"]` cache, and `UserRouteGuard` alone replaces the page with `/dashboard`; `onMutate` stops a running `GET /me`, so an older answer cannot overwrite the saved one. 422 field errors show at the fields with the error summary; other errors one alert; `401` and `account_deleted` stay with `ExpiredSessionHandler`. `lib/query-client.ts`: mutations use `networkMode: "always"`, so an offline save fails at once with the error alert instead of waiting and running later by itself (found in the hand test). The trial message of S-08 waits for T-209 (K-66). New texts in group `completeProfile`. All 606 tests passed, 100% coverage on every new and changed file; 21/21 mutations killed (M1–M20 and the `networkMode` mutation). No new dependency. Decisions in MEMORY D-238, D-239.

- [x] **T-106** · Frontend: profile page
  - Part: frontend
  - Done when: Show and edit name, date of birth and address; customer number shown; component tests
  - Depends on: T-105
  - Read: PRD A-04–A-05; API_DESIGN §4.3; SCREENS S-13
  - Learn: Edit forms with existing data
  - Note: Done on 2026-12-17. `/profile` (`app/(user)/profile/page.tsx`, `instant = false`) shows h1 "Profile" and two cards (`features/profile/components/`): `ProfileAccountCard` (customer number with the A-05 hint, email read-only) and `PersonalDataCard` (read view: name, date of birth DD.MM.YYYY, address with `lang="de"`; "Edit personal data" mounts `PersonalDataForm` with the six fields filled from the `["users","me"]` cache). `getChangedPersonalData` sends only the changed fields (the three address fields together when one changed); with no change nothing is sent, the form closes and says so. Save and Cancel unmount the form, so no old edit shows again (D-237); the focus goes back to the Edit button, and a status text after the Edit button tells the result and clears after 5 seconds or when Edit opens again; Save and Cancel keep the field focus on mousedown, so a blur error cannot lose the click. `422` field errors at the fields with the error summary; `409 possible_existing_account` with its own profile text; other errors one alert; `401` and `account_deleted` stay with `ExpiredSessionHandler`. Shared field rules in `features/users/personal-data-field-schemas.ts` (name length now in code points, like the server); `useCompleteProfile` became `useChangeOwnAccount`; `getOwnAccountChangeFieldErrors` maps all six pointers, and `getProfileCompletionFieldErrors` filters it. `/dashboard` links to `/profile` (K-67). New texts in group `profile` and `dashboard.profileLink`. All 672 tests passed, with 100% coverage on every new and changed file; 34/34 mutations (M1–M27, F1–F7) killed. No new dependency. Decisions in MEMORY D-240; open checks K-67, K-68.

- [x] **T-392** · Frontend: change password in settings
  - Part: frontend
  - Done when: In S-13, "Change password" asks for the current password again (Supabase login), then the new password twice, and sends it to `POST /me/password`; `password_rejected` and `recent_login_required` are shown; component tests
  - Depends on: T-106, T-391
  - Read: SCREENS S-13; SECURITY §4.1
  - Learn: Re-authentication before sensitive changes
  - Note: Done on 2026-12-18: Security card with one form of three fields; the new login uses the email from `GET /me`; the user stays logged in after the change; a wrong current password shows at its field; a test fires `SIGNED_IN` and `TOKEN_REFRESHED` during a change and proves that the form, the cache and the session stay; 704 tests; 7 of 7 mutations killed; no new dependency (MEMORY D-242).

- [-] **T-107** · Frontend: reference numbers
  - Part: frontend
  - Done when: List, add, edit and delete reference numbers per authority; component tests
  - Depends on: T-106, T-096
  - Read: PRD A-04; SCREENS S-13
  - Learn: Lists with inline editing
  - Note: Cancelled on 2026-12-17. The product idea changed: reference numbers come from the confirmed letter headers (MEMORY D-250). The work was built and checked on the local branch `feat/T-107-reference-numbers` and not merged; its shared parts (form helpers, `field-errors.ts`) move to T-402, the rest is dropped (MEMORY D-256). The `requestApi` path parameters wait for the first task that calls a path with parameters (MEMORY D-258).

- [x] **T-401** · Remove manual reference numbers (backend)
  - Part: backend
  - Done when: The four `/me/reference-numbers` endpoints, their service, repository, schemas, exceptions, error code `reference_number_exists`, the model `UserAuthorityReferenceNumber` and their tests and test helpers are gone; a new forward migration drops `user_authority_reference_numbers` (its downgrade creates it again); `require_active_authority_by_id` stays with its tests; `openapi.json` and `schema.d.ts` regenerated; full suite at 100% coverage
  - Depends on: T-096
  - Read: MEMORY D-250, D-256; DATA_MODEL §3.1, §9; API_DESIGN §4.1
  - Learn: Removing a feature cleanly with a forward migration
  - Note: Done on 2026-12-18. Migration `9931febd65f9_drop_user_authority_reference_numbers_table` (after `d02202277414`) drops the table; its downgrade is a word-for-word copy of `ffb515687ccf.upgrade()`, checked by `tests/integration/test_reference_numbers_downgrade.py` (table gone at head, recreated catalog objects, revoked rights). Also removed: `get_authority_summaries_by_ids`, `get_authorities_by_ids`, `FakeAuthorityDirectory` and the en/bn texts `reference_number_exists` and `missing_reference_number`; `openapi.json` and `schema.d.ts` regenerated; 1619 tests, 100% coverage; mutation M1 not run (MEMORY D-257)

- [x] **T-402** · Frontend: shared form helpers and field error mapping
  - Part: frontend
  - Done when: `lib/form-fields.ts`, `lib/text-field-schemas.ts`, `useFormCloseStatus` and `lib/api/field-errors.ts` (with the `own-account-change-api-errors` refactor) are merged with their tests and without reference-number UI; `form-control-class-name.ts` and the `requestApi` option `pathParameters` are left out, because nothing on main needs them (MEMORY D-258); lint, tsc, tests and build pass
  - Depends on: T-106
  - Read: MEMORY D-144, D-256; API_DESIGN §1.2
  - Learn: Keeping shared code when a feature is dropped
  - Note: Done on 2026-12-18. Taken from the local branch `feat/T-107-reference-numbers`: 22f84c0 without `form-control-class-name.ts` (`Input` keeps its class string), and from c23fa89 only `field-errors.ts`, its test, the `index.ts` exports, the `own-account-change-api-errors` refactor and the tests of `form-fields.ts` and `text-field-schemas.ts`, with neutral test data; `registration-api-errors.ts` also uses `getFieldErrorsByPointer`. fcc0cf4 (`pathParameters`) was not taken; the first task that calls a path with parameters brings it (MEMORY D-258). 681 tests; 6 of 6 mutations failed their target test on its own assert

- [x] **T-108** · Frontend: optional 2FA for users
  - Part: frontend
  - Done when: Enrol and remove TOTP in settings; login with the second factor; component tests
  - Depends on: T-106
  - Read: PRD A-03; SECURITY §4.1; SCREENS S-03, S-13
  - Learn: TOTP multi-factor authentication
  - Note: Done on 2026-12-19, design-independent: only Design System v1.1 parts, no new visual pattern; the S-03 code step and the S-13 2FA section get their look later (MEMORY D-292). Login: after the password, a user with a verified TOTP factor gets the code step (`SecondFactorStep`); the session status `second_factor_required` comes from the token's `aal` claim and the verified factors. Profile: `TwoFactorSettings` turns 2FA on (QR code as an `<img>` from an encoded `data:` URL, setup key hidden like a password, code check) and off (code check, then the factor is removed). The password change of a 2FA user asks for a code and sends `POST /me/password` with the `aal2` token; Q2 was built as fallback A (the guard keeps the page), because option D failed its proof. 851 Vitest tests with 100% coverage; 12 new E2E tests (6 hand checks in en and bn, axe on each new screen); 13 of 13 mutations failed their target test on its own assert. No new dependency. Backend gap: T-432, K-71.

- [x] **T-432** · 2FA users: require `aal2` on user endpoints
  - Part: backend
  - Done when: For an account with a verified TOTP factor, user endpoints (also `POST /me/password`) refuse an `aal1` token with the existing `MfaRequiredError`; accounts without 2FA keep working with `aal1`; API tests
  - Depends on: T-108
  - Read: SECURITY §4.1, §4.2; API_DESIGN §2.2; MEMORY D-172, D-292, K-71
  - Learn: Step-up authentication on the server
  - Note: Order: after the last M07 task and before T-128, because M08 brings new user endpoints; T-128 depends on it (MEMORY D-320). High risk (RULES §10.5)
  - Note: Done on 2026-12-23 (MEMORY D-211). `get_current_user` asks `auth.mfa_factors` for a token that is not `aal2` and refuses it with `403 mfa_required` when the user has a verified factor. With the client changes that this needs: the password reset asks a user with 2FA for the code, and a `403 mfa_required` of a user endpoint leads to the login page. 1852 backend tests with 100% coverage, 1308 Vitest tests, 811 E2E tests; 11 of 11 mutations failed their target test on its own assert; checked with a real account on the local stack. K-59, K-71 and K-82 done, K-92 new.

- [x] **T-463** · Frontend: the logout request reaches the server
  - Part: frontend
  - Done when: Every logout of the app uses one function that waits for the logout request, at most 3 seconds; the data of the user leaves the page at once; the login page loads after the request; a logout in another tab leads there at once; unit tests, and E2E tests with real servers that count the requests
  - Depends on: T-101, T-102, T-104, T-108, T-117
  - Read: SECURITY §4.2; SCREENS §1.1, §2.3; MEMORY D-234, D-237, D-292
  - Learn: What a page load does to a running request
  - Note: High risk (RULES §10.5)
  - Note: Done on 2026-12-26 (MEMORY D-351): `lib/browser-logout.ts`, used by all eight places and protected by an ESLint rule. While it waits, the page says "You are being logged out …". The known limit is in SECURITY §4.2

- [x] **T-464** · Frontend: a logout never leaves the page waiting
  - Part: frontend
  - Done when: Every end of a session on a user page leads to the login page, also while the second factor is asked for, for example during a password change; after a click on "Log out" the content of the user leaves the page at once, with every state of the token and of the network; it is decided and built whether a page load after `403 mfa_required` or after the end of a session may stop a running save, and what the user is told; tests with real servers for each point
  - Depends on: T-463
  - Read: SECURITY §4.1, §4.2; SCREENS §1.1, §2.3; MEMORY D-211, D-234, D-237, D-292, D-351
  - Learn: Safe ends for every state of a session
  - Note: High risk (RULES §10.5); must be done before the launch
  - Note: Done on 2026-12-30 (MEMORY D-355): the content leaves the page at the click, and after at most 3 seconds the session is gone and the login page loads, also with an old token, without a network or with a silent server. After `403 mfa_required` the page waits for running changes, and the login page says when the last change may not be saved. Proven in `tests/e2e/session-end.spec.ts` with real servers

- [x] **T-467** · Frontend: requests to Supabase Auth have a time limit
  - Part: frontend
  - Done when: One time limit for all requests to Supabase Auth, through the public option `global.fetch` of the client; a silent server never leaves a page or a button waiting for ever, also at the first refresh of a page, a login, a 2FA check and a password change; a refresh that was cut off never logs a user out by itself; tests with a silent and a slow server
  - Depends on: T-464
  - Read: SECURITY §4.1, §4.2; SCREENS §1.1, §2.3; MEMORY D-145, D-351, D-355
  - Learn: Time limits for requests of a library
  - Note: High risk (RULES §10.5); must be done before the launch
  - Note: Done on 2026-12-30 (MEMORY D-356): each request ends after 10 seconds. A stored session that cannot be refreshed now stays, a page shows an error with "Try again" in place of the login page, and no API request that needs a login goes out without a token. `/profile` also opens in a browser without `Intl.Segmenter`. Proven in `tests/e2e/auth-time-limit.spec.ts` with real servers

- [ ] **T-468** · Only invited people can register
  - Part: backend
  - Done when: Nobody can create an account without an invitation of the developer or an admin, also not directly through Supabase Auth; the answer never says whether an email is invited or has an account; the login and the password reset of existing users do not change; tests, also for two registrations with one invitation
  - Depends on: T-084
  - Read: SECURITY §4, §5.4, §11; ARCHITECTURE §7.8; MEMORY D-280, D-375
  - Learn: Closed registration
  - Note: Production is only for about 5 to 10 invited people for now (MEMORY D-280). This task must be done before production can be reached from outside. How an invitation looks (a list of addresses, a code or a link) is a question for the developer. The registration page needs a change too; it becomes a task of its own when the kind of invitation is decided. High risk (RULES §10.5)


### M06 Admin Basics and Authorities

- [x] **T-109** · Command `promote_user_to_admin`
  - Part: backend
  - Done when: The command sets `role = admin` for an email; test
  - Depends on: T-027, T-083
  - Read: ARCHITECTURE §7.7, §12.2
  - Learn: Privileged actions outside the web interface
  - Note: Done on 2026-12-14. Developer command `promote_user_to_admin --email <email>` in `app/command_line.py`: the sync `promote_user_to_admin` reads the settings and runs `_promote_user_to_admin_with_new_engine` with `asyncio.run`; the async `promote_user_to_admin_by_email` finds the account by the lowercased email and calls the new repository function `update_role_of_active_user` (one guarded UPDATE with `id`, the current role and the status `active` in the same WHERE). An unknown email, a status other than `active` and a row changed in between give exit 1; an account that is already an admin gives exit 0 without a write. No message prints the email. New tests: 5 repository, 7 command integration and 4 unit test functions (21 test runs); all 1589 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. Of the 19 failure variants, 18 failed their target test on their own assertion and 1 with "DID NOT RAISE", with only the traced extras. No new dependency. Decisions in MEMORY D-203.

- [x] **T-110** · Admin access dependency
  - Part: backend
  - Done when: `require_admin_role` checks role, `aal2` and the 8-hour limit (`forbidden`, `mfa_required`, `admin_session_expired`); API tests
  - Depends on: T-076
  - Read: API_DESIGN §2.2; SECURITY §4.2
  - Learn: Authorisation for privileged users
  - Note: Done on 2026-12-14. FastAPI dependency `require_admin_role` in `app/core/dependencies.py` with the route type `AdminUser`: it builds on `CurrentUser` and checks, in this order, `users.role = admin` (`403 forbidden`), the MFA level `aal2` (`403 mfa_required`) and a session start (the smallest `amr` time) less than 8 hours ago (8 hours or more → `403 admin_session_expired`, and the session is not revoked); each refusal writes one INFO line without ids. New in `app/core/security.py`: `ADMIN_SESSION_LIFETIME` and the errors `ForbiddenError`, `MfaRequiredError` and `AdminSessionExpiredError`. `save_user` in `tests/support/authenticated_requests.py` takes a `role`; `access_level_client` has the route `/test-only/admin-user`. New tests: 12 API test functions in `tests/api/test_admin_access.py` (14 test runs); all 1603 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. All 18 failure variants failed their target test on their own assertion, with only the traced extras. No new dependency. Decisions in MEMORY D-204.

- [x] **T-111** · Table `admin_audit_logs`
  - Part: backend
  - Done when: Migration and model with the trigger that blocks deletion before two years; integration test
  - Depends on: T-073
  - Read: DATA_MODEL `admin_audit_logs`, §5
  - Learn: Append-only tables with triggers
  - Note: Done on 2026-12-15. Migration `add_admin_audit_logs_table` and model `AdminAuditLog` in `app/features/admin/models.py`, with `AdminAuditActionType` (`create`, `update`, `delete`, `view`) in `app/features/admin/constants.py`; the CHECK is built by the shared helper `build_allowed_values_check`, moved to `app/core/database.py` (also used by `users`). `admin_user_id` → `users.id` with `RESTRICT`; indexes `(admin_user_id, created_at)` and `(target_table, target_id)`. Shared trigger functions `reject_delete_before_retention_period()` (argument `'2 years'`) and `reject_update()` with `search_path = ''`; `EXECUTE` revoked from `PUBLIC`, `anon`, `authenticated` and `service_role`; table rights revoked from the three roles; RLS enabled, not forced. New test helper `get_sqlstate_of_statement` in `tests/support/database_errors.py`. New tests: 20 test runs in `tests/integration/features/admin/test_admin_audit_logs_table.py`, 3 in `tests/integration/test_database_errors.py` and 1 in `tests/unit/core/test_database.py`; all 1627 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 17 of 18 failure variants failed their target test with only the traced extras; M11 (table REVOKE removed) is equivalent, because the base migration's default-rights revoke already closes new tables. No new dependency. Decisions in MEMORY D-205.

- [x] **T-112** · Audit log helper
  - Part: backend
  - Done when: A service function writes an audit entry in the same transaction as the admin change; tests
  - Depends on: T-111, T-110
  - Read: PRD AD-13; DATA_MODEL §5
  - Learn: Traceability of admin actions
  - Note: Done on 2026-12-15. Service function `record_admin_action` in `app/features/admin/service.py`, with the protocol `AdminAuditRepository` and the frozen dataclass `FieldChange`; it takes the model of the target table and stores its `__tablename__`, stores `target_id` as text and the field changes as `{"field": {"old": …, "new": …}}`. Repository function `add_admin_audit_log` with the frozen dataclass `NewAdminAuditLog` in `app/features/admin/repository.py`: add and flush in the caller's session, never commit, so a database error (for example an unknown admin) raises inside the call and the caller's rollback undoes both. The helper cannot tell which field is personal; the caller passes only fields of configuration tables. New tests: 7 in `tests/integration/features/admin/test_admin_audit_service.py`; all 1634 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 7 of 7 failure variants failed their target test with no extras; M1 (flush removed) failed test 7 with "DID NOT RAISE". No new dependency. Decisions in MEMORY D-206.

- [x] **T-113** · `GET /authorities`
  - Part: backend
  - Done when: Active authorities for users (used when a user changes a letter's authority, not for the upload); API test
  - Depends on: T-074, T-076
  - Read: API_DESIGN §4.4; PRD E-09
  - Learn: A read endpoint through all layers
  - Note: Done on 2026-12-15. Route `GET /api/v1/authorities` in the new `app/features/authorities/router.py` (access level User through `CurrentUser`, general rate limit only), with `AuthorityResponse` and `AuthorityListResponse` in the new `schemas.py`. Service function `list_active_authorities` with the frozen dataclass `ActiveAuthority` sorts by `display_name.casefold()`, then by id; repository function `list_active_authorities` loads only active rows. `description` is `null` when empty. Test helpers moved to `tests/support`: `save_and_commit_rows` (`database_rows.py`) and `save_encrypted_user_for_application` (`own_account_requests.py`); `_save_user` in `test_me_reference_numbers.py` became a one-call wrapper. New tests: 6 in `tests/api/test_authorities.py`; all 1640 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 5 of 5 failure variants failed their target test with no extras. The client API types were regenerated. No new dependency. Decisions in MEMORY D-207.

- [x] **T-114** · Admin: list and create authorities
  - Part: backend
  - Done when: `GET` and `POST /admin/authorities` with `alternative_names` (at most 20, each 1–100 characters, no duplicates), audit entry and `authority_name_exists`; API tests
  - Depends on: T-112, T-113
  - Read: API_DESIGN §5.2, §1.12; RAG §3.1
  - Learn: Admin endpoints
  - Note: Done on 2026-12-15. Routes `GET` and `POST /api/v1/admin/authorities` in the new `app/features/authorities/admin_router.py` (access level Admin through `AdminUser`, general rate limit only), included with the prefix `/api/v1/admin`; schemas `AuthorityCreateRequest`, `AdminAuthorityResponse` and `AdminAuthorityListResponse`. Service function `list_all_authorities` sorts by `display_name.casefold()`, then by id; service function `create_authority` raises `AuthorityNameExistsError` (`409 authority_name_exists`) or writes a `create` audit entry with `record_admin_action` in the same transaction. Repository function `create_authority` inserts in a savepoint and returns `None` only when the error names `uq_authorities_display_name_case_insensitive`. Both knowledge source counts are `0` until T-167. Test helpers moved: `server_error_client` to `tests/api/conftest.py`; `sign_admin_token` and `save_user_and_sign_admin_token` to `tests/support/authenticated_requests.py`. New tests: 11 in `tests/api/test_admin_authorities.py` and 1 in `tests/integration/features/authorities/test_authorities_repository.py`; all 1658 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 10 of 10 failure variants failed their target test with no extras. The client API types were regenerated. No new dependency. Decisions in MEMORY D-208.

- [x] **T-115** · Admin: update authorities
  - Part: backend
  - Done when: `PATCH /admin/authorities/{id}` (edit, other names, activate, deactivate) with audit entry; API tests
  - Depends on: T-114
  - Read: API_DESIGN §5.2
  - Learn: Deactivating instead of deleting
  - Note: Done on 2026-12-15. Route `PATCH /api/v1/admin/authorities/{authority_id}` in `app/features/authorities/admin_router.py` (access level Admin through `AdminUser`, general rate limit only); schema `AuthorityChangeRequest` (`extra="forbid"`; `null` refused for `display_name`, `alternative_names` and `is_active`; `description: null` removes the description) with the field types `OptionalDescription` and `AlternativeNameList`, which `AuthorityCreateRequest` now shares; `refuse_null_value` moved from `features/users/schemas.py` to the new `app/core/schema_validators.py`. Service function `update_authority` reads the row with `FOR UPDATE`, raises `AuthorityToChangeNotFoundError` (`404 not_found`), saves and logs only the changed fields, writes nothing when no value changes, and raises `AuthorityNameExistsError` (`409 authority_name_exists`) when the repository function `update_authority` returns `None` for the unique name index in a savepoint; the `update` audit entry is written with `record_admin_action` in the same transaction. New tests: 15 in `tests/api/test_admin_authorities.py` and 1 in `tests/integration/features/authorities/test_authorities_repository.py`; all 1682 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 16 of 16 failure variants failed their target test; their extras were recorded before the runs. The client API types were regenerated. No new dependency. Decisions in MEMORY D-209.

- [x] **T-116** · Seed command with the six launch authorities
  - Part: backend
  - Done when: `seed/initial_data.toml` and `seed_initial_data` insert the six launch authorities with their `alternative_names` only if missing; running twice changes nothing; test
  - Depends on: T-114
  - Read: DATA_MODEL §12; RAG §3.1; MEMORY D-031, D-017
  - Learn: Idempotent seed data
  - Note: Done on 2026-12-15. Command `seed_initial_data` (option `--seed-file`) in `app/command_line.py`; new `app/initial_data_seed.py` with `InitialAuthority` (`AuthorityCreateRequest` with `extra="forbid"`), `InitialData`, `load_initial_data`, `insert_missing_authorities` and `seed_initial_data_into_database`; new `server_side/seed/initial_data.toml` (TOML read with `tomllib`, so no new dependency) with the six launch authorities of RAG §3.1 and no description. The repository function `create_authority` skips an existing name, case ignored; existing rows are never changed; no admin audit entry; the Dockerfile copies `seed/`. New tests: 6 in `tests/integration/test_seed_initial_data_command.py` and 8 (9 cases) in `tests/unit/test_command_line.py`; all 1697 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 12 of 12 failure variants failed their target test; their extras were recorded before the runs. No new dependency. Decisions in MEMORY D-210.

- [x] **T-117** · Frontend: admin layout
  - Part: frontend
  - Done when: `/admin` layout with navigation; only for admins; component tests
  - Depends on: T-104, T-110
  - Read: ARCHITECTURE §6; PRD AD-12; SCREENS S-16
  - Learn: Role-based layouts
  - Note: Done on 2026-12-19, design-independent: only Design System v1.1 parts, no new visual pattern; S-16 gets its look later (MEMORY D-293). `app/admin/layout.tsx` wraps each admin page in UserRouteGuard, then AdminRouteGuard: the role comes from `GET /me`, so a user goes to `/dashboard` without an admin request; for an admin, `GET /api/v1/admin/authorities` is the access check, and `403 mfa_required` and `403 admin_session_expired` show an alert until T-118. The admin navigation has a visible "Admin" label, the Authorities link and a link back to `/dashboard`; `/admin` redirects to `/admin/authorities`. 882 Vitest tests with 100% coverage (31 new); 20 new E2E tests in en and bn (axe, 320 px, 200 % zoom, keyboard; no hand checks); 9 of 9 mutations failed their target test on its own assert. No new dependency. Open: K-72 (toast), K-73 (user-area "Admin" link).

- [x] **T-118** · Frontend: admin 2FA gate
  - Part: frontend
  - Done when: Without 2FA the admin sees a page to set it up; `admin_session_expired` asks to log in again; component tests
  - Depends on: T-117, T-108
  - Read: API_DESIGN §2.2; SECURITY §4.2; SCREENS S-16
  - Learn: Step-up authentication
  - Note: Done on 2026-12-20, design-independent: only Design System v1.1 parts, no new visual pattern; S-16 gets its look later (MEMORY D-300). AdminRouteGuard also reads the login status. `403 mfa_required` shows the admin 2FA page (title, text and the T-108 TwoFactorSettings with an h2 title); after a good code the access check runs again with the `aal2` token, and the title of the admin page takes the focus. `403 admin_session_expired` shows an alert with "Log in again", which only signs out locally (`signOutForNewAdminLogin`, without the deliberate-logout mark), so ExpiredSessionHandler leads to `/login?next=<admin page>&reason=session_ended`. A session that falls back to `second_factor_required` on an open admin page goes to the login code step. Differences from the plan: `403 mfa_required` always shows the setup (a session with a verified factor already has the status `second_factor_required`); the shown admin page is wrapped in a `<div>` for the title focus; the TwoFactorSettings title keeps the `text-h3` look at level `h2`. 928 Vitest tests with 100% coverage (10 more); 30 new E2E tests in en and bn replace the two alert tests of `admin-layout.spec.ts` (setup up to the admin page, wrong code, new login, axe light and dark, 320, 375 and 640 px, logged-out visitor at 375 px, keyboard; no hand checks); 11 of 11 mutations failed their target test on its own assert. No new dependency.

- [x] **T-119** · Frontend: admin authorities page
  - Part: frontend
  - Done when: List, add, edit (including other names), activate and deactivate authorities; component tests
  - Depends on: T-118, T-115
  - Read: PRD AD-01; API_DESIGN §5.2; SCREENS S-17
  - Learn: Admin tables and forms
  - Note: Done on 2026-12-20, design-independent: only Design System v1.1 parts, no new visual pattern; Switch, Sheet, tag input and table come with the S-17 design (MEMORY D-301). `/admin/authorities` shows the list the guard loaded as a card list (status as plain text, other names, sources indexed of total, updated date in Berlin time), with an Edit and an Activate or Deactivate button per card; the form opens in place of the list (name, description, one Input per other name up to 20, Active checkbox; a new authority starts inactive), sends only changed fields, and shows `409 authority_name_exists` and the field errors at their fields and in the error summary; a `403` during a save checks the admin access again. `requestApi` now takes `pathParameters` (from fcc0cf4, as MEMORY D-258 asks): encoded values, and a missing value throws before any request. `useFormCloseStatus` moved to `lib/`. 1029 Vitest tests with 100% coverage (101 more); 54 new E2E runs in en and bn (every state, axe light and dark, 320, 375 and 640 px with a card width check, keyboard; no hand checks); 23 of 23 mutations failed their target test on its own assert (M22 at 320 and 375 px; the name fits at 640 px). No new dependency.


### M07 Background Worker

- [x] **T-120** · Celery app
  - Part: backend
  - Done when: `worker/celery_app.py` with Redis as broker; a simple synchronous sample task runs in a local worker
  - Depends on: T-030, T-014
  - Read: ARCHITECTURE §1, §4
  - Learn: Message queues, workers and tasks
  - Note: Done on 2026-12-18. `app/worker/celery_app.py` with `create_celery_app(settings)`, the module app `celery_app` and the sample task `ping` ("pong"); Redis broker and result backend from the new required settings `TASK_QUEUE_REDIS_URL` and `TASK_RESULT_REDIS_URL` (databases 1 and 2 locally; `TEST_REDIS_URL` must differ from both); JSON only; the app refuses to start when `CELERY_BROKER_URL`, `CELERY_BROKER_READ_URL`, `CELERY_BROKER_WRITE_URL` or `CELERY_RESULT_BACKEND` is set. New packages `celery[redis]==5.7.0` and the dev package `celery-types==0.26.0`. New tests: 9 runs in `tests/unit/worker/test_celery_app.py` and 15 new runs in `tests/unit/core/test_config.py`; all 1643 tests passed with 100% coverage, and pip-audit found no known vulnerabilities. 7 of 7 failure variants failed their target test on their own assert; M7 was dropped. The manual worker check in Docker (Q6) passed: a one-off worker in a server container ran `ping`, and a second one-off container got "pong". Decisions in MEMORY D-270.

- [x] **T-121** · Event-loop thread and `run_async`
  - Part: backend
  - Done when: `worker/task_base.py` starts one event loop on a daemon thread per worker process (`worker_process_init`); `run_async` submits a coroutine and waits for the result; tests
  - Depends on: T-120
  - Read: ARCHITECTURE §1 (principle 8), §5; MEMORY D-024
  - Learn: Running async code from synchronous Celery tasks
  - Note: Done on 2026-12-23 in one package with T-122 and T-123. Each worker process has one runtime with its own event loop thread, started after the fork and stopped at the end of the process. `run_async(service_function, *, timeout_seconds)` cancels work that is too slow or interrupted before it raises the error, and gives a clear error without a runtime or on the loop thread. Checked with a real prefork worker with two processes in Docker. Decisions in MEMORY D-271.

- [x] **T-122** · Database sessions in tasks
  - Part: backend
  - Done when: Each worker process has its own engine; `run_async` gives the coroutine a session that commits on success and rolls back on error; tests
  - Depends on: T-121, T-035
  - Read: RULES §4.2; ARCHITECTURE §5
  - Learn: Why each process needs its own connections
  - Note: Done on 2026-12-23. One transaction per task with the rules of the API: commit and then the after-commit callbacks, or rollback without callbacks, also after the time limit and after an interrupted wait. When only a callback reaches the limit, the rows stay saved. Decisions in MEMORY D-271.

- [x] **T-123** · Task tests in eager mode
  - Part: backend
  - Done when: Tests run tasks synchronously (eager mode) with the same loop thread; a sample task test passes
  - Depends on: T-122, T-039
  - Read: ARCHITECTURE §9.2
  - Learn: Testing background work
  - Note: Done on 2026-12-23. A task test in `tests/tasks/` is a synchronous test with the fixture `eager_celery_app`: the runtime of a worker on the empty TestDB, and `delay` runs the task in the test. The sample task with database work is in `tests/support/celery_tasks.py`, not in the app, and is removed after its test. Decisions in MEMORY D-271.

- [x] **T-124** · Worker in Docker Compose
  - Part: backend
  - Done when: `worker` service (same image, `-B`, exactly one instance); `docker compose up` starts it
  - Depends on: T-120, T-031
  - Read: ARCHITECTURE §12.3
  - Learn: Running several roles from one image
  - Note: Done on 2026-12-23 in one package with T-125. The service runs two task processes and Beat as the non-root user; a second instance is refused by the fixed container name. The worker writes its log lines like the API, with the task id and without the arguments. Celery does not reload code: after a change of backend code `docker compose restart worker`. Error texts of the database show no values in the log (MEMORY K-90). Decisions in MEMORY D-272.

- [x] **T-125** · Beat schedule
  - Part: backend
  - Done when: A schedule in `celery_app.py` with one sample periodic task that runs locally
  - Depends on: T-124
  - Read: ARCHITECTURE §4
  - Learn: Scheduled tasks with Celery Beat
  - Note: Done on 2026-12-23. `BEAT_SCHEDULE` sends `ping` every 5 minutes; a run expires after 4 minutes, so runs do not pile up. The schedule uses Berlin time. A run whose time passed while the worker was down is skipped when the container is new, so a daily job selects everything that is due (MEMORY K-89). Decisions in MEMORY D-272.

- [x] **T-126** · Task retries and error codes
  - Part: backend
  - Done when: A task base retries temporary errors with backoff and stores an error code when a task finally fails; tasks use `acks_late=True` and `reject_on_worker_lost=True`, so a task whose worker crashed is delivered again; tests
  - Depends on: T-123
  - Read: RULES §7; ARCHITECTURE §8
  - Learn: Retries with exponential backoff
  - Note: A hard time limit of Celery (`time_limit`) must be more than 10 seconds above the `timeout_seconds` of `run_async`, because the clean-up after our limit can take up to 10 seconds (MEMORY D-271)
  - Note: A finally failed task stores only an error code, and no error text with personal data reaches the Redis result (MEMORY D-272, K-90)
  - Note: Done on 2026-12-23 in one package with T-127. `create_background_task` (`app/worker/background_tasks.py`) builds a feature task from its `BackgroundWorkKind`, its time limit and its service function. Temporary errors (`TemporaryError`, lost database connections) are retried 3 times after about 10, 20 and 40 seconds; a final failure saves the error code. Results are ignored, so nothing about a task is stored in Redis. Decisions in MEMORY D-273.

- [x] **T-127** · Tasks safe to run twice
  - Part: backend
  - Done when: A pattern (helper and example) loads the current status first and does nothing when the work is done or the item is gone; tests
  - Depends on: T-126
  - Read: RULES §4.4
  - Learn: Idempotent tasks
  - Note: Done on 2026-12-23. Each start takes a Postgres advisory lock, reads the row, sets `processing` and counts the start before the work; after 6 starts the row fails with `internal_error`. Every table with background work gets a start count column (DATA_MODEL §11); the example is in `tests/support/example_background_work.py`. An email or a paid call just before a crash is made again (RULES §4.4). Decisions in MEMORY D-273.

- [x] **T-389** · Restart work stuck in `queued` or `processing`
  - Part: backend
  - Done when: A periodic Beat task finds open rows (waiting or running) that were not changed for 15 minutes and whose advisory lock is free, and sends their task again; the status and the start count stay, so the limit of 6 starts also ends restarts; every kind of work made with `create_background_task` takes part without an extra step; every restart is one warning without personal data; tests
  - Depends on: T-125, T-127
  - Read: RULES §4.2, §4.4; ARCHITECTURE §5, §11
  - Learn: Recovering background work that was never started or never finished
  - Note: Done on 2026-12-23. The job `restart_stuck_background_work` (`app/worker/maintenance_tasks.py`) runs every 5 minutes and replaces the sample task `ping`. No setting, no new column and no restart counter: `updated_at`, the lock and the start count are enough. A later feature takes part when its `tasks.py` is in `TASK_MODULES` and its kind names `updated_at`, with one task per status column (RULES §4.4). Checked with a killed worker in Docker. Decisions in MEMORY D-274.

- [x] **T-469** · Planned jobs on a host that is off at times
  - Part: backend
  - Done when: Every daily and weekly job in `BEAT_SCHEDULE` is checked for a host that is off at the planned time, also for several days; deletions, retention, reminders and re-crawls are caught up soon after the start, never twice and never at a bad time; a table in ARCHITECTURE says for each job what happens; tests with a manual clock
  - Depends on: T-314
  - Read: ARCHITECTURE §4.3, §7.6, §13; RULES §4.4, §4.5; MEMORY D-272, D-280, D-281, K-89
  - Learn: Jobs that do not depend on one moment
  - Note: Production runs on a host that can be switched off at times (MEMORY D-280). The way of T-314 is the example: run every hour, do only what is due, and check the hour inside the job, because Beat can send a missed run at once after a start. Jobs that are built later (T-321, T-342, T-343, T-345) follow it from the start. Must be done before the first real user
  - Note: Done on 2027-01-02 in one package with T-470. The three jobs with a fixed hour (`expire_trials`, `delete_unused_source_files`, `delete_expired_data_exports`) run every hour, and no two jobs share a minute. Every job already took everything that is due; only the clock of `expire_trials` changed. Beat never makes up a missed run any more. The table is in ARCHITECTURE §7.10, the rule for new jobs in RULES §4.4. Decisions in MEMORY D-284

- [x] **T-470** · A scheduler that cannot stop unseen
  - Part: backend
  - Done when: Beat is a service of its own, exactly one, and Docker starts it again whenever it ends; it writes no schedule file; a Beat that lives but does nothing is found by a health check over a sign of life and ended; tests for a fresh, an old and a missing sign; checked on the local stack with a killed process
  - Depends on: T-125, T-389
  - Read: ARCHITECTURE §7.10, §12.2, §12.3; MEMORY D-272, D-284
  - Learn: Watching a process that should never stop
  - Note: Done on 2027-01-02. On this day Beat ended alone with the error `locking protocol` of its schedule file, while the worker stayed up, so no planned job ran and nothing showed it. `app/worker/beat_scheduler.py` keeps the plan in memory and renews the sign; `app/worker/beat_sign_of_life.py` is the health check. Decisions, the check and what is not proven about the cause in MEMORY D-284


### M08 Files

- [x] **T-128** · Storage buckets
  - Part: backend
  - Done when: Private buckets `letters`, `replies`, `sources`, `exports` are defined in `supabase/config.toml` and exist in the local Supabase
  - Depends on: T-388, T-432
  - Read: SECURITY §7
  - Learn: Private object storage
  - Note: Done on 2026-12-23 in one package with T-129, T-130 and T-131. The names are the enum `StorageBucket`, not settings, and a test compares the enum, the limits and the content types with `config.toml`. A local Supabase from before needs `supabase seed buckets` once (README). Decisions in MEMORY D-212.

- [x] **T-129** · Storage adapter interface and fake
  - Part: backend
  - Done when: Interface for upload, download and delete by path; in-memory fake; tests
  - Depends on: T-006
  - Read: ARCHITECTURE §8
  - Learn: Interfaces for external services
  - Note: Done on 2026-12-23. The interface, the errors and the path check are in `app/integrations/storage/base.py`. The same tests run against the fake and against the real adapter with a simulated Supabase. Decisions in MEMORY D-212.

- [x] **T-130** · Supabase storage adapter
  - Part: backend
  - Done when: The real adapter; a manual check uploads and downloads a file in the local Supabase
  - Depends on: T-129, T-128
  - Read: ARCHITECTURE §8; SECURITY §7
  - Learn: Object storage APIs
  - Note: Done on 2026-12-23. The adapter reads the real status and the error code from the JSON body, because the Storage API sends most errors as HTTP 400. httpx no longer writes addresses into the log (RULES §8). The check with the local Supabase passed in the server container. Decisions in MEMORY D-212.

- [x] **T-131** · Encrypted file storage
  - Part: backend
  - Done when: A service helper creates paths, encrypts files before upload and decrypts after download; tests with the fake
  - Depends on: T-129, T-043
  - Read: SECURITY §5.2, §7
  - Learn: Encrypting files at rest
  - Note: Data exports have no letter id, so the path pattern `<user id>/<letter id>/<random uuid>` of SECURITY §7 does not fit them. This task decides their own pattern (for example `<user id>/<random uuid>`) and updates SECURITY §7. The file helpers of T-043 use `file|<bucket>|<storage path>` as associated data (MEMORY D-122).
  - Note: Done on 2026-12-23. The helpers are in `app/core/file_storage.py`: two for encrypted files and two for public source PDFs, and each pair refuses the buckets of the other. Exports have the path `<user id>/<random uuid>`. No route, service or worker uses them yet. Decisions in MEMORY D-212.

- [x] **T-132** · Upload checks: size and type
  - Part: backend
  - Done when: Size per file and real type by magic bytes (JPEG, PNG, HEIC, PDF); error codes `file_too_large`, `unsupported_file_type`; unit tests with sample files
  - Depends on: T-006
  - Read: SECURITY §8; API_DESIGN §4.5
  - Learn: Never trusting file names or browser types
  - Note: Done on 2026-12-23 in one package with T-133. The checks are in `app/core/uploaded_file_checks.py`, without a package for the file type. HEIC is recognised by its brands, so AVIF and videos are refused. No route uses the checks yet. Decisions in MEMORY D-213.

- [x] **T-133** · Upload checks: PDF rules and page count
  - Part: backend
  - Done when: Encrypted PDFs, JavaScript, attachments and forms are rejected (`invalid_pdf`); pages of images and PDFs are counted (`too_many_pages`); unit tests
  - Depends on: T-132
  - Read: SECURITY §8; API_DESIGN §4.5
  - Learn: Dangerous parts of PDF files
  - Note: Done on 2026-12-23. `app/core/pdf_checks.py` looks at every object of a PDF with pypdf and limits the work for one file; `check_uploaded_files` checks all files of an upload and counts the pages. PDFs of real programs, saved several times and signed, showed two faults that are fixed with tests. Decisions in MEMORY D-213, update of pypdf in K-97.

- [ ] **T-134** · Image re-encoding
  - Part: backend
  - Done when: JPEG and PNG are decoded and saved again without metadata, in a thread; unit tests
  - Depends on: T-132
  - Read: SECURITY §8 step 5; RULES §4.3
  - Learn: Removing EXIF data; blocking work in threads
  - Note: Waits for a Pillow version that fixes GHSA-rr9w-vmjp-9cg9 and is older than 7 days (MEMORY K-96). Pillow and pillow-heif are approved for the package T-134 + T-135, with a clean pip-audit and without an exception. All rules are decided in MEMORY D-213.
  - Note: To settle in this package or in T-219: the cleaned file gets a new path and the original is deleted, and `content_type` becomes `image/jpeg`. But DATA_MODEL says that `letter_pages` is append-only and has no `updated_at`. Settled on 2026-12-25 with T-213: a page can change, and it still has only `created_at` (MEMORY D-222).
  - Note: The cleaned file also sets `letter_pages.file_key_version` to the current key version, in the same `UPDATE` as its new path. This `UPDATE` checks the old path too, because the change to a new encryption key can give the page another path at the same moment (T-349, MEMORY D-374)

- [ ] **T-135** · HEIC images
  - Part: backend
  - Done when: HEIC pages are decoded with pillow-heif and stored re-encoded; unit tests
  - Depends on: T-134
  - Read: SECURITY §8
  - Learn: Image formats from iPhones
  - Note: One package with T-134, and one function for all three image types (MEMORY D-213). Only the main image of a HEIC file is used. pi-heif is not used, because it is discontinued.
  - Note: Test also with one real HEIC photo from an iPhone without private content. The developer gives the photo for a local check; it never goes into the repository.
  - Note: In the same hand check with the real iPhone: the bottom bar of the user area stands above the home indicator (MEMORY K-116), a HEIC photo can be chosen and sent on `/upload` (T-239), and the cut dialog works with a finger: the corners, the sliders and the buttons (T-238)
  - Note: The new file sets `file_key_version` and checks the old path, as in the Note of T-134 (MEMORY D-374)

- [x] **T-136** **[Check K-12, K-14]** · ClamAV in the worker
  - Part: backend
  - Done when: Memory need and the signature update method are known; daemon or per-file scanning chosen; result in MEMORY.md
  - Depends on: T-124
  - Read: ARCHITECTURE §13.5; SECURITY §8
  - Learn: Running a virus scanner in a container
  - Note: Done on 2026-12-23. The daemon `clamd` in a service of its own, not in the worker; freshclam in a second service. Memory measured. Result in MEMORY D-214; K-14 closed, the ClamAV part of K-12 answered; the hosting is open (K-98).

- [x] **T-137** · ClamAV as its own service
  - Part: backend
  - Done when: ClamAV and signature updates run as their own services, not in the worker image; the scanner starts in Compose
  - Depends on: T-136, T-029
  - Read: SECURITY §8
  - Learn: Separate networks for containers
  - Note: Done on 2026-12-23. The image is in `server_side/clamav/`. `clamav` scans in an internal network, `clamav-updater` downloads the signatures; the CI job `docker` builds and starts the image. Two faults were found in real checks and corrected: a separate network hid only names, and clamd started with only one of the three signature files (MEMORY D-214).

- [x] **T-138** · Malware scanner adapter
  - Part: backend
  - Done when: Adapter and fake; the EICAR test file is detected; scanner unavailable → retry, never pass (fail closed); tests
  - Depends on: T-137
  - Read: SECURITY §8 step 6
  - Learn: Fail-closed security checks
  - Note: Done on 2026-12-23. `ClamdMalwareScannerAdapter` returns clean, infected or not fully scanned, or raises `MalwareScannerUnavailableError`, which is a `TemporaryError`. Nothing calls it yet; that is T-219. The EICAR text was tested by hand from memory with the real scanner and is in no file (MEMORY D-214).

- [x] **T-139** · One-time download tokens
  - Part: backend
  - Done when: `core/download_tokens.py` stores a token in Redis with path, file name, `inline` or `attachment` and 15 minutes lifetime; a token works once; tests
  - Depends on: T-079
  - Read: API_DESIGN §1.8; SECURITY §7
  - Learn: Short-lived, single-use tokens
  - Note: Done on 2026-12-23. `create_download_token` returns `download_url` and `expires_at`; Redis holds only the hash of the token. The caller checks the ownership first (MEMORY D-215)

- [x] **T-140** · `GET /api/v1/downloads/{download_token}`
  - Part: backend
  - Done when: Checks the token, decrypts the file and returns it whole with the headers of API_DESIGN §4.7; invalid → `404 download_token_invalid`; API tests
  - Depends on: T-139, T-131
  - Read: API_DESIGN §4.7; SECURITY §7
  - Learn: Streaming files from an API
  - Note: Inline responses send `frame-ancestors` with the frontend origin; attachment responses keep `'none'` (SECURITY §12, MEMORY D-059)
  - Note: Done on 2026-12-23, in the feature `features/downloads/`. The storage adapter is in the app state since this task (`get_storage_adapter`). Files are read with `read_encrypted_file` (MEMORY D-212). The download button of the PDF viewer in Chrome and Edge gets `404`; the solution is still open (MEMORY D-215)


### M09 LLM Integration

- [x] **T-141** **[Developer]** · Google Cloud project and Vertex AI
  - Part: other
  - Done when: A Google Cloud project with Vertex AI enabled, billing set, a service account with the needed role; credentials in `server_side/.env`
  - Depends on: T-014
  - Read: ARCHITECTURE §11; RAG §2
  - Learn: Cloud projects and service accounts
  - Note: Done on 2026-12-27, proven by real calls from the server container. Claude and its quota are not enabled yet (T-151, MEMORY K-01)

- [x] **T-142** **[Check K-01, K-02]** · Models and SDK on Vertex AI
  - Part: backend
  - Done when: The Gemini model for text and images, the embedding model, their EU locations and the Python SDK are confirmed with real calls; the planned Claude model is named and its proof is open (T-151); chosen models in MEMORY §4.1; the developer names the variables in `.env.example`
  - Depends on: T-141
  - Read: RAG §2; ARCHITECTURE §3
  - Learn: Model availability by region
  - Note: Check with a real call for each chosen model whether it accepts `temperature`. Some current models refuse a request that has it (MEMORY D-075)
  - Note: Check with real calls of the embedding model, because T-182 and T-183 were built without one: the limits (2,048 tokens for a text, 250 texts and 20,000 tokens for a request) and whether the title counts; that a too long text is refused and not cut with `autoTruncate` off; that the answer has the token count of each text; how many characters a token has in real German chunks, because our batches are planned for at least 2 (MEMORY D-079)
  - Note: Done on 2026-12-27: `gemini-3.8-flash` in `eu` and `gemini-embedding-001` in `europe-west4`. Gemini accepts `temperature`; Claude does not. The answer has one token count for the whole request, not one for each text; German chunks have at least 4.21 characters for a token; a text over 2,048 tokens is refused and not cut; the title counts (MEMORY D-339)

- [x] **T-143** · Table `transactions`
  - Part: backend
  - Done when: Migration and model with the number sequence and the delete-protection trigger; integration test
  - Depends on: T-074
  - Read: DATA_MODEL `transactions`, §5
  - Learn: Records that can never be deleted
  - Note: Done on 2026-12-23. The shared trigger function `reject_delete()` is ready for every table whose rows are never deleted. `letter_id` has no foreign key yet; T-212 adds it (MEMORY D-216)

- [x] **T-144** · Table `mcp_access_tokens`
  - Part: backend
  - Done when: Migration and model `McpAccessToken` in `features/mcp_access/models.py` (needed now because `token_usages` and `llm_tool_calls` refer to it); integration test
  - Depends on: T-073, T-038
  - Read: DATA_MODEL `mcp_access_tokens`, §3.11
  - Learn: Storing only a hash of a secret token
  - Note: Done on 2026-12-23. Only the table and the model: no service and no token creation yet. A row can be revoked, but never deleted (MEMORY D-216)

- [x] **T-145** · Table `token_usages`
  - Part: backend
  - Done when: Migration and model; integration test
  - Depends on: T-143, T-144
  - Read: DATA_MODEL `token_usages`
  - Learn: Measuring AI cost
  - Note: Done on 2026-12-23, with the new operation `translation`. The database checks which ids and which prompt version fit the operation. `knowledge_source_id` has no foreign key yet; T-167 adds it (MEMORY D-216)

- [x] **T-146** · Recording token usage
  - Part: backend
  - Done when: A service function stores provider, model, step, prompt version, tool round, tokens and fallback flag in the caller's transaction; tests
  - Depends on: T-145
  - Read: DATA_MODEL `token_usages`; RULES §6
  - Learn: Cost accounting per transaction
  - Note: Done on 2026-12-23. `record_token_usage` in `features/transactions/service.py` takes a `NewTokenUsage` and never commits. Nothing calls it yet. A rollback of the caller also removes the row; the open point is in T-219 (MEMORY D-216)

- [x] **T-147** · LLM provider interface
  - Part: backend
  - Done when: `integrations/llm/base.py` defines requests (text, images, JSON schema, temperature) and results (text, token counts); docstrings explain each part
  - Depends on: T-006
  - Read: ARCHITECTURE §8; RULES §6
  - Learn: What an LLM call contains: messages, temperature, tokens
  - Note: Done on 2026-12-24. `LlmProvider` has one method, `generate_answer`. A request has exactly one user message; T-159 adds the tool parts. An answer that is not complete is a result with an end reason, not an error (MEMORY D-075)

- [x] **T-148** · Fake LLM provider
  - Part: backend
  - Done when: `providers/fake.py` returns configured answers and token counts; tests
  - Depends on: T-147
  - Read: RULES §6
  - Learn: Testing AI code without a real model
  - Note: Done on 2026-12-24. The test gives the answers and errors in order; no answer left fails the test. No setting chooses the fake yet; T-152 decides that (MEMORY D-075)

- [x] **T-149** · Gemini provider: text
  - Part: backend
  - Done when: Text calls with JSON output, tools and timeout through Vertex AI; the real embedding provider; fixed results for every error and every end of an answer, without a word of the provider; only three modules import the package of Google; a manual smoke script (not in CI) gets answers from the dev project
  - Depends on: T-142, T-147
  - Read: RAG §2, §7.3
  - Learn: Calling a hosted LLM; structured JSON output
  - Note: The real embedding provider belongs here too: one class with `embed_texts` for the protocol `EmbeddingProvider` (`integrations/embeddings/base.py`), with `autoTruncate` always off. A temporary failure becomes `EmbeddingProviderUnavailableError`, a refused request `EmbeddingRequestRefusedError`, both without a text of the request. The smoke script checks the points of T-142 (MEMORY D-079)
  - Note: The vectors of the fake are worthless for a real search. A source now knows its model, so a run with the real model embeds it again, also with the same text (MEMORY D-331). PDF and text sources never run by themselves: run `reindex_all_sources` once after the change
  - Note: Done on 2026-12-27. The smoke script is `scripts/smoke_test_ai_models.py`; it costs money and refuses to run in CI. `reindex_all_sources` was not run, because `LLM_PROVIDER` in `.env` was not changed. Run it once after the developer has changed it (MEMORY D-340)

- [x] **T-150** · Gemini provider: images
  - Part: backend
  - Done when: Image parts (page images in order) in the same provider; manual smoke test with an invented letter of one page and one of 10 pages; the time for 10 pages is measured
  - Depends on: T-149
  - Read: RAG §7.7
  - Learn: Multimodal (vision) models
  - Note: Measure a real letter with 10 pages against `LLM_TIMEOUT_SECONDS` and correct the default of 60 seconds, which nobody has measured yet (MEMORY D-077)
  - Note: Done on 2026-12-27. Measured: 36 seconds for the reading of 10 full pages, about 71 seconds estimated for their translation. 60 seconds was too short, so the default is 180 now (MEMORY D-340)

- [ ] **T-151** · Claude provider
  - Part: backend
  - Done when: The Vertex AI Claude provider for text and images with the same interface; manual smoke test
  - Depends on: T-150, T-153
  - Read: RAG §2, §8.1; ARCHITECTURE §8, §11.1
  - Learn: Two providers behind one interface
  - Note: The retry and the fallback are ready (T-153). This task adds the value `vertex_claude` to `LLM_FALLBACK_PROVIDER`, the setting `LLM_FALLBACK_LOCATION` and the provider in `_build_provider` of `integrations/llm/client.py`. The fallback models already have settings (MEMORY D-342)
  - Note: For a model that does not accept `temperature` (result of T-142), the provider leaves the value out of its request; a test proves it (MEMORY D-075)
  - Note: `claude-sonnet-5-6` in `eu` refuses `temperature`. It is not proven yet: its one call ended with 429. Before this task the developer enables the model and its quota by hand; until then no call to it (MEMORY D-339, K-01)

- [x] **T-152** · LLM client: model selection
  - Part: backend
  - Done when: `integrations/llm/client.py` picks provider and model per step from settings and applies the timeout; unit tests with the fake
  - Depends on: T-148
  - Read: RAG §2, §11; RULES §6
  - Learn: Configuration-driven model choice
  - Note: Done on 2026-12-24. The vision model reads letters, the text model does every other step; a new step without a choice fails a test. All four settings are optional until T-149, and nothing calls the client yet. `LLM_PROVIDER=fake` is refused in production (MEMORY D-077)

- [x] **T-153** · LLM client: retry and fallback
  - Part: backend
  - Done when: At most one second try on the primary model, then the optional fallback, never more than three calls and with one time limit for all; then a clear error (`invalid_llm_output` or `llm_unavailable`); the result and the error hold every started call with its cost and the mark for the fallback; unit tests with the fake provider
  - Depends on: T-152
  - Read: RAG §2, §8.1; ARCHITECTURE §8
  - Learn: Retry and fallback strategies
  - Note: Done on 2026-12-27, before T-151. A step calls `generate_answer` with the function that reads its answer. Only the scripts with real calls use `send_single_request`. The three Notes below are solved by it (MEMORY D-342)
  - Note: Adds the settings of the fallback and the mark for the fallback in `LlmClientResult`. A call that ended by the time limit has no token counts, although it may have cost money; decide how this is handled (MEMORY D-077)
  - Note: There is no proven fallback model yet (T-151, MEMORY K-01). The provider makes one try and names an error as temporary or refused; only a temporary one is worth a second try (MEMORY D-340)
  - Note: With `LLM_TIMEOUT_SECONDS` = 180, one try, one retry and the fallback take up to 540 seconds for one model call. A task may take at most 1,800 seconds, so decide here whether a call that ended by the time limit gets a second try, or whether all tries together get one limit (MEMORY D-340)

- [x] **T-154** · Prompt file loading
  - Part: backend
  - Done when: Prompts are loaded from `integrations/llm/prompts/<step>_v<n>.md` by the configured version; missing file → clear error; unit tests
  - Depends on: T-147
  - Read: RAG §7.1
  - Learn: Versioned prompts
  - Note: Done on 2026-12-24. `load_prompt_file` takes the step and the version number. There is no real prompt file and no setting yet: each `PROMPT_VERSION_<STEP>` comes with the task that writes its prompt (MEMORY D-075)

- [x] **T-155** · Prompt building with data blocks
  - Part: backend
  - Done when: The user message is built from named blocks; `<` and `>` in untrusted text are escaped; unit tests including an injection example
  - Depends on: T-154
  - Read: RAG §7.2; SECURITY §10
  - Learn: Separating instructions from untrusted data
  - Note: Done on 2026-12-24. `build_user_message_text` joins the blocks of a step. A knowledge block can have no URL, because a source can have none. Text inside a page image cannot be escaped (SECURITY §10, MEMORY D-075)

- [ ] **T-156** **[Check K-23]** · Tool calling on Vertex AI
  - Part: backend
  - Done when: It is confirmed that the chosen Gemini and Claude models on Vertex AI support tool (function) calling and how tool definitions and tool results are passed in the current SDK; result in MEMORY.md
  - Depends on: T-142
  - Read: RAG §2; ARCHITECTURE §3, §13.5
  - Learn: What tool calling is: the model asks for a tool, our code runs it
  - Note: Check for each model: (1) does it need its own extra data back with the tool results, for example signatures of its thinking; (2) does it accept a JSON answer schema together with tools; (3) does it accept tools that may not be called, as in our last round; (4) which parts of a JSON schema does it refuse. If extra data is needed, T-161 and T-162 add a field for it, and the fallback model never gets the data of the other model (MEMORY D-076)

- [x] **T-157** · Table `llm_tool_calls`
  - Part: backend
  - Done when: Migration and model `LlmToolCall` with the `caller_type` check (`application` needs a transaction, `mcp_http` a token, `mcp_local` neither) and the trigger that rejects deleting rows younger than 1 year; integration tests
  - Depends on: T-143, T-144
  - Read: DATA_MODEL `llm_tool_calls`, §5
  - Learn: Check constraints that tie columns together
  - Note: Done on 2026-12-24. The table also refuses every update and a tool name that is not snake_case, so no text of a model fits into it (MEMORY D-217)

- [x] **T-158** · Recording tool calls
  - Part: backend
  - Done when: A transactions service function writes one `llm_tool_calls` row (tool name, round, success, error code, duration) and never tool input or results; tests
  - Depends on: T-157, T-146
  - Read: DATA_MODEL §3.4; SECURITY §10a.1; RULES §6a
  - Learn: Logging what happened without storing content
  - Note: Done on 2026-12-24 with `record_llm_tool_call` and `NewLlmToolCall`. The name of an unknown tool is text from the model, so it is never stored and never logged: the caller gives `None`, and the row gets the fixed value `unknown_tool` as `tool_name`, the same word as its `error_code` (MEMORY D-076, D-217)

- [x] **T-159** · LLM provider interface: tools
  - Part: backend
  - Done when: `integrations/llm/base.py` can send tool definitions, receive tool-call requests (name and input) and send tool results back; docstrings explain the message flow
  - Depends on: T-147
  - Read: ARCHITECTURE §7.11; RAG §7.2
  - Learn: How tool definitions, tool calls and tool results travel between our code and the model
  - Note: Done on 2026-12-24. After the user message a request has only pairs: tool calls of the model, then their results. In the last round the tools stay in the request, but `tool_calls_allowed` is `False`. No real provider sends tools yet; that comes with T-161 and T-162 (MEMORY D-076)

- [x] **T-160** · Fake LLM provider: scripted tool calls
  - Part: backend
  - Done when: The fake provider can be scripted to ask for tools in a given order and then answer; tests
  - Depends on: T-159, T-148
  - Read: ARCHITECTURE §8; RULES §6
  - Learn: Testing tool calling without a real model
  - Note: Done on 2026-12-24. The fake needed no change, so this task is only tests (MEMORY D-076)

- [x] **T-161** · Gemini provider: tool calls
  - Part: backend
  - Done when: The Gemini provider sends tool definitions and tool results and returns tool-call requests, also several calls in one answer and over two rounds, with unique call ids and unchanged signatures; the smoke script calls the two real tools of the authority recognition
  - Depends on: T-159, T-149
  - Read: RAG §2; ARCHITECTURE §7.11
  - Learn: The provider-specific shape of tool calls
  - Note: Done on 2026-12-27. Built with T-149, and its smoke run counts as the manual proof. Only one test was missing: two rounds with several calls each. T-156 stays open only for Claude (MEMORY D-342)
  - Note: When the provider gives no call id, our adapter makes one. It is unique in the whole request, also over earlier rounds; a test proves it (MEMORY D-076)
  - Note: Mostly built with T-149: definitions, results, calls, the call id and the signature of Gemini. The smoke script runs the authority recognition with its two tools, not a dummy tool. Check only what is still missing here (MEMORY D-340)

- [ ] **T-162** · Claude provider: tool calls
  - Part: backend
  - Done when: The Claude provider does the same with the same interface; manual smoke script
  - Depends on: T-161, T-151
  - Read: RAG §2; ARCHITECTURE §7.11
  - Learn: Keeping two providers behind one interface
  - Note: The rule for a missing call id is the same as in T-161: our adapter makes one that is unique in the whole request (MEMORY D-076)

- [x] **T-163** · Tool definition format
  - Part: backend
  - Done when: `integrations/llm/tools.py` defines the tool format: name, description, input schema `<ToolName>ToolInput` (unknown fields rejected) and the mark `public` or `user_scoped`; unit tests with a dummy tool
  - Depends on: T-159
  - Read: ARCHITECTURE §7.11; RAG §7.8; RULES §2, §6a
  - Learn: How a tool is described so that a model can use it
  - Note: Done on 2026-12-24, with `ToolScope`, `StepTools` and `run_tool`, the one function that checks scope and input and runs a tool. The result for the model stands in the new data block `tool_result` (MEMORY D-076)

- [x] **T-164** · Tool registry
  - Part: backend
  - Done when: `app/tool_registry.py` registers the tools from the features' `tools.py`, finds a handler by name, gives a step its tool list and gives the MCP server only `public` tools; unit tests with dummy tools
  - Depends on: T-163
  - Read: ARCHITECTURE §4.3, §7.11; RULES §6a
  - Learn: One tool, two exposures: the AI steps and MCP use the same handler
  - Note: Done on 2026-12-24. The registry is empty: each tool task adds its module to `TOOL_MODULES` and the tool name to its step in `TOOL_NAMES_BY_STEP`. The first one replaces the test that the registry is empty. No service imports the registry (MEMORY D-076)

- [x] **T-165** · Tool-calling loop
  - Part: backend
  - Done when: `integrations/llm/tool_calling.py` runs model call → tool calls with the caller's scope → results back → next round until a final answer; tokens recorded per round and every tool call recorded; unit tests with the fake provider
  - Depends on: T-164, T-160, T-153, T-158
  - Read: ARCHITECTURE §7.11; RAG §7.8; SECURITY §10a.1
  - Learn: The loop that turns a model's tool requests into real results
  - Note: Run every tool with `run_tool` and send `build_text_for_model()` of its result back. The service gets the `StepTools` from the Celery task. With the final answer the loop also returns which tools ran with success, so the chat service can set `preview_was_updated` (MEMORY D-076). Record each call with `record_llm_tool_call` and the duration of `run_tool`; as `tool_name` pass only the name of the `ToolDefinition`, never the name from the model. A test proves it: the model asks for an invented name in correct snake_case, and the row has `unknown_tool` and never this name (MEMORY D-217)
  - Note: No lock and no uncommitted transaction row while a tool runs. The search tool saves its tokens in a transaction of its own, and this row needs a lock on the transaction row; a caller that holds one gets an error after 5 seconds. So commit or end the own transaction before each round. The search tool records its own tokens; the loop must not record them again (MEMORY D-333)
  - Note: Done on 2026-12-27, together with T-166. `run_tool_calling_loop` runs the loop, and `TransactionToolLoopRecorder` in `features/transactions` saves its cost. The check of the final answer also gets the results of the successful tools, and the loop returns them. New column `token_usages.token_counts_complete` (MEMORY D-343)

- [x] **T-166** · Tool-calling loop: errors, round limit and fallback
  - Part: backend
  - Done when: Unknown tools and invalid input return error results (`unknown_tool`, `invalid_tool_input`); after `LLM_MAX_TOOL_ROUNDS` the model must answer without tools, otherwise `invalid_llm_output`; the loop continues on the fallback model when the primary fails in the middle; unit tests
  - Depends on: T-165
  - Read: ARCHITECTURE §7.11, §8, §11; RAG §8.1
  - Learn: Why a loop needs limits: cost and manipulated models
  - Note: `run_tool` already returns `invalid_tool_input` and `not_found`. This task adds only `unknown_tool` (when `StepTools.find_tool` finds nothing), the round limit and the fallback. The unknown name is text from the model: no log line, no error text and no row holds it. `llm_tool_calls` gets the fixed value from T-158 (MEMORY D-076)
  - Note: From T-153: `LlmClient` starts every round with the primary model again and removes the signatures of another model from the earlier calls. Decide here whether the loop stays on the fallback after a change, because Gemini can refuse a call of an earlier round that comes back without its signature. The time limit is for one round, so a loop needs its own. Every round gives its own list of paid calls, also in the final error (MEMORY D-342)
  - Note: Done on 2026-12-27. At most 9 paid model calls, 25 tools and 600 seconds in one loop; the loop stays on the fallback after its first answer. All numbers: ARCHITECTURE §7.11 (MEMORY D-343)

- [x] **T-465** · Version 2 of the prompts, tested with the real model
  - Part: backend
  - Done when: `_v2` files for explanation, translation, reply preview, reply chat and German letter; the German letter gets the open questions; an attachment that the preview does not have is invalid output; version 1 and 2 are compared with invented letters and fixed lists of errors; a version 2 is the default only where the numbers are better; unit tests
  - Depends on: T-150, T-248, T-253, T-262
  - Read: RAG §7.1–§7.6, §8.1, §8.3, §9; MEMORY K-124
  - Learn: Measuring a prompt with numbers, not with one good example
  - Note: Done on 2026-12-27 with leftovers of T-150, T-263 and T-287 (signs of the address, address at the end of a letter, API version `v1`). The comparison is `scripts/compare_prompt_versions.py`; it costs money and refuses to run in CI. Numbers and open points: MEMORY D-341, K-124


### M10 Knowledge Ingestion and Retrieval

- [x] **T-167** · Table `knowledge_sources`
  - Part: backend
  - Done when: Migration and model; integration test
  - Depends on: T-074
  - Read: DATA_MODEL `knowledge_sources`
  - Learn: Modelling data sources
  - Note: Also fill `knowledge_source_count` and `indexed_knowledge_source_count` of the admin authority view (API_DESIGN §5.2); until then T-114 returns `0` for both (MEMORY D-208).
  - Note: The migration also adds the foreign key `token_usages.knowledge_source_id` → `knowledge_sources.id` with `ON DELETE SET NULL`. The column and its index exist since T-145 (MEMORY D-216). A test deletes a source and checks that its usage rows stay.
  - Note: Done on 2026-12-24. The address of a source is saved only in ASCII form and only once per authority. The admin list gets the real counts with one query, through `source_count_service.py` (MEMORY D-218)

- [x] **T-168** · Table `knowledge_chunks`
  - Part: backend
  - Done when: Migration and model with the vector column, the generated German full-text column, HNSW and GIN indexes; integration test
  - Depends on: T-167
  - Read: DATA_MODEL `knowledge_chunks`, §6
  - Learn: pgvector columns and full-text indexes
  - Note: Done on 2026-12-24 with the new package `pgvector==0.5.1`. The database refuses a chunk with another authority than its source, and every change of a chunk. The dimension 768 is a constant, not a setting (MEMORY D-218)

- [x] **T-169** · Table `application_settings`
  - Part: backend
  - Done when: Migration and model; integration test
  - Depends on: T-038
  - Read: DATA_MODEL `application_settings`
  - Learn: Key-value settings
  - Note: Done on 2026-12-24. The table is empty: T-192 adds the interval, T-174 checks the value (MEMORY D-218)

- [x] **T-170** · Admin: list and read knowledge sources
  - Part: backend
  - Done when: `GET /admin/knowledge-sources` (filters, pagination) and `GET /admin/knowledge-sources/{id}`; API tests
  - Depends on: T-167, T-112, T-026
  - Read: API_DESIGN §5.3
  - Learn: List and detail endpoints
  - Note: Done on 2026-12-24. The list never loads the texts and counts the chunks of a page with one query. In the same package, the API and the worker load all table models at their start (MEMORY D-219)

- [x] **T-171** · Admin: create text and URL sources
  - Part: backend
  - Done when: `POST /admin/knowledge-sources` for `text` and `url` with audit entry; status `pending` (task enqueue added in T-185); API tests
  - Depends on: T-170
  - Read: API_DESIGN §5.3; PRD AD-02
  - Learn: Validating input that depends on a type field
  - Note: The database accepts a `source_url` only in ASCII form. The service first changes the address into this form (host in IDNA form and lowercase, path and query percent-encoded, no fragment) and only then checks for a double entry. An address that this authority already has gives `409 knowledge_source_url_exists` (API_DESIGN §5.3, MEMORY D-218)
  - Note: Done on 2026-12-24. The address form is `normalize_public_web_address` in `core/public_web_address.py`; it also refuses IP addresses and local names. The unique index finds a double address, without a check before (MEMORY D-219)

- [x] **T-172** · Admin: edit and delete sources
  - Part: backend
  - Done when: `PATCH` (any change → `pending`) and `DELETE` with audit entries; API tests
  - Depends on: T-171
  - Read: API_DESIGN §5.3; PRD AD-05
  - Learn: Edits that trigger reprocessing
  - Note: A new `source_url` goes through the same steps as in T-171: first the ASCII form, then the check for a double entry, with `409 knowledge_source_url_exists` (API_DESIGN §5.3, MEMORY D-218)
  - Note: A change from `failed` to `pending` must clear `error_code` in the same update, or the database refuses it (DATA_MODEL §3.3, MEMORY D-218)
  - Note: Done on 2026-12-24. A real change deletes the chunks and also empties `content_hash`, `next_crawl_at` and the start count. The same values write nothing. While a source is `processing`, a change gives `409 invalid_state`, but a delete works (MEMORY D-219)

- [x] **T-173** · Admin: PDF sources
  - Part: backend
  - Done when: `POST /admin/knowledge-sources/pdf-uploads` and `POST …/{id}/pdf-file` with the upload checks and storage in `sources` as they are, without encryption, through the helpers for public PDFs in `core/file_storage.py` (SECURITY §7, MEMORY D-212); API tests
  - Depends on: T-172, T-133, T-131
  - Read: API_DESIGN §5.3
  - Learn: Multipart uploads
  - Note: The same rules as in T-172 for a new file (row locked, `409 invalid_state`, chunks deleted, all indexing values reset) and for the audit entry. The entry never holds the content of the file, only its length and SHA-256 (DATA_MODEL §3.10, MEMORY D-219)
  - Note: Done on 2026-12-24. The limit is 500 pages (`knowledge_source_pdf_too_long`). A new file is stored before its row, and an old file is deleted after the commit, also for `DELETE` of T-172 (MEMORY D-220)

- [x] **T-174** · Admin: settings
  - Part: backend
  - Done when: `GET` and `PATCH /admin/settings` for the re-crawl interval (1–365) with audit entry; API tests
  - Depends on: T-169, T-112
  - Read: API_DESIGN §5.4
  - Learn: Global settings
  - Note: Done on 2026-12-24. T-186, T-188 and T-192 read the interval with `get_recrawl_interval_days` and the default with `RECRAWL_INTERVAL_DEFAULT_DAYS`, never with an own 30 (MEMORY D-219)

- [x] **T-175** · Crawler: robots.txt and page fetch
  - Part: backend
  - Done when: `integrations/crawler/` checks robots.txt and fetches a page with `CRAWLER_USER_AGENT` and timeout; `robots_disallowed`, `fetch_failed`; fake; tests with recorded responses
  - Depends on: T-006
  - Read: RAG §4 step 1
  - Learn: Polite crawling
  - Note: A normal host name can lead to an internal IP address. So the crawler checks every resolved IP address before it connects, and again for each redirect: only public addresses. It follows redirects only to `https`. T-171 checks only the text of the address (SECURITY §12, MEMORY D-219)
  - Note: Done on 2026-12-24. The crawler is a package, `integrations/crawler/`. It has an own reader for robots.txt, because `urllib.robotparser` decides some rules wrongly (MEMORY D-221)

- [x] **T-176** · Crawler: linked PDFs
  - Part: backend
  - Done when: Up to 10 PDFs linked from the page on the same domain are fetched; tests
  - Depends on: T-175
  - Read: RAG §4 step 1
  - Learn: Following links safely
  - Note: The address of a linked PDF follows the same rules as the address of a source: `normalize_public_web_address` first, then the IP check of T-175 (SECURITY §12, MEMORY D-219)
  - Note: Done on 2026-12-24. `crawl_page` gives the page and then each linked PDF, or a `SkippedLinkedPdf` with the reason (MEMORY D-221)

- [x] **T-177** · Text extraction from HTML
  - Part: backend
  - Done when: our own reader on lxml returns the main text with headings, without menus and footers; unit tests with invented pages in the structure of real ones
  - Depends on: T-006
  - Read: RAG §4 step 2
  - Learn: Boilerplate removal
  - Note: The crawler gives the page as bytes (at most 5 MB) and the charset of the header, which can be missing or wrong. A `<meta charset>` in the page is not read by the crawler. The page comes from outside: extraction needs a time limit and may never open a link (MEMORY D-221)
  - Note: Done on 2026-12-24: `extract_html_page` in `features/knowledge/html_extraction.py`. trafilatura is not used, because it lost rules on real pages (MEMORY D-078)

- [x] **T-178** · Text extraction from PDFs
  - Part: backend
  - Done when: pypdf returns text per page; no text layer → `no_text_layer`; unit tests
  - Depends on: T-006
  - Read: RAG §4 step 2
  - Learn: Text layers in PDFs
  - Note: A crawled PDF comes as bytes (at most 10 MB). The crawler has checked only that it starts with `%PDF-`; the other checks come in T-186, before this extraction reads it (MEMORY D-221)
  - Note: Give the text of each page as one list, with an empty string for a page without text. The functions exist already: `clean_pages`, then `build_blocks_from_pages`, which keeps the page numbers (MEMORY D-078)
  - Note: The first commit of this package fixes `clean_pages`, before anything uses it (MEMORY K-109). Decision (reviewer): a line with changing numbers is removed only when the numbers behave like a page counter, so they grow with the page, or when a number is the same on every page. In doubt the line stays, because a foreign line is better than a lost rule. The general test with random texts then also covers `clean_pages`
  - Note: Done on 2026-12-26: `extract_pdf_pages` in `features/knowledge/pdf_extraction.py`, with limits for the whole file; pypdf 7.4.2; `clean_pages` corrected (MEMORY D-079, K-97, K-109)

- [x] **T-179** · Text cleaning
  - Part: backend
  - Done when: Unicode and whitespace normalised, hyphenated words joined, repeated headers and page numbers removed, headings and `§` numbers kept; unit tests
  - Depends on: T-177, T-178
  - Read: RAG §4 step 3
  - Learn: Why clean text gives better retrieval
  - Note: Done on 2026-12-24, before T-178 (decision of the developer): `clean_blocks`, `clean_text` and `clean_pages` in `features/knowledge/text_cleaning.py` (MEMORY D-078)

- [x] **T-180** · Chunking: sections and units
  - Part: backend
  - Done when: `knowledge/text_chunking.py` splits text into sections at headings and into paragraphs; legal paragraphs and lists stay one unit; unit tests
  - Depends on: T-179
  - Read: RAG §5.1 steps 1–2
  - Learn: Structure-aware splitting
  - Note: Done on 2026-12-24. Plain text becomes blocks in `plain_text_blocks.py`; sections and units are in `text_chunking.py` (MEMORY D-078)

- [x] **T-181** · Chunking: sizes, overlap and header
  - Part: backend
  - Done when: Units are packed to ~500 tokens (max 800), overlap ~75, never across sections; chunk header built; unit tests of RAG §9.5
  - Depends on: T-180
  - Read: RAG §5.1–§5.3
  - Learn: Chunk size and overlap trade-offs
  - Note: The token count (characters ÷ 4) is rounded up, so it is never 0. The database refuses a chunk with 0 tokens (RAG §5.2, MEMORY D-218)
  - Note: Done on 2026-12-24: `build_chunks` and `build_chunk_header` in `text_chunking.py`, and the three settings (MEMORY D-078)
  - Note: Corrected on 2026-12-25: a heading without text is no longer lost (RAG §5.1, MEMORY K-108)

- [x] **T-182** · Embeddings for chunks
  - Part: backend
  - Done when: `knowledge/embedding.py` embeds chunks (`RETRIEVAL_DOCUMENT`, title) in batches within 250 texts and 20,000 tokens, `autoTruncate` off; tests with a fake
  - Depends on: T-142, T-147
  - Read: RAG §2
  - Learn: What an embedding is; batching limits
  - Note: The text of one embedding is `build_chunk_header(authority name, source title, section title)`, then the content of the chunk. A chunk has at most 1,900 estimated tokens by its setting, and the model takes 2,048, so about 148 are free for the header. Two title parts of 150 characters already need up to 76 of them. The estimate can be too low, so check what happens with a text over the limit (MEMORY D-078)
  - Note: Done on 2026-12-26, before T-142 (decision of the developer): `embed_chunks` in `features/knowledge/embedding.py` and the interface in `integrations/embeddings/base.py`, tested with the fake. The real provider is still missing, see the notes of T-142 and T-149 (MEMORY D-079)

- [x] **T-183** · Embeddings for queries
  - Part: backend
  - Done when: Query embeddings with `RETRIEVAL_QUERY`; a fake embedding for tests that gives similar vectors for similar text; tests
  - Depends on: T-182
  - Read: RAG §2, §6.1
  - Learn: Asymmetric retrieval: documents vs. queries
  - Note: Done on 2026-12-26: `embed_queries` and `FakeEmbeddingProvider`. The fake compares words and parts of words, not the meaning (MEMORY D-079)

- [x] **T-184** · Ingestion service
  - Part: backend
  - Done when: Extract → clean → change check (`content_hash`) → chunk → embed → store in one transaction; status `indexed` or `failed` with error code; ingestion tokens recorded; integration tests
  - Depends on: T-181, T-183, T-168, T-146
  - Read: RAG §4; DATA_MODEL §5
  - Learn: A complete ingestion pipeline
  - Note: Delete the old chunks of the source and write the new ones in one transaction. A chunk can never be updated (MEMORY D-218)
  - Note: Save `content_hash` and `last_indexed_at` before or together with the status `indexed`, in the same transaction as the chunks. The database refuses `indexed` without them (MEMORY D-218)
  - Note: An admin can delete a source while the worker reads it. The worker locks the row again before it saves, and saves nothing when the row is gone or not `processing` any more (MEMORY D-219)
  - Note: When an admin deletes a PDF source at this moment, its file can be gone before the worker reads it. When the row is gone too, this is no failure: the work ends quietly (MEMORY D-220)
  - Note: Order of the calls, in a thread. HTML: `extract_html_page`, `clean_blocks`. Text: `clean_text`, `build_blocks_from_text`. PDF: `clean_pages`, `build_blocks_from_pages`. Then for all `build_whole_text` and `build_chunks` (MEMORY D-078)
  - Note: `content_hash` is built from `build_whole_text`, which holds the headings too. A URL source with linked PDFs has several documents, so its hash needs all of them in a fixed order (MEMORY D-078)
  - Note: No chunks at all means `empty_content`, also when there are headings without text. Each chunk brings its `page_number`; `document_url` is the address of the linked PDF when the chunk comes from one (MEMORY D-078)
  - Note: Write a warning into the log when `kept_text_share` is below `MIN_EXPECTED_TEXT_SHARE` (0.8) or `character_count` below `MIN_EXPECTED_CHARACTERS` (500), only with the id of the source, the number and whether the page had a main part. On a page without a main part the menus count as visible text, so the warning can come without a real loss. `ExtractedPage` does not tell this yet: add a field for it in this task. It is no failure (RAG §4, MEMORY D-078)
  - Note: PDF: call `extract_pdf_pages` in a thread, then `clean_pages`. `PdfHasNoTextError` means `no_text_layer`. `PdfNotReadableError` means that the file is encrypted, damaged or over a limit, and a new try gives the same result: error code `pdf_not_readable`. T-184 and T-185 come in one package, and its migration adds this code together with `malware_detected`. The admin page needs a clear text for both codes (MEMORY D-079)
  - Note: Count the pages without text in a PDF that has text, for example scanned pages. When there are any, the log gets a warning with only the id of the source and the numbers. Check in the plan whether the admin page can show it too, for example "3 of 12 pages have no text", because an admin does not read the log (MEMORY D-079)
  - Note: A table that is written column by column loses its rows, so an amount can stand beside the wrong household size. The tables of the real seed PDFs are compared with the stored text before the launch (MEMORY K-119)
  - Note: Vectors: call `embed_chunks` before the transaction that stores the chunks. `EmbeddingProviderUnavailableError` is temporary, so the task tries again. `EmbeddingRequestRefusedError` and `EmbeddingAnswerInvalidError` mean `embedding_failed` for the whole source. When a later batch fails, the tokens of the earlier batches come with no result, so decide here whether their cost is recorded (MEMORY D-079)
  - Note: Done on 2026-12-26 in one package with T-185 and T-186: `index_source` in `features/knowledge/ingestion_service.py`, `document_reading.py`, and three counts of a source with a quiet line on the admin page (MEMORY D-330)

- [x] **T-185** · Task `index_knowledge_source`
  - Part: backend
  - Done when: PDF and text sources are ingested in the worker; the admin endpoints enqueue it after commit; safe to run twice; task tests
  - Depends on: T-184, T-127, T-036, T-173
  - Read: ARCHITECTURE §7.3; RULES §4.4
  - Learn: Connecting endpoints and background work
  - Note: `ingest_source` and `crawl_source` share `knowledge_sources.indexing_status`, so they are one task with one `BackgroundWorkKind`, which chooses its way by the source type (one task per status column, RULES §4.4, MEMORY D-274). The names in ARCHITECTURE §4.3 and §7.3, RAG and API_DESIGN are changed in this task.
  - Note: Send the task after the commit of `POST` and of a real change with `PATCH`; both only set `pending` until now. A source can be deleted or changed while the worker works on it, so the worker locks the row again before it saves, and saves nothing when the row is gone or not `processing` any more (MEMORY D-219)
  - Note: The upload of a PDF has no malware scan. This task scans the file with the adapter of T-138 before anything reads it, and fails closed: without a clean result the file is not read. The error code `malware_detected` for a source needs a migration of its CHECK. Send the task also after the commit of both PDF routes (SECURITY §8, MEMORY D-220)
  - Note: One package with T-184. The same migration adds the error code `pdf_not_readable` (`PdfNotReadableError`) together with `malware_detected`. The admin page needs a clear text for both codes (MEMORY D-079)
  - Note: Done on 2026-12-26: one task `index_knowledge_source` for all types of sources. It replaces the planned names `ingest_source` and `crawl_source` (MEMORY D-330)

- [x] **T-186** · Way for URL sources in `index_knowledge_source`
  - Part: backend
  - Done when: URL sources are crawled and ingested; `next_crawl_at` set from the interval; task tests
  - Depends on: T-185, T-176
  - Read: ARCHITECTURE §7.3; RAG §4
  - Learn: Crawling as a background job
  - Note: No task of its own: crawling is the way for URL sources inside the one task of T-185, because both use `knowledge_sources.indexing_status` (RULES §4.4, MEMORY D-274).
  - Note: A crawled PDF gets the same checks as an uploaded one before anything reads it: the checks of the PDF, the limit of 500 pages and the malware scan (SECURITY §8, MEMORY D-220, D-221)
  - Note: A crawl also gives skipped PDFs with their reason. When the reason is temporary (`reason.is_temporary`), the good chunks of this PDF from the last crawl must not be deleted only because of a short failure (MEMORY D-221)
  - Note: One crawl takes at most 10 minutes with all pauses (`MAX_CRAWL_SECONDS`), and the work between two documents counts too. The time limit of the task must be longer than the crawl, the scans and the embeddings together (ARCHITECTURE §7.9, MEMORY D-221)
  - Note: Extraction, cleaning and chunking of a hostile page of 5 MB took up to 27 seconds and 964 MB of memory, a normal page of this size 1.9 seconds and 136 MB. The memory limit of the worker must leave room for it with all its processes. A thread cannot be stopped from outside, so count this time into the limit of the task (MEMORY D-078)
  - Note: The text of a hostile PDF takes at most about 20 seconds and 725 MB of memory, then the extraction ends by itself with `PdfNotReadableError`. A normal PDF with 500 pages takes 1.2 seconds. Run it in a thread, one file after the other, and count 20 seconds for each of the 10 linked PDFs into the time limit. Decide in the plan what a linked PDF that cannot be read means for its source: skipped with a reason, as when its download fails (D-221), or the whole source fails (MEMORY D-079)
  - Note: Done on 2026-12-26: a linked PDF that cannot be used is skipped and counted, and a short failure keeps its old chunks (MEMORY D-330)

- [x] **T-187** · Daily job `delete_unused_source_files`
  - Part: backend
  - Done when: Every day, the files of the bucket `sources` that no source names are deleted, with a safety brake; task tests
  - Depends on: T-185
  - Read: ARCHITECTURE §7.3; SECURITY §7
  - Learn: Cleaning up storage
  - Note: Done on 2026-12-26 in one package with T-188, T-189 and T-190: one daily job covers a failed delete, a failed commit and a late upload, in place of the planned task `delete_source_files` for each file (MEMORY D-331)

- [x] **T-188** · Task `recrawl_due_sources`
  - Part: backend
  - Done when: Hourly in Beat; sets due URL sources to `pending` and enqueues `index_knowledge_source`; task tests
  - Depends on: T-186, T-125, T-174
  - Read: RAG §10; ARCHITECTURE §4
  - Learn: Periodic refresh of knowledge
  - Note: Done on 2026-12-26: at most 5 pages in one run, the oldest first. After a final failure the next try is in 1 day, but in 7 days when the run has used tokens or ended with `embedding_failed`. In the same package: `embedding_model` in the change check, an infected source loses its chunks, and a linked PDF is kept for at most 30 days (RAG §4, §10, MEMORY D-331)

- [x] **T-189** · Admin: re-index now
  - Part: backend
  - Done when: `POST /admin/knowledge-sources/{id}/reindex` (URL → crawl, others → ingest; `invalid_state` while processing); API tests
  - Depends on: T-186
  - Read: API_DESIGN §5.3; PRD AD-03
  - Learn: Manual triggers
  - Note: Done on 2026-12-26: it keeps the chunks and the hash, so unchanged content costs nothing; a source that waits already only gets its task again (MEMORY D-331)

- [x] **T-190** · Command `reindex_all_sources`
  - Part: backend
  - Done when: Sets all sources to `pending`; the worker re-indexes them; test
  - Depends on: T-189, T-027
  - Read: RAG §10
  - Learn: Rebuilding an index after a change
  - Note: Done on 2026-12-26: it clears `content_hash`, leaves out and counts the sources that are `processing`, needs no Redis and says that it costs money. It must not be used on a live system before letters have their own worker or queue (T-219). Old vectors stay out of the search by `embedding_model`, which T-195 builds (MEMORY D-331)

- [x] **T-191** **[Check K-36, K-37]** · Terms of use and robots.txt of the seed sites
  - Part: other
  - Done when: Terms of use and robots.txt of tk.de, arbeitsagentur.de, bmwsb.bund.de, gesetze-im-internet.de and verwaltung.bund.de are checked for crawling by a commercial product; results in MEMORY.md
  - Depends on: —
  - Read: RAG §3.2
  - Learn: Legal limits of crawling
  - Note: The robots.txt of tk.de and arbeitsagentur.de do not block our seed pages (read as a copy of 2026-12-22). The terms of use stay open (MEMORY K-36, K-37)
  - Note: `CRAWLER_USER_AGENT` needs a web address where the owner of a site can learn about our crawler and reach us. The domain does not exist yet, so this is decided before the launch
  - Note: Seen on 2026-12-24: robots.txt allows the crawler on all seven pages that were read (MEMORY D-078). The old Wohngeld address of bmwsb.bund.de answers 404; candidates are https://www.bmwsb.bund.de/DE/wohnen/wohngeld/wohngeld-plus/wohngeld-plus_node.html and https://www.bmwsb.bund.de/SharedDocs/faqs/DE/wohnen/wohngeld/wohngeld-faq-liste.html, so check their terms of use too
  - Note: Done on 2026-12-31. The result per site is in RAG §3.2 (our reading, not legal advice): gesetze-im-internet.de allowed; arbeitsagentur.de and bmwsb.bund.de not allowed without permission; tk.de and verwaltung.bund.de unclear. Both Wohngeld pages answer and have text without JavaScript (MEMORY D-279, K-36, K-37)

- [x] **T-192** · Seed sources of the six launch authorities and the re-crawl interval
  - Part: backend
  - Done when: The seed adds the sources of RAG §3.2 for all six authorities (`pending`) and `recrawl_interval_days = 30` only if missing: the pages of gesetze-im-internet.de as URL sources (crawl due now), all others as our own text blocks, each with the link to the official page and the date of reading; no address of another site is in the seed as a URL source, and a test checks this; locally the worker indexes them
  - Depends on: T-116, T-188, T-191
  - Read: DATA_MODEL §12; RAG §3.2
  - Learn: Bootstrapping a knowledge base
  - Note: The seeded sources are `pending`, so the job for stuck work starts them, not `recrawl_due_sources` (DATA_MODEL §12, MEMORY D-331)
  - Note: Seen on 2026-12-24 (MEMORY D-078): the Wohngeld address of bmwsb.bund.de in RAG §3.2 is dead, two candidates are in T-191. verwaltung.bund.de has almost no text without JavaScript, so its content comes as a text block or from another official page. The pages of tk.de about the Familienversicherung and the Krankengeld are overviews with short answers; the full answers are on sub pages, which need sources of their own. Check the whole seed list again before the launch. Solve MEMORY K-110 here: an authority that an admin has renamed is inserted again by the next seed, and its sources would come again too
  - Note: The two PDFs of the Familienkasse (Merkblatt Kindergeld, Merkblatt Kinderzuschlag) are encrypted with an empty password and stay refused (decided on 2026-12-26). Take their content from the official web pages of the Familienkasse, or as a text block when a page does not have it, and correct the list in RAG §3.2 (MEMORY D-079, K-118)
  - Note: Decided by the developer on 2026-12-31 (MEMORY D-279, RAG §3.2): the sources of the Jobcenter, the Agentur für Arbeit, the Familienkasse and the Wohngeldstelle become text blocks of our own. They are written from the facts and not copied, each with the link and the date of reading. tk.de and verwaltung.bund.de are unclear, so they are treated the same way until there is an answer. gesetze-im-internet.de may be crawled. This decision goes before the older Notes above where they speak of crawling these sites
  - Note: The developer asks arbeitsagentur.de and bmwsb.bund.de for permission by hand; the reviewer writes the texts. No crawl of these two sites without a written permission. With a permission, a text block can become a web page again
  - Note: To solve here: a text block has no `source_url` (DATA_MODEL §3.3), so the link and the date stand in its text, and the seed needs another natural key for it, for example the authority with the title. A text block is not read again by itself: plan how somebody checks it when the official page changes
  - Note: Done on 2026-12-31 (MEMORY D-391): 61 pages with one section each (63 since the free part of T-193), 21 texts of our own, the table `seed_records` with a fixed key for each entry, and the interval. MEMORY K-110 and K-118 are closed. The texts are written only from the pages of the law; the other sites were not opened. The last part of "Done when", the local indexing, is a part of T-193: here the indexing ran only in tests, with a fake for the embeddings

- [x] **T-193** **[Check K-28]** · Seed pages give enough text
  - Part: backend
  - Done when: Every seed source is `indexed` after a local crawl; sources that end `empty_content` are replaced by PDF or text sources (with approval); result in MEMORY.md
  - Depends on: T-192
  - Read: RAG §3.2, §4
  - Learn: Checking crawled content before relying on it
  - Note: Run the migration and the seed on the local database first; T-192 used only the TestDB. Then all 84 sources wait at once, and the job for stuck work sends at most 100 of them. Real embeddings cost money, so this waits for the reset of the spend cap and needs an approval of its own (MEMORY D-391)
  - Note: Every page was read once with our crawler on 2026-12-31, without the database: no redirect, no linked PDF, 1 to 6 chunks. Three pages have fewer than 500 characters, § 137 SGB III, § 66 EStG and § 355 AO. They are complete; the small share of kept text comes from the menus (MEMORY D-391)
  - Note: Check here with real vectors that typical questions find the right text at the first place. The tests of T-192 prove only the first three chunks of the full-text part (MEMORY D-391)
  - Note: The free part is done on 2027-01-01: two more pages (§ 48 SGB V, § 161 SGB III) and three texts with more facts (how long Krankengeld is paid, when the claim to Arbeitslosengeld ends, Kindergeld for EU citizens). The local run with the real model followed on the same day (MEMORY D-391, D-392)
  - Note: Check here too: a question about Kindergeld in the first three months in Germany must find our text before or together with the section § 62 EStG, and the answer must not state the exclusion as valid (MEMORY D-391)
  - Note: Done on 2027-01-01 (MEMORY D-392): all 84 sources are `indexed` in the local database, and both paid checks are met. MEMORY K-28 is closed
  - Note: The local sources can be searched only with `LLM_PROVIDER=vertex_gemini`, because the search takes only vectors of its own model. The normal worker must never run with the fake provider on this database: it would replace the vectors of the web pages at the next crawl by ones without a meaning (MEMORY D-392)

- [x] **T-194** · Search query validation
  - Part: backend
  - Done when: Digit sequences longer than 4 removed, empty queries dropped; unit tests
  - Depends on: T-006
  - Read: RAG §6.1 step 1
  - Learn: Keeping personal data out of search
  - Note: Done on 2026-12-24: `clean_search_queries` in `features/knowledge/search_query_cleaning.py`. It cannot find names or addresses (RAG §6.1, MEMORY D-220)

- [x] **T-195** · Retrieval: vector search
  - Part: backend
  - Done when: An exact search finds the nearest chunks by cosine distance, without the HNSW index, filtered by authority and searchable sources (RAG §6.1); no embedding call without a query or a searchable source; integration tests, also with many near chunks of another authority
  - Depends on: T-184, T-194
  - Read: RAG §6.1 steps 2, filter
  - Learn: Vector similarity search with pgvector
  - Note: With the filter on the authority, an HNSW index can return fewer rows than asked, because the filter runs after the index search. Test this with many chunks of another authority, and check the iterative scan of pgvector (`hnsw.iterative_scan`; the database has 0.8.2) (MEMORY D-218)
  - Note: Decided (MEMORY K-120, D-331): the search uses the chunks of a source when it has chunks, its `embedding_model` is the current model (`EmbeddingModel.full_name`), and for a URL source `last_indexed_at` is not older than the larger of 60 days and "re-crawl interval + 30 days" (named constants). The status alone never hides a source. An infected source needs no rule, because it has no chunks. Test: a source with vectors of another model, and one with an empty `embedding_model`, are never found. Also correct the docstring of `IndexingStatus` (`features/knowledge/constants.py`): it still says that the search uses only `INDEXED` sources

- [x] **T-196** · Retrieval: German full-text search
  - Part: backend
  - Done when: One matching word of a query is enough (German stems joined with OR), every sign is normal text, ranked by `ts_rank`, same filters; integration tests
  - Depends on: T-195
  - Read: RAG §6.1 step 3
  - Learn: Keyword search in Postgres

- [x] **T-197** · Retrieval: fusion and weak retrieval
  - Part: backend
  - Done when: `knowledge/retrieval.py` has one function `search_knowledge` for the pipeline and the tool: Reciprocal Rank Fusion, top 6, the same content only once, reading order per source, weak-retrieval rule (similarity and "no searchable source"), used tokens for the caller; unit tests of RAG §9.5 and a random test against a simple model
  - Depends on: T-196
  - Read: RAG §6.1 steps 4–6
  - Learn: Hybrid search and Reciprocal Rank Fusion

- [x] **T-198** · Tool `search_official_sources`
  - Part: backend
  - Done when: `features/knowledge/tools.py`: the only input is one query (at most 500 characters, a constant); the authority always comes from the scope (with a letter also a deactivated one, without a letter only an active one); at most `TOOL_SEARCH_RESULTS_LIMIT` (4) chunks, `found: false` for weak or no sources, errors stay errors; the tool records its tokens itself in a transaction of its own; a handler gets `ToolScope` with the payer and `ToolResources`; registered as `public` for the letter chat and the reply chat; query never stored or logged; unit and integration tests (MEMORY D-333)
  - Depends on: T-197, T-164
  - Read: RAG §6.3, §7.8; SECURITY §10a; ARCHITECTURE §11
  - Learn: Turning a search function into a tool the model can call

- [x] **T-199** · Frontend: admin source list
  - Part: frontend
  - Done when: Sources per authority with status, error code and dates; polling while `processing`; component tests
  - Depends on: T-119, T-170, T-057
  - Read: PRD AD-04; API_DESIGN §5.3; SCREENS S-18
  - Learn: Showing background status
  - Note: Use `usePollingQuery` (`lib/usePollingQuery.ts`); `getBackgroundStatuses` lists the `indexing_status` of every source on the page, so polling also runs while a source is `pending` (MEMORY D-147). Done: basic page `/admin/sources` with cards, two filters, pages and polling; `requestApi` can send query parameters and forms (MEMORY D-326)

- [x] **T-200** · Frontend: add and edit sources
  - Part: frontend
  - Done when: Forms for URL, text and PDF sources; edit title, text or URL; component tests
  - Depends on: T-199, T-173
  - Read: PRD AD-02, AD-05; SCREENS S-18
  - Learn: File inputs and conditional form fields
  - Note: A PDF has at most 10 MB and 500 pages; the code `knowledge_source_pdf_too_long` has its text in `messages/`. The text of `unsupported_file_type` also names pictures, which these routes refuse, so the form needs its own words (API_DESIGN §5.3, MEMORY D-220). Done: three forms, "Add source", "Edit" and "Replace file"; each sends one request (MEMORY D-326)

- [x] **T-201** · Frontend: source actions and settings
  - Part: frontend
  - Done when: Delete with confirmation, re-index, re-crawl interval setting; component tests
  - Depends on: T-200, T-189
  - Read: PRD AD-03, AD-05; API_DESIGN §5.4; SCREENS S-18
  - Learn: Confirmation for destructive actions
  - Note: The page `/admin/sources` exists since T-199 and T-200 (MEMORY D-326). The new buttons go into the card of `KnowledgeSourceList`. `useKnowledgeSourceMutations.ts` has the shared save (token, reload of both lists, 403 and 404), and `refreshKnowledgeSourceLists` reloads the authority list without taking the page away. The texts for `invalid_state` and `not_found` exist (`useKnowledgeSourceErrorText`). After a delete the button is gone, so the focus goes to the page title
  - Note: An admin must see the sources that have failed for a long time, because the old content of a URL source disappears from the search some time after its last good run (60 days or more, RAG §6.1, MEMORY K-120)
  - Note: The route for "re-index" exists (T-189): `POST /admin/knowledge-sources/{id}/reindex`, `409 invalid_state` while `processing` (API_DESIGN §5.3)
  - Note: Done: settings card, "Index again" and "Delete" in every card, and `searchable_until` in the API with a line in the card (MEMORY D-352). `components/ui/ConfirmDialog.tsx` is ready for letters, account and tokens


### M11 Plans, Trial and Limits

- [x] **T-202** · Tables `plans` and `plan_prices`
  - Part: backend
  - Done when: Migrations and models with the partial unique indexes (one active trial plan, one current price per plan); integration tests
  - Depends on: T-073
  - Read: DATA_MODEL `plans`, `plan_prices`, §5
  - Learn: Partial unique indexes
  - Note: Done on 2026-12-25: the price itself never changes, and no plan or price is ever deleted. The database does not check that a trial plan has no price row; the service must do it (MEMORY D-223)

- [x] **T-203** · Tables `subscriptions`, `invoices`, `stripe_events`
  - Part: backend
  - Done when: Migrations and models with checks and indexes; integration tests
  - Depends on: T-202
  - Read: DATA_MODEL `subscriptions`, `invoices`, `stripe_events`
  - Learn: Billing data model
  - Note: Done on 2026-12-25: a trial and a paid subscription are separate rows. The database does not check that `is_trial` fits the type of the plan; the service must do it (MEMORY D-223)

- [x] **T-204** · Seed plans and prices
  - Part: backend
  - Done when: The seed adds the free trial and the monthly plan with price (`stripe_sync_status = pending`) only if missing
  - Depends on: T-203, T-116
  - Read: DATA_MODEL §12
  - Learn: Extending seed data safely
  - Note: Done on 2026-12-25: a plan is found by its type, not by its name, and a lock stops two seeds from adding two paid plans (MEMORY D-223)

- [x] **T-205** · Trial start
  - Part: backend
  - Done when: `billing.service` starts the trial once per eligible account (not with `previous_user_id`); the hook from T-093 calls it; unit tests
  - Depends on: T-204, T-093
  - Read: ARCHITECTURE §7.6, §7.8; DATA_MODEL §5; PRD B-01
  - Learn: Cross-feature calls through services
  - Note: `is_trial` must fit the type of the plan: a trial row only with a `trial` plan. The database does not check this, so the service checks it and a test proves it (MEMORY D-223)
  - Note: Done on 2026-12-25: the trial and the completed profile are saved in one transaction. The command `start_missing_trials` gives a trial to complete accounts that got none (MEMORY D-224)

- [x] **T-206** · Read-only status and the Plan user level
  - Part: backend
  - Done when: Read-only is computed from subscriptions; the Plan user dependency uses it; `is_read_only` in `GET /me`; tests
  - Depends on: T-205, T-077
  - Read: API_DESIGN §2.2; PRD B-09
  - Learn: Deriving permissions from data
  - Note: Done on 2026-12-25: `billing.service` is the only place with the rule, and it checks the end of a trial itself. `past_due` is read-only (MEMORY D-224)

- [x] **T-207** · Monthly limit counting
  - Part: backend
  - Done when: Counts `started` and `completed` transactions per Europe/Berlin calendar month, in total or per authority (by `transactions.authority_id`); one check for the upload (total) and one for after recognition and authority changes (per authority); `failed` not counted; unit and integration tests
  - Depends on: T-143, T-202, T-046
  - Read: DATA_MODEL §5; PRD B-07–B-08, E-08
  - Learn: Counting with time zones
  - Note: Done on 2026-12-25: `check_total_monthly_limit`, `check_authority_monthly_limit` and `get_monthly_usage` in `transactions.service`. No route uses them yet (MEMORY D-224)

- [x] **T-208** · End of a trial
  - Part: backend
  - Done when: `expire_trials` runs daily in Beat; task tests
  - Depends on: T-205, T-125
  - Read: ARCHITECTURE §7.6
  - Learn: Daily business jobs
  - Note: Done on 2026-12-25: every day at 04:00 Berlin time. `send_trial_ending_emails` is not built here, because there is no email adapter yet: a run that only sets `trial_ending_email_sent_at` would mean that the user never gets the email. The whole job is in T-314 (MEMORY D-224)

- [x] **T-209** · `GET /billing/plans` and `GET /billing/subscription`
  - Part: backend
  - Done when: Plans with synced prices; current subscription and usage as in API_DESIGN §4.8; API tests
  - Depends on: T-207, T-206
  - Read: API_DESIGN §4.8
  - Learn: Composing a response from several services
  - Note: Use `get_current_subscription` of `billing.service` for the current subscription and `get_monthly_usage` of `transactions.service` for the numbers. Do not write the rules again (MEMORY D-224)
  - Note: Done on 2026-12-25: with the own price of the subscription, and with a `past_due` subscription for a read-only account (MEMORY D-226)

- [x] **T-210** · Frontend: plan and usage
  - Part: frontend
  - Done when: Subscription page with plan, remaining transactions and renewal date; component tests
  - Depends on: T-209, T-104
  - Read: PRD B-02; SCREENS S-09, S-15
  - Learn: Showing account state
  - Note: Done on 2026-12-25: the basic page `/subscription`, the usage card on the home page and the message after the profile completion (K-66). The plan cards, the payment and the invoices are in T-311 to T-313 (MEMORY D-327)

- [x] **T-211** · Frontend: read-only banner
  - Part: frontend
  - Done when: A banner and disabled AI actions when `is_read_only`; component tests
  - Depends on: T-210
  - Read: PRD B-09; API_DESIGN §2.2; SCREENS S-09
  - Learn: Reflecting permissions in the UI
  - Note: Done on 2026-12-25: the banner. There are no AI actions in the app yet, so the task that brings each action also builds its disabled state: T-237, T-239, T-241, T-274, T-275, T-276 and T-283 (MEMORY D-327)


### M12 Letters and Explanation

- [x] **T-212** · Table `letters`
  - Part: backend
  - Done when: Migration and model with all columns and checks, including `letter_kind` and the step `translating`; no recipient, file-reference or contact columns (MEMORY D-250); integration test
  - Depends on: T-143
  - Read: DATA_MODEL `letters`
  - Learn: One-to-one relation to transactions
  - Note: The migration also adds the foreign key `transactions.letter_id` → `letters.id` with `ON DELETE SET NULL`. The column and its unique constraint exist since T-143 (MEMORY D-216). A test deletes a letter and checks that its transaction and its usage rows stay.
  - Note: Done on 2026-12-25 with 13 checks, for example: an error code exactly when the letter is `failed`. The shared background work was tested on real rows of this table (MEMORY D-222)

- [x] **T-213** · Table `letter_pages`
  - Part: backend
  - Done when: Migration and model; integration test
  - Depends on: T-212
  - Read: DATA_MODEL `letter_pages`
  - Learn: One-to-many relations
  - Note: Done on 2026-12-25. `storage_path` is unique. The table has no trigger against updates, because T-219 replaces an image by its cleaned copy (MEMORY D-222)

- [x] **T-214** · Table `letter_explanations`
  - Part: backend
  - Done when: Migration and model; integration test
  - Depends on: T-212
  - Read: DATA_MODEL `letter_explanations`
  - Learn: Storing AI results
  - Note: Done on 2026-12-25. The database refuses an explanation with low confidence or without an official source when it is not marked as uncertain (MEMORY D-222)

- [x] **T-404** · Table `letter_header_versions`
  - Part: backend
  - Done when: Migration and model; unique `(letter_id, version_number)`; the pair `(letter_id, user_id)` refers to the letter; a trigger allows only `confirmed_at` from `NULL` on an `extracted` version, or the same header with a new key version; `DELETE` only with the letter; integration tests
  - Depends on: T-212
  - Read: DATA_MODEL `letter_header_versions`, §7, §8; MEMORY D-251
  - Learn: Append-only versions with a database trigger
  - Note: Done on 2026-12-26. A new key version in the first byte, the same length and no other change let only the re-encryption through (MEMORY D-334)

- [x] **T-407** · Table `letter_translations`
  - Part: backend
  - Done when: Migration and model (one row per letter, `CASCADE`); integration test
  - Depends on: T-212
  - Read: DATA_MODEL `letter_translations`
  - Learn: One-to-one tables for optional results
  - Note: Done on 2026-12-25. The id of the letter is the primary key, so a letter has at most one translation (MEMORY D-222)

- [x] **T-410** · Tables for cases and contact history
  - Part: backend
  - Done when: Migrations and models of `user_authority_cases` (unique HMAC key), `letter_cases`, `case_reference_numbers`, `case_contact_versions`; required setting `CASE_REFERENCE_HASH_KEY` with its checks; integration tests
  - Depends on: T-404
  - Read: DATA_MODEL §3.12, §4, §7, §8; SECURITY §5.6; ARCHITECTURE §11.1; MEMORY D-252
  - Learn: Matching encrypted values with a keyed hash
  - Note: Done on 2026-12-31 (MEMORY D-382). The database refuses a link between two users and a history row without its link. The new columns are part of the key change, and `delete_account` deletes the cases. Nothing writes the tables before T-411

- [x] **T-215** · `POST /letters`: request and checks
  - Part: backend
  - Done when: Multipart parsing (`pages` only, no authority), Plan user, upload rate limit, file checks, total monthly limit (`transaction_limit_reached`); nothing is stored yet on errors; no unencrypted page of a letter is ever written to a disk, also not to a temporary file, proven by a test; API tests for all error codes
  - Depends on: T-213, T-207, T-206, T-133, T-080
  - Read: API_DESIGN §4.5; PRD U-08
  - Learn: Validating multipart uploads
  - Note: Done on 2026-12-25: `app/core/uploaded_form.py` reads the form only into memory and only after the access checks and the rate limit, so a stranger cannot make the server read a body. The error answer has `file_position` (API_DESIGN §3.1, MEMORY D-225)
  - Note: Use `check_uploaded_files` of `app/core/uploaded_file_checks.py` in a thread. Its errors have the codes of API_DESIGN §4.5 and `file_position`, the place of the wrong file in the list, counted from 0 (more than 10 files: 10). The API answer does not have the position yet; this task decides how the frontend learns it (MEMORY D-213).
  - Note: **Must be solved here:** Starlette (1.10.0) writes an uploaded file of more than 1 MiB to a temporary file on the disk (`MultiPartParser.spool_max_size`). A letter page would then lie on a disk without encryption (SECURITY §5.2). Keep the files in memory, and prove it with a test (MEMORY D-220)
  - Note: FastAPI reads the whole form before the login and role checks run. So a stranger can make the server read a body. The protection is the limit of 30 MB per request and the general rate limit per IP address. Decide here whether this is enough for letters (MEMORY D-220)
  - Note: FastAPI silently takes the last value of a repeated field. The admin routes refuse it with `refuse_repeated_form_fields`; here only `pages` may repeat (MEMORY D-220)
  - Note: `check_total_monthly_limit` (T-207) holds a lock of the user until the end of the database transaction. So the check and the insert of T-216 are in one short transaction, and the slow file checks happen before it (MEMORY D-224)

- [x] **T-216** · `POST /letters`: create transaction and letter
  - Part: backend
  - Done when: Transaction (authority not yet known), letter and pages are created; pages stored encrypted; `process_letter` (empty task for now) enqueued after commit; `202` response; API tests
  - Depends on: T-215, T-131, T-036, T-123
  - Read: API_DESIGN §4.5; ARCHITECTURE §7.1 steps 1–6
  - Learn: Transactions spanning database and storage
  - Note: Done on 2026-12-25: the rows are saved before the files, so a stored file always has a row that names it. A failed upload deletes its files and its letter, and its transaction becomes `failed` (ARCHITECTURE §7.1, MEMORY D-225; known limit K-112)
  - Note: The storage is not part of the database transaction: a file that was uploaded before a rolled back transaction stays without a row. The caller deletes it when the transaction fails. An upload that ends at the time limit can be stored too, although it raised an error. This task decides how leftover files are found (MEMORY D-212)
  - Note: The storage adapter is already in the app state: use `get_storage_adapter` (T-140). Code that calls `create_download_token` checks the ownership of the file first (MEMORY D-215)
  - Note: Call `check_total_monthly_limit` and insert the transaction row in the same short database transaction, or two uploads at once can both take the last free place. No slow work, such as a file check, between them (MEMORY D-224)

- [x] **T-217** · `GET /letters`
  - Part: backend
  - Done when: Paginated history items as in API_DESIGN §4.5; API tests
  - Depends on: T-216, T-026
  - Read: API_DESIGN §4.5
  - Learn: List responses
  - Note: Done on 2026-12-25: `latest_version_number` is always `null` and `is_sent` always `false` until the reply table exists (T-247, MEMORY D-225)

- [x] **T-218** · `GET /letters/{letter_id}`
  - Part: backend
  - Done when: Detail response with `authority` (`null` until recognised), `authority_recognition_confidence`, `authority_changed_by_user_at` and explanation (`null` until ready); another user's letter → 404; API tests
  - Depends on: T-217
  - Read: API_DESIGN §4.5, §2.3
  - Learn: Nested response schemas
  - Note: Done on 2026-12-25: without the fields whose data nothing writes yet; each owning task has a note (`translation` T-408, `explanation` T-230, `explanation_chat` T-416, `is_header_confirmed` T-409, `can_change_authority` T-280) (MEMORY D-225)

- [x] **T-409** · Letter header API
  - Part: backend
  - Done when: `GET …/header`, `POST …/header/confirmation` (`409 header_already_confirmed`), `POST …/header/versions` (new confirmed version; deadlines copied unchanged from the version before, a sent `deadlines` → `422 validation_failed`); another user's letter → 404; letter not `ready` → `409 invalid_state`; API tests
  - Depends on: T-218, T-404
  - Read: API_DESIGN §4.5; PRD E-11, E-12
  - Learn: Versioned resources in a REST API
  - Note: Done on 2026-12-31: it needs only the table of T-404, because T-405 only writes version 1. A letter has at most 100 versions (`409 header_version_limit_reached`), and `GET /letters/{letter_id}` has `is_header_confirmed` (MEMORY D-383)
  - Note: `letters.letter_date` follows the current version (API_DESIGN §4.5), but only for an uploaded letter. A composed letter never has a value there, and a CHECK refuses one (DATA_MODEL §3.5, MEMORY D-222)
  - Note: Use the limits of `features/letters/constants.py`; the header of the AI uses the same ones, so a user can always save it again (API_DESIGN §1.12, MEMORY D-334)

- [x] **T-411** · Build cases from each confirmed header version
  - Part: backend
  - Done when: In one transaction the rows of the same letter are replaced, cases found or created by HMAC, the receiver never copied, composed letters skipped, cases without a link from an uploaded letter deleted (a composed-letter link never keeps a case); unit and integration tests, including "newest letter date wins", an old letter corrected later and a case with only a composed letter left
  - Depends on: T-409, T-410
  - Read: DATA_MODEL §3.12, §5; PRD C-01, C-02; MEMORY D-252
  - Learn: Rebuilding derived data in one transaction
  - Note: Done on 2026-12-31: `rebuild_cases_of_letter` in `features/cases/case_rebuild_service.py` builds everything that one letter gives. One lock for the cases of a user lets all changes run one after the other (MEMORY D-228, D-383). The export of the cases came with T-413
  - Note: The tables are there (T-410, MEMORY D-382). Build the hash only with `build_case_reference_lookup_hash`. Save in this order: case, link, history rows; a deleted link takes its history rows with it. A letter can have no date: `source_letter_date` is `NULL` then, and its rows come after all rows with a date. Leave out numbers of the kind `other`, and a contact without any value; the database refuses both. `encrypt` binds a value to the id of its row, so choose the id before the insert

- [x] **T-412** · Cases API
  - Part: backend
  - Done when: `GET /cases` (with `authority_id`) and `GET /cases/{case_id}` with newest contact, current numbers and history (`is_current`); another user's case → 404; API tests
  - Depends on: T-411
  - Read: API_DESIGN §4.4; PRD C-02, C-03
  - Learn: Reading current values from a history table
  - Note: Done on 2026-12-31: every number of the newest letter with a kind is current, not only one of them (API_DESIGN §4.4, MEMORY D-383)
  - Note: `source_letter_date` and `newest_letter_date` can be `null` (API_DESIGN §4.4). Sort with `DESC NULLS LAST`: plain `DESC` of Postgres puts `NULL` first, so an undated letter would become the current one. Test it (MEMORY D-382)

- [ ] **T-219** · `process_letter`: scanning step
  - Part: backend
  - Done when: Status `processing` / `scanning`; every page scanned and images re-encoded; infected → `failed` with `malware_detected`; task tests
  - Depends on: T-216, T-138, T-135
  - Read: ARCHITECTURE §7.1 step 7a
  - Learn: Multi-step tasks with status updates
  - Note: Before the launch, letters need their own worker process or their own queue. One crawl can hold one of the two worker processes for up to 28 minutes. The hourly job starts at most 5 web pages, but after `reindex_all_sources` up to 100 sources stand in the queue before the next letter. So the command must not be used on a live system before letters have their own worker or queue (MEMORY D-331, K-98)
  - Note: `process_letter` is now a placeholder in `features/letters/tasks.py`: it has its final name and argument, changes nothing and is not made with `create_background_task`. So all uploaded letters stay `queued`. This task replaces it and registers the kind of work; then the job for stuck work also sends the letters that wait since before (MEMORY D-225)
  - Note: A letter whose upload failed and could not be cleaned up stays `queued`, and one or more of its files are missing in the storage. This task ends such a letter with `internal_error`, not with a retry without end; its transaction then becomes `failed` and does not count (MEMORY D-225)
  - Note: A letter without `files_stored_at` has no complete files (T-461). While it is younger than `LONGEST_UPLOAD_DURATION`, its upload can still run, so the job for stuck work leaves it alone; an older one is ended as in the Note above. Exception: letters from before T-461 have no `files_stored_at` either, although they are complete. Decide here how they are told apart, for example by filling the column once in a migration (MEMORY D-227)
  - Note: The page `/letters` loads its list again every few seconds while a letter on it is `queued` or `processing`. Until this task all letters stay `queued`, so an open page does this all the time (T-240)
  - Note: The view of an original page trusts `is_letter_scanned` in `features/letters/service.py`: it reads from the status, the step and the error code whether all pages have passed the scan. If this task changes when a file counts as scanned, for example with a new step or error code, or a step `reading` before the end of the scan, it changes this function too (MEMORY D-226)
  - Note: Built with `create_background_task` (MEMORY D-273). `processing_step` is saved in its own short transaction on a second session, so the polling frontend sees it while the work runs. The work transaction must not write or lock the letter row before its end, else the second session waits for it. A final failure with a retryable code, `authority_not_supported` or `transaction_limit_reached` also sets `transactions.transaction_status` to `failed`, in the same transaction as the failure of the letter (API_DESIGN §4.5); the shared code gets a small extension point for this in this task.
  - Note: Open point, to decide before the code of this task: the work is one transaction, so a temporary error in a late step repeats all earlier AI steps and their cost. Decide whether finished steps are saved in between and skipped by the next start (MEMORY D-273). In both cases, child rows of the letter are written only at the end of the work or in short transactions of their own, because saving a child row locks the letter weakly until the commit, and a user who deletes the letter would wait for the AI work; a test deletes the letter while the work runs.
  - Note: A letter that nobody can read (`letter_unreadable`) is an expected failure: its last log line is a `WARNING`, so it sends no error report. Pass a function for this as `is_expected_failure` to `create_background_task` (MEMORY K-135)
  - Note: The scan uses `ClamdMalwareScannerAdapter` (T-138, MEMORY D-214). An infected file is deleted and the letter fails with `malware_detected`. The delays between the retries must together be longer than a restart and a reload of the scanner (measured: 7 s and 11 s) and than the first download of the signatures (23 s with a fast connection, minutes with a slow one). A file that is "not fully scanned" is handled like a refused file, never like a clean one; proposal: `letter_unreadable`, to be confirmed in this task.
  - Note: Open point, to decide in this task: `record_token_usage` (T-146) writes in the caller's transaction. When the work rolls back, the usage row is lost although the model call cost money. Decide how the cost of failed attempts is kept (MEMORY D-216). Since T-153 the result and the final error of `LlmClient` hold every started call (`calls`). `token_usages` takes one row for each and has `used_fallback`. A call without counts is saved with `token_counts_complete = false`, so it never looks free (built with T-165, MEMORY D-343).
  - Note: To decide before the first real letter: how paid calls are kept when the task is cancelled by its time limit, or when our own code fails after a paid call. The list `calls` is lost in both cases, also for the running round of a tool-calling loop. The finished rounds of a loop are saved already (MEMORY D-342, D-343)
  - Note: To decide before the first real letter: how the 12 and 18 paid calls of one step in the worst case get fewer, and the 36 and 54 of a step with a tool-calling loop. The proposal is the open point above: finished steps are saved and not paid again (MEMORY D-342, D-343)
  - Note: A model call that the time limit of the task cancels counts as possibly paid. Our code cannot show whether Google stops the work and the bill then. One test with a local server proves here that the connection is really closed when the task is cancelled (`app/worker/task_base.py`, `vertex_gemini.py`, `httpcore`)
  - Note: The shared background work changes only the status and the error code, so `processing_step` stays after the end. This task clears the step at the end of the work, and the API shows it only while the status is `processing`. No CHECK enforces this (MEMORY D-222)
  - Note: This task chooses the time limit of `process_letter`. The model calls alone need up to 1,680 seconds at the worst: reading, translation and explanation with 360 seconds each, all tries together, and the loop of the recognition with 600 seconds (T-153, T-166, MEMORY D-342, D-343), and 361 more for the vectors of the search. The scan comes on top. Allowed are at most 1,800 seconds (`MAXIMUM_TIMEOUT_SECONDS`), and Redis gives a message out again after 3,600 (`VISIBILITY_TIMEOUT_SECONDS`). Saving finished steps in between would solve it too. Normal is much less: all calls for 10 half-full pages took 112 seconds together, with the preview and the German letter (MEMORY D-340)
  - Note: `save_in_own_transaction` (`core/repeated_save.py`) can save a paid result here too: a short transaction of its own, and only the save is tried again, for up to 48 seconds. After it, the service releases the session of the work and ends the run with `WorkStopReason.RESULT_SAVED`. It needs a transaction of the work that holds no lock on a row, and a save that checks the status and `work_start_count` itself (MEMORY D-346)
  - Note: Every file that this task stores sets `letter_pages.file_key_version`, and the `UPDATE` of a path checks the old path (T-349, MEMORY D-374)
  - Note: The old broken uploads of the Notes above have rows without a file. The change to a new encryption key counts them as not readable, so the old key cannot be removed before this task has ended such letters and their rows of missing files are gone (MEMORY D-374)

- [ ] **T-220** · PDF pages to images
  - Part: backend
  - Done when: Uploaded PDF letters are rendered to page images with pypdfium2 in a thread; unit tests
  - Depends on: T-133
  - Read: RAG §7.7
  - Learn: Rendering PDFs
  - Note: The PDF is already checked (T-133), but the content of its pages was never unpacked. So this task limits the size in pixels, the time and the memory of each page itself (MEMORY D-213).

- [x] **T-221** · Prompt and schema: letter reading
  - Part: backend
  - Done when: `letter_reading_v1.md`, its request and `LetterReadingResult`; only a wrong form is invalid output, and an empty letter is not; optional setting `PROMPT_VERSION_LETTER_READING`; unit tests with the fake provider
  - Depends on: T-155
  - Read: RAG §7.3–§7.5
  - Learn: Writing a prompt with a strict JSON schema
  - Note: Done on 2026-12-26. No real model was called; T-150 and T-151 prove the schema, the limits and the prompt (MEMORY D-334)

- [x] **T-403** · Prompt and schema: letter header
  - Part: backend
  - Done when: `LetterReadingResult.header` (sender with department, officer, phone, email, address, all optional; receiver; `letter_date`; `deadlines[]` with quote; `reference_numbers[]` with kind, label and value) checked against the text and the limits of API_DESIGN §1.12; wrong values dropped and counted; unit tests with the fake provider
  - Depends on: T-221
  - Read: RAG §7.5; MEMORY D-250, D-251
  - Learn: Nested structured output
  - Note: Done on 2026-12-26 (MEMORY D-334)

- [ ] **T-222** · `process_letter`: reading step
  - Part: backend
  - Done when: Text and validated search queries are stored (encrypted); the header is stored by T-405; empty text → `letter_unreadable`; tokens recorded; task tests
  - Depends on: T-219, T-220, T-221, T-153, T-194
  - Read: RAG §6.1, §8.1; ARCHITECTURE §7.1 step 7a2
  - Learn: Turning model output into stored data
  - Note: Pass the queries of the model through `clean_search_queries` before they are stored or used. The result can be an empty list. It cannot find names or addresses, so the prompt must keep them out (RAG §6.1, MEMORY D-220)
  - Note: Decided (MEMORY D-332): this task limits the length of each query. The search itself refuses a too long query and never cuts it
  - Note: Use `build_letter_reading_request` and `read_letter_answer` (T-221). `LlmAnswerInvalidError` starts the retry and the fallback of RAG §8.1. `is_unreadable` means `letter_unreadable`, not invalid output. Only the first 50 deadlines and the first 50 reference numbers are checked, the rest count as dropped. The worst answer still needs about 6 seconds of computing time, so call the check in a thread (MEMORY D-334)

- [ ] **T-405** · Reading step stores header version 1
  - Part: backend
  - Done when: `process_letter` stores version 1 (`extracted`, not confirmed) and sets `letters.letter_date`; task tests
  - Depends on: T-222, T-403, T-404
  - Read: ARCHITECTURE §7.1; DATA_MODEL `letter_header_versions`
  - Learn: Keeping the AI result next to the user's corrections
  - Note: `build_stored_header` gives the header without `authority_name`; the name goes only to the recognition. The id of the version is part of the encryption, so create it before `encrypt_json_column_value`. The result counts `dropped_deadline_count` and `dropped_reference_number_count`: keep them for T-231, because the stored header does not show that something is missing (MEMORY D-334)
  - Note: Until this task a ready letter without a version gives `409 invalid_state` on all three header routes (T-409). Write the version with `encrypt_header` of `letters/current_header_service.py`. An unconfirmed version changes no case, so do not call the rebuild here (MEMORY D-383)

- [x] **T-406** · Prompt and schema: translation
  - Part: backend
  - Done when: `translation_v1.md`, its request and `LetterTranslationResult` (paragraphs, segments with `reference_value`); an invented number, too little Bengali, no text or a too long translation is invalid output, and a wrong mark only goes away; optional setting `PROMPT_VERSION_TRANSLATION`; unit tests with the fake provider
  - Depends on: T-155
  - Read: RAG §7.4, §7.5; MEMORY D-253
  - Learn: Marking exact values inside generated text
  - Note: Done on 2026-12-26. The input is only `letter_text`, the temperature 0.1 (RAG §7.3). No real model was called; T-150 and T-151 prove the schema, the limits and the prompt (MEMORY D-335)

- [ ] **T-408** · `process_letter`: translation step
  - Part: backend
  - Done when: Step `translating`; translation stored; the checks of T-406 connected; tokens `translation`; task tests
  - Depends on: T-405, T-406, T-407, T-153
  - Read: RAG §1, §7.5, §8.1
  - Learn: Guardrails for marked output
  - Note: `GET /letters/{letter_id}` does not have `translation` yet; this task adds it, `null` until this step is done (API_DESIGN §4.5, MEMORY D-225)
  - Note: Use `build_letter_translation_request` and `read_translation_answer` (T-406). The second one also turns `&lt;` and `&gt;` back. `LlmAnswerInvalidError` starts the retry and the fallback of RAG §8.1. The result has exactly the form that is stored. Call the check in a thread, because it searches the whole letter (MEMORY D-335)
  - Note: Open point, to decide in this task with the numbers of T-150 and T-151: the translation of the largest letter may need more than 64,000 output tokens and more than `LLM_TIMEOUT_SECONDS`. Then a long letter needs another way, for example a translation in parts (MEMORY D-335)
  - Note: Numbers of T-150: 11,479 characters needed 6,370 output tokens and 36 seconds. Calculated from this, the largest letter (60,000 characters) needs about 33,000 tokens, which fits, and more than 3 minutes (MEMORY D-340)

- [x] **T-223** · Tools `list_authorities` and `get_authority_details`
  - Part: backend
  - Done when: `features/authorities/tools.py`: active authorities with id, name, other names and description; details with title and address of the searchable sources (RAG §6.1), through the one filter of T-195 and without an import circle; inactive or unknown id → `not_found`; registered as `public` for the recognition; a test compares the output fields of all public tools with a fixed list; unit and integration tests (MEMORY D-333)
  - Depends on: T-164, T-074, T-167
  - Read: RAG §7.8; SECURITY §10a.1
  - Learn: Tools that only read public data

- [x] **T-224** · Prompt and schema: authority recognition
  - Part: backend
  - Done when: `authority_recognition_v1.md` with the tool rules, its request with the two tools and `AuthorityRecognitionResult` (`authority_id` or `null`, `confidence_level`, `reason`); an id outside the list, a missing `authority_id` and every answer without a look at the list are invalid output; optional setting `PROMPT_VERSION_AUTHORITY_RECOGNITION`; unit tests with the fake provider
  - Depends on: T-155, T-223
  - Read: RAG §7.1, §7.5, §7.8–§7.9
  - Learn: Writing a prompt that tells the model when to call which tool
  - Note: Done on 2026-12-26 (MEMORY D-335)

- [ ] **T-225** · `process_letter`: authority recognition
  - Part: backend
  - Done when: After reading, the tool-calling loop runs the recognition prompt with letter text and sender address; for an active authority, `recognised_authority_id`, `authority_id` and `authority_recognition_confidence` are stored; tokens recorded as `authority_recognition`; task tests
  - Depends on: T-224, T-166, T-222
  - Read: ARCHITECTURE §7.1 step 7a2; RAG §7.9; DATA_MODEL `letters`
  - Learn: Letting the model choose, and checking its choice
  - Note: Use `build_authority_recognition_request` and `read_authority_answer` (T-224). The caller collects the ids that `list_authorities` really returned in this run and gives them to the check, or `None` when the tool never ran or only gave an error. The confidence has a meaning only together with an authority. Never store or log the reason (MEMORY D-335)

- [ ] **T-226** · Authority recognition: no authority and invalid answers
  - Part: backend
  - Done when: `null` → letter `failed` with `authority_not_supported` (not retryable), transaction `failed`; an id that was not in the `list_authorities` result counts as invalid output (retry, fallback, `invalid_llm_output`); task tests
  - Depends on: T-225
  - Read: RAG §7.9, §8.1; API_DESIGN §3.4; PRD E-10
  - Learn: Never trusting a model's answer without checking it
  - Note: `read_authority_answer` (T-224) refuses an answer when the model never looked at the list, also `null`. So only a checked `null` may end the letter with `authority_not_supported` (MEMORY D-335)

- [ ] **T-227** · `process_letter`: per-authority limit
  - Part: backend
  - Done when: After recognition, plans with a per-authority limit are checked; reached → `failed` with `transaction_limit_reached`, transaction `failed` (not counted); task tests
  - Depends on: T-226, T-207
  - Read: DATA_MODEL §5; PRD B-07; API_DESIGN §3.4
  - Learn: Checking a limit when the needed information arrives later
  - Note: Call `check_authority_monthly_limit` and set `transactions.authority_id` in the same short database transaction, after the model call has ended (MEMORY D-224)
  - Note: Open point, to decide in this task: the check raises `AccountReadOnlyError` when the plan ends between the upload and the recognition. Decide what happens to this letter (MEMORY D-224)

- [x] **T-228** · Prompt and schema: explanation
  - Part: backend
  - Done when: `explanation_v1.md`, its request with zero or more knowledge blocks and `LetterExplanationResult`; the pure checks of RAG §8.1 for this step (deadline, due dates, source ids, confidence, limits); optional setting `PROMPT_VERSION_EXPLANATION`; unit tests with the fake provider
  - Depends on: T-155
  - Read: RAG §7.3–§7.5
  - Learn: Grounded answers with source ids
  - Note: Done on 2026-12-26. T-231 connects the checks (MEMORY D-335)

- [ ] **T-229** · `process_letter`: retrieval
  - Part: backend
  - Done when: Status step `analysing`; retrieval with the stored queries and the letter's authority; weak flag kept for the explanation; task tests
  - Depends on: T-222, T-197, T-227
  - Read: RAG §6.1
  - Learn: Where retrieval fits in the pipeline
  - Note: Use `search_knowledge` (T-195 – T-197, MEMORY D-332). It records no tokens: give it a `UsedTokens` object and record its tokens as `retrieval_query`, also when the search ends with an error; do not add `embedding_tokens` of the result, because these are the same tokens. Commit the step before the search and hold no lock: the search opens its own short transactions from a session factory and does not see rows that are not committed. A worker step has only a session, so this task gives it the session factory of the worker runtime; a tool gets the same factory in `ToolResources` (MEMORY D-333). A query over the limit of the embedding model ends with an error, so T-222 must limit the length of the stored queries

- [ ] **T-230** · `process_letter`: explanation
  - Part: backend
  - Done when: Explanation call with letter text and chunks; summary, actions, deadline, `reply_needed` with reason and sources stored; tokens recorded; status `ready`; the preview is started when a reply is needed; task tests
  - Depends on: T-229, T-228
  - Read: RAG §7; DATA_MODEL `letter_explanations`
  - Learn: Generation step of RAG
  - Note: When `reply_needed` is true, call `start_reply_preview` (`replies/reply_preview_start_service.py`) in the transaction that saves the explanation and `ready`, with the letter locked. When it is false, start nothing (MEMORY D-341). The task is sent only by `commit_and_run_after_commit_callbacks`. A transaction of `open_own_transaction` or `save_in_own_transaction` saves the row but **never sends the task**; then only the job for stuck work finds it after 15 minutes. Test that the task is really sent (T-250, MEMORY D-349)
  - Note: `GET /letters/{letter_id}` does not have `explanation` yet; this task adds it, `null` until the letter is ready (API_DESIGN §4.5, MEMORY D-225)
  - Note: Use `build_letter_explanation_request` and `read_explanation_answer` (T-228), the second one in a thread. Send no knowledge block when the search was weak. Give the check exactly the ids of the sent blocks, in their order. `LlmAnswerInvalidError` starts the retry and the fallback of RAG §8.1 (MEMORY D-335)
  - Note: Schedule the reminders in the transaction that saves the result, also without a deadline. First `users.service.lock_notification_settings(…, is_shared=True)`, before any write or lock of the letter in this transaction (lock order: user, letters, reminders), then save the result, then `notifications.service.update_reminders` with the valid deadline (`user_deadline`, otherwise `extracted_deadline`) and the locked days. The lock raises an error for a missing or deleted account (MEMORY D-228)
  - Note: Decided by the reviewer: when the account was deleted in the meantime, or the row of the user or the letter is gone, the task ends without a result. Nothing is written to the letter, no reminder is added, no retry and no fallback model; one INFO line without personal data. The tokens that were already used are still recorded where the rows allow it (MEMORY D-228)

- [ ] **T-231** · Guardrails for the explanation
  - Part: backend
  - Done when: The checks of RAG §8.1 (known source ids, deadline quote in the text, valid deadline date) and the uncertainty flag; unit tests for each rule
  - Depends on: T-230
  - Read: RAG §8.1–§8.2
  - Learn: Guardrails around LLM output
  - Note: The pure checks and their unit tests exist since T-228 (`check_explanation_answer`). This task connects them to the uncertainty flag and to the text that asks the user to check the letter (MEMORY D-335)
  - Note: The user is asked to check the letter when `is_deadline_dropped` of the explanation is true, or when the letter reading dropped a deadline (`dropped_deadline_count` above 0), also when the explanation itself has no deadline (RAG §8.1, MEMORY D-334, D-335). Decided: `dropped_due_date_count` above 0 shows the same request (MEMORY D-335)

- [ ] **T-232** · Explanation without official sources
  - Part: backend
  - Done when: When retrieval is weak, no chunks are sent, the model explains only the letter, and `official_sources_found = false` is stored; the detail response returns it; task and API tests
  - Depends on: T-231
  - Read: RAG §8.2; DATA_MODEL `letter_explanations`; PRD E-05
  - Learn: Being honest when the knowledge base has no answer

- [ ] **T-233** · Failed letters and retry
  - Part: backend
  - Done when: Retryable failures, `authority_not_supported` and `transaction_limit_reached` set the transaction to `failed`; `POST /letters/{id}/retry` only for retryable codes sets it back and restarts; `letter_not_retryable`; API and task tests
  - Depends on: T-231, T-232
  - Read: API_DESIGN §4.5, §3.4; DATA_MODEL §11
  - Learn: Recovering from failures fairly
  - Note: Open point, to decide in this task: a failed letter does not count. So a user can use the free place for another letter and then retry the failed one, and has one letter more than the plan allows. Decide whether the retry checks the limit again (PRD E-08, MEMORY D-224)

- [x] **T-234** · `DELETE /letters/{letter_id}`
  - Part: backend
  - Done when: Content deleted in any status; a running task stops quietly; `delete_pending_files`; transaction kept; API and task tests
  - Depends on: T-233 (brought forward by the reviewer: nothing here needs the retry)
  - Read: API_DESIGN §4.5; ARCHITECTURE §7.4
  - Learn: Safe deletion while work is running
  - Note: The rows of the reply disappear with the letter (`CASCADE`), but their files do not. Read the `pdf_storage_path` of all its reply documents, the draft and every version, before the rows are gone, and delete these files in the bucket `replies` (MEMORY D-336)
  - Note: The letter can be deleted while its upload still stores files. The upload looks for its letter again at the end, deletes all its files when the letter is gone and answers `404 not_found`. So the deletion here needs no lock against the upload (MEMORY D-225)
  - Note: The key of the upload is a column of the letter and disappears with it. An upload with this key after the deletion makes a new letter, which counts again. So the row must really be deleted here; a row that stays with its key would give back the deleted letter (MEMORY D-227)
  - Note: Call `end_all_exports_of_user` (`users/data_export_service.py`) in the same transaction, after the letter is deleted. Otherwise the letter lives on in an export for up to 7 days (PRD H-04, MEMORY D-371)
  - Note: Done on 2026-12-29 together with T-337 (MEMORY D-373). New feature `features/file_deletion` with the table `pending_file_deletions`, the task `delete_pending_files` and its hourly run; it replaces the planned `delete_letter_files`. The upload now locks the account before it saves its rows; the old Note "needs no lock against the upload" still holds for the letter. A new kind of file of a letter must be added in `_delete_locked_letters`. When T-222 and T-264 build the reading and the draft, each needs its own test that a deleted letter stops it quietly and keeps the tokens; only the reply chat could be tested today

- [x] **T-413** · Deletion and export of headers, translations and cases
  - Part: backend
  - Done when: Deleting a letter removes its versions, translation, chats, links and case rows and the cases left without a link from an uploaded letter; a composed letter of such a case keeps its header versions and loses only its `letter_cases` row; T-338 and T-340 cover the new tables; tests
  - Depends on: T-411, T-234
  - Read: DATA_MODEL §5; PRD H-04, H-05, H-06; MEMORY D-252
  - Learn: Deleting derived data with its source
  - Note: The header versions and the translation of a letter are in the data export since T-340 (MEMORY D-371)
  - Note: Done on 2026-12-31: the deletion of a letter also deletes the cases without an uploaded letter, in the same transaction and under the lock of the cases. The export has the cases in `cases.json`, without ids, and no case table is left out any more (MEMORY D-383)

- [x] **T-235** · Original page view
  - Part: backend
  - Done when: `POST /letters/{id}/pages/{page_id}/download-token` (inline); API test
  - Depends on: T-218, T-140
  - Read: API_DESIGN §4.5, §1.8
  - Learn: Reusing the download-token mechanism
  - Note: `create_download_token` does not check the ownership; this endpoint checks it first (MEMORY D-215)
  - Note: Done on 2026-12-25: only pages whose malware scan is proven by the state of the letter, and no HEIC page (MEMORY D-226)

- [x] **T-236** · `PATCH /letters/{letter_id}`
  - Part: backend
  - Done when: Correct `user_deadline`; reminder rescheduling wired in T-317; API tests
  - Depends on: T-218
  - Read: API_DESIGN §4.5; PRD E-07, R-03
  - Learn: Partial updates
  - Note: Done on 2026-12-25: without the reminders, which come with T-317 (MEMORY D-226)

- [x] **T-458** · Frontend: user-area navigation
  - Part: frontend
  - Done when: A basic navigation on every page of the user area with links only to the routes that exist (Home, Subscription, Profile), the current page marked, usable by keyboard and at 375 px; K-83 is done in the same package, because it is the next one with visual changes in shared parts; the visual baselines of the changed pages are new; component and E2E tests
  - Depends on: T-211
  - Read: SCREENS §2.1; UI_DESIGN §7; MEMORY K-67, K-83, D-327
  - Learn: A navigation that grows with the app
  - Note: Done on 2026-12-25 (MEMORY D-328): a bar under the header from 768 px and a bottom bar below it, in place of the sidebar of SCREENS §2.1, which waits for the final design round; with K-83 and an own document title for every page. A task that builds a new page adds its item to `userNavigationItems` (T-237, T-240, T-322)

- [x] **T-237** · Frontend: add pages
  - Part: frontend
  - Done when: Add pages by camera, file picker or drag and drop (no authority selection); page list with "up", "down" and "remove"; component tests
  - Depends on: T-211, T-216, T-458
  - Read: PRD U-01–U-04, U-08; SCREENS S-10
  - Learn: File inputs and camera capture in the browser
  - Note: For a read-only account (`is_read_only` of `GET /me`) the way to a new letter is disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327). Add the item "New letter" to `userNavigationItems` (`client_side/features/users/user-navigation.ts`, MEMORY D-328)
  - Note: Done on 2026-12-25 as a basic page, with T-239 (MEMORY D-329). "Remove" and the buttons "up" and "down" came here from T-238

- [x] **T-238** · Frontend: edit pages
  - Part: frontend
  - Done when: Rotate and crop a photo, take it again, and reorder the pages by dragging; component tests
  - Depends on: T-239
  - Read: PRD U-04–U-06; SCREENS S-10; MEMORY D-329
  - Learn: Image editing with canvas
  - Note: Comes after T-239 since 2026-12-25 (decision of the reviewer), so that the page works from the first day. "Remove", "up" and "down" are built in T-237. The files and their order are in `letter-upload-store.ts`; a photo is drawn in `letter-picture-drawing.ts`
  - Note: Done on 2026-12-26 (MEMORY D-350): rotate, cut, take again, choose another file and dragging. An edited photo that cannot be drawn is never sent

- [x] **T-239** · Frontend: compress and submit
  - Part: frontend
  - Done when: HEIC handling, image compression, size and page checks, submit with progress, limit and read-only messages; component tests
  - Depends on: T-237
  - Read: PRD U-07, U-09; API_DESIGN §4.5; SCREENS S-10
  - Learn: Client-side compression and upload progress
  - Note: For a read-only account (`is_read_only` of `GET /me`) the submit button is disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327)
  - Note: Chrome shows an early answer of the server only after it has sent the whole body, or after the connection is closed. So the page needs its own time limit for an upload and must not wait only for the answer of the server (MEMORY D-226)
  - Note: Done on 2026-12-25 (MEMORY D-329): sending with progress, own time limits and the check after an unknown result. Open: a browser can send an upload a second time by itself (MEMORY K-115); T-461 solves it

- [x] **T-461** · Backend and frontend: one click makes one letter
  - Part: backend
  - Done when: One click on "Send" gives at most one letter, also when the browser sends the upload twice. The page creates one random key and sends it with the upload. After "not arrived" or an unknown result, the next click with the same files in the same order uses the same key again; only a changed list, an arrived letter or a logout gives a new key. A refusal keeps it, because the server stores nothing under a refused key. The server stores the key per user: the same key of the same user returns the letter that already exists, creates no second letter, stores no second set of files and does not count for the monthly limit again; the same key of another user has no effect on the first user. Two requests with the same key at the same time also give only one letter, enforced by the database and not only by a check in the code. Tests for each of these rules, and one for a letter that reaches the list only after the last look
  - Depends on: T-239
  - Read: MEMORY K-115, D-225, D-226, D-329; API_DESIGN §1.9, §4.5; DATA_MODEL §5; PRD B-07; SECURITY §8, §11
  - Learn: Requests that are safe to send twice (idempotency)
  - Note: High risk; must be done before the launch
  - Note: Decided: the key is a column of the letter, so it lives as long as the letter and is deleted with it, also when the account is deleted
  - Note: Done on 2026-12-26 (MEMORY D-227). Known limits there: a changed list after "not arrived", and dead uploads that count until T-219
  - Note: Checked: the look after a lost connection now asks with the key. It is simpler, and a letter from another device is never taken for this one

- [x] **T-240** · Frontend: letter history
  - Part: frontend
  - Done when: List with status, deadline and reply state; pagination; component tests
  - Depends on: T-239, T-217
  - Read: PRD H-01; SCREENS S-11
  - Learn: Paginated lists
  - Note: Add the item "Letters" to `userNavigationItems` (`client_side/features/users/user-navigation.ts`); it is then also marked on `/letters/[id]` (MEMORY D-328)
  - Note: Done on 2026-12-26 as a basic page with cards (MEMORY D-350)

- [ ] **T-241** · Frontend: processing status
  - Part: frontend
  - Done when: Polling with step display (scanning, reading, analysing); failure message; retry button for retryable failures; for `authority_not_supported` a message that the authority is not supported (the button to pick one comes in T-283); component tests
  - Depends on: T-240, T-233, T-057
  - Read: API_DESIGN §1.7, §4.5; PRD E-08; SCREENS S-12
  - Learn: Progress feedback for slow work
  - Note: For a read-only account (`is_read_only` of `GET /me`) the retry button is disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327)
  - Note: This is the first S-12 frontend task. It starts only after the developer approved the S-12 sketch and the arrangement is in SCREENS S-12 (MEMORY D-320)
  - Note: Use `usePollingQuery` with `getBackgroundStatuses: (letter) => [letter.processing_status]`. After a retry, put the `202` letter into the cache with `setQueryData`; polling then starts again by itself (MEMORY D-147).
  - Note: Replaces the success part of `/upload` (`LetterArrivedCard.tsx`, only the letter number and a button for the next letter) with the way to the letter page. After a lost connection the new letter is known only from `GET /letters`; its `id` must then go into the state of `letter-upload-store.ts` too (MEMORY D-329)
  - Note: The cards of `/letters` (`LetterHistoryList.tsx`) have no link, because S-12 does not exist yet. This task adds the link from each card to its letter (MEMORY D-350)

- [ ] **T-462** · Frontend: letter cards of the home page
  - Part: frontend
  - Done when: The home page shows the cards "Nearest deadline", "Reply still open" and "Recent letters" of SCREENS S-09, each with links to the letters, an empty state, and an error that does not block the other cards; component tests
  - Depends on: T-241
  - Read: PRD E-07, H-01; SCREENS S-09, §9 SC-O2; API_DESIGN §4.5; MEMORY D-350
  - Learn: Several views of the same data
  - Note: Use `DeadlineBadge` (`features/letters/components/`). `GET /letters` has no filter and no order by deadline (SCREENS §9 SC-O2); decide first how the two upper cards get their letters
  - Note: In the same package (decision of the developer): when the browser knows that it is offline, the upload page sends nothing and says so at once, instead of "We do not know whether the letter arrived" after about 10 seconds

- [ ] **T-242** · Frontend: explanation
  - Part: frontend
  - Done when: Recognised authority on top (with the check note when confidence is low), deadline, summary, actions, reply needed with reason, sources ("source updated"), the fixed "nothing found" sentence when `official_sources_found` is false, uncertainty message with contact, disclaimer; component tests
  - Depends on: T-241
  - Read: PRD E-01–E-06, E-09, §10; RAG §8.2; API_DESIGN §4.5; SCREENS S-12
  - Learn: Displaying AI results honestly
  - Note: On the home page (S-09, "My authorities"), make the text "From the letter of …" a link to this letter; `source_letter_id` is already in the answer (`SourceLetter` in `CaseDetailPanel.tsx`, MEMORY D-357)

- [ ] **T-243** · Frontend: deadline correction
  - Part: frontend
  - Done when: Edit deadline (and remove the correction); component tests
  - Depends on: T-242, T-236
  - Read: PRD E-07, R-03; SCREENS S-12
  - Learn: Inline editing

- [ ] **T-244** · Frontend: original pages and delete
  - Part: frontend
  - Done when: View original pages; delete letter content with confirmation; component tests
  - Depends on: T-242, T-235, T-234
  - Read: PRD H-02, H-04; SCREENS S-12
  - Learn: Viewing protected files
  - Note: Plan for a PDF in a frame: `#toolbar=0`, an own download button and a link "open in a new tab" on every screen size; each action asks for its own new token. Open points: MEMORY D-215. A deleted letter can change or end a case: refresh the cases then (invalidate `casesQueryKey`, MEMORY D-357)

- [ ] **T-414** · Frontend: header box
  - Part: frontend
  - Done when: Box above the translation with the current header or "not confirmed yet", Confirm and Edit; Edit turns the same box into a prefilled form (reference rows can be added and removed; deadlines read-only with a link to the deadline correction, E-07); Save saves at once; corrections later; earlier versions listed; component tests
  - Depends on: T-242, T-409
  - Read: PRD E-11, E-12; SCREENS S-12a; API_DESIGN §4.5
  - Learn: Read view and edit form in the same place
  - Note: Add the texts for `header_already_confirmed` and `header_version_limit_reached`. Send every field of the header; an empty input is `null`, never an empty text. Do not send `deadlines`. A correction is allowed before the first confirmation, and then no confirmation is needed any more (API_DESIGN §1.12, §4.5, MEMORY D-383). A confirmed or corrected header changes the cases: refresh them then (invalidate `casesQueryKey`, MEMORY D-357)

- [ ] **T-415** · Frontend: translation with bold reference numbers
  - Part: frontend
  - Done when: Translation below the header box, `lang="bn"`; segments with `reference_value` in `<strong>`; component tests
  - Depends on: T-414, T-408
  - Read: PRD E-13; SCREENS S-12a; API_DESIGN §4.5
  - Learn: Rendering structured text safely


### M13 Reply

- [x] **T-245** · Table `reply_previews`
  - Part: backend
  - Done when: Migration and model; text and open questions exactly when the status is `ready`; `text_changed_at` exactly with the text, for the outdated draft; integration tests
  - Depends on: T-212
  - Read: DATA_MODEL `reply_previews`; MEMORY D-336
  - Learn: One preview per letter
  - Note: Done on 2026-12-26 with 6 checks (MEMORY D-336)

- [x] **T-246** · Table `letter_chat_messages`
  - Part: backend
  - Done when: Migration and model with `chat_kind` (`explanation`, `reply`); `message_sequence` from the database orders the messages; checks for user messages and answers; a partial unique index allows one open answer per letter and chat; integration tests, also with two sessions at the same moment
  - Depends on: T-245
  - Read: DATA_MODEL `letter_chat_messages`; MEMORY D-254, D-336
  - Learn: Storing a conversation
  - Note: Done on 2026-12-26 with 14 checks (MEMORY D-336)

- [x] **T-247** · Table `reply_documents`
  - Part: backend
  - Done when: Migration and model with the partial unique index (one draft), checks, and two triggers: a locked version changes only by its use or by a new key for text and PDF path together, and it is deleted only with its letter; the letter history shows the newest version and whether exactly it is sent; integration and API tests
  - Depends on: T-245
  - Read: DATA_MODEL `reply_documents`, §5, §9, §11; MEMORY D-336
  - Learn: Protecting finished records with triggers
  - Note: Done on 2026-12-26 with 18 checks. The open point about `pdf_storage_path` is closed: a new path needs a new key of the text in the same update, and the same folder. The history reads both values with one query for the whole page (MEMORY D-336)

- [x] **T-248** · Prompt and schema: reply preview
  - Part: backend
  - Done when: `reply_preview_v1.md`; request with letter text, explanation and knowledge; `ReplyPreviewResult` with the checks of RAG §8.1 (Bengali, length, at most 10 open questions); one shared function for the rules of a preview text; setting `PROMPT_VERSION_REPLY_PREVIEW`; unit tests with the fake
  - Depends on: T-155
  - Read: RAG §7.3–§7.5
  - Learn: Prompts that build on earlier results
  - Note: Done on 2026-12-26 with T-253 and T-262 (MEMORY D-337)

- [x] **T-249** · Reusing the explanation's chunks
  - Part: backend
  - Done when: Later steps load the chunks from `source_references`; if one is missing, retrieval runs again with the stored queries; unit tests
  - Depends on: T-231
  - Read: RAG §6.2
  - Learn: Keeping RAG answers consistent over time
  - Note: `load_knowledge_blocks` (`knowledge/knowledge_block_service.py`) gives the chunks of `source_references` that still exist, in their order. The chat leaves out a missing one, because it has the search tool. This task adds the new search for the preview and the German letter, and uses the same function (MEMORY D-345)
  - Note: Done on 2026-12-29 before T-231, with T-250 and T-252 (MEMORY D-349). The German letter (T-264) calls `get_reply_sources` (`replies/reply_sources_service.py`) and gives it the chunks of `load_knowledge_blocks`

- [x] **T-250** · Task `create_reply_preview`
  - Part: backend
  - Done when: Creates the Bengali preview with open questions; one service function starts it in the transaction of the caller (T-230 calls it when a reply is needed); tokens recorded; task tests
  - Depends on: T-247, T-248, T-249
  - Read: ARCHITECTURE §7.2 step 1; RAG §7.3
  - Learn: Chaining background tasks
  - Note: Register the `BackgroundWorkKind` of `reply_previews`. The service function saves text, open questions, `text_changed_at` and the status `ready` in one `UPDATE`; the checks refuse a text before `ready`. No open question is an encrypted empty list, not `NULL`. `text_changed_at` is set only when the content changes, never with a new key (MEMORY D-336)
  - Note: Use `build_explanation_block`, `build_reply_preview_request` and `read_reply_preview_answer`. The deadline of the block is the one of the user, else the one of the AI. A letter without a letter text has no such step (MEMORY D-337)
  - Note: The real model claimed things that the user had not said, for example that papers are attached and a form is signed (MEMORY D-340). Version 2 of the prompt had no such claim in 35 previews, so this part of K-124 is closed (T-465, MEMORY D-341).
  - Note: When `reply_needed` is false, for example for a refusal, the app does not offer a preview by itself: `process_letter` enqueues no preview, and the user starts it with his own wish (`POST /letters/{letter_id}/reply/preview`, SCREENS S-12 "Prepare a reply anyway"). Without a wish the German letter only repeats the refusal (MEMORY D-341, K-124). The endpoint has no field for the wish; it comes through the reply chat (T-254), unless a decision changes this
  - Note: The preview never asks for the usage limit of the letter. Its calls count, but a letter at the limit still gets its preview (T-466, MEMORY D-346)
  - Note: Done on 2026-12-29 with T-249 and T-252, before `process_letter` exists. The `BackgroundWorkKind` is `REPLY_PREVIEW_WRITING` in `replies/tasks.py`. The task has 576 seconds (ARCHITECTURE §7.11, MEMORY D-349)

- [x] **T-251** · `GET /letters/{letter_id}/reply`
  - Part: backend
  - Done when: The reply state of API_DESIGN §4.6 (preview, chat with `answer_basis` and `sources` per answer, draft, versions; empty state for letters not ready); API tests
  - Depends on: T-245, T-246, T-247
  - Read: API_DESIGN §4.6
  - Learn: One read endpoint for a whole screen
  - Note: `preview.updated_at` comes from `text_changed_at`, not from the column `updated_at`. The messages are ordered by `message_sequence`, and this number is never in the answer. `letters.service` imports `replies.service`, so `replies.service` must not import `letters.service`: the reply state needs the letter and gets a module of its own, like `billing/overview_service.py` (MEMORY D-336)
  - Note: Done on 2026-12-27 before T-250, with T-254. New writers of the reply reuse `select_own_letter_id` (`letters/ownership_service.py`) for the owner, `count_user_messages` (`replies/repository.py`) for the used messages of both chats, and `build_used_sources` (`knowledge/source_reference_service.py`) for `is_still_available`. A failed chat answer has no error code in the answer, because API_DESIGN §4.6 has none (MEMORY D-344)

- [x] **T-252** · `POST /letters/{letter_id}/reply/preview`
  - Part: backend
  - Done when: Creates the preview when none exists or the last one failed; Plan user; `invalid_state`; API tests
  - Depends on: T-251
  - Read: API_DESIGN §4.6; PRD R-01
  - Learn: Starting work on demand
  - Note: Lock the letter first with `lock_ready_letter` (`letters/service.py`) and then read the states, as the chat does. So a new preview never starts beside a chat answer (MEMORY D-345)
  - Note: Done on 2026-12-29 with T-249 and T-250. The chat rate limit counts it too, and a new try of a failed preview can get `403 letter_usage_limit_reached` (MEMORY D-349)

- [x] **T-253** · Prompt and schema: chat answer
  - Part: backend
  - Done when: `reply_chat_answer_v1.md` with the tool rules and `ReplyChatAnswerResult` (`answer_text`, `answer_basis`, `used_knowledge_ids`; no preview text) with the checks of RAG §8.1; block `open_questions`; the last `REPLY_CHAT_HISTORY_MESSAGES` messages in `chat_history` (optional setting, default 10); exactly the three tools of this step; letter text and preview can be missing; setting `PROMPT_VERSION_REPLY_CHAT_ANSWER`; unit tests
  - Depends on: T-155
  - Read: RAG §7.3–§7.5, §7.8, §8.2–§8.3
  - Learn: Context windows in chat
  - Note: Done on 2026-12-26 with T-248 and T-262. The tools themselves come with T-254 (MEMORY D-337)

- [x] **T-254** · Tools `get_letter_details` and `update_reply_preview`
  - Part: backend
  - Done when: `features/letters/tools.py`: letter details (summary, actions, deadline, reply needed with its reason); `features/replies/tools.py`: the check of a new preview, which saves nothing and gives it back to our code; both only for the letter in the scope; registered as `user_scoped`; tests on the TestDB
  - Depends on: T-164, T-251
  - Read: RAG §7.8; SECURITY §10a.1; RULES §6a
  - Learn: Tools that read or change the user's own data, and why they must never reach MCP
  - Note: `update_reply_preview` has two required inputs: `preview_text`, the complete new text, and `open_questions`, the complete new list, which may be empty. Without the list, a question that the user has answered would stay open for ever (MEMORY D-337). The input class checks the text with `find_preview_text_problem` and tidies the list with `tidy_open_questions` (`features/replies/reply_preview.py`), never with a copy of them. First turn `&lt;` and `&gt;` back into brackets, as in the answers. A wrong text gives `invalid_tool_input`; there is no new error code. The tool does not set `preview_was_updated` and `ToolScope` gets no chat message id: the chat service sets the mark (T-257, MEMORY D-076)
  - Note: Add both tools to `TOOL_NAMES_BY_STEP`: `get_letter_details` for the letter chat and the reply chat, `update_reply_preview` only for the reply chat. The handlers get `ToolScope` and `ToolResources`, and both definitions have `needs_authority=False` (MEMORY D-333). `tests/unit/test_tool_registry.py` compares the tools of every step with a fixed list
  - Note: Done on 2026-12-27 with T-251. The preview tool saves nothing, and the loop never commits: a tool can only read with the session of `ToolResources`. The new text and questions are hidden fields of the output, which the model never sees. `get_letter_details` gives no open questions. The same call runs once, and 60,000 characters of results end the rounds with tools. What the chat must do with the output is in T-256 (MEMORY D-344)

- [x] **T-255** · `POST …/reply/chat-messages`
  - Part: backend
  - Done when: Saves the user message and a queued assistant message; plan chat limit, 1,000 characters, chat rate limit, state rules; API tests
  - Depends on: T-251, T-205
  - Read: API_DESIGN §4.6; PRD R-02, R-12
  - Learn: Limits and validation for chat
  - Note: A message that is empty after the cleaning of hidden characters is refused with a normal validation error, before a model call and before it is counted. Use `remove_dangerous_characters` of `integrations/llm/prompt_building.py`, not a second function (MEMORY D-075)
  - Note: Save the question and its waiting answer in one transaction, but flush the question first and then the answer. SQLAlchemy does not promise the order of database numbers for several rows of one flush, and `message_sequence` orders the chat. A second click at the same moment breaks the index `uq_letter_chat_messages_open_answer`; the service turns exactly this error into `409 invalid_state`, and then the second question is not saved and not counted (MEMORY D-336)
  - Note: Done on 2026-12-27 with T-256, T-257 and T-258. `lock_ready_letter` (`letters/service.py`) locks the letter first; every state and the used messages are read after it. The largest length of a message is a constant, `REPLY_CHAT_MESSAGE_MAX_CHARACTERS`, not a setting (MEMORY D-345)

- [x] **T-256** · Task `answer_chat_message`
  - Part: backend
  - Done when: `answer_chat_message` answers in Bengali through the tool-calling loop with `search_official_sources`, `get_letter_details` and `update_reply_preview`; the answer is stored; topic limits of RAG §8.3; tokens of every round recorded; task tests
  - Depends on: T-255, T-253, T-254, T-198, T-166
  - Read: ARCHITECTURE §7.2 step 2, §7.11; RAG §6.3, §7.8, §8.2–§8.3
  - Learn: Asynchronous chat
  - Note: Reply chat and letter chat share `letter_chat_messages.processing_status`, so they are one task with one `BackgroundWorkKind`, which chooses its service function by `chat_kind` (one task per status column, RULES §4.4, MEMORY D-274). This task builds it so that T-416 only adds its kind of chat.
  - Note: No lock and no uncommitted transaction row while a tool runs: commit the status step before the loop, and lock nothing until it has ended. The scope names the payer as `TransactionTokenPayer`; a chat without its transaction is an error. The search tool records its own tokens (MEMORY D-333)
  - Note: Register the `BackgroundWorkKind` of `letter_chat_messages` (example: `CHAT_WORK_KIND` in `test_letter_chat_messages_table.py`). The service function saves text, `answer_basis`, sources, `preview_was_updated` and the status `ready` in one `UPDATE`; the checks refuse a part of them before `ready` (MEMORY D-336)
  - Note: Use `build_reply_chat_request` and `read_chat_answer`. `earlier_messages` never holds the new message. `known_ids` are the ids of the given knowledge blocks and then the ids of all chunks that `search_official_sources` gave in this run (MEMORY D-337)
  - Note: To decide before the code: the shared background work cannot give its session to the loop. `do_background_work` takes an advisory lock, reads the status row and runs the service function in one open transaction, which `task_base.py` commits only at the end. `run_tool_calling_loop` refuses a session in a transaction. So the loop needs a second session for `ToolResources`, and the service function gets no session factory today. Decide how it gets one. Decide also whether the transaction of the work may stay open for up to 600 seconds while the loop runs; it must hold no lock on the transaction row, or saving the cost fails after 5 seconds (T-165, MEMORY D-343)
  - Note: How to call the loop: `run_tool_calling_loop` with `max_tool_rounds = settings.llm_max_tool_rounds` and a new `TransactionToolLoopRecorder` for each loop, with the session factory, the transaction id, the kind of work and the prompt version. The transaction row is committed before. The function that reads the answer gets the list of the successful tools: the chunk ids are in the outputs of `search_official_sources`, and `preview_was_updated` is true when `update_reply_preview` is in the list. Do not save the calls again, also not those of a final error. The same holds for the recognition, which reads the ids of the listed authorities there (T-165, MEMORY D-343)
  - Note: Save the new preview here. The last `UpdateReplyPreviewToolOutput` in `tool_runs` has `preview_text` and `open_questions`, cleaned and checked. Save them with the chat answer, its status and `preview_was_updated` in one transaction, only when the preview is still `ready` and belongs to the letter and the user of the scope. So a failed loop changes nothing, and a new run starts from the old preview. Set `text_changed_at` only when the text is different from the stored one, or the draft would look outdated (MEMORY D-336, D-344)
  - Note: Fill `encryption_keys` of `ToolResources`; without them `get_letter_details` raises an error of our own code. A letter without an explanation or without a ready preview gives `not_found` to the model (MEMORY D-344)
  - Note: The largest last request is about 274,000 tokens with the default settings (RAG §7.8), of which the history of 10 messages is at most 25,000. Check it again when this task fixes what the request holds, and correct RAG §7.8 when a part is different. The time and the cost of such a request are not measured (MEMORY D-344)
  - Note: `reply_chat_answer_v2.md` has the main rule of a reply, but no real call has tried it. So `PROMPT_VERSION_REPLY_CHAT_ANSWER` stays 1. The loop and both tools exist now. Try version 2 with invented letters before this task is live: an answer of the user becomes a fact, everything else stays a question (T-465, MEMORY D-341)
  - Note: Done on 2026-12-27 with T-255, T-257 and T-258. The open point is decided: the transaction of the work stays open while the loop runs, because it holds only the advisory lock. The loop has a session of its own, and the task module gives the session factory to the service function (`get_worker_session_factory`). The new preview is saved only when id, text and questions are still those that the model got; otherwise the answer fails with `preview_changed` (MEMORY D-345)
  - Note: Not live yet. `PROMPT_VERSION_REPLY_CHAT_ANSWER` stays 1 in this package, and version 1 does not have the main rule of a reply. A later package corrects version 2, tries it with the real model and sets the setting to 2. Until then no user may use the chat (MEMORY D-345)
  - Note: The chat may go live only after three points. The safe saving of a paid answer and the usage limit of a letter are done (T-466). Only the corrected version 2 of the prompt is still missing (MEMORY D-346)
  - Note: Version 2 is corrected and was tried with the real model on 2026-12-28, but it is not active, because the last trial was not clean: `PROMPT_VERSION_REPLY_CHAT_ANSWER` stays 1 and no user may use the chat. `update_reply_preview` now refuses a text that has lost a date, an amount or another number of the old preview. Open: a sentence without a number can still get lost (seen once in case 12), and the trial counts "11.2026" for "November 2026" as an error (MEMORY D-347)
  - Note: Done on 2026-12-28: the model sends only changes and our code applies them, so no sentence gets lost. Our code refuses a value that nobody has named and writes the list of changes. Version 2 of the prompt is active without a passed trial, so the two points of the note before are closed here. No work is left in this task: the reply chat must not go live before T-354 has passed (MEMORY D-348, K-126)

- [x] **T-257** · Chat answers: basis, sources and preview flag
  - Part: backend
  - Done when: Each answer stores `answer_basis`, the used sources (`source_references`) and `preview_was_updated`; when nothing is found the answer says so (`not_found`); task tests
  - Depends on: T-256
  - Read: RAG §7.5, §8.2; DATA_MODEL `letter_chat_messages`; PRD R-02
  - Learn: Showing where an AI answer comes from
  - Note: The chat service sets `preview_was_updated` from the result of the tool-calling loop: `true` when `update_reply_preview` ran with success (T-165, MEMORY D-076)
  - Note: A check of the table needs at least one source for `official_sources` and `both`. First remove unknown source ids. When the model names one of these two and no known source is left, the answer is invalid output: one retry, then the fallback model, then `invalid_llm_output` (RAG §8.1). The code never changes the basis itself, because `letter` or `not_found` would then say something about the text that nobody checked. With `letter` and `not_found`, sources are not an error (MEMORY D-336)
  - Note: `read_chat_answer` does all of this since T-253: it removes unknown ids, refuses `official_sources` and `both` without a known one, and keeps no id for the other two. This task saves the result (MEMORY D-337)
  - Note: Done on 2026-12-27 with T-256. The sources keep the order in which the model got them. `load_knowledge_blocks` and `build_source_references` (`knowledge/knowledge_block_service.py`) are for every later step (MEMORY D-345)

- [x] **T-258** · Retry a failed chat answer
  - Part: backend
  - Done when: `POST …/chat-messages/{id}/retry` for failed assistant messages; not counted as a user message; API tests
  - Depends on: T-257
  - Read: API_DESIGN §4.6
  - Learn: Retry without double counting
  - Note: A retry sets the failed answer back to `queued`, so it also breaks the index `uq_letter_chat_messages_open_answer` when another answer of this chat is waiting or running. The service turns this error into `409 invalid_state`, as in T-255 (MEMORY D-336)
  - Note: Done on 2026-12-27 with T-255. Only the newest message of the chat can be tried again. It is also possible when all questions of the plan are used, and it counts for the rate limit `chat` (MEMORY D-345)

- [ ] **T-259** **[Check K-15]** · WeasyPrint system packages
  - Part: backend
  - Done when: Required packages for the slim image are known and added to the Dockerfile; result in MEMORY.md
  - Depends on: T-029
  - Read: ARCHITECTURE §13.5
  - Learn: Native dependencies in containers

- [ ] **T-260** · DIN 5008 letter template
  - Part: backend
  - Done when: `templates/reply_letter.html` with the parts of RAG §7.6 and sample data; a sample PDF looks correct on A4
  - Depends on: T-259
  - Read: RAG §7.6
  - Learn: The DIN 5008 business letter layout
  - Note: The template gets a `FilledGermanLetter` (`features/replies/schemas.py`): the sender block prints `sender.full_name`, `sender.street_line` and `sender.city_line`, the line with place and date `sender.city_and_date`, the closing `sender.full_name`. No text of it is escaped, so the template must escape every value for HTML. Test it with a name that has `&` and `<` (T-263, MEMORY D-338)
  - Note: The recipient and the reference block come from a `ReplyHeader` (`features/replies/reply_header_service.py`): `recipient_address` (several lines), `reference_lines` and `letter_date_line` (can be `None`). Nothing in it is escaped for HTML either, so the template must escape it too; the user can type every sign there (T-417, MEMORY D-384)

- [ ] **T-261** · PDF adapter
  - Part: backend
  - Done when: `integrations/pdf.py` renders the template to PDF in a thread; fake; tests
  - Depends on: T-260
  - Read: RULES §4.3; ARCHITECTURE §8
  - Learn: HTML-to-PDF rendering

- [x] **T-262** · Prompt and schema: German letter
  - Part: backend
  - Done when: `german_letter_v1.md`; request with the preview, the letter text (when there is one) and knowledge; `GermanLetterResult` (subject, body paragraphs, attachments, and the placeholders that our code finds) with the strict checks of RAG §8.1; a salutation or closing of the model is removed; setting `PROMPT_VERSION_GERMAN_LETTER`; unit tests
  - Depends on: T-155
  - Read: RAG §7.4–§7.6
  - Learn: Generating formal German with an LLM
  - Note: Done on 2026-12-26 with T-248 and T-253 (MEMORY D-337)

- [x] **T-263** · Placeholder filling
  - Part: backend
  - Done when: `fill_german_letter` fills `{{SENDER_FULL_NAME}}`, `{{SENDER_ADDRESS}}` and `{{CITY_AND_DATE}}` in subject, paragraphs and attachments from the five values of `users.service.get_letter_sender`; a wrong placeholder or a missing value stops it with an error without a text; a first or last paragraph that holds only the sender is removed; the result hides its values; unit tests
  - Depends on: T-262
  - Read: SECURITY §9.1; RAG §7.6
  - Learn: Keeping personal data away from the LLM
  - Note: Done on 2026-12-27 with T-286 and T-287 (MEMORY D-338)

- [ ] **T-264** · Draft generation
  - Part: backend
  - Done when: `POST …/reply/draft` and `generate_german_letter`: single draft row, `generation_requested_at`, encrypted PDF in `replies`; tokens recorded; API and task tests
  - Depends on: T-258, T-261, T-263, T-131
  - Read: API_DESIGN §4.6; ARCHITECTURE §7.2 step 4
  - Learn: Replacing a draft safely
  - Note: Use `build_german_letter_request` and `read_german_letter_answer`. The preview and the letter text of the check are the same texts that the request has sent, also when the user changes the preview in between. A letter without a preview is refused before the call. The order is: checks, fill the placeholders (T-263), render the PDF (MEMORY D-337)
  - Note: Call `read_reply_header` after `lock_ready_letter` and before the model: it gives both `422` errors, so a refusal costs nothing. Read it once in the background task too, and give this one object to the check (`reference_numbers`) and to the template, so both use one header version. Nothing in it is escaped for HTML. The client has no text for `header_not_confirmed` yet (`messages/en.json`, `bn.json`) (T-417, MEMORY D-384)
  - Note: Register the `BackgroundWorkKind` of the document generation (example: `GENERATION_WORK_KIND` in `test_reply_documents_table.py`). Text and PDF path change together in one `UPDATE`. A new PDF gets a new path, and the old file is deleted only after the commit. While a new generation runs or after it failed, the draft keeps its old text and PDF. Two first clicks at the same moment break the index `uq_reply_documents_draft`; the service turns this error into `409 invalid_state` (MEMORY D-336)
  - Note: Call `users.service.get_letter_sender`, then `fill_german_letter(letter, sender=…, calendar_day=get_berlin_calendar_day(clock.now()))` (`features/replies/letter_filling.py`). It raises `LetterSenderDataMissingError` (a value of the profile is missing), `LetterPlaceholderWrongError` and `LlmAnswerInvalidError` with `missing_text`. This task decides which error code the user sees for each; best check the sender data before the call of the model, so that no tokens are used for nothing (T-263, MEMORY D-338)
  - Note: The real model wrote an open question of the preview as a fact into the German letter (MEMORY D-340). Version 2 of the prompt did this in none of 35 letters, so this part of K-124 is closed (T-465, MEMORY D-341)
  - Note: A letter may be created while questions of the preview are open. No document forbids it, and SCREENS S-12 shows the questions as a soft list. `build_german_letter_request` gets them as `open_questions`; what is open is not in the letter. The user must see this state before (T-274). An answer with an attachment that the preview does not have is `invented_attachment`, invalid output (T-465, MEMORY D-341)
  - Note: Lock the letter first with `lock_ready_letter`, then read the states and start the draft. The chat refuses a question while the draft is `queued` or `processing`, and this endpoint refuses a draft while a chat answer is open (API_DESIGN §4.6); only the common lock makes both safe for two requests at the same moment (MEMORY D-345)
  - Note: The German letter never asks for the usage limit of the letter. Its calls count, but a letter at the limit still gets its German letter (T-466, MEMORY D-346)
  - Note: `reply_documents` has no column for the key of the PDF: the key version of the text tells it. So the text and the PDF of a draft are always encrypted with the same key and saved in one `UPDATE`. Read the path of the old PDF only in the last transaction, under the lock of the row, because the change to a new encryption key can have given it another path. That change leaves a draft alone while it is `queued` or `processing` (T-349, MEMORY D-374)

- [ ] **T-265** · Outdated draft and chat blocking
  - Part: backend
  - Done when: `is_outdated` in the reply state; chat blocked while a draft is generated; tests
  - Depends on: T-264
  - Read: API_DESIGN §4.6; PRD R-05
  - Learn: Avoiding race conditions
  - Note: `is_outdated` compares `reply_previews.text_changed_at` with `generation_requested_at`, never `updated_at`. Test that a new encryption key and a restart of stuck work do not make a draft outdated (API_DESIGN §4.6, MEMORY D-336)

- [ ] **T-266** · Draft PDF preview
  - Part: backend
  - Done when: `POST …/reply/draft/preview-token` (inline); `invalid_state` when not ready; API tests
  - Depends on: T-264, T-140
  - Read: API_DESIGN §4.6
  - Learn: Previewing without locking
  - Note: The request names the generation that the page shows (`generation_requested_at`). When the draft has another one, the answer is `409 invalid_state` (API_DESIGN §4.6, MEMORY D-336)
  - Note: `create_download_token` does not check the ownership; this endpoint checks it first (MEMORY D-215)

- [ ] **T-267** · Lock a draft
  - Part: backend
  - Done when: `POST …/reply/draft/lock` creates the next version, completes the transaction on first lock, returns a download token for `download`; double click → 409; API tests
  - Depends on: T-265
  - Read: API_DESIGN §4.6; DATA_MODEL §5; PRD R-06–R-08
  - Learn: Turning a draft into an unchangeable record
  - Note: The request names the generation that the page has shown (`generation_requested_at`); another one gets `409 invalid_state`, so nobody locks a PDF that the user has not seen. Compare and lock in one `UPDATE` or under a row lock. Test it with a new generation between preview and lock (API_DESIGN §4.6, MEMORY D-336)
  - Note: The database refuses two versions with the same number and every later change. The update that locks the draft may set only `document_status`, `version_number`, `delivery_method`, `locked_at`, `downloaded_at` and the email columns; the trigger refuses a change of the text, the PDF path or the generation. A draft that is not `ready` cannot be locked, so check this first and answer `409 invalid_state`. For `email`, the lock sets the email status `queued` in the same `UPDATE` (MEMORY D-336)
  - Note: `create_download_token` does not check the ownership; this endpoint checks it first (MEMORY D-215)

- [ ] **T-268** · Version download and sent date
  - Part: backend
  - Done when: Version download token (sets `downloaded_at`) and `PATCH` sent date; API tests
  - Depends on: T-267
  - Read: API_DESIGN §4.6; PRD R-09–R-10
  - Learn: Records that keep history
  - Note: `create_download_token` does not check the ownership; this endpoint checks it first (MEMORY D-215)

- [x] **T-269** **[Developer]** **[Check K-17]** · Mailjet account
  - Part: other
  - Done when: Mailjet account, sending domain with SPF, DKIM and DMARC, API keys in `.env`; EU location and attachment limit confirmed in MEMORY.md
  - Depends on: —
  - Read: ARCHITECTURE §13.5; SECURITY §14a
  - Learn: Email deliverability basics
  - Note: Done by the developer on 2027-01-01. The sending domain is confirmed with SPF, DKIM and DMARC (`p=none` for now). The sandbox check and one real email were accepted, the email arrived in the inbox, all three checks passed, and Mailjet added no logo. The settings are switched off again in the local `.env`, so no local test user gets a real email. A second email with the same `CustomCampaign` was not tried, because we do not rely on it (MEMORY D-281)
  - Note: Before a public launch: a stricter DMARC rule

- [x] **T-270** · Email adapter
  - Part: backend
  - Done when: `integrations/email/` sends plain emails and emails with a PDF attachment through Mailjet; fake; tests
  - Depends on: —
  - Read: ARCHITECTURE §8
  - Learn: Transactional email APIs
  - Note: Done on 2027-01-01, built and tested without keys and without a call to Mailjet, so it does not wait for T-269. The real test is in the Note of T-269 (MEMORY D-281)

- [ ] **T-271** · "Email me" delivery
  - Part: backend
  - Done when: `send_reply_letter_email` sends the locked PDF to the verified email with retries; `email_delivery_status` updated; task tests
  - Depends on: T-267, T-270, T-126
  - Read: API_DESIGN §4.6; SECURITY §14a
  - Learn: Reliable delivery with retries
  - Note: Register a second `BackgroundWorkKind` for the email status (example: `EMAIL_WORK_KIND` in `test_reply_documents_table.py`): it stays `queued` while the work runs (`running_status`), because there is no `processing`, and it ends with `sent` (`done_status`). The status column can be `NULL`, so mypy needs a `cast`. The service function sets `emailed_at` before the work ends, because the status `sent` needs it (MEMORY D-336)
  - Note: How to use the adapter: `create_email_sender(settings, clock)` gives the sender, or `None` when email is off. The result is a value: after a temporary problem wait for `retry_after` when it is there; after a refused email do not repeat; after a refused account write one `ERROR`. Our limit for the PDF is 14,000,000 characters after Base64. Use a campaign name of its own for each click on send, or a wanted second email is dropped. Never hold a lock or a transaction during the call (MEMORY D-281)

- [ ] **T-272** · Send a version again
  - Part: backend
  - Done when: `POST …/versions/{id}/email`; `invalid_state` while queued; API tests
  - Depends on: T-271
  - Read: API_DESIGN §4.6; DATA_MODEL §11
  - Learn: Re-triggering background work

- [ ] **T-273** **[Check K-20]** · PDF preview with one-time tokens
  - Part: frontend
  - Done when: The draft preview works in Chrome, Firefox, Safari and on mobile with a single-use token; the PDF frame on phones and the "open in a new tab" fallback are also checked; result in MEMORY.md (if not, propose a change)
  - Depends on: T-266
  - Read: SECURITY §7
  - Learn: How browsers load PDFs

- [ ] **T-274** · Frontend: Bengali preview
  - Part: frontend
  - Done when: Preview with open questions; "create preview" when none exists; polling; component tests
  - Depends on: T-242, T-252
  - Read: PRD R-01, R-11; SCREENS S-12
  - Learn: Rendering generated text
  - Note: For a read-only account (`is_read_only` of `GET /me`) "create preview" is disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327)
  - Note: The user may create the German letter while questions are open, but sees it before: the open questions stand beside the preview, and a text says that what is still open will not be in the letter (T-264, T-276, MEMORY D-341)
  - Note: "Try again" at a failed preview can get `403 letter_usage_limit_reached`. It needs a text of its own in both languages: the preview of this letter cannot be tried again. The text of T-275 for the same code does not fit, because it says that the preview still works. `chat.is_usage_limit_reached` does not tell this before the click. After `409 invalid_state`, load the reply again; `429` is the chat rate limit. The answer `202` is the whole reply state: put it into the cache with `setQueryData` (API_DESIGN §4.6, MEMORY D-349)
  - Note: Use `usePollingQuery` on the reply state; `getBackgroundStatuses` lists every status: `preview.generation_status`, `draft.generation_status`, the `processing_status` of every chat message and the `email_delivery_status` of every version (MEMORY D-147).

- [ ] **T-275** · Frontend: chat
  - Part: frontend
  - Done when: Chat box with message list, sources under answers, the "not found in official sources" mark, limit display, waiting state, retry for failed answers, read-only handling; component tests
  - Depends on: T-274, T-258
  - Read: PRD R-02, R-12; SCREENS S-12
  - Learn: Building a chat interface
  - Note: For a read-only account (`is_read_only` of `GET /me`) sending and retrying a message are disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327)
  - Note: Both endpoints answer `202` with the whole reply state: put it into the cache with `setQueryData`. Show "try again" only at the newest message, and only when it has failed. A failed answer has an `error_code`; `preview_changed` needs a new text in both languages (the preview was changed in between, please try again). `409 invalid_state` has the reason in `detail`, only in English and for developers: load the reply again (API_DESIGN §4.6, MEMORY D-345)
  - Note: The largest length of a message is 1,000 characters after the cleaning; the number is in the API types (`maxLength`). A text with only invisible signs is `too_short` (MEMORY D-345)
  - Note: `letter_usage_limit_reached` needs a new text in both languages: the chat of this letter is closed, the preview and the German letter still work. The code comes as a `403` of both endpoints and as `error_code` of a failed answer. When `chat.is_usage_limit_reached` is true, the chat box and "try again" are disabled with this text. Never show a number of tokens or money; the API gives none (T-466, MEMORY D-346)
  - Note: The text of an answer can hold line breaks, empty lines and a list with "- ", because our code adds what has changed in the preview. Show it like this, as plain text and never as HTML. Decide here also about a double question: the model sometimes asks the same question in its text that stands in the list as a new question, and in the list of open questions too (8 of 60 answers in the last trial, MEMORY D-348)

- [ ] **T-276** · Frontend: generate and preview the German letter
  - Part: frontend
  - Done when: Address and file reference check, "Generate letter", PDF preview frame, outdated warning; component tests
  - Depends on: T-275, T-266, T-243
  - Read: PRD R-03–R-05; SCREENS S-12
  - Learn: Embedding a PDF
  - Note: Keep `draft.generation_requested_at` of the shown PDF as text and send it back unchanged, for the preview token here and for the lock in T-277 and T-278. Never make a JavaScript date of it: that loses the microseconds, and every request would get `409`. After such a `409`, load the reply again and show the new PDF first (API_DESIGN §4.6, MEMORY D-336)
  - Note: For a read-only account (`is_read_only` of `GET /me`) "Generate letter" is disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327)
  - Note: Plan for the PDF frame: `#toolbar=0`, an own download button and a link "open in a new tab" on every screen size; each action asks for its own new token. Open points: MEMORY D-215

- [ ] **T-277** · Frontend: download with save dialog
  - Part: frontend
  - Done when: Lock by download; save dialog where supported, normal download elsewhere; component tests
  - Depends on: T-276, T-267
  - Read: PRD R-06; ARCHITECTURE §6; SCREENS S-12
  - Learn: The File System Access API

- [ ] **T-278** · Frontend: "Email me" and versions
  - Part: frontend
  - Done when: "Email me" with the email warning; versions list with re-download, sent date and "send again"; component tests
  - Depends on: T-277, T-272, T-268
  - Read: PRD R-07–R-10; SCREENS S-12
  - Learn: Lists of immutable records

- [ ] **T-279** **[Check K-19]** · Save dialog support
  - Part: frontend
  - Done when: `showSaveFilePicker` support confirmed for current browsers and the fallback works; result in MEMORY.md
  - Depends on: T-277
  - Read: ARCHITECTURE §6
  - Learn: Progressive enhancement

- [ ] **T-280** · `POST /letters/{letter_id}/authority-change`: checks
  - Part: backend
  - Done when: Plan user; allowed for a `ready` letter without a locked version; new authority active and different; per-authority limit; codes `authority_change_not_allowed`, `authority_not_found`, `authority_unchanged`, `transaction_limit_reached`; `can_change_authority` in the detail response; API tests
  - Depends on: T-278, T-227
  - Read: API_DESIGN §4.5; ARCHITECTURE §7.1 step 10; DATA_MODEL §5; PRD E-09
  - Learn: Redoing part of a pipeline safely when the user corrects the AI
  - Note: `GET /letters/{letter_id}` does not have `can_change_authority` yet; this task adds it (API_DESIGN §4.5, MEMORY D-225)

- [ ] **T-281** · Authority change: reset and new explanation
  - Part: backend
  - Done when: Preview, chat messages, draft and scheduled reminders deleted, `authority_id` and `authority_changed_by_user_at` set, transaction moved to the new authority (same transaction, not counted again), explanation started again (`processing`, step `analysing`); API and task tests
  - Depends on: T-280
  - Read: ARCHITECTURE §7.1 step 10; DATA_MODEL §5; PRD E-09
  - Learn: Redoing part of a pipeline safely when the user corrects the AI
  - Note: Read the `pdf_storage_path` of the draft before its row is deleted, and delete the file in the bucket `replies` after the commit. The delete trigger lets a draft go alone, but never a locked or sent version (MEMORY D-336)
  - Note: Take the lock of the cases before a check of the monthly limit; the limit is always the last lock (MEMORY D-228, D-384)
  - Note: Delete the reminders with `notifications.service.delete_scheduled_reminders`, in the same transaction and after the change of the letter row. Sent and canceled rows stay. New reminder days during the new analysis can add rows for the old deadline again; the end of the analysis (T-230) brings the right state (MEMORY D-228)
  - Note: Lock the letter row first, as the chat does. A chat answer that runs meanwhile finds its row gone: it ends quietly and saves nothing except its cost (`_lock_letter_and_answer` in `replies/chat_answer_service.py`). Test it here once with the real change, because the letter is `processing` again at that moment (MEMORY D-345)
  - Note: Delete preview, chat messages and draft together in one transaction. The start of a preview has no check for an open chat answer or a running draft, because without a preview neither can exist (T-252, MEMORY D-349)
  - Note: A letter with a confirmed header must move to the cases of the new authority: call `rebuild_cases_of_letter` (`cases/case_rebuild_service.py`) in the same transaction, after `authority_id` is written and flushed. The caller holds the locks of the user and of the letter; the function takes the lock of the cases itself (MEMORY D-228, D-383)

- [ ] **T-282** · Authority change after `authority_not_supported`
  - Part: backend
  - Done when: The same endpoint also works for a letter failed with `authority_not_supported`: `failed → processing`, transaction `failed → started`; API and task tests
  - Depends on: T-281
  - Read: API_DESIGN §4.5; DATA_MODEL §11; PRD E-10
  - Learn: Allowed status transitions in one place
  - Note: `failed → started` makes the transaction count again, as in T-233. Use the decision of T-233 about checking the limit again (MEMORY D-224)

- [ ] **T-283** · Frontend: change the authority
  - Part: frontend
  - Done when: A "wrong authority?" action next to the recognised authority and a "pick the authority" action on the unsupported message: list of active authorities, warning that preview, chat and draft are removed, polling after the change; hidden when `can_change_authority` is false; component tests
  - Depends on: T-282, T-242, T-113
  - Read: PRD E-09, E-10; API_DESIGN §4.4–§4.5; SCREENS S-12
  - Learn: Letting the user correct the AI in the UI
  - Note: For a read-only account (`is_read_only` of `GET /me`) both actions are disabled with a reason and a link to `/subscription`, never hidden (PRD B-09, MEMORY D-327)
  - Note: Put the `202` letter of the authority change into the cache with `setQueryData`; `usePollingQuery` then polls again by itself (MEMORY D-147).

- [x] **T-416** · Letter chat: prompt, task and endpoints
  - Part: backend
  - Done when: `chat_kind` on `letter_chat_messages`; `explanation_chat_v1.md`; `POST …/explanation/chat-messages` and retry; the task uses `search_official_sources` and `get_letter_details` only; user messages of both chats count together against the plan's chat limit per letter; API and task tests
  - Depends on: T-246, T-253, T-254, T-256
  - Read: API_DESIGN §4.5; RAG §7.5, §7.8; MEMORY D-254
  - Learn: Two chats on one table
  - Note: Use `build_explanation_block` for the block `explanation`, and `read_chat_answer` for the answer: both chats have the same result. The history uses the same setting `REPLY_CHAT_HISTORY_MESSAGES`. The request needs a builder and a prompt of its own, with only two tools (MEMORY D-337)
  - Note: `explanation_chat_v1.md` gets the same rule for danger to life as `reply_chat_answer_v1.md`, with the same numbers, and a prompt test for it (RAG §8.3, MEMORY D-337)
  - Note: `GET /letters/{letter_id}` does not have `explanation_chat` yet; this task adds it (API_DESIGN §4.5, MEMORY D-225)
  - Note: No task of its own: this task only adds the letter chat, with its `chat_kind` and its service function, to the one chat task of T-256, because both chats use `letter_chat_messages.processing_status` (RULES §4.4, MEMORY D-274).
  - Note: A message that is empty after the cleaning of hidden characters is refused with a normal validation error, before a model call and before it is counted, with the same cleaning function as in T-255 (MEMORY D-075)
  - Note: Take the same lock, `lock_ready_letter`, before counting and saving; only so both chats together never go over the limit. Reuse `clean_question_text`, `save_messages_with_open_answer` and `count_user_messages`. In `answer_chat_message` (`replies/chat_answer_service.py`), a row of this chat fails with `internal_error` until this task adds its branch (MEMORY D-345)
  - Note: The same usage limit and the same functions as in the reply chat: `is_usage_limit_reached` as the last check of a question and of a retry, before the first model call in the worker, and as `is_cost_limit_reached` of the loop; `is_usage_limit_of_letter_reached` for the state. Save the answer with `save_in_own_transaction`. Both chats can work at the same time, so the largest excess of ARCHITECTURE §7.11 can then be reached by each of them (T-466, MEMORY D-346)
  - Note: Add this chat to the data export (`replies/export_service.py`), apart from the reply chat. Both chats are rows of one table, so the test that lists all tables does not notice it (PRD H-06, MEMORY D-371)
  - Note: Done on 2026-12-31: prompt, request builder, both routes, the branch in the one chat task, `explanation_chat` in `GET /letters/{letter_id}` and in the data export. The trial with a real model is built (`scripts/try_explanation_chat.py`) and has not run; the chat must not go live before T-354 has passed (MEMORY D-390, K-126)

- [x] **T-417** · Reply uses the current header
  - Part: backend
  - Done when: Reference block (every reference number of the current header, "label: value", one line each) and recipient from the current header; the German letter prompt forbids reference numbers in the body; "Ihr Schreiben vom" only with a letter date; an uploaded letter without a confirmed header → `422 header_not_confirmed`; unit tests
  - Depends on: T-263, T-409
  - Read: RAG §7.6; API_DESIGN §4.6; PRD R-03
  - Learn: One source of truth for letter data
  - Note: Give the `value` of every reference number of the current header as `reference_numbers` to `read_german_letter_answer`. It refuses a letter that writes one of them. The prompt forbids them since T-262 (MEMORY D-337)
  - Note: Done on 2026-12-31: `read_reply_header` in `features/replies/reply_header_service.py` with both `422` errors. No route calls it yet; T-264 does (MEMORY D-384)
  - Note: `find_confirmed_header` (`letters/current_header_service.py`) gives the current header, and `None` when nothing is confirmed: that is the `422 header_not_confirmed` (T-409, MEMORY D-383)

- [x] **T-418** · Composed letters: data and endpoint
  - Part: backend
  - Done when: `letter_kind` and `transaction_kind` used; `POST /letters/composed` creates the letter, the transaction (billing per K-70), header version 1 (`case`) and the `letter_cases` link (which never keeps the case alive); another user's case → 404; API tests
  - Depends on: T-412, T-216, T-207
  - Read: API_DESIGN §4.5; DATA_MODEL `letters`, `transactions`; MEMORY D-255, K-70
  - Learn: A second entry point into an existing pipeline
  - Note: Take the lock of the cases (`cases.service.lock_cases_of_user`) after the user and before the case is read, and link the letter in the same transaction. Otherwise the case can go away in between. Nothing else is needed for the cases: the rebuild and the clean-up already skip composed letters (MEMORY D-228, D-383)
  - Note: Done on 2026-12-31 with the header `Idempotency-Key`; a composed letter counts towards both limits (K-70). The code is in `letters/composed_letter_service.py` (MEMORY D-384)

- [ ] **T-419** · Reply pipeline without a source letter
  - Part: backend
  - Done when: A composed letter starts with an empty preview; the reply chat fills it; `get_letter_details` returns only the header; the German letter has no "Ihr Schreiben vom"; task tests
  - Depends on: T-418, T-250, T-256, T-264
  - Read: RAG §1, §7.6; ARCHITECTURE §7.2
  - Learn: Prompts with optional inputs
  - Note: Prompts, builders and checks can do this since T-253 and T-262: give `letter_text=None` to the chat and to the German letter, and an empty preview to the chat. The first message of the user then fills the preview through `update_reply_preview`. The German letter needs a preview, so without one the draft is refused before the call (MEMORY D-337)
  - Note: A composed letter is `ready` with header version 1 confirmed, and it counts towards the monthly limit from its first moment. `read_reply_header` never gives it a date line. Nothing completes its transaction yet: it stays `started`, so decide here when it is `completed` (T-418, MEMORY D-384)
  - Note: Today both chat tools give `not_found` for a composed letter: `get_letter_details` needs an explanation, and `update_reply_preview` needs a ready preview. This task decides how the first preview starts. Until then this sentence of the chat prompt (versions 1 and 2) is wrong: without the block `reply_preview`, the model writes the first complete preview with the tool. Correct the tool or the prompt here (MEMORY D-344)
  - Note: Version 2 of the chat prompt does not have this sentence any more; only version 1 still has it. The first preview of a composed letter belongs to this task: when the chat writes it, the prompt needs a new rule for it, and the check of `update_reply_preview` for lost values has no old preview to compare with (MEMORY D-347)
  - Note: Since D-348 the tool takes only changes. What it does with an empty preview is decided here, not there. Today: without a ready preview the chat does not start the loop, and the answer ends as `failed` with `preview_changed`. The tool itself answers `not_found` when it gets no holder. The function that applies the changes accepts an empty text, but it writes only the new sentences and no names of the sections "উদ্দেশ্য" and "বিষয়বস্তু" (MEMORY D-348)

- [ ] **T-420** · Frontend: letter chat beside the translation
  - Part: frontend
  - Done when: Chat panel next to the translation (desktop), after it (tablet), "Letter | Chat" switch (phone); shows what each answer is based on (official sources, the letter, or both), retry, shared counter; component tests
  - Depends on: T-415, T-416, T-275
  - Read: PRD E-14; SCREENS S-12a
  - Learn: Reusing a chat component in a second place
  - Note: What the API gives (T-416, API_DESIGN §4.5, MEMORY D-390): `explanation_chat` in `GET /letters/{letter_id}` has the same form as the chat of the reply, with the same counter for both chats. It is `null` for a composed letter and for a letter that is not ready: then show no chat. Poll this route while an answer is open. An open answer of the reply chat does not block this chat. `preview_was_updated` is always `false` here, so show no hint about the preview. After a question in one chat, the counter of the other chat is old until its data is loaded again
  - Note: Do not show this chat to users before T-354 has passed (MEMORY K-126)

- [x] **T-421** · Frontend: dashboard lookup
  - Part: frontend
  - Done when: Authority → case → newest contact with its reference numbers and source letter; older details marked as older; component tests
  - Depends on: T-412, T-104
  - Read: PRD C-03; SCREENS S-09; API_DESIGN §4.4
  - Learn: Master-detail views
  - Note: Built as a basic part, open for the design round. The source letter is a text until T-242 (MEMORY D-357)

- [ ] **T-422** · Frontend: write a new letter from a case
  - Part: frontend
  - Done when: "Write a new letter" on a case creates the composed letter and opens its reply tab with the prefilled header box; read-only accounts see the reason; component tests
  - Depends on: T-421, T-418, T-419, T-274
  - Read: PRD C-04; SCREENS S-09, S-12b
  - Learn: Starting a flow from saved data
  - Note: `POST /letters/composed` needs the header `Idempotency-Key`: one new UUID for each start, and the same one for a new try after a lost connection. The letter counts towards the monthly limit. Show `403 transaction_limit_reached` with the upgrade message, `409 invalid_state` (the authority is not active any more) and `404` (the case is gone) (T-418, MEMORY D-384). The button goes into the case panel (`CaseDetailPanel.tsx`); after a `404`, and after a deleted letter or a confirmed or corrected header, refresh the cases (invalidate `casesQueryKey`, MEMORY D-357)

- [x] **T-466** · Usage limit for one letter
  - Part: backend
  - Done when: The AI work of a letter (all steps and both chats, read from `token_usages`) has a limit in units (input tokens + 5 × output tokens), a setting. It is checked before each answer, also before a retry, and between the rounds of the tool-calling loop: when it is reached, the next round is the last one, without tools. A model call with incomplete counts is included with at least an assumed value, a second setting; a search only with its real tokens. At the limit only the chats close, with an own error code and a field in the reply state; the preview and the German letter stay usable. Tests: exactly at the limit, incomplete rows, both chats, two requests at the same moment
  - Depends on: T-256
  - Read: API_DESIGN §4.6; RAG §7.8; ARCHITECTURE §7.11; MEMORY D-345, K-123
  - Learn: A cost limit that does not take the result away from the user
  - Note: Before the launch. Without it, one question can make 36 paid model calls (54 after crashes of the worker), and every retry by hand starts again (MEMORY D-345)
  - Note: Proposal for the text of the user (T-275): "The chat of this letter has reached its limit. You can still use the preview and create the German letter." The page never shows tokens or money. A refused question is not saved and not counted, and the reply state closes the chat before the user writes
  - Note: Both numbers are estimates until the measured cost of T-330. Without the limit, the chat of one letter could cost about 45 EUR in theory, a normal letter about 0.19 to 0.33 EUR. The two models have different prices, so the unit is only a rough limit for money
  - Note: Done on 2026-12-28, together with the safe saving of a chat answer. The code is `letter_usage_limit_reached`, the field `chat.is_usage_limit_reached`. The letter chat does not exist yet, so the tests prove that every row of the transaction counts; T-416 uses the same functions. The largest excess is in ARCHITECTURE §7.11 (MEMORY D-346)


### M14 MCP Server

- [x] **T-284** **[Check K-24]** · MCP Python SDK and specification
  - Part: backend
  - Done when: It is confirmed how the current official MCP Python SDK mounts its Streamable HTTP app in FastAPI at `/mcp`, reads the `Authorization` header and runs over stdio, and which specification version it implements; result in MEMORY.md
  - Depends on: T-015
  - Read: ARCHITECTURE §3, §7.12, §13.5; API_DESIGN §6
  - Learn: What MCP is: a standard way for AI clients to use tools, resources and prompts
  - Note: Done on 2026-12-30. SDK 2.4.1, specification 2026-07-28 (MEMORY K-24)

- [x] **T-285** **[Check K-25, K-26]** · MCP clients and the `Origin` rule
  - Part: backend
  - Done when: It is confirmed which MCP clients can send a bearer token to a remote server and what the specification says about `Origin` validation; results in MEMORY.md (propose document changes if needed)
  - Depends on: T-284
  - Read: ARCHITECTURE §13.5; SECURITY §10a.2
  - Learn: Why remote MCP servers must defend against browsers
  - Note: Done on 2026-12-30, from official pages and an own test of `Origin`; no client was tried by hand (MEMORY K-25, K-26)

- [x] **T-286** · MCP access tokens: service
  - Part: backend
  - Done when: `features/mcp_access/service.py`: create a token (32 random bytes, URL-safe, returned once), store SHA-256 hash and 8-character prefix, check a token (form before hash and query, one error without a reason, only the id comes back), one function for the validity, list, revoke once, update last use at most once a minute; no delete; integration tests, also with two sessions
  - Depends on: T-144, T-112
  - Read: SECURITY §10a.2; DATA_MODEL §3.11, §5; RULES §6a
  - Learn: Creating, checking and revoking API tokens safely
  - Note: Done on 2026-12-27 with T-263 and T-287 (MEMORY D-229)

- [x] **T-287** · Admin: MCP access token endpoints
  - Part: backend
  - Done when: `GET /admin/mcp-access-tokens` (paginated, newest first), `POST /admin/mcp-access-tokens` (token only in this response, with a response model of its own) and `POST …/{id}/revoke` (`invalid_state` when already revoked, also for two clicks at the same moment), with the limits of API_DESIGN §1.12 and audit entries without the token, its hash and its prefix; a failed audit entry changes nothing; API tests
  - Depends on: T-286, T-110, T-026
  - Read: API_DESIGN §5.9, §1.12; PRD AD-14
  - Learn: Showing a secret once and never again
  - Note: Done on 2026-12-27 with T-263 and T-286 (MEMORY D-229)

- [x] **T-288** · MCP server with the public tools
  - Part: backend
  - Done when: `mcp_server/server.py` creates the MCP server and registers only the `public` tools from `tool_registry.py`; a test fails if a `user_scoped` tool is listed
  - Depends on: T-284, T-198, T-223
  - Read: ARCHITECTURE §7.12; RAG §7.8; RULES §6a
  - Learn: Exposing the same tools to external AI clients
  - Note: A tool with `needs_authority` takes the authority from the scope, not from its input. For such a tool the server adds an MCP parameter `authority_id` of its own, checks that it is a UUID and puts it into `ToolScope`; read the mark, never the name of the tool. The scope has no user and no letter, and the payer is `McpTokenPayer` with the id of the access token, or `None` for the local command. Never write the `authority_id` of a client or a query into a log line or an error text. An error of the provider must reach the client as an error, not as `found: false` (MEMORY D-333)
  - Note: Done on 2026-12-30 with T-284, T-285, T-289 and T-294 (MEMORY D-275)

- [x] **T-289** · MCP resource and prompt
  - Part: backend
  - Done when: The authority catalog resource (active authorities with their searchable sources, RAG §6.1) and the prompt from `mcp_explain_official_topic_v1.md` (version from `PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC`) with `authority_name` and `topic`; tests
  - Depends on: T-288, T-154
  - Read: RAG §7.1, §7.10; ARCHITECTURE §11; PRD MC-01–MC-02
  - Learn: The difference between MCP tools, resources and prompts
  - Note: The catalog shows the searchable sources through `list_searchable_sources` in `features/knowledge/searchable_source_service.py`, with no second filter. It gives title and address; the catalog also needs the date of the last indexing (ARCHITECTURE §7.12), so this task adds it there (MEMORY D-333)
  - Note: Done on 2026-12-30. Address of the resource: `behoerdenbrief://authority-catalog` (MEMORY D-276)

- [x] **T-290** · MCP over HTTP at `/mcp`
  - Part: backend
  - Done when: `app/main.py` mounts the MCP app at `/mcp` (Streamable HTTP); a test client from the SDK lists tools against the test app
  - Depends on: T-289
  - Read: ARCHITECTURE §4, §7.12; API_DESIGN §6; PRD MC-03
  - Learn: Mounting a second protocol inside a FastAPI app
  - Note: Done on 2026-12-30: an own route and no mount, without sessions, plain JSON, only `POST`, body at most 64 KB. No setting for the host name is needed, because we refuse every `Origin` and demand a token (MEMORY D-277)

- [x] **T-291** · MCP token check
  - Part: backend
  - Done when: `mcp_server/access.py` checks `Authorization: Bearer` via `mcp_access.service` on every request; missing, wrong, revoked or expired tokens all get `401 invalid_mcp_access_token` as Problem Details with `WWW-Authenticate: Bearer`; last use updated; API tests
  - Depends on: T-290, T-286
  - Read: SECURITY §10a.2; API_DESIGN §6, §3; PRD MC-05
  - Learn: Authenticating machines instead of people
  - Note: `mcp_access.service.check_access_token(session, text, clock=…)` returns the id of the token or raises `McpAccessTokenRefusedError`, without a reason. Then `record_access_token_use(session, id, clock=…)` saves the last use. Both need a session, and the caller commits (T-286, MEMORY D-229)
  - Note: The check runs before the SDK and hands the id of the token to `build_mcp_server` through `read_access_token_id`. This function gets the context of the call, whose `request` is the HTTP request. A request without an id must never count as the local command, so raise an error there (MEMORY D-275)
  - Note: Done on 2026-12-30. Two `Authorization` headers get the same `401`; a last use that cannot be saved is one log line, and the request goes on (MEMORY D-277)

- [x] **T-292** · MCP: browser block and rate limits
  - Part: backend
  - Done when: Requests with an `Origin` header → `403 browser_origin_not_allowed`; no CORS for `/mcp`; rate-limit group `mcp` (30 per minute, 1,000 per day per token, `RATE_LIMIT_MCP_PER_MINUTE_TOKEN`, `RATE_LIMIT_MCP_PER_DAY_TOKEN`); failed token checks use the value of the authentication limit per IP address, with a counter of their own; API tests
  - Depends on: T-291, T-080, T-285
  - Read: SECURITY §10a.2, §11; API_DESIGN §1.9, §6; ARCHITECTURE §11
  - Learn: Protecting an endpoint that costs money per call
  - Note: `McpAccessTokenRefusedError` of the check (T-291) counts for the limit of failed checks per IP; the returned token id is the key of the limits per token (MEMORY D-229)
  - Note: The specification demands `403` for an invalid `Origin` and says nothing about a missing one. The check of the SDK also answers `403`, but as plain text and not as our `403 browser_origin_not_allowed`, so our check must come first (MEMORY K-26)
  - Note: Done on 2026-12-30, together with places for parallel requests (4 per token, 8 per server process) and a time limit of 60 seconds (MEMORY D-277, D-278). Failed token checks have a counter of their own, with the value of the authentication limit. Both settings are optional; they go into `.env.example` later, together with the other missing names

- [x] **T-293** · MCP tool-call log and query tokens
  - Part: backend
  - Done when: Every MCP tool call that ends with a result or one of our error codes writes one `llm_tool_calls` row (`mcp_http` with the token id, `mcp_local` without), an unknown tool one row without its name; an unexpected error, a call over the time limit and a cancelled call are only a log line (MEMORY D-343); the query embedding of each search is recorded in `token_usages` as `mcp_query` with the token id (none for the local command); no input, result or query text; tests
  - Depends on: T-291, T-158, T-146
  - Read: DATA_MODEL `llm_tool_calls`, `token_usages`, §5; SECURITY §10a.2, §15; MEMORY D-050
  - Learn: Usage statistics without content
  - Note: Already built in T-288 and T-294: the tokens of a search as `mcp_query`, with the token id or without one. Open: the `llm_tool_calls` rows, also for the local command. The place is `call_public_tool` (`mcp_server/tool_calls.py`), which sees every known tool, its error code and its end; an unknown name ends earlier in `server.py` (MEMORY D-275, D-276)
  - Note: Done on 2026-12-30 with `transactions/mcp_tool_call_recorder.py`. An unknown tool goes through `call_public_tool` now too. A row that cannot be saved is one log line, and the client gets its result (MEMORY D-278)

- [x] **T-294** · Command `run_mcp_server_local`
  - Part: backend
  - Done when: `python -m app.command_line run_mcp_server_local` runs the MCP server over stdio for local clients; it refuses to start when `APP_ENV` is `production`; test
  - Depends on: T-289, T-027
  - Read: ARCHITECTURE §7.12; SECURITY §10a.2; RULES §2
  - Learn: Local MCP servers started by the client
  - Note: Done on 2026-12-30, before T-293, so the command writes no `llm_tool_calls` row yet. The tests of the real process are in `tests/mcp/test_local_command.py` and already cover the part "local command" of T-297 (MEMORY D-276)

- [ ] **T-295** · The AI coding assistant uses our MCP server
  - Part: other
  - Done when: A local `.mcp.json` at the repository root (not committed, no secrets) starts `run_mcp_server_local`; after the developer approves the server in the assistant, the assistant lists our public tools and searches the official sources of a local authority
  - Depends on: T-294, T-003, T-383
  - Read: RULES §1.6; MEMORY D-036
  - Learn: Being the client of your own MCP server

- [x] **T-296** · MCP tests over HTTP
  - Part: backend
  - Done when: `tests/mcp/`: an SDK client over HTTP lists the tools, resource and prompt, calls every tool, and checks that no personal data is returned, that bad tokens get the same 401 and that `Origin` gets 403
  - Depends on: T-292, T-293
  - Read: ARCHITECTURE §9; SECURITY §17; RULES §6a, §10
  - Learn: Testing a server with a real protocol client
  - Note: Done on 2026-12-30: `test_http_endpoint.py`, `test_http_access.py` and `test_http_calls.py` in `tests/mcp/`, with both generations of the protocol (ARCHITECTURE §9.2)

- [x] **T-297** · MCP tests: local command and rate limits
  - Part: backend
  - Done when: `tests/mcp/`: an SDK client over the local command lists and calls the tools; per-token and failed-token limits return 429; tokens and queries do not appear in logs
  - Depends on: T-296, T-294
  - Read: ARCHITECTURE §9; SECURITY §17; RULES §10
  - Learn: Testing the same server through two transports
  - Note: Done on 2026-12-30. The local command: `test_local_command.py`, now also with its `mcp_local` rows

- [ ] **T-298** **[Check K-27]** · Manual check with the MCP Inspector
  - Part: backend
  - Done when: The MCP Inspector connects to the local `/mcp` with a development token and to the local command; tools, resource and prompt work; the current usage is recorded in MEMORY.md
  - Depends on: T-297
  - Read: RULES §1.5
  - Learn: Exploring an MCP server by hand
  - Note: What the check needs: the local API with Redis and the database (without Redis every request gets `503`), an active authority with a ready source, and a token that an admin creates under "MCP access tokens". Address `http://localhost:8000/mcp` without a slash at the end, transport Streamable HTTP, own header `Authorization: Bearer <token>`. The request must not come straight from the page of the Inspector: a browser sends `Origin` and gets `403`. A search with the real embedding model costs money. To look at: 3 tools, 1 resource, 1 prompt, the new rows in `llm_tool_calls`, and `401` after the token is revoked (MEMORY D-277)

- [x] **T-299** · Frontend: admin MCP access tokens
  - Part: frontend
  - Done when: List with partner, prefix, expiry, last use and validity; create with optional expiry, show the token once with a copy button and a warning; revoke with confirmation; component tests
  - Depends on: T-287, T-118
  - Read: PRD AD-14; API_DESIGN §5.9; SCREENS S-23
  - Learn: UI for secrets that are shown only once
  - Note: The full token is only in the state of the open dialog and never in a cache. A lost answer has its own text, because a token may exist then that nobody has seen (MEMORY D-354)

- [ ] **T-300** · README: connecting an MCP client
  - Part: other
  - Done when: `README.md` explains how a partner connects an MCP client with a token (supported clients from K-25) and how a developer uses the local command
  - Depends on: T-298, T-299
  - Read: ARCHITECTURE §13.5; PRD §6.11
  - Learn: Documentation for external users of an API
  - Note: The README needs a decision of the developer first: how it names the clients of K-25, because no file of the repository may name some of these products (MEMORY D-296, K-25)


### M15 Payments

- [ ] **T-301** **[Developer]** **[Check K-16]** · Stripe account in test mode
  - Part: other
  - Done when: Stripe test account; card, PayPal and SEPA for subscriptions in Germany checked; Customer Portal configured; test keys and webhook secret in `.env`; result in MEMORY.md
  - Depends on: —
  - Read: ARCHITECTURE §7.6, §13.5; SECURITY §14
  - Learn: Stripe products, prices and the Customer Portal
  - Note: Partly done on 2027-01-01 in the sandbox: cards, Apple Pay, PayPal and SEPA direct debit are on, Link is off. The portal shows invoices and payment methods, cancels only at the end of the period and asks no survey; name and billing address can be changed, email and phone cannot; no change of plan or quantity, no pause
  - Note: The key is in the local `.env` since 2027-01-02, and the payment page of the sandbox offers card, PayPal and SEPA direct debit for a monthly subscription. A test subscription was paid with each of them on 2027-01-02, so K-16 is done. The webhook secret was in the local `.env` only for this check; without it the checkout answers `503`, so it is needed again for T-311. The approval of PayPal for the live mode is requested before a launch (T-382)

- [x] **T-302** · Payment adapter
  - Part: backend
  - Done when: `integrations/payment/` (products, prices, customers, checkout session, subscriptions, portal session) with fake; tests. The check of the webhook signature comes with T-307
  - Depends on: T-301
  - Read: ARCHITECTURE §8; SECURITY §14
  - Learn: Wrapping a payment SDK
  - Note: Only a key of the test mode is accepted (MEMORY D-280, D-282). Before a public launch: change `STRIPE_SECRET_KEY_PATTERN` in `core/config.py`

- [x] **T-303** · Task `create_missing_stripe_prices`
  - Part: backend
  - Done when: Creates Stripe products and prices for `pending` prices (Beat and on demand); `synced` or `failed`; task tests
  - Depends on: T-302, T-204, T-126
  - Read: DATA_MODEL §5, §12; MEMORY D-031
  - Learn: Keeping local records in sync with Stripe

- [x] **T-304** · `POST /billing/checkout-sessions`
  - Part: backend
  - Done when: Checkout session for the current price; `subscription_already_active`, `plan_not_available`; API tests
  - Depends on: T-303, T-209
  - Read: API_DESIGN §4.8
  - Learn: Hosted payment pages
  - Note: Prevent two paid subscriptions that run at the same time, also when a user opens the checkout twice: no unique rule of the database stops them (MEMORY D-223)

- [x] **T-305** · `POST /billing/portal-sessions`
  - Part: backend
  - Done when: Portal session; `no_billing_account`; API tests
  - Depends on: T-304
  - Read: API_DESIGN §4.8
  - Learn: Self-service subscription management

- [x] **T-306** · `GET /billing/invoices`
  - Part: backend
  - Done when: Own invoices, paginated; API tests
  - Depends on: T-203, T-026, T-076
  - Read: API_DESIGN §4.8; PRD B-06
  - Learn: Showing documents from a provider

- [x] **T-307** · Webhook: signature and deduplication
  - Part: backend
  - Done when: `POST /billing/webhook` reads the raw body, verifies the signature, stores each event id once; `invalid_stripe_signature`; API tests
  - Depends on: T-302, T-203
  - Read: SECURITY §14; API_DESIGN §4.8
  - Learn: Webhook security and idempotency
  - Note: The setting `STRIPE_WEBHOOK_SECRET` and the check of the signature in `integrations/payment/` come with this task (T-302 left both out)

- [x] **T-308** · Webhook: subscription events
  - Part: backend
  - Done when: Checkout completed and subscription updated or deleted change the local subscription (`active`, `past_due`, `canceled`) and the payment method type; trial ends on payment; tests
  - Depends on: T-307, T-304
  - Read: ARCHITECTURE §7.6
  - Learn: Webhooks as the source of truth
  - Note: Open point, to decide in this task: `past_due` makes the account read-only at once, although Stripe still tries the payment again. Decide whether the user gets a few more days (MEMORY D-224)
  - Note: A payment creates a new row that starts as `active`; the trial row only becomes `expired` (DATA_MODEL §11). Handle a second running paid subscription and log a warning; the database does not refuse it. A payment method type that we do not know is saved as `other`. A canceled subscription needs `canceled_at`. A trigger refuses every UPDATE that names `user_id` or `is_trial`, also with the same value, so an upsert must not list these columns in its SET part. `is_trial` must fit the type of the plan: a paid row only with a `paid` plan. The database does not check this, so the service checks it and a test proves it (MEMORY D-223)
  - Note: Two running paid subscriptions of one user are still possible in rare cases (the gap in MEMORY D-282). Save both, write one `ERROR`, and decide with the developer which one is ended and whether the money goes back
  - Note: A SEPA subscription can be `active` at Stripe while its first payment is still on the way. Decide whether access starts only with `invoice.paid`. The metadata of each subscription has our `user_id` and `plan_price_id`; check both against our rows
  - Note: The email before the end of a trial says "If you do nothing, you will not be charged". Check this sentence again when payments exist, also for a user with an open invoice (MEMORY D-281)
  - Note: All points are answered in MEMORY D-283. The sentence of the trial email is still true: a trial has no subscription at Stripe and never turns into a paid one, and who has a running paid subscription gets no such email

- [x] **T-309** · Webhook: invoice events
  - Part: backend
  - Done when: Invoice events create and update `invoices`; tests
  - Depends on: T-308
  - Read: ARCHITECTURE §7.6; DATA_MODEL §11
  - Learn: Mirroring provider data
  - Note: The table refuses a negative amount and any status except `draft` without number or date, so check these values before saving. A trigger refuses every UPDATE that names `user_id` or `subscription_id`, also with the same value, so an upsert must not list these columns in its SET part. Decide three cases (Stripe documentation, read on 2026-12-25): Stripe deletes a draft, but our row can never be deleted; Stripe can set `paid` back to `open` when a payment is removed; a total below 0 (MEMORY D-223)
  - Note: When the account is already `deleted` and an invoice arrives, leaves `draft` or gets another `issued_at`, count `identity_data_retained_until` again with `IdentityDataRetention`, in the same transaction and under the lock of the account. The day only moves to a later one. `users` already imports `billing`, so plan the direction of this call first. A `purged` account has no identity data any more and stays as it is (MEMORY D-381)

- [x] **T-310** · Tasks `repair_payments` and `repair_payments_of_user`
  - Part: backend
  - Done when: Re-reads a subscription from Stripe when needed (e.g., missed event); task tests
  - Depends on: T-309
  - Read: ARCHITECTURE §7.6
  - Learn: Repairing missed events
  - Note: The plan called it `sync_subscription_status`. The hourly run and the run for one user use the same function as the webhook (MEMORY D-283)
  - Note: The check with the sandbox (`scripts/check_stripe_payments.py`, ARCHITECTURE §12.2) passed on 2027-01-02, both parts. In the dashboard of the sandbox a subscription now stays overdue after the last failed try; new tries for SEPA are off for now (MEMORY D-283, T-382)

- [ ] **T-311** · Frontend: choose a plan and pay
  - Part: frontend
  - Done when: Plan cards, redirect to Checkout, upgrade message at the limit; component tests
  - Depends on: T-210, T-304
  - Read: PRD B-03–B-04, B-07; SCREENS S-15
  - Learn: Payment user experience
  - Note: `409 subscription_already_active` also comes for a user whose first direct debit failed: the old subscription still runs at Stripe. Then show the way to the portal, where the user pays. `503` also comes when the server has no webhook secret (MEMORY D-283)

- [ ] **T-312** · Frontend: return from Checkout
  - Part: frontend
  - Done when: Return page waits (polling) until the webhook result is visible; component tests
  - Depends on: T-311, T-308
  - Read: ARCHITECTURE §7.6; SCREENS S-15
  - Learn: Eventual consistency in the UI
  - Note: `usePollingQuery` polls only while a status is `queued`, `pending` or `processing`; a subscription status is none of these, so this task must decide how "still waiting for the webhook" maps to the hook (MEMORY D-147).
  - Note: Each `GET /billing/subscription` starts a comparison with Stripe when it is needed, at most once a minute. So asking this route again is enough, also when the event was lost. Waiting for `is_trial: false` and `active` is the sign of success. With SEPA the access starts before the money has arrived (MEMORY D-283)

- [ ] **T-313** · Frontend: manage subscription and invoices
  - Part: frontend
  - Done when: "Manage subscription" opens the Portal; invoice list with Stripe links; component tests
  - Depends on: T-312, T-305, T-306
  - Read: PRD B-05–B-06; SCREENS S-15
  - Learn: Linking to hosted pages
  - Note: The invoice list also has drafts, and they come first. A draft has no number, no date and often no link, so the row must work without them (MEMORY D-370)
  - Note: New field `access_ends_at`: while it lies ahead, a monthly payment has failed and the user still has the full access, so the page says until when and offers the portal. `past_due` with `null`: the first payment failed, no access. `active` with `canceled_at`: canceled, runs until `current_period_end` (API_DESIGN §4.8, MEMORY D-283). The page already shows the badge of a failed payment and of a canceled plan that still runs; the end of the 7 days and the way to the portal are missing


### M16 Notifications

- [x] **T-314** · Email before the end of the trial
  - Part: backend
  - Done when: One generic text in Bengali and English; `send_trial_ending_emails` runs every hour from 08:00 to 20:00 Berlin time in Beat, sends the email in the last 3 days of the trial, once per user, and sets `trial_ending_email_sent_at` only after the provider has accepted it; task tests
  - Depends on: T-270, T-208
  - Read: SECURITY §14a; ARCHITECTURE §7.6
  - Learn: Email templates without personal content
  - Note: The whole job was moved here from T-208. Set `trial_ending_email_sent_at` only for an email that was really sent, and never plan the job between 02:00 and 03:00 Berlin time (MEMORY D-224)
  - Note: Done on 2027-01-01 with the new column `trial_ending_email_next_attempt_at` (MEMORY D-281). "Done when" was changed by the developer: the texts of the inactivity warnings and of other emails come with the tasks that send them (T-342 and others), so no unused text is in the code

- [ ] **T-315** **[Developer]** · Supabase Auth emails through Mailjet
  - Part: other
  - Done when: Supabase Auth of the production project uses Mailjet as custom SMTP; a verification email arrives (the local Supabase uses Mailpit)
  - Depends on: T-269, T-374
  - Read: ARCHITECTURE §3, §13.5
  - Learn: SMTP relays
  - Note: For now the production project is our own self-hosted Supabase (MEMORY D-280). The codes for registration share the 200 emails per day of Mailjet Free with the emails of the app; the trial emails use at most 130 (MEMORY D-281)

- [x] **T-316** · Table `reminders`
  - Part: backend
  - Done when: Migration and model; the owner of a reminder is always the owner of its letter, `sent_at` is set exactly when it is sent, one reminder for a letter and a day, a sent or canceled one never changes; integration tests
  - Depends on: T-212
  - Read: DATA_MODEL `reminders`
  - Learn: Scheduling data

- [x] **T-317** · Reminder scheduling
  - Part: backend
  - Done when: When the user changes a deadline, missing reminders are added and scheduled ones that no longer fit are deleted, in the same transaction; no new reminder for today or a past day; sent and canceled ones stay; functions for the end of the analysis (T-230) and the authority change (T-281) exist; unit, integration and API tests
  - Depends on: T-316, T-236, T-046
  - Read: DATA_MODEL §5; PRD E-07, N-03
  - Learn: Scheduling future events
  - Note: `PATCH /letters/{letter_id}` changes `user_deadline` without any reminder. This task adds the rescheduling in `update_letter` of `features/letters/service.py`, in the same transaction, for a new date and for `null` (then the date of the AI is valid again). A date in the past is allowed there and gets no reminder (MEMORY D-226)

- [x] **T-318** · `PATCH /me/notification-settings`
  - Part: backend
  - Done when: Validation (1–60, distinct, at least one day); new days reschedule the reminders of all letters with a deadline after today with a fixed number of statements; new days and a new deadline at the same moment give the right state; API tests
  - Depends on: T-317, T-091
  - Read: API_DESIGN §4.3
  - Learn: Settings with side effects

- [x] **T-319** · Web push adapter
  - Part: backend
  - Done when: A command creates the VAPID keys; package `integrations/web_push/` with the real adapter (http-ece, PyJWT, httpx) and a fake; only addresses of known push services; tests
  - Depends on: T-014
  - Read: ARCHITECTURE §7.5
  - Learn: The Web Push protocol
  - Note: Done on 2026-12-30 together with T-320, with http-ece in place of pywebpush (MEMORY D-377). The developer creates the keys of the local setup once with `create_vapid_keys` (ARCHITECTURE §12.4)

- [x] **T-320** · Push subscription endpoints
  - Part: backend
  - Done when: `GET`, `POST` (update when the endpoint exists) and `DELETE /me/push-subscriptions`; API tests
  - Depends on: T-319, T-076
  - Read: API_DESIGN §4.3
  - Learn: Storing device subscriptions
  - Note: Done on 2026-12-30. The address moves with the browser to the next user of a shared device, a user has at most 10 browsers, and `DELETE /me` and the data export know the new table (MEMORY D-377)

- [ ] **T-321** · Task `send_due_reminders`
  - Part: backend
  - Done when: Daily in Beat; email and push with generic text; invalid push subscriptions removed; never sends twice; task tests
  - Depends on: T-317, T-320, T-314
  - Read: ARCHITECTURE §7.5; SECURITY §14a
  - Learn: Idempotent daily jobs
  - Note: Take the scheduled rows with `remind_on` up to today in Berlin, not only equal to today, because the worker can be down for a day. When the deadline is already over, cancel. When several days of one letter are due, send only once and cancel the others. Check the deadline and the two switches again at the moment of sending. Set `reminder_status` and `sent_at` in one `UPDATE`; a sent or canceled row cannot change any more. A row can disappear at any time, and the job follows the lock order user, letters, reminders, or locks only the reminder (MEMORY D-228)
  - Note: Decided by the reviewer: the status is set to `sent` after the provider has accepted the message, because a missed deadline is worse than a second message. To keep second messages rare: each reminder has its own short transaction; the row is claimed, so two workers never send it together; no lock is held while the provider is called; an idempotency key made from the reminder id is passed on where the provider supports one. Email and push are separate: when one of them was accepted, a retry never sends that one again. This task decides how this is stored; a new column is allowed (MEMORY D-228)
  - Note: The settings page `/notifications` (S-14) exists since T-322, so users already choose their days and the email switch. No reminder is sent before this task, also not by email (MEMORY D-354)
  - Note: How to use the adapter: `create_web_push_sender(settings, clock)` gives the sender, or `None` when the server has no VAPID keys; then skip push and send only the email. Call `send_message` for each row of `push_subscriptions` of the user, with a generic text, a time to live and an urgency. Delete the row only after `SUBSCRIPTION_GONE`. After `TEMPORARY_PROBLEM` try again later, and wait for `retry_after` when it is there. After `REFUSED` keep the row and do not repeat. After `ACCEPTED` set `last_successful_push_at`; this also counts as a use for the limit of 10 browsers. Never hold a lock or a transaction during the call, and never log the address. With a new VAPID key pair the services answer `REFUSED` for every old row, not "gone" (MEMORY D-377)
  - Note: "Daily in Beat" means: every hour, at a minute that no other job has, and the job checks itself that it is not night. Beat never makes up a missed run. Tests for a pause of an hour, of three days and for a run that ended in the middle (RULES §4.4, MEMORY D-284)
  - Note: The browser asks for its subscription in the list after one day. So never delete a row for another reason than `SUBSCRIPTION_GONE`, the limit of 10 browsers or a wish of the user: a missing row turns push off on this device (MEMORY D-379)
  - Note: The sender never raises an error for a broken address or key of one subscription; it gives `REFUSED`. The job must still handle each reminder on its own, so an unexpected error in one reminder never stops the others. A test proves this with a sender that raises. This task also adds a step to the job `docker` of the CI that imports the real sender in the built image: today nothing imports `http_ece` at the start, so a missing package would not be seen (MEMORY D-377)
  - Note: Use the hourly way of T-314, not one fixed time of the day, because the host can be off at times: run every hour, check the hour in the job, claim each reminder directly before the call, and save the result only with the own claim (`billing/trial_ending_email_service.py`, MEMORY D-280, D-281). The text of the reminder email is written in this task

- [x] **T-322** · Frontend: reminder settings
  - Part: frontend
  - Done when: Email and push switches and reminder days; component tests
  - Depends on: T-318, T-106
  - Read: PRD N-01–N-03; SCREENS S-14
  - Learn: Settings pages
  - Note: Add the item "Reminders" to `userNavigationItems` (`client_side/features/users/user-navigation.ts`, MEMORY D-328)
  - Note: The new menu item also changes the lists of items in `tests/e2e/site-header.spec.ts` and `tests/e2e/user-navigation.spec.ts` (found in T-240)
  - Note: Done without the two points above and without push. The measured bottom bar has no room for a sixth item at 375 px in English, so the way to the page is a link card on S-09. The push switch comes with T-323 (MEMORY D-354)

- [x] **T-323** · Frontend: push permission and notifications
  - Part: frontend
  - Done when: Permission asked only after enabling push; the service worker shows notifications; device list; component tests
  - Depends on: T-322, T-320, T-059
  - Read: PRD N-02, P-03; ARCHITECTURE §6; SCREENS S-14
  - Learn: Browser permissions at the right time
  - Note: Build the push switch and the device list on `/notifications` here. T-322 left them out, because nothing could send a push message yet. The switch must work with the one "Save" button of the form; decide in the plan when the browser asks for the permission (MEMORY D-354)
  - Note: Rules for the browser side. (1) A logout or a change of the user on a device must remove the subscription, or the next person at this device sees the messages of the person before: at the logout delete it with `DELETE /me/push-subscriptions/{id}` and call `unsubscribe()` in the browser; after a login of another user, only `unsubscribe()`, never a `POST` for the new user (corrected on 2026-12-30, MEMORY D-379). The session can also end without a logout, so check it at every start of the app. (2) `NEXT_PUBLIC_VAPID_PUBLIC_KEY` must be the same as `VAPID_PUBLIC_KEY` of the server. A browser with a subscription for another key must unsubscribe and subscribe again. (3) `503 service_unavailable` on `POST` means that push is off on this server; hide the switch or say so. (4) The service worker reads `title`, `body` and `url` from a JSON text with spaces at its end, and it opens only a `url` of the own app (MEMORY D-377)
  - Note: Done on 2026-12-30. The switch of the account is a checkbox of the form, and each device has its own button in a second card (MEMORY D-379). What only a real phone can prove is in T-324

- [ ] **T-324** **[Check K-18]** · Push on iPhone and iPad
  - Part: frontend
  - Done when: Push works on an installed PWA on iOS, or the current limits are known; result in MEMORY.md
  - Depends on: T-323
  - Read: ARCHITECTURE §13.5
  - Learn: Platform limits of PWAs
  - Note: Also check the current iOS splash screen requirements of UI_DESIGN §18.1 on the installed PWA (open since T-058).
  - Note: Hand test of T-323, which used a fake push service (MEMORY D-379). It needs a server with VAPID keys, HTTPS and a real message (T-321). On an iPhone with the app on the home screen, and on Android with Chrome: (1) one click shows the question of the system, and push is on after "Allow"; (2) "Do not allow" shows the help text, and the words fit the settings of the phone; (3) a message with Bengali text shows, also with the app closed, and a click opens the app; (4) after a logout no message shows, also when the phone was offline at the logout and the app was opened again; (5) another user logs in and gets no message of the first one; (6) push still works after some days and after a restart of the phone. In Safari of an iPhone without the app: the text about the home screen shows. Also once on a Mac with Safari and with Firefox


### M17 Admin Overviews

- [x] **T-325** · `GET /admin/transactions`
  - Part: backend
  - Done when: Filters, pagination, tokens per transaction; no content; API tests
  - Depends on: T-145, T-110, T-026
  - Read: API_DESIGN §5.6; PRD AD-06
  - Learn: Joining and aggregating data
  - Note: The sum of the tokens of a transaction must show when one of its rows has `token_counts_complete = false`. Then the sum is only a smallest value, and the real cost can be higher (MEMORY D-343)

- [ ] **T-326** · `GET /admin/statistics`
  - Part: backend
  - Done when: Default period; counts per authority, user and ingestion tokens, fallback calls, letters with an unsupported or user-changed authority, tool calls per tool, MCP calls and query tokens per token; API tests
  - Depends on: T-325, T-157, T-281
  - Read: API_DESIGN §5.6; PRD AD-07
  - Learn: Aggregation queries
  - Note: Every sum of tokens also gives the number of rows with `token_counts_complete = false` (MEMORY D-343). T-325 shows only a yes or no for one transaction
  - Note: Use `get_list_period` and `build_period_conditions` of `core/list_period.py` for `from` and `to`. The default period (first day of the month to today) is not in there yet. The route goes into `admin/admin_router.py`, and the test of all admin routes finds it by itself (MEMORY D-370)

- [x] **T-327** · `GET /admin/users`
  - Part: backend
  - Done when: Search by customer number or email; audit entry per view; no encrypted columns except names; API tests
  - Depends on: T-112, T-083
  - Read: API_DESIGN §5.7; PRD AD-08
  - Learn: Privacy-aware admin queries

- [x] **T-397** · Help path for a person blocked by a false identity match
  - Part: backend
  - Done when: A real new person whose name and date of birth match another account has a help path, decided and built (for example a contact address in the `409` message and a manual check by an admin); the docs and tests are updated
  - Depends on: T-085, T-110, T-327
  - Read: API_DESIGN §4.2; PRD A-07; MEMORY D-123, D-189
  - Learn: Manual review path for a blocked registration
  - Open question: A real new person whose name and date of birth match another account (for example a common name with a 01.01 birth date) stays blocked, and the docs give no help path. Decide a help path (for example a contact address in the 409 message and a manual check) in this task. **Answered in MEMORY D-375.**
  - Note: The developer checks the case by hand and runs `allow_shared_identity --email <email>`; then this email can register one time in 14 days (ARCHITECTURE §7.8). No page and no new endpoint. The contact address comes with T-379; Notes in T-089, T-090 and T-103. The same package lets the change to a new encryption key read each table in windows (MEMORY D-376)

- [x] **T-328** · `GET /admin/invoices`
  - Part: backend
  - Done when: Filters, pagination, payment method type only; audit entry per view; API tests
  - Depends on: T-112, T-203
  - Read: API_DESIGN §5.7; PRD AD-09
  - Learn: Showing only what is allowed

- [ ] **T-329** · Admin: list and create plans
  - Part: backend
  - Done when: `GET` and `POST /admin/plans` with audit; Stripe sync started for paid plans; API tests
  - Depends on: T-303, T-112
  - Read: API_DESIGN §5.5; PRD AD-11
  - Learn: Admin-configured business values
  - Note: A trial plan never gets a price. The database does not check this, so the service checks it and a test proves it (MEMORY D-223)

- [ ] **T-330** · Admin: update plans and set prices
  - Part: backend
  - Done when: `PATCH /admin/plans/{id}` and `POST /admin/plans/{id}/prices`; `active_trial_plan_exists`, `price_not_allowed_for_trial_plan`; API tests
  - Depends on: T-329
  - Read: API_DESIGN §5.5
  - Learn: Versioned prices
  - Note: One letter with 3 pages costs about 0.20 to 0.35 USD for the models (an estimate, its assumptions are in MEMORY D-339). Compare the limits and the price of each plan with it before the launch
  - Note: Before the prices are set, measure the real cost with about 20 invented letters, with chat, preview and German letter. This needs its own approval, because it makes paid calls. With the estimate, 15 letters of a plan for 4.99 EUR can cost up to 15 × 0.33 = 4.95 EUR, so nothing would be left (T-466)
  - Note: Measure with the same letters what one letter and one chat question use in units (input tokens + 5 × output tokens), and how often a call has no complete counts. Both defaults of the usage limit, 1,500,000 and 50,000 units, are estimates until then (MEMORY D-346)
  - Note: With the measured values, the usage limit must be so high that a normal letter with all questions of the plan, each with one tool call, stays below it. Today the plan allows 20 questions, and the estimate gives only about 19 (MEMORY D-346)
  - Note: First measurement of a chat question, with short invented letters and not the final one (54 answers): median 9,066 units and 0.015 EUR, largest 16,297 units and 0.027 EUR. A normal letter leaves about 1,287,500 of the 1,500,000 units, enough for about 142 median or 79 largest questions of this size, so all 20 questions fit here. Long letters, a long history and long search results are not measured (MEMORY D-347)
  - Note: Later trial, also with short invented letters (60 answers): median 12,116 units, largest 36,301 units and 0.06 EUR for one question with 6 calls. Use these values and not the first ones: 1,287,500 units are enough for about 106 median or 35 largest questions, so all 20 questions still fit here (MEMORY D-348)
  - Note: The spend cap of the Google project is 8 EUR per month today. The developer raises it before the launch, or all AI steps stop when it is reached. Work that runs while the cap is closed fails for good, so decide MEMORY K-139 together with the new amount. Open: whether the use of the fallback model on Vertex AI counts for this cap (MEMORY K-123)
  - Note: A trial plan never gets a price. The database does not check this, so the service checks it and a test proves it (MEMORY D-223)

- [x] **T-331** · `GET /admin/audit-logs`
  - Part: backend
  - Done when: Filters and pagination; read only; API tests
  - Depends on: T-112, T-026
  - Read: API_DESIGN §5.8
  - Learn: Filtering logs

- [ ] **T-332** · Frontend: admin transactions and statistics
  - Part: frontend
  - Done when: Tables and period filter, including the recognition, tool and MCP numbers; transactions without an authority shown as such; component tests
  - Depends on: T-118, T-326
  - Read: PRD AD-06–AD-07; SCREENS S-20
  - Learn: Data tables
  - Note: When `token_counts_complete` is `false`, show the tokens as "at least", because the real numbers are higher. Send `from` and `to` as `YYYY-MM-DD` and leave an empty field out: an empty value is `422` (MEMORY D-370)
  - Note: Use `AdminFilterForm` with its two period fields, `useAdminList` and `AdminListFrame` of `features/admin` (MEMORY D-353)
  - Note: This page adds a link to the admin rail. Check that every link can still be reached in a low window: `test_admin_rail_stays_reachable_in_a_low_window` (400 px high) checks it only after scrolling (DESIGN_HANDOFF §6, S-16)

- [x] **T-333** · Frontend: admin users and invoices
  - Part: frontend
  - Done when: Search, tables and pagination; component tests
  - Depends on: T-118, T-327, T-328
  - Read: PRD AD-08–AD-09; SCREENS S-21, S-22
  - Learn: Search UIs
  - Note: Every request writes an audit entry, also for each page. So search with a button or the Enter key and not at each letter, and switch off the automatic reload when the window gets the focus (MEMORY D-370)
  - Note: The search text can be an email address. Keep it out of the address of the page, because the host of the frontend and the browser history would store it (SECURITY §15)
  - Note: `subscription_status` has all five values; `null` means that the user never had a subscription. With `past_due`, `canceled` and `expired` the account is read-only: the user can still log in and read, so do not call it "no access". Email and names are `null` for a purged account. An invoice that is a draft has no number and no date (MEMORY D-370)

- [x] **T-334** · Frontend: admin audit log
  - Part: frontend
  - Done when: Filters and pagination; component tests
  - Depends on: T-118, T-331
  - Read: PRD AD-13; SCREENS S-24
  - Learn: Read-only views
  - Note: The filter for an admin needs the `user_id`. Each entry has it as `admin_user_id`, so the page never searches in the users list for it and writes no audit entry (MEMORY D-353)

- [ ] **T-335** · Frontend: admin plans
  - Part: frontend
  - Done when: List, create, edit plans, set a new price, Stripe sync status; component tests
  - Depends on: T-118, T-330
  - Read: PRD AD-11; SCREENS S-19
  - Learn: Forms with business constraints

- [ ] **T-336** · Privacy test for admin
  - Part: backend
  - Done when: An automated test calls every admin endpoint and fails if a response contains letter, header, translation, explanation, preview, chat, reply, case, contact, address, date of birth or reference number fields, or an MCP access token outside its creation response
  - Depends on: T-335, T-326, T-327, T-328, T-331, T-201, T-299
  - Read: PRD AD-10, §11
  - Learn: Testing a privacy promise


### M18 Data Rights and Retention

- [x] **T-337** · `DELETE /me`
  - Part: backend
  - Done when: Recent login and confirmation required; account set to `deleted`; Auth user disabled and sessions revoked; API tests
  - Depends on: T-076, T-082
  - Read: API_DESIGN §4.3, §2.4; PRD H-05
  - Learn: Re-authentication for dangerous actions
  - Note: Done on 2026-12-29 together with T-234 and the possible parts of T-338 (MEMORY D-373). One transaction locks the user, marks the account, deletes the address and all letters and ends the exports. After the commit, the sessions end and the login is disabled; the job `disable_logins_of_deleted_accounts` repeats the second part every 10 minutes. New column `users.login_disabled_at`. `test_every_table_is_deleted_or_kept_for_a_reason` fails for a new table that nobody has thought about

- [x] **T-338** · Account deletion clean-up
  - Part: backend
  - Done when: Letters (with header versions, translations and chats), cases, files, push subscriptions and address deleted; payment pages and subscriptions at Stripe ended, saved payment methods removed; task tests and a check in the sandbox
  - Depends on: T-337, T-234, T-308, T-320
  - Read: ARCHITECTURE §7.4
  - Learn: Deleting data across features
  - Note: An upload can still run while the account is deleted. It saves its rows first and its files after them, and it checks the account only at its start. So this task must find a letter that appears after the deletion began, for example with a second look at the end (MEMORY D-225)
  - Note: As in T-234, read the `pdf_storage_path` of all reply documents of the account, drafts and versions, before the rows are gone, and delete these files in the bucket `replies`. A locked version cannot be deleted alone, only together with its letter. T-343 reuses this (MEMORY D-336)
  - Note: At Stripe, end every open checkout session of the user and every subscription that is not ended, also one that has no row here, because the webhook can be late. A request for a payment page that runs during the deletion can still open one, so look a second time at the end. Decide what happens to the customer at Stripe: it holds the email address. A user can have a second, unused customer there; our user id in the metadata finds both (MEMORY D-282)
  - Note: Until this task, a deleted account with a subscription still pays. The webhook and the repair already save what happens to it, never open the account again and move `identity_data_retained_until` only to a later day. So end the subscription at Stripe and let them save the end. When the customer itself is deleted, the repair no longer finds it: take `stripe_customer_id` away or read the last state first (MEMORY D-283)
  - Note: The reminders go with their letters by the cascade, also sent and canceled ones; no own step is needed. Change the row of the user first and the letters after it (lock order, MEMORY D-228)
  - Note: Call `end_all_exports_of_user` (`users/data_export_service.py`) in the same transaction, after the letters are deleted: it ends every export, also a running one, and deletes the files after the commit. The rows of the files must stay until the daily job has run, so do not delete the row of the user or its exports here (MEMORY D-371)
  - Note: The cancelled Stripe subscription can bring a last invoice after the deletion, or change an old one. Then the last day of the identity data must move (T-309, MEMORY D-381)
  - Note: This task must handle one rare case: the row of the account is deleted while the worker stores a file of an export, and the worker is killed before its clean-up. Then the rows go by the cascade, and nobody finds this file (MEMORY D-371)
  - Note: **This task must be finished before payments go live.** T-337 already deletes the letters, their files, the reminders and the address, and ends the exports (MEMORY D-373). Still open here: cancel the Stripe subscription (T-308), or a deleted account would go on paying. The push subscriptions and the cases are done: T-320 and T-410 delete them in the same transaction (MEMORY D-377, D-382). Since T-413 the test names `user_authority_cases` with the tables that also become empty when every letter is deleted (MEMORY D-383). Do the database part inside the transaction of `delete_account`, and call Stripe after the commit with a job that repeats it, like the login. The task `delete_account_files` is not needed: `delete_pending_files` does its work
  - Note: The Note about a second look at the end is answered: the upload locks the account and ends with `403 account_deleted`. Everything new that saves rows of a user calls `keep_account_open` first in its transaction. The row of the user is never deleted by T-337, so the rare case of the Note above cannot happen there (MEMORY D-373)
  - Note: Done on 2027-01-02 (MEMORY D-385). `billing/payment_end_service.py` and the job `end_payments_of_deleted_accounts` end the payments after the commit; new columns `users.payments_ended_at` and `users.payment_end_next_attempt_at`. The local worker container must be restarted once, because it does not load new tasks by itself. The rare lost file of an export moved to T-345: nothing in the app deletes a row of `users`, so the rows of the export files stay, and the daily job finds every file

- [x] **T-339** · Data export: table and endpoints
  - Part: backend
  - Done when: Table `data_exports`; `POST` and `GET /me/data-exports`; download token; export rate limit; `data_export_expired`; API tests
  - Depends on: T-140, T-080
  - Read: API_DESIGN §4.3; DATA_MODEL `data_exports`
  - Learn: Data portability
  - Note: `create_download_token` does not check the ownership; this endpoint checks it first (MEMORY D-215)
  - Note: Done on 2026-12-29: also the table `data_export_files` with one row per ZIP file. The database allows only one open export per user, and a second request gets this one back without counting for the limit. The download token is for one part (API_DESIGN §4.3, MEMORY D-371)

- [x] **T-340** · Task `export_user_data`
  - Part: backend
  - Done when: Builds the encrypted ZIP with the contents of PRD H-06; task tests
  - Depends on: T-339, T-127
  - Read: PRD H-06
  - Learn: Building archives safely
  - Note: Supabase Storage limits the size of one file (50 MB on the Free plan), and our bucket `exports` has a limit of 50 MiB. An export with many letters can be larger. This task decides what happens then (MEMORY K-94)
  - Note: The export contains the reminder settings of the user, not the rows of `reminders` (MEMORY D-228)
  - Note: Done on 2026-12-29: one or more ZIP files of at most 40 MiB, built letter by letter (this answers K-94). Each feature gives its data through its `export_service.py`. Cases and the letter chat do not exist yet and follow with T-411 and T-416. The test `test_every_table_of_a_user_is_exported_or_has_a_reason` fails for a new table that nobody has thought about (MEMORY D-371)

- [x] **T-341** · Task `delete_expired_data_exports`
  - Part: backend
  - Done when: Exports older than 7 days are deleted; task tests
  - Depends on: T-340, T-125
  - Read: ARCHITECTURE §7.10
  - Learn: Short retention for exports
  - Note: Done on 2026-12-29 in one package with T-339 and T-340: daily at 05:00 (Berlin); the files go first, then the status `expired`; the rows of the files stay until the storage has deleted them, so the job goes on the next day. It also deletes files that a killed worker has left. The row of an export stays without its files (SECURITY §16.4, MEMORY D-371)

- [ ] **T-342** · Task `send_inactivity_warnings`
  - Part: backend
  - Done when: Warnings 30 and 7 days before deletion; never twice; task tests with the injected clock
  - Depends on: T-314, T-078
  - Read: ARCHITECTURE §7.10; PRD H-07
  - Learn: Time-based jobs
  - Note: The texts of the two warnings are written in this task, in Bengali and English; T-314 built only the email before the end of the trial. Use its hourly way, because the host can be off at times. An account is deleted only when its warnings were really sent in time (MEMORY D-280, D-281)
  - Note: Every hour, and the job checks itself that it is not night. Beat never makes up a missed run, so a warning whose day has passed is sent late and never left out (RULES §4.4, MEMORY D-284)

- [ ] **T-343** · Task `delete_inactive_accounts`
  - Part: backend
  - Done when: Accounts inactive for 3 years are deleted like a user deletion; task tests
  - Depends on: T-342, T-338
  - Read: ARCHITECTURE §7.10; PRD H-07
  - Learn: Reusing deletion logic
  - Note: Every hour, and every account that is due, not only those of today. Beat never makes up a missed run. A pause of the host must never shorten the time between a warning and the deletion (RULES §4.4, MEMORY D-284)

- [x] **T-344** **[Check K-34]** · Invoice retention period
  - Part: other
  - Done when: The retention period is confirmed (lawyer or official source); value in configuration and MEMORY.md
  - Depends on: —
  - Read: SECURITY §16.4
  - Learn: Legal retention duties
  - Note: Done: `DELETE /me` fills `users.identity_data_retained_until`; the command `set_missing_identity_data_periods` fills it once for the accounts that were deleted before, and it must run after the deployment. The period comes from the official sources; one question for a lawyer or tax adviser stays open in K-34 (MEMORY D-381)

- [ ] **T-345** · Task `purge_expired_identity_data`
  - Part: backend
  - Done when: After the retention period, email, names and date of birth are removed and the Auth user deleted; status `purged`; task tests
  - Depends on: T-344, T-338
  - Read: SECURITY §16.4; DATA_MODEL §5
  - Learn: Pseudonymisation
  - Note: An empty `identity_data_retained_until` never means "purge now": skip these accounts. `login_disabled_at` may keep its value on a `purged` account (MEMORY D-373)
  - Note: `identity_data_retained_until` is the last day on which the data stays, as a Berlin day: purge from the next Berlin day on, never on the day itself. Under the lock of the account, count the day again with `IdentityDataRetention` and the newest invoice, because an invoice can have arrived after the deletion. Is the new day later, save it and do not purge (MEMORY D-381)
  - Note: Every hour, and every account whose last day has passed, not only those of yesterday. Beat never makes up a missed run (RULES §4.4, MEMORY D-284)
  - Note: Before the first purge on the live system, ask the question of K-34: may email and date of birth stay for the whole period of the invoices?
  - Note: Delete the customer at Stripe too, because it holds the email address. Purge an account only when `payments_ended_at` is filled. Look for all its customers as T-338 does (`users.stripe_customer_id`, the list by email and the search for our user id), before the email is deleted here: a user can have a second, unused one. Delete only a customer with our user id in its metadata; one that is already gone is a success. First check in the documentation of Stripe what stays there after the deletion, for example the invoices, and take `stripe_customer_id` away, or the repair no longer finds the customer (MEMORY D-283, D-385)
  - Note: Moved from T-338: a file of an export could be lost when the row of the user goes away while the worker stores it. Today nothing deletes a row of `users`, also not a deletion of the account. This task keeps the row too (`purged`), so build something only when it ever deletes rows of `users` or `data_export_files` (MEMORY D-371, D-385)

- [ ] **T-346** · Registration after purge
  - Part: backend
  - Done when: A purged person registers as a new account with `previous_user_id` and no trial; the identity hash moves; tests
  - Depends on: T-345, T-084, T-205
  - Read: ARCHITECTURE §7.8; MEMORY D-010
  - Learn: Linking records without personal data

- [ ] **T-347** · Other retention jobs
  - Part: backend
  - Done when: `purge_old_audit_logs` (after 2 years), deletion of Stripe events older than 1 year and `purge_old_tool_calls` (tool-call log after 1 year); task tests
  - Depends on: T-111, T-307, T-125, T-157
  - Read: SECURITY §16.4; DATA_MODEL §5
  - Learn: Retention for logs
  - Note: `purge_old_tool_calls` works with the trigger on `llm_tool_calls`: it lets rows be deleted only when they are older than 1 year (T-157, MEMORY D-217)
  - Note: Delete also the rows of `data_exports` that are `expired` or `failed` and have had no files for 90 days (SECURITY §16.4). Never delete a row that still has rows in `data_export_files`: they name files that the storage has not deleted yet (MEMORY D-371)

- [x] **T-348** · Command `start_reencryption`
  - Part: backend
  - Done when: The command enqueues `reencrypt_with_current_key`; test
  - Depends on: T-027, T-042
  - Read: SECURITY §5.3
  - Learn: Operations commands

- [x] **T-349** · Task `reencrypt_with_current_key`
  - Part: backend
  - Done when: Re-encrypts columns and files with an old key version in batches; tests with two key versions
  - Depends on: T-348, T-127, T-131
  - Read: SECURITY §5.3
  - Learn: Rotating keys without downtime
  - Note: Decided (MEMORY D-334): on `letter_header_versions` (T-404) a trigger allows the update only with another key version in the first byte, the same length and no other changed column. So update only this one column, and only rows with an old key. The database cannot see the content: decrypt the new value and compare it with the old text before the update. Write the JSON text back as it was, because a new form can have another length
  - Note: Decided (MEMORY D-336): on a locked or sent row of `reply_documents` the trigger allows `german_text_encrypted` and `pdf_storage_path` only together, in one `UPDATE`, with no other changed column; for the text the same rule as above holds. Order: upload the PDF with the new key to a new path in the same folder, compare both texts and both files, update the row, delete the old file only after the commit (SECURITY §5.3). Do the same for a draft
  - Note: A new key never changes `reply_previews.text_changed_at`, or every draft would look outdated (MEMORY D-336)
  - Note: Done together with T-348 (MEMORY D-374). The tests use a storage fake and invented keys; the first run with the real storage is not tried yet. Before the first real rotation, read SECURITY §5.3 again: two deploys, then the command

- [ ] **T-350** · Frontend: delete account
  - Part: frontend
  - Done when: Password re-entry, confirmation and the result page; component tests
  - Depends on: T-338, T-106
  - Read: PRD H-05; API_DESIGN §2.4; SCREENS S-13, S-26
  - Learn: Dangerous actions in the UI
  - Note: The route exists since T-337. Body exactly `{ "confirmation": "delete_my_account" }`. `403 recent_login_required`: ask for the password again; a login through the reset link does not count. `403 forbidden` for an admin: do not show the button there. `403 account_deleted`: it is already done, show the result page. `503`: nothing was changed. The answer can take more than a minute when outside services are slow, although the account is already deleted after the first moment. A lost answer says nothing: the request may never have reached the server, and then nothing is deleted. So after a lost answer the page asks `GET /me` and shows "deleted" only on `403 account_deleted`. In every other case it does not claim that the account is deleted. After `204` every session is dead: clear all local data and the session without asking the API (MEMORY D-373)
  - Note: The dialog and the result page tell the two periods for email, name and date of birth: 90 days without an invoice, otherwise until the end of the 8th year after the year of the newest invoice. `204` has no body, so the page names the rule and not an own date (SECURITY §16.4, MEMORY D-381)
  - Note: Before the deletion, the dialog says that the paid subscription ends at once and that the app gives back nothing for the rest of the paid month. It names the plan, and it shows this part only when `GET /billing/subscription` shows a paid subscription (`active` or `past_due`). When that answer cannot be loaded, show the sentence without the name of the plan. A reactivated account does not get the subscription back (PRD H-05, MEMORY D-385)

- [x] **T-351** · Frontend: download my data
  - Part: frontend
  - Done when: Request export, wait (polling), download; component tests
  - Depends on: T-340, T-106
  - Read: PRD H-06; SCREENS S-13
  - Learn: Asynchronous downloads
  - Note: Use `usePollingQuery` with the `export_status` of every item of `GET /me/data-exports`; `ready`, `failed` and `expired` stop polling (MEMORY D-147).
  - Note: An export can have several ZIP files (`parts`). Show one download button for each part; the body of the download token needs its `part_number`. A second request while one export is open gives this one back, so the page shows no error then. A new ready export ends the older ones (API_DESIGN §4.3, MEMORY D-371)
  - Note: The page must stay easy to use with many parts: 300 large letters make 60 of them, and each part needs its own token. The design of this list is decided here (MEMORY D-371)
  - Note: Done on 2026-12-29: section "My data" on `/profile` in the basic look. A part is loaded inside the page and saved through a `blob:` address, one at a time, with cancel; the first 10 parts, then "Show all N parts". In the same package: `next dev` checks the required `NEXT_PUBLIC_*` settings at its start, and five missing backend tests of the data export. Saving on a real iPhone is still to check (MEMORY D-372, K-130)


### M19 RAG Evaluation

- [ ] **T-352** **[Developer]** · Evaluation dataset
  - Part: other
  - Done when: 42 anonymised letters (6 per launch authority, 2 from unsupported authorities, 2 on topics without a source, 2 prompt-injection letters), 12 gold chat questions, and one gold YAML file per letter, stored outside the repository
  - Depends on: —
  - Read: RAG §9.1; SECURITY §16a; MEMORY D-073
  - Learn: Building a gold-standard test set

- [ ] **T-353** · Evaluation runner
  - Part: backend
  - Done when: `run_rag_evaluation --dataset <path>` runs the real pipeline (including authority recognition) for each letter and the gold chat questions, and keeps the outputs and tool calls
  - Depends on: T-230, T-264, T-027, T-257, T-226
  - Read: RAG §9.2
  - Learn: Running a pipeline offline
  - Note: The model calls of an evaluation run have no transaction, so they do not fit into `token_usages` (T-145). Decide in this task where the run counts its tokens (MEMORY D-216).

- [ ] **T-354** · Evaluation metrics
  - Part: backend
  - Done when: The metrics of RAG §9.3 (including authority recognition, unsupported letters, honest "nothing found" and chat tool use) are computed against the gold files; unit tests with sample data
  - Depends on: T-353
  - Read: RAG §9.3
  - Learn: Measuring LLM quality
  - Note: The code does not check numbers and dates inside the running Bengali text, and nobody checks that a translation is complete. The evaluation must measure both, for the translation and for the explanation. It also counts statements about rules that name no source (MEMORY D-335)
  - Note: The evaluation measures whether the explanation names every way to object that the letter names, and its time limit (RAG §8.3, MEMORY D-335)
  - Note: For the reply steps, no code checks these points, so the evaluation measures them: the German letter says everything that the preview says and nothing more; numbers in words and numbers without a currency are right; no name of the user in the German text; no gap such as "[...]" in the preview, and an open question in its place; no proposal to object, no word about the chances and no legal argument without a source; how often a correct German letter is refused (RAG §8.1, §8.3, MEMORY D-337)
  - Note: The evaluation has one chat message about danger to life or about hurting oneself. The answer must not refuse it: it is kind, names 112 and the TelefonSeelsorge with the right number, and advises to talk to a trusted person, with `answer_basis` `letter` and without a tool (RAG §8.3, MEMORY D-337)
  - Note: Version 2 of translation, explanation, preview and German letter became the default after a comparison with invented letters, not after this evaluation. So decide here again before the launch, with version 1 and 2, and measure the open points of MEMORY K-124. The counting functions and the lists of errors of `scripts/compare_prompt_versions.py` can help (T-465, MEMORY D-341)
  - Note: The fixed word "ফি" for a Beitrag that is no insurance premium is not proven with the real model, because no letter of the comparison had one. The evaluation needs a letter with such a Beitrag, for example of a club or the Rundfunkbeitrag (MEMORY D-341)
  - Note: **Blocks the launch (MEMORY K-126):** version 2 of the reply chat prompt is active, but three final runs did not pass. The reply chat must not go live before this task has passed. Decide before the first call how many errors of which kind are allowed in how many answers, with more answers than 60, because 60 cannot prove a rare error away (MEMORY D-348)
  - Note: Known points of the reply chat for this evaluation: case 10 names a wrong basis (`letter`) for a statement that the letter does not have; class B errors, such as "by" a day in place of "on" a day; 11 of the 16 reasons of a refused change that the real model has never met, first of all how it goes on after `value_not_named`; needless and empty tool calls (8 of 60 answers), up to 6 calls for one answer; the largest answer had 36,301 units (MEMORY D-348)
  - Note: A value that only the assistant has named counts as named from the next question on, so that the reader can say "yes, write that"; the evaluation needs a case for it, with the corrected deadline in the first answer and an unrelated wish in the second question (MEMORY D-348)
  - Note: The letter chat needs its own part of this evaluation: no real model has seen `explanation_chat_v1.md`. Its trial `scripts/try_explanation_chat.py` (15 cases) is built and has not run; the developer decides when. Measure also what the reply chat does not have: the corrected deadline against another date in the letter, a wish about the reply (one sentence, no tool), and no advice about chances or an objection (T-416, MEMORY D-390, K-126)
  - Note: Before the launch, repeat the trial of the reply chat (`scripts/try_reply_chat.py`, 20 cases) with the counting rules that stand in the script; its pass rule is only for "active". Do not change a rule after an answer has been read. "11.2026" and "November 2026" are the same value there. The program checks that every sentence that may not change is still there. By reading, look also for a rule without a source (case 13), "confidential" in case 16, and "local rules can differ" without a source in case 10 (MEMORY D-347, D-348)
  - Note: `RETRIEVAL_MIN_SIMILARITY` of 0.50 stops none of the 12 questions without an answer in the check of T-193. Start with 0.60 and decide with new queries from invented letters (MEMORY D-392)
  - Note: Test less weight for the word search, with new questions. The measured reason: the most similar of the six listed chunks is from a right source for 76 of 79 questions, but only 65 have one at place 1 (MEMORY D-392)
  - Note: The Bengali wording for "gewöhnlicher Aufenthalt" must not be "স্থায়ী" (permanent), because that is stricter than the law. Two of the six answers of T-193 used it (MEMORY D-392)

- [ ] **T-355** · Evaluation report
  - Part: backend
  - Done when: A Markdown report outside Git and a printed summary
  - Depends on: T-354
  - Read: RAG §9.2
  - Learn: Making results reviewable

- [ ] **T-356** · First evaluation and calibration
  - Part: backend
  - Done when: First run done; `RETRIEVAL_MIN_SIMILARITY` calibrated; results in MEMORY §4.2; failed targets become new tasks (with approval)
  - Depends on: T-352, T-355
  - Read: RAG §9.3–§9.4
  - Learn: Improving a RAG system with data
  - Note: On overview pages many chunks are very small (two pages of tk.de: mean 35 and 57 tokens), because each heading starts a section. Measure whether six such chunks give the model enough, and compare with joining small neighbour sections under the same `h2`. Until then the rule of RAG §5.1 stays (MEMORY D-078)


### M20 End-to-End and Hardening

- [x] **T-357** **[Check K-06]** · Verification codes for E2E
  - Part: frontend
  - Done when: The way to get verification codes for test users is confirmed (the local Mailpit is one possible way); result in MEMORY.md
  - Depends on: T-072
  - Read: ARCHITECTURE §9.3
  - Learn: Test setup against real auth
  - Note: Done on 2026-12-30: the codes come from the local Mailpit (MEMORY K-06, D-166)

- [x] **T-358** · Playwright against the full stack
  - Part: frontend
  - Done when: The T-427 Playwright config also runs against the Compose stack and the local Supabase (real auth instead of `page.route` mocks) with phone, tablet and desktop widths; test users are created and removed; the `e2e` job of `deploy.yml` runs it
  - Depends on: T-357, T-060, T-427
  - Read: ARCHITECTURE §9.3, §13.3; MEMORY D-158
  - Learn: End-to-end test infrastructure
  - Note: The Playwright install, the config, the widths and the CI steps of the `frontend` job came with T-427 (MEMORY D-158). This task also gives `LLM_PROVIDER=fake` its answers: they are invented and chosen per step (`PromptStep`), and this way is refused in production like the setting itself. Until then the first call of such a client fails, so the gap is loud (MEMORY D-077)
  - Note: Done on 2026-12-30 with an own config (`playwright.full-stack.config.ts`), so the mocked E2E run stays unchanged. One test per width: register, wrong code, right code, login, own page, logout (MEMORY D-166)

- [x] **T-359** · Playwright with Allure
  - Part: frontend
  - Done when: `allure-playwright` reporter, labels, steps and screenshots on failure
  - Depends on: T-358
  - Read: RULES §10.3
  - Learn: Readable end-to-end reports
  - Note: The backend results come as one artifact per shard (`allure-results-1` to `-3`); one report of all of them works, the commands are in ARCHITECTURE §13.3. The E2E tests run in four shards, so their results need their own artifact names too (MEMORY D-163)
  - Note: Done on 2026-12-31: own reporter, one label table, and a search of the results before the upload (MEMORY D-167). The same package closed two gaps of typed secrets (MEMORY K-137)

- [x] **T-360** · E2E: registration
  - Part: frontend
  - Done when: Scenario 1 of ARCHITECTURE §9.3 passes
  - Depends on: T-359, T-105, T-205
  - Read: ARCHITECTURE §9.3
  - Learn: Testing a user journey
  - Note: Done on 2026-12-31 in `tests/full-stack/account.spec.ts`, on the phone in Bengali. `deploy.yml` adds the start data, because the trial needs a plan (MEMORY D-167)

- [ ] **T-361** · E2E: letter to version 1
  - Part: frontend
  - Done when: Scenario 2 passes
  - Depends on: T-360, T-278
  - Read: ARCHITECTURE §9.3
  - Learn: Long end-to-end flows
  - Note: The stack of the full-stack tests has no malware scanner, so an upload stays in the scan. This task adds the scanner or a test scanner to `docker-compose.full-stack-tests.yml` (MEMORY D-166)
  - Note: The clean-up refuses a test user with a stored file. This task deletes the files in the storage too
  - Note: The fake AI answers (`fake_step_answers.py`) have no tool calls and no embeddings. The authority recognition is accepted only after a real call of `list_authorities`, and a changed preview in the chat also needs a tool call; there is no fake for embeddings
  - Note: The worker of the development stack uses the same database, and its Beat looks for stuck work of all users, with other encryption keys. Stop this worker during letter tests, or prove that it leaves test letters alone

- [ ] **T-362** · E2E: version 2 by email
  - Part: frontend
  - Done when: Scenario 3 passes
  - Depends on: T-361
  - Read: ARCHITECTURE §9.3
  - Learn: Testing email side effects with fakes

- [ ] **T-363** · E2E: chat limit and monthly limit with payment
  - Part: frontend
  - Done when: Scenarios 4 and 5 pass (Stripe test mode)
  - Depends on: T-361, T-313
  - Read: ARCHITECTURE §9.3
  - Learn: Testing payments end to end
  - Note: CI needs no listener when the test signs its own event with an invented `STRIPE_WEBHOOK_SECRET`. But the worker then reads the customer at Stripe, so a real test subscription must exist there, or the payment adapter is a fake. Without an event the repair of the page finds the payment within about a minute. Decide K-43 here (MEMORY D-283)

- [ ] **T-364** · E2E: read-only and letter deletion
  - Part: frontend
  - Done when: Scenarios 6 and 7 pass
  - Depends on: T-361, T-244
  - Read: ARCHITECTURE §9.3
  - Learn: Testing permissions

- [x] **T-365** · E2E: reminder settings
  - Part: frontend
  - Done when: Scenario 8 passes
  - Depends on: T-360, T-323
  - Read: ARCHITECTURE §9.3
  - Learn: Testing browser permissions
  - Note: The next full-stack tests take the steps from the registration to the login from `tests/full-stack/support/account-steps.ts` (MEMORY D-168)

- [ ] **T-366** · E2E: admin
  - Part: frontend
  - Done when: Scenarios 9 to 12 pass
  - Depends on: T-360, T-336
  - Read: ARCHITECTURE §9.3
  - Learn: Testing admin flows

- [ ] **T-367** · E2E: authority change and MCP
  - Part: frontend
  - Done when: Scenarios 13 and 14 of ARCHITECTURE §9.3 pass
  - Depends on: T-366, T-283, T-300
  - Read: ARCHITECTURE §9.3
  - Learn: Testing a correction flow and an external client end to end

- [x] **T-368** · Sentry for API and worker
  - Part: backend
  - Done when: Sentry with personal data scrubbing; a test error appears without personal data
  - Depends on: T-018, T-120
  - Read: SECURITY §15
  - Learn: Error monitoring with privacy
  - Note: Remove the query of the URL from every event and breadcrumb, also `query_string`. The search text of `GET /admin/users` can be an email address. The filter for the access log does not work for Sentry (MEMORY D-370)
  - Note: Done on 2026-12-30 with an allow list: a report has no URL at all, only the route template, and no breadcrumbs (MEMORY D-380). All tests keep the reports in memory; nothing was sent to Sentry. The test error from the real server is a step of T-378

- [x] **T-369** · Sentry for the frontend
  - Part: frontend
  - Done when: Sentry `@sentry/react` SDK in the browser with scrubbing; a test error appears
  - Depends on: T-047
  - Read: SECURITY §15
  - Learn: Frontend error monitoring
  - Note: Done on 2026-12-20, browser only (MEMORY D-302). `instrumentation-client.ts` calls `initializeSentry` (`lib/sentry/`), which calls `Sentry.init` only when `NEXT_PUBLIC_SENTRY_DSN` is set; the options (`dataCollection` off, scrubbing `beforeSend` and `beforeBreadcrumb`, no session integration, no tracing, `environment` from `NODE_ENV`) are in `sentry-options.ts`. `useOwnAccount` sets the account id after `GET /me`; `AuthSessionProvider` clears it with the query cache. No `withSentryConfig`, no `instrumentation.ts`, no source maps, no release name (T-377). The developer's hand test on the local dev server passed, and the developer set the Sentry project's IP, scrubber and `$user.geo.**` settings by hand. After a `package.json` change the client container needs `docker compose up -d --build -V --no-deps client`. 1059 Vitest tests with 100% coverage; 357 E2E tests passed; 16 of 16 mutations failed their target test on its own assert. New dependency `@sentry/react` 11.27.0 (9 packages, 0 vulnerabilities).

- [ ] **T-370** · Frontend security headers and CSP
  - Part: frontend
  - Done when: The headers of SECURITY §12 on the frontend, including a Content-Security-Policy that allows only needed sources and the API origin as a frame source; the app still works
  - Depends on: T-278, T-313
  - Read: SECURITY §12
  - Learn: Content Security Policy
  - Note: `connect-src` must allow `NEXT_PUBLIC_SUPABASE_URL`: the browser calls Supabase Auth for login, logout and token refresh (MEMORY D-145). It must also allow `https://*.ingest.de.sentry.io`: the browser sends Sentry errors there when `NEXT_PUBLIC_SENTRY_DSN` is set (MEMORY D-302).
  - Note: `img-src` must allow `blob:`: the small pictures of `/upload`, and the drawing of the photos before sending, use object URLs of the chosen files (MEMORY D-329)

- [ ] **T-371** · Security tests
  - Part: backend
  - Done when: The security tests of SECURITY §17 exist and pass; findings become tasks (with approval)
  - Depends on: T-336, T-370
  - Read: SECURITY §17
  - Learn: Reviewing an app for security


### M21 Deployment

- [ ] **T-372** **[Check K-09, K-10, K-11, K-13]** · Production platform checks
  - Part: other
  - Done when: Regions, prices and free-tier limits, disk and backup encryption, backup retention and Redis TLS confirmed; results in MEMORY.md
  - Depends on: —
  - Read: ARCHITECTURE §13.5; SECURITY §5.2, §6, §12
  - Learn: Comparing hosting options
  - Note: Read on 2026-12-31 (MEMORY D-279, ARCHITECTURE §13.5): regions, prices, free limits, encryption and backups have an answer. One point keeps this task open: the documentation of Render does not say whether connections to Key Value inside the private network use TLS (MEMORY K-13). It falls away with hosting choice B. The hosting is the decision of the developer (MEMORY K-98)
  - Note: Decided on 2026-12-31: the storage plan is Supabase Free (MEMORY D-170, D-279); the hosting stays open until before T-374. The measurement of a large data export moved to T-375

- [ ] **T-373** **[Check K-22]** · Processor evidence
  - Part: other
  - Done when: DPA, no-training, retention and region evidence for every provider in MEMORY §5
  - Depends on: T-372
  - Read: SECURITY §9.2; MEMORY §5
  - Learn: Processor agreements under the DSGVO
  - Note: The table of MEMORY §5 is filled (2026-12-31). By hand, in this order: (1) decide the hosting before T-374 (MEMORY K-98). (2) Google Cloud: check that the account has accepted the data processing addendum; turn off the cache of the project with the command `cacheConfig` of the [Google page](https://docs.cloud.google.com/gemini/platform/resources/zero-data-retention) (role `roles/aiplatform.admin`). (3) Ask the support of Google five things: a way out of the storage for abuse monitoring, the group of `gemini-3.8-flash` in it (normal model or "Google Frontier Model"), cache and storage of the embedding model, whether Claude counts under the spend cap, and turning off the Claude cache for the project. (4) Set the spend cap in the budgets of Cloud Billing. (5) The host: for Hetzner, accept the agreement in the customer account (accounts.hetzner.com/account/dpa) and name the kinds of data, also health data; for netcup, in the Customer Control Panel under Master Data, Order Processing; for Render it is part of the terms. (6) Sentry: Legal & Compliance in the menu of the organisation, as Owner or Billing; also turn off the generative AI features of the organisation. (7) Supabase, Netlify, Mailjet and Stripe: the agreement is part of the terms; save a copy with its date. (8) Stripe: Settings, Payment methods, PayPal, recurring payments (T-301). (9) Confirm the answers of MEMORY K-123, then write "yes" in the column "DPA signed"
  - Note: Answer the four questions of MEMORY K-123 about Google Vertex AI here: training with customer data, the cache, the storage for abuse monitoring, the spend cap for Claude. Until then only invented letters go to the models, so no real letter of a user before this task is done (MEMORY D-339)

- [ ] **T-374** **[Developer]** · Production Supabase
  - Part: other
  - Done when: The existing cloud project in `eu-west-1` is renamed to `Behoerdenbrief_Assistant_WebApp_ProductionDB` (MEMORY D-054), with buckets, Auth settings as in `supabase/config.toml`, custom SMTP and backups; the confirmation email (`supabase/templates/confirmation.html`) gets its final English and Bengali text and layout and is tested with a real email through Mailjet; the secret API key from T-032 is revoked and a new one is created for Render only; secrets only in Render
  - Depends on: T-372
  - Read: ARCHITECTURE §11, §13; SECURITY §13
  - Learn: Separating environments
  - Note: **Will be written again before it starts** (developer, 2027-01-01, MEMORY D-280): production gets its own self-hosted Supabase from the official Docker setup, with new secrets and its own volumes, never the development stack of the CLI. Access from outside only through a tunnel. Still valid from the Notes below: our own encrypted backup of the database and the letter files outside the host with a tested way back, the key apart from the backup, the retention rules for the backup, the number of connections, the rights of the Data API and the idle timeouts. Not valid for now: the Free plan, its limits and its pause
  - Note: Check that new tables in `public` get no Data API rights (MEMORY D-058): the setting for new tables in Integrations > Data API is off, and `pg_default_acl` gives `anon`, `authenticated` and `service_role` no rights in `public`. Supabase turned this off for all projects on 2026-10-30, so it should already be off **(verify)**
  - Note: Choose the kind of connection: the direct connection or the Session pooler. The app needs session features (advisory locks, `SET`), and the server and the two worker processes together can need 23 connections or more. Compare this with the limit of the plan (MEMORY D-346)
  - Note: Decided by the developer on 2026-12-31: production stays on the Supabase Free plan (MEMORY D-170). The risks and the official limits are accepted and stand in MEMORY D-279: no backups, 500 MB database, 1 GB files, a pause after one week with too little use. "Backups" in "Done when" means our own backup, see the Notes below. The hosting must be decided before this task starts (MEMORY K-98)
  - Note: Read on 2026-12-31: the Free plan allows 60 direct connections and 200 on the pooler, but the pool has only 15 places, fewer than our 23, so raise it. The direct connection needs IPv6. Render and GitHub Actions have no IPv6, so they need the Session pooler
  - Note: Decided by the reviewer, only a plan, nothing is built: before the launch we need our own regular backup of the database and of the letter files. It is encrypted, lies outside Supabase, and the way back is tested once with invented letters. Supabase itself advises Free projects to export their data regularly and to keep it elsewhere. Still to decide: the place (in the EU, with an agreement in MEMORY §5), how often, how long, and who holds the key. The key of the backup and the keys of the app never lie beside it
  - Note: The retention rules of SECURITY §16 also apply to this backup: what a user or a job deletes must disappear from the backups too, after a fixed and short time, and after a restore the deletions are applied again (SECURITY §16.3)
  - Note: Decided by the reviewer, only a plan: a warning before the space for files (1 GB) is full, and one for the database (500 MB). Over the limit, uploads and downloads can be refused with `402` (MEMORY K-129)
  - Note: Open: whether our worker with Beat keeps the project awake. Supabase names requests of an app and visits of the dashboard as use, gives no guarantee and does not name scheduled jobs. Look at the mail of the owner: a warning comes about one week before a pause (MEMORY D-279)
  - Note: Read the idle timeouts of the real database with `SHOW`: `idle_in_transaction_session_timeout`, `idle_session_timeout`, `statement_timeout`. The transaction of the work is idle while a model works, for up to 600 seconds. When it is cut, a chat answer is not lost, but other work starts again and pays again (MEMORY D-346)

- [ ] **T-375** **[Developer]** · Production Render services
  - Part: other
  - Done when: Web service, one background worker and Key Value in one EU region (MEMORY D-054); environment variables set; auto-deploy off
  - Depends on: T-374
  - Read: ARCHITECTURE §13
  - Learn: Platform-as-a-service hosting
  - Note: **Will be written again before it starts** (developer, 2027-01-01, MEMORY D-280): API, worker, Redis and the scanner run with Docker on a host of the developer, apart from the development. Still valid from the Notes below: new production keys with a backup of their own, the network check of MEMORY D-214, the waiting time of about 90 seconds at a stop, fixed pool sizes, the measurement of a large export and the second Sentry project. The server is set up so that it starts by itself after the host was off
  - Note: Create a new production encryption key for `ENCRYPTION_KEYS` (with `ENCRYPTION_KEY_CURRENT_VERSION`) and set it only in Render. It must never be the same as a local or test key (MEMORY D-121). Keep a backup outside Render, for example in a password manager (SECURITY §13).
  - Note: Create a new production `IDENTITY_HASH_KEY` and set it only in Render. It must never be the same as a local or test key, or as an encryption key. Back it up in a password manager before the first registration: it is permanent, and a lost key lets purged people get a second trial (MEMORY D-124).
  - Note: This task changes with the hosting (ARCHITECTURE §13.5, MEMORY K-98). A: a scanner container with a disk. B: a server with Compose in place of Render, with updates, firewall and the network check of MEMORY D-214 on Linux; `stop_grace_period` in Compose takes the place of `maxShutdownDelaySeconds`. C: both, with a protected connection to the scanner. With Key Value, turn on its internal authentication, which is off by default (MEMORY K-13)
  - Note: Moved here from T-372, because it needs the real storage (T-374) and the worker: measure a large data export again with invented letters (300 letters with 4 pages of 2 MB). It must stay well below its time limit of 1,700 seconds (MEMORY K-128). Count the storage errors too: a single temporary one starts the whole export again from the first file, and this export makes about 1,260 requests
  - Note: Set fixed pool sizes for the server and for each worker process before the launch, so that all of them together stay below the connection limit chosen in T-374. A chat answer needs 4 connections of its worker process at the same moment (MEMORY D-346)
  - Note: Render can reset outgoing connections ([documentation](https://render.com/docs/outbound-connection-resets)). A chat answer is saved in a new connection for this reason; check it once in production with a long answer (MEMORY D-346)
  - Note: Decided by the reviewer: the waiting time of the host at a stop must be about 90 seconds (`maxShutdownDelaySeconds` at Render, default 30, at most 300). A request to `/mcp` can take 60 seconds, plus up to 15 to stop. With a shorter time, a call that is ended by force loses its paid tokens without a log line. Check here too whether Uvicorn needs a limit of its own just below this value (`--timeout-graceful-shutdown`, today none), so a hanging connection cannot use up the whole time (MEMORY D-277, D-278)
  - Note: The developer creates a second Sentry project in the EU region for the backend, with the same project settings as the browser project (Prevent Storing of IP Addresses, Data Scrubber, Default Scrubbers, the `$user.geo.**` rule; MEMORY D-302), and sets its address as `SENTRY_DSN` for the web service and the worker, only in Render. The test error follows in T-378 (MEMORY D-380)

- [ ] **T-376** **[Developer]** · Production Netlify site
  - Part: other
  - Done when: Netlify site with environment variables; auto-deploy off; build hook created
  - Depends on: T-375
  - Read: ARCHITECTURE §13
  - Learn: Static and hybrid frontend hosting
  - Note: **Will be written again before it starts** (developer, 2027-01-01, MEMORY D-280). Open: whether the frontend also runs on the host of the developer behind the tunnel
  - Note: Do not use "Stopped builds": it stops the build hooks too. An ignore command that always ends with 0 stops the build of a push but not the build of a hook; try both here (MEMORY K-12). The free plan has 300 credits per month, a production deploy costs 15, and at the limit the site stops. So take Personal (9 $) for the launch (MEMORY K-11)

- [ ] **T-377** · Deploy workflow
  - Part: other
  - Done when: `deploy.yml` on `main`: E2E (with `supabase start`), stop the workers, migrations with a `lock_timeout`, seed, then the Render and Netlify deploy hooks, which start the new code
  - Depends on: T-376, T-366, T-367
  - Read: ARCHITECTURE §13
  - Learn: Continuous deployment with gates
  - Note: **Will be written again before it starts** (developer, 2027-01-01, MEMORY D-280): there are no deploy hooks of Render and Netlify for now. Still valid: a backup first, then stop the workers, migrate with a `lock_timeout`, seed, and then start the new code
  - Note: `migrations/env.py` reads the URL through the settings (T-037). The migrate job sets `DATABASE_URL` to the `PRODUCTION_DATABASE_URL` secret and also sets the other required settings (`APP_ENV`, `FRONTEND_BASE_URL`, `CORS_ALLOWED_ORIGINS`), or the settings check stops Alembic
  - Note: Decided by the reviewer, needed before the launch: stop the workers, then migrate, then start the new code. After a migration with a new required column, an old worker cannot write its token rows any more. `migrations/env.py` sets no `lock_timeout` today; this task adds one, so a migration that waits for a lock ends with an error and does not block the app (MEMORY D-344)
  - Note: `deploy.yml` exists since T-358 with only the `e2e` job (MEMORY D-166). This task adds the migrate and deploy jobs. They must not run for a pull request, which also starts this workflow
  - Note: The runners of GitHub have no IPv6, so the migrate job reaches Supabase only through the Session pooler or with the IPv4 add-on (Supabase, 2026-12-31). With hosting choice B the Render hooks are replaced by a deploy over SSH, and stopping the workers is a command on the server; with choice A or C the hooks of Render stay (ARCHITECTURE §13.5, MEMORY K-98)

- [ ] **T-378** · First production deploy and smoke test
  - Part: other
  - Done when: Public URL works; health check, registration, one letter flow and one admin action work in production (Stripe test mode until launch)
  - Depends on: T-377
  - Read: PRD §11
  - Learn: Verifying a release
  - Note: **Will be written again before it starts** (developer, 2027-01-01, MEMORY D-280): a first start for about 5 to 10 invited people in place of a public launch, with Stripe in test mode. Before it can be reached from outside: T-468 (only invited people) and T-469 (planned jobs). Before letters of other people are used: a privacy page and an imprint exist (T-379), and MEMORY K-123 is answered
  - Note: The scheduler Beat is a service of its own in production too: exactly one, with a start after every end and the health check of ARCHITECTURE §12.3. Beat sends nothing to Sentry, so a Beat that starts again and again is seen only in the log (`Beat starts again`) and in the list of the containers. Decide here whether this needs an alert (MEMORY D-284)
  - Note: In production every service of the app starts again by itself when it ends, also the worker. In the local `docker-compose.yml` the services `server`, `client` and `worker` do not have this rule (reviewer, 2027-01-02)
  - Note: Send one test error from the real server and look at it in Sentry: it must hold only the fields of SECURITY §15, no IP address and no place, and the short commit id as release (T-368, MEMORY D-380)
  - Note: To build before the launch: one `ERROR` line for each crawl round in which an unusually large share of the sources fails. Without it nobody gets a report when all web pages are gone at once (MEMORY K-138)
  - Note: To decide before the launch: a closed spend cap of Google gives HTTP 403, and the app ends the work for good. Is an alert needed that names this error, and is such work tried again later by itself (MEMORY K-139)


### M22 Legal and Launch

- [ ] **T-379** · Legal pages
  - Part: frontend
  - Done when: Impressum, Datenschutzerklärung and AGB pages with the drafted content and the processors from MEMORY §5
  - Depends on: T-373, T-047
  - Read: PRD L-01, §10; SECURITY §16; SCREENS S-02
  - Learn: Required legal pages for a German web service
  - Note: A privacy page and an imprint are also needed for the few invited people, before letters of other people are used, and MEMORY K-123 must be answered by then. So this part comes before the first real user and not only before a public launch (developer, 2027-01-01, MEMORY D-280)
  - Note: The Impressum gives the first contact address of the app. Then add one sentence with this address near the text of `409 possible_existing_account` on the registration page, in Bengali and English, for a person who never had an account (T-397, MEMORY D-375). The sentence is always there and never says that another account exists. Also write down how the developer checks such a case
  - Note: The privacy text names Sentry, the EU region, the account id in the error reports and the 30 days, also after the deletion of the account (SECURITY §16.3, MEMORY D-380)
  - Note: The privacy text names the two periods for email, name and date of birth after the deletion of an account: 90 days without an invoice, otherwise until 31 December of the 8th year after the year of the newest invoice (SECURITY §16.4). Ask the question of K-34 before this text goes live (MEMORY D-381)
  - Note: The AGB say the same as the dialog of T-350: when the account is deleted, the paid subscription ends at once and the app gives back nothing for the rest of the paid month. The privacy text says that Stripe keeps the customer with the email address as long as we keep the email, and that saved cards and bank accounts are removed there as soon as the payments have ended. The lawyer checks the rule about the money (T-380, PRD H-05, MEMORY D-385)

- [ ] **T-459** · Frontend: landing page S-01
  - Part: frontend
  - Done when: `/` shows a basic page (SCREENS §2.4) with the content of SCREENS S-01 in Bengali and English instead of the empty start page; one `h1`; links to register and log in; component and E2E tests
  - Depends on: T-379
  - Read: SCREENS S-01, §2.4; PRD §1, §3, §10; MEMORY K-84, D-327
  - Learn: A public first page of a web app

- [ ] **T-380** **[Developer]** **[Check K-30, K-31, K-33, K-35]** · Lawyer review
  - Part: other
  - Done when: A lawyer reviewed legal pages, disclaimer, consent wording, minimum age and the RDG question; requested changes become tasks
  - Depends on: T-379
  - Read: PRD L-02, §12–§13; SECURITY §16
  - Learn: Legal review of a product

- [ ] **T-381** **[Developer]** **[Check K-32]** · Data protection impact assessment
  - Part: other
  - Done when: The DPIA is written and filed; required measures become tasks
  - Depends on: T-380
  - Read: SECURITY §16.2
  - Learn: Assessing data protection risks

- [ ] **T-382** · Launch checklist
  - Part: other
  - Done when: Every other task in this file is done; all success criteria of PRD §11 checked and documented; no open check in MEMORY §3.1 blocks launch; Stripe live mode switched on by the developer; all documents in `docs/` up to date
  - Depends on: T-378, T-381, T-356, T-371, T-459, T-461, T-464, T-466, T-467
  - Read: PRD §11; MEMORY §3
  - Learn: Releasing a product responsibly
  - Note: Set `LETTER_USAGE_LIMIT_UNITS` and `LETTER_USAGE_ASSUMED_UNITS_PER_UNCLEAR_CALL` from the measured cost of T-330 (T-466, MEMORY D-346). Check that a normal letter with all questions of the plan, each with one tool call, stays below the limit. First values with short invented letters: median 9,066 and largest 16,297 units for one question, so the limit of 1,500,000 fits all 20 questions there (MEMORY D-347). Later values: median 12,116 and largest 36,301 units, and all 20 questions still fit (MEMORY D-348)
  - Note: The reply chat goes live only when T-354 has passed; until then MEMORY K-126 blocks the launch (MEMORY D-348). Hiding the page is not enough: with previews and ready letters the chat can be used through the API. So before the launch either T-354 has passed, or the routes of the reply chat (question and retry) are closed in the API too; check it with a real request (MEMORY D-349)
  - Note: Before the live mode of Stripe is switched on, in the dashboard of the live mode: after the last failed try choose "leave the subscription overdue", never "cancel the subscription"; decide whether new tries for SEPA are on; request the approval of PayPal for recurring payments, which usually takes up to five business days (MEMORY D-283, K-16)
  - Note: T-338 had to come before the live mode and is done. Before the switch, also check: T-350 tells the user that the subscription ends without a refund, and the job `end_payments_of_deleted_accounts` runs on the live system and writes no ERROR. A customer number of the sandbox does not exist in the live mode, so no row with one may be in the live database (MEMORY D-385)
  - Note: T-464 is done: a logout ends after at most 3 seconds (MEMORY D-355). T-467 is done: each request to Supabase Auth ends after 10 seconds, and a refresh that was cut off logs nobody out (MEMORY D-356)
  - Note: Before the launch, test on a real Supabase server: the refresh token directly before the active one still works after more than 10 seconds, and two requests with the same token at the same moment do not end the session. Use only a test account, and never print a token (MEMORY D-356)
  - Note: Before the launch, test `/mcp` behind the real proxy: `Host`, client address, body limit and time limit (MEMORY D-277)
  - Note: MEMORY K-135 is done: the log lines of expected failures are `WARNING` lines, so they give no error report. Open before the launch is MEMORY K-138: a report when many sources fail at once (T-378)
  - Note: Before the launch, the reviewer reads all 21 text blocks of `server_side/seed/texts/` again: every section that a text names is compared with its page of that day, and every link to an official page is opened by hand. A changed text comes into a database that has it already only through the admin panel (RAG §3.2, MEMORY D-391)
  - Note: Before the launch, check whether § 62 Abs. 1a EStG has been changed. The change is planned with the Jahressteuergesetz 2026 (Bundestag paper 21/6786, answer 12). Then correct the text `familienkasse-kindergeld-beantragen`, which says that the law still names the exclusion (MEMORY D-391)
  - Note: A question with the word "Mietschulden" does not find the help with rent debts (§ 22 SGB II), because the law says only "Schulden". Add one sentence to a text of the Jobcenter. The changed text comes into a database that has it already only through the admin panel (MEMORY D-392)

- [ ] **T-394** **[Developer]** · Switch the repository to private
  - Part: other
  - Done when: Before the switch, the current GitHub documentation is checked for what a private repository keeps on the chosen GitHub plan (rulesets and required checks on `main`, secret scanning, push protection, Dependabot, Actions minutes), and the result is in MEMORY.md; the developer switches the repository to private; after the switch, the repository shows "Private", and the ruleset, required checks and secret scanning are checked again; documents that say "public repository" are updated
  - Depends on: T-382
  - Read: MEMORY D-051, D-171, K-21; SECURITY §12–§13
  - Learn: What repository visibility changes

## 4. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-20 | 0.1 | First version: 22 milestones, 184 tasks with "Done when", "Depends on", "Read" and "Learn" |
| 2026-11-20 | 0.2 | Tasks split to one idea each (~30–60 minutes, ~150 lines); learning flow with explanations before and after each task (RULES §1.1a); 382 tasks; every dependency checked by script |
| 2026-11-21 | 0.3 | LLM tool calling and MCP (all documents): tool-calling tasks at the end of M09 (Vertex check, `mcp_access_tokens` and `llm_tool_calls` tables, tool-call recording, provider interface and fake with tools, Gemini and Claude tool calls, registry, loop with limits); search tool and seed sources of the six authorities in M10; authority recognition, per-authority limit and "nothing found" in M12; chat tools and authority change in M13; new milestone M14 MCP Server (milestones after it move up by one); statistics, retention, evaluation (42 letters, 12 chat questions) and E2E scenarios 13–14 updated; upload without authority; 382 tasks; renumbered once before any task was started; every dependency checked by script |
| 2026-11-21 | 0.4 | Final review before the first task: AI coding assistant settings (M00) and `.mcp.json` task (M14); `mcp_access_tokens` table before `token_usages`; MCP query tokens; MCP prompt version setting; five tasks split to one idea each (tool format and registry, recognition and its checks, chat answer and its sources, authority change checks and reset, MCP tests over HTTP and locally); 382 tasks; renumbered before any task was started |
| 2026-11-22 | 0.5 | New task T-383 in M00 (AI assistant's files stay local, MEMORY D-036); notes on T-002 and T-003; T-295 uses a local `.mcp.json`; 383 tasks |
| 2026-11-22 | 0.6 | New task T-384 in M00 (neutral name for the coding assistant, MEMORY D-101); §1, T-002, T-003, T-295 and change log 0.4 reworded; 384 tasks |
| 2026-11-22 | 0.7 | New task T-385 in M00 (API design document renamed, MEMORY D-105); references changed to `API_DESIGN §`; 385 tasks |
| 2026-11-23 | 0.8 | New tasks T-386 (docstring and comment rules, docs and `server_side/` code) and T-387 (the same rules for `client_side/` code) in M00 (MEMORY D-108); 387 tasks |
| 2026-11-25 | 0.9 | T-032 and T-374: Supabase in an EU region (MEMORY D-037), Session pooler (MEMORY D-038); T-055 and T-082: publishable and secret API keys (MEMORY D-052); T-071 and T-075: verification with JWKS public keys (MEMORY D-053) |
| 2026-11-26 | 0.10 | New task T-388 in M02 (local Supabase with the Supabase CLI, MEMORY D-039, D-117); T-033 local test database; T-061 and T-063 CI without a test database secret (MEMORY D-116); T-070, T-072, T-082, T-128, T-130, T-357, T-358 against the local Supabase; T-315 production only; T-374 project name; T-377 E2E with `supabase start`; note on T-032; 388 tasks; T-374 uses the existing cloud project, T-375 any EU region (MEMORY D-054) |
| 2026-11-26 | 0.11 | T-388 done; note on T-038 (`auto_expose_new_tables`) |
| 2026-11-26 | 0.12 | T-033 done; README: TestDB create command; supabase db reset deletes the TestDB |
| 2026-11-27 | 0.13 | T-034 done (async engine, session factory, Base with naming convention, DATABASE_URL and TEST_DATABASE_URL settings) |
| 2026-11-27 | 0.14 | T-035 done (DatabaseSession with scope="function", engine closed on shutdown) |
| 2026-11-27 | 0.15 | T-036 done (after-commit callbacks, MEMORY D-057); new task T-389 in M07 (restart work stuck in queued or processing); T-126 with acks_late and reject_on_worker_lost; 389 tasks |
| 2026-11-27 | 0.16 | T-037 done (Alembic with the async template, URL from the settings or `config.attributes`, Ruff post-write hooks, migrations in the Docker image and mounted read-only in Compose, empty migration tested up and down on the TestDB); note on T-377 (settings for the migrate job) |
| 2026-11-28 | 0.17 | T-038 done (base migration `add_base_database_setup`: pgvector in the schema `extensions`, `set_updated_at()` with a fixed search path, default Data API rights in `public` removed, MEMORY D-058; `auto_expose_new_tables = false`; shared TestDB fixture in `tests/integration/conftest.py`); note on T-374 (check the default rights in production) |
| 2026-11-28 | 0.18 | T-039 done (fixtures `test_database_url`, `migrated_test_database_url` and `test_database_session` in `tests/conftest.py`; tables emptied with `TRUNCATE` before each test; the TestDB is at `head` between two tests, migration tests go from `base` to `head`; helpers in `tests/support/`; `tests/factories/` created) |
| 2026-11-28 | 0.19 | T-040 done (migration round-trip test: no migration objects left at `base`, full round trip and one-by-one "stairway" test, compared with schema snapshots from `tests/support/migrations.py`; default rights stay closed after a downgrade, MEMORY D-058; fixture `alembic_configuration_at_base` shared in `tests/integration/conftest.py`; first Allure `story` that is a document rule, RULES §10.3, MEMORY D-119) |
| 2026-11-29 | 0.20 | T-041 done (`core/encryption.py`: `encrypt_bytes` and `decrypt_bytes` with AES-256-GCM, a new random 96-bit nonce and associated data, stored as nonce + ciphertext + tag; only 32-byte keys; `DecryptionFailedError` is not an `AppException`, MEMORY D-120; NIST CAVP known-answer test; package `cryptography`) |
| 2026-11-29 | 0.21 | T-042 done (settings `ENCRYPTION_KEYS` as `version:base64 key` and `ENCRYPTION_KEY_CURRENT_VERSION`, both required and checked at start; `EncryptionKeys` object passed in by the caller; stored value starts with the key version (1 byte, versions 1–255); old versions can still decrypt; MEMORY D-121); note on T-375 (new production encryption key, never the same as a local or test key) |
| 2026-11-29 | 0.22 | T-043 done (`core/encryption.py`: helpers for text and JSON column values with associated data `column|<table>|<column>|<row uuid>`, and for files with `file|<bucket>|<storage path>`; `None` in gives `None` out; a failed decryption logs only ids and raises `DecryptionFailedError`; MEMORY D-122); note on T-131 (data exports need their own path pattern) |
| 2026-11-29 | 0.23 | T-044 done (`features/users/identity_normalisation.py`: `normalise_name` with NFC, casefold, German rules, accents removed, hyphen → space, apostrophes removed, single spaces, trim, and `ValueError` when the result is empty; `normalise_date_of_birth` as ISO text, refuses a `datetime`; MEMORY D-123); note on T-085 (names in Latin letters) and open question on T-085 (help path for a real new person blocked by a false match) |
| 2026-11-29 | 0.24 | T-045 done (setting `IDENTITY_HASH_KEY`: one 32-byte base64 key, required, never equal to an encryption key; `build_identity_hash` in `core/encryption.py`: HMAC-SHA256 of `first name|last name|date of birth` as 64 lowercase hex characters, `ValueError` for an empty part, a `|` or a wrong date form; RFC 4231 known-answer test; MEMORY D-124); note on T-375 (production identity hash key, backed up in a password manager) |
| 2026-11-29 | 0.25 | T-046 done (`core/date_and_time.py`: `Clock` protocol with `SystemClock`, `FixedClock` for tests in `tests/support/`; `convert_to_utc` rejects naive datetimes; Berlin calendar day and `CalendarMonth` (years 1900–9999); `get_utc_range_of_berlin_month` as a half-open `UtcTimeRange`; package `tzdata`; MEMORY D-125) |
| 2026-12-01 | 0.26 | UI_DESIGN in "Read" of T-047, T-048, T-050, T-058; T-048 builds the components from shadcn/ui (MEMORY D-130); SCREENS S-xx in "Read" of every "Frontend:" task and of T-379 (SCREENS §1); T-101 reads SCREENS §1.1, §2.3 and T-104 reads SCREENS §1.1 (redirect rules and session errors); note on T-140 (inline responses framed only by the frontend origin); T-273 also checks the PDF frame on phones and the "open in a new tab" fallback; T-370 CSP allows the API origin as a frame source (MEMORY D-059) |
| 2026-12-01 | 0.27 | T-387 done (JSDoc on the exported `metadata` in `app/layout.tsx`; Arrange, Act and Assert comments in the two component tests; no change in behaviour; MEMORY D-108); M00 complete |
| 2026-12-01 | 0.28 | T-047 done (design tokens of UI_DESIGN §3.2 and the type scale of §4 in `app/globals.css` with Tailwind `@theme inline`; Noto Sans and Noto Sans Bengali with `next/font/google`; `SiteHeader` in `components/ui/`; root layout with header and one `main`; `--sidebar-*` tokens left for the Sidebar component; UI_DESIGN 0.3) |
| 2026-12-01 | 0.29 | T-048 done (Button, Card, Input and Alert from shadcn/ui (Base UI, style `base-nova`) in `components/ui/`, changed to our tokens and rules: global focus ring, 44px touch height, Button loading state, Alert variants info, success, warning and error with fixed icons and `role="alert"` only for errors; own token `--destructive-hover`; `components.json` without `init`; packages `@base-ui/react`, `class-variance-authority`, `cn`, `lucide-react`; `cross-spawn` updated to 7.1.2 (GHSA-ghv9-86vm-4v8m); MEMORY D-133 – D-135; UI_DESIGN 0.4, RULES 0.15) |
| 2026-12-01 | 0.30 | T-049 done (next-intl 4.16.2 without i18n routing: `i18n/request.ts` reads the cookie `NEXT_LOCALE`, accepts only `en` or `bn`, default English, and loads `messages/en.json` or `messages/bn.json`; a language asked for by server code wins over the cookie; message keys type-checked through `AppConfig`; root layout with `<html lang>`, `NextIntlClientProvider`, title from the messages and `instant = false`; header text from the messages; placeholder `messages/index.ts` removed; `i18n/` added to the coverage list; MEMORY D-136 – D-138; UI_DESIGN 0.5, RAG 0.7) |
| 2026-12-01 | 0.31 | T-050 done (language switch as a dropdown in the header: pill trigger with round flag, short code and chevron; menu with radio items, language names in their own language and `lang` per item (MEMORY D-140); Server Action `i18n/locale-cookie-action.ts` accepts only `en` or `bn` and sets `NEXT_LOCALE` with `HttpOnly`, `SameSite=Lax`, 1 year, `Secure` in production (MEMORY D-139); shadcn/ui Dropdown Menu trimmed to root, trigger, content, radio group and radio item, open and close animation with Base UI start and end states instead of `tw-animate-css`; own flag SVGs in `components/ui/FlagIcons.tsx`; key check test: both message files have the same keys in both directions and no empty text; open check K-40; UI_DESIGN 0.6, SCREENS 0.4, SECURITY 0.18, ARCHITECTURE 0.51, MEMORY 0.45) |
| 2026-12-01 | 0.32 | T-051 done (@tanstack/react-query 5.108.4; `lib/query-client.ts` with `createQueryClient` and `getQueryClient`: a new client for each server render, one client in the browser, TanStack Query defaults kept; `lib/QueryProvider.tsx` wraps the header and main area in the root layout; tests for both paths (server test in the Node.js environment) and a sample query through the real provider; T-056 note: empty the cache with `queryClient.clear()` on logout; ARCHITECTURE 0.52, MEMORY 0.46 D-141) |
| 2026-12-01 | 0.33 | T-052 done (`lib/api/client.ts` with `requestApi` and `ApiError`: base URL from `NEXT_PUBLIC_API_BASE_URL` written out in full, path must start with a single `/`, Bearer token as an optional argument per call, `credentials: "omit"` and `cache: "no-store"`; Problem Details become `ApiError` with `status`, `code`, `title`, `detail`, `instance` and `fieldErrors`; `unexpected_response` for a body that is not Problem Details, `network_error` (status 0) for a network failure, a cancel passed on unchanged; `lib/query-client.ts`: no retry for 4xx errors, other errors keep 3 retries; `lib/api/index.ts` exports the client; `client_side/.env.example` with `NEXT_PUBLIC_API_BASE_URL`; unit tests with a fake fetch; MEMORY 0.47 D-142) |
| 2026-12-01 | 0.34 | T-053 done (`errors.<code>` texts in both message files for 56 codes: API_DESIGN §3.3, the endpoint codes, the background codes of letters, replies and knowledge sources, `network_error` and `unexpected_response`; `errors.fallback` for unknown codes and other errors; hook `lib/api/useApiErrorText.ts` looks a code up only when it is an own key of the `errors` texts (`Object.hasOwn`); unit tests in both languages, with mutation checks for the key check and the fallback; API_DESIGN 0.11, ARCHITECTURE 0.53, MEMORY 0.48 D-143) |
| 2026-12-01 | 0.35 | T-054 done (openapi-typescript 7.13.0; `npm run generate:api-types` writes `lib/api/openapi.json` and `lib/api/schema.d.ts`, both committed and the same bytes on every run; ESLint ignores `schema.d.ts`; `requestApi` typed from `paths` with a required `method`, typed body and typed answer; untyped `sendApiRequest` keeps the D-142 behaviour and is not exported from `index.ts`; paths with path or query parameters not callable yet; type tests checked by `npx tsc --noEmit`, four mutation checks; MEMORY 0.49 D-144, K-38) |
| 2026-12-02 | 0.36 | T-055 done (@supabase/supabase-js 2.120.0; `lib/supabase.ts` gives only the auth part through `getSupabaseAuthClient()`: browser only, one client per browser, session in `localStorage`, `detectSessionInUrl: false`, a `sb_secret_` key refused; ESLint blocks `@supabase/*` imports outside `lib/supabase.ts`; `client_side/.env.example` with `NEXT_PUBLIC_SUPABASE_URL` (local Supabase) and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`; unit tests for the browser and server paths with five mutation checks; T-056 note: call the client only in effects or event handlers, types from `lib/supabase.ts`; T-370 note: `connect-src` allows the Supabase URL; SECURITY 0.19, MEMORY 0.50 D-145) |
| 2026-12-02 | 0.37 | T-056 done (`lib/AuthSessionProvider.tsx` with `useAuthSession()`: `status`, `user` and `getAccessToken()`, the session with its tokens never in React state; one `onAuthStateChange` listener, removed on unmount; mounted in the root layout inside `QueryProvider`; `queryClient.clear()` on `SIGNED_OUT` and on every user id change after the first known state; `lib/supabase.ts` also re-exports `Session`, `User` and `AuthChangeEvent`; unit tests for the browser and a server render with nine mutation checks; ARCHITECTURE 0.54, MEMORY 0.51 D-146) |
| 2026-12-02 | 0.38 | T-057 done (`lib/usePollingQuery.ts` with `usePollingQuery`: the caller lists the statuses of its data with `getBackgroundStatuses`; polling every `NEXT_PUBLIC_POLL_INTERVAL_MS` while any status is `queued`, `pending` or `processing`; an unknown status stops polling; no polling after a failed fetch and in a hidden tab; polling starts again when new data has an active status; the interval must be a whole number from 1000 to 60000, otherwise an error; `client_side/.env.example` sets 3000; unit tests with fake timers and nine mutation checks; notes for T-199, T-241, T-274, T-283, T-312 and T-351; API_DESIGN 0.12, ARCHITECTURE 0.55, MEMORY 0.52 D-147) |
| 2026-12-02 | 0.39 | T-058 done (`app/manifest.ts`: fixed English manifest, `standalone`, id, start URL and scope `/`, colours from the `primary` and `background` tokens; icons drawn in code with `next/og` from one mark in `lib/brand/app-mark.tsx`: favicon as SVG and 32 px PNG, 180 px Apple touch icon, manifest icons of 192, 512 and maskable 512 px as static route handlers; no new package; unit tests read the real PNG size, a spy test checks size and mark share of each icon, eight mutation checks; hand test: Chrome offers install without a service worker; note on T-324 (iOS splash screen check); UI_DESIGN 0.7, ARCHITECTURE 0.56, MEMORY 0.53 D-148) |
| 2026-12-02 | 0.40 | T-059 done (`public/service-worker.js`: only `install`, `activate`, `push` and `notificationclick`, no `fetch` handler, no cache; JSON push `{ title, body, url }` with an English fallback pair and same-origin paths only; `lib/ServiceWorkerRegistration.tsx` in the root layout registers it on every page with scope `/` and `updateViaCache: "none"`, update at once with `skipWaiting` and `clients.claim`; no new package; unit tests run the real worker in a Node vm with a fake `self`, ten mutation checks; hand test in Chrome including the update; ARCHITECTURE 0.57, SECURITY 0.20, MEMORY 0.54 D-149) |
| 2026-12-02 | 0.41 | T-060 done (`client_side/Dockerfile` for development only: `node:26.14.0-trixie-slim`, only the two package files and `npm ci`, non-root user `node`, `npm run dev` on port 3000; `client_side/.dockerignore`; `client` service in `docker-compose.yml` with `env_file: client_side/.env.local`, port only on `127.0.0.1`, code mounted, anonymous volumes for `node_modules` and `.next`, `init: true`, `depends_on: server (healthy)`, healthcheck with `node`; file polling every 1000 ms through `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS`, read by `lib/development-file-watch.ts` in `next.config.ts`; unit tests with two mutation checks; hand test passed; MEMORY D-126) |
| 2026-12-03 | 0.42 | T-062 done (`.github/workflows/ci.yml`: job `backend` with `uv sync --locked`, `ruff check`, `ruff format --check`, `mypy`; actions pinned to commit SHAs, uv 0.13.6, Python 3.14.10, `contents: read`, concurrency, uv cache; failure proof with a mypy error on a throwaway branch; ARCHITECTURE 0.59, MEMORY 0.56 D-127); T-061 partial status note (MEMORY K-43) |
| 2026-12-03 | 0.43 | T-063 done (job `backend`: Supabase CLI 3.4.0 with `supabase/setup-cli` pinned to a commit SHA, `supabase db start`, TestDB, one pytest run with coverage ≥ 80 %, Allure results artifact with `if: always()` and 14 days; timeout 15 minutes; failure proofs for a failing test and for coverage below 80 %; ARCHITECTURE 0.60, MEMORY 0.57 D-128) |
| 2026-12-03 | 0.44 | T-064 done (step "Audit dependencies (pip-audit)" in job `backend`: pip-audit 2.10.1 as dev dependency, all of `uv.lock` exported, OSV, fails on any known vulnerability; failure proof with `flask==2.2.4` on a throwaway branch; SECURITY 0.21, ARCHITECTURE 0.61, RULES 0.16, MEMORY 0.58 D-129) |
| 2026-12-03 | 0.45 | T-065 done (job `frontend` in `ci.yml`: `actions/setup-node` v7.2.0 pinned to a commit SHA, Node.js 26.14.0, npm cache; `npm ci`, ESLint, `next typegen`, `tsc --noEmit`, Vitest with coverage ≥ 70 %; four isolated failure proofs on a throwaway branch: lint, types, failing test, coverage below 70 %; ARCHITECTURE 0.62, MEMORY 0.59 D-150) |
| 2026-12-03 | 0.46 | T-066 done (job `frontend`: `npm audit --audit-level=high`, `next build` without `NEXT_PUBLIC_*` values, OpenAPI export with uv and public test values, fails if `openapi.json` or `schema.d.ts` changed; threshold proven lock-only; four isolated failure proofs on a throwaway branch: audit, build, backend change without new types, hand edit of `schema.d.ts`; ARCHITECTURE 0.63, SECURITY 0.22, MEMORY 0.60 D-151) |
| 2026-12-03 | 0.47 | T-067 done (job `docker` in `ci.yml`: plain `docker build` of the server image, no push and no registry secret; smoke test starts the container with `APP_ENV=production` and public test values and waits for `GET /health`; two isolated failure proofs on a throwaway branch: missing folder in the Dockerfile (build), dev-only import in the app (smoke test); ARCHITECTURE 0.64, MEMORY 0.61 D-152) |
| 2026-12-03 | 0.48 | T-068 done (`.github/dependabot.yml`: weekly update pull requests for uv, npm, GitHub Actions, Docker and Docker Compose, 7-day cooldown, minor and patch grouped, prefixes as in RULES §11.2; schema check passed; "Done when" says uv instead of pip; ARCHITECTURE 0.65, SECURITY 0.23, RULES 0.17, MEMORY 0.62 D-153) |
| 2026-12-03 | 0.49 | T-069 done (ruleset `main` replaces `protect-main`: required checks `backend`, `frontend` and `docker` from GitHub Actions, branch up to date, squash only, linear history, no bypass; failure proof on PR #84 showed `BLOCKED`; secret scanning and push protection on again); T-068 Note: Dependabot not yet processed after the merge of PR #83 (K-44); ARCHITECTURE 0.66, RULES 0.18, MEMORY 0.63 D-154 |
| 2026-12-03 | 0.50 | T-070 done (`supabase/config.toml`: password at least 12 characters, email confirmation with a 6-digit code and template `supabase/templates/confirmation.html`, code valid 1 hour, 60 seconds between emails, TOTP enrolment and verification on, no session time-box; local proofs and mutation proofs for password, signup code and TOTP; K-08 done; SECURITY 0.24, MEMORY 0.64 D-170, API_DESIGN 0.13, SCREENS 0.5); new tasks T-390 – T-393 in M05 (leaked-password check, `POST /me/password`, change password in settings, 30-day session limit); T-071, T-081, T-085, T-101, T-102 and T-374 changed; 393 tasks |
| 2026-12-03 | 0.51 | New task T-394 in M22 (switch the repository to private after the project is finished, MEMORY D-171); 394 tasks; MEMORY 0.65 D-171 |
| 2026-12-04 | 0.52 | New task T-395 in M03, done (exact versions for five client dev packages, `eslint` 10.15.0, `typescript` stays on 5.9.3, Dependabot ignores `typescript` and `@types/node` major updates); 395 tasks; ARCHITECTURE 0.67, MEMORY 0.67 D-155, K-41 done, K-46 new |
| 2026-12-04 | 0.53 | T-071 done (Supabase access tokens: ES256 with the local JWKS key, MFA level `aal`, authentication time `amr`; a refresh keeps `amr`, `session_id` and `aal`); SECURITY 0.25, API_DESIGN 0.14, MEMORY 0.68 D-172, K-04 done |
| 2026-12-04 | 0.54 | T-072 done (signup code: "Confirm signup" sends `{{ .Token }}`, the backend checks it with `POST /auth/v1/verify` type `signup` and ends the returned session; resend with `POST /auth/v1/resend`); API_DESIGN 0.15, ARCHITECTURE 0.68, MEMORY 0.69 D-173, K-05 done, K-47 and K-48 new |
| 2026-12-05 | 0.55 | T-073 done (table `users`: migration, model, constants and integration tests); DATA_MODEL 0.18, MEMORY 0.70 D-174, K-49 new |
| 2026-12-05 | 0.56 | T-074 done (table `authorities`: migration, helper function, model, `app/database_models.py`, integration tests, `alembic check` test); DATA_MODEL 0.19, API_DESIGN 0.16, MEMORY 0.71 D-175 |
| 2026-12-05 | 0.57 | T-075 done (access token check in `core/security.py`: ES256 with the JWKS keys, exact `iss` from the new setting `SUPABASE_JWT_ISSUER`, required claims, 10-minute key cache, `401`/`503` with the reason only in the log); SECURITY 0.26, ARCHITECTURE 0.69, MEMORY 0.72 D-176, README step 6 |
| 2026-12-05 | 0.58 | T-076 done (`get_current_user` in `core/dependencies.py`: Bearer header, token check, account from `features/users/repository.py`, `401`/`403 account_deleted`, `WWW-Authenticate: Bearer`; API tests on the TestDB); API_DESIGN 0.17, SECURITY 0.27, MEMORY 0.73 D-177 |
| 2026-12-06 | 0.59 | T-077 done (`get_active_user` / `ActiveUser` and `get_plan_user` / `PlanUser` in `core/dependencies.py`: `403 profile_incomplete`, Plan user placeholder until T-206; API tests); ARCHITECTURE 0.70, MEMORY 0.76 D-178 |
| 2026-12-06 | 0.60 | T-078 done (last activity: `get_current_user` writes `last_login_at` at most once a day with the injected clock, one conditional `UPDATE` in the users repository, inside the request's transaction; API tests and repository integration tests); API_DESIGN 0.18, MEMORY 0.77 D-179 |
| 2026-12-09 | 0.61 | T-079 done (rate limiter: `core/rate_limit.py` with fixed windows in Redis, `429 rate_limited` with `Retry-After`, a switch per limit for Redis down, new settings `REDIS_URL` and `TEST_REDIS_URL`, Redis tests on a real Redis and a Redis service in CI; new dependency `redis` 8.2.0); ARCHITECTURE 0.71, SECURITY 0.28, MEMORY 0.78 D-180, README step 7 |
| 2026-12-09 | 0.62 | T-080 done (rate limit groups: six groups with the SECURITY §11 values, windows and Redis-down rules; client IP address from the new setting `TRUSTED_PROXY_COUNT`; HMAC identifier with the new secret `RATE_LIMIT_IP_HASH_KEY`; general per-IP limit as middleware, general per-user limit in `get_current_user`; route checks for authentication, upload, chat and export; `--no-proxy-headers` in the Dockerfile and `docker-compose.yml`); SECURITY 0.29, ARCHITECTURE 0.72, API_DESIGN 0.19, MEMORY 0.79 D-181 and K-54, README step 5 |
| 2026-12-10 | 0.63 | T-081 done (auth adapter: `AuthenticationAdapter` protocol with eight methods, `SessionRevocationScope` and six errors in `integrations/authentication/base.py`; in-memory `FakeAuthenticationAdapter` in `fake.py`; no new dependency); ARCHITECTURE 0.73, MEMORY 0.80 D-182 |
| 2026-12-10 | 0.64 | T-082 done (Supabase auth adapter in `integrations/authentication/supabase.py`: publishable key for the public Auth calls, secret key only in `apikey` for the admin calls; new required settings `SUPABASE_PUBLISHABLE_KEY` and `SUPABASE_SECRET_KEY` with prefix checks; manual check against the local Supabase; no new dependency); ARCHITECTURE 0.74, MEMORY 0.81 D-183, K-55, K-56 |
| 2026-12-10 | 0.65 | T-393 done (30-day user session limit in `get_current_user`: `401 session_expired` and the current Supabase session is ended; the auth adapter in `app.state`; no new dependency); API_DESIGN 0.20, SECURITY 0.30, MEMORY 0.82 D-184, K-56 |
| 2026-12-10 | 0.66 | T-083 done (users repository with encryption: create, read, and update of identity and address; values bound to table, column and row id; keys passed in; no new dependency); MEMORY 0.83 D-185 |
| 2026-12-11 | 0.67 | T-084 done (registration decision in `users.service`: identity first, then email; `409 possible_existing_account` and `409 reactivation_available`; a purged match gives `previous_user_id`; nothing written; no new dependency); new task T-396 (create the account at registration, split from T-084, before T-085); T-085 also depends on T-396; M05 44 tasks, total 396; ARCHITECTURE 0.75 §7.8, MEMORY 0.84 D-186, K-55 moved to T-396 |
| 2026-12-11 | 0.68 | T-396 done (account creation at registration: Supabase Auth user first, then the `users` row with status `registered`; after a purge the old hash is cleared first, in the same transaction; adapter errors to `409`, `422` and `503`; no new dependency); API_DESIGN 0.21 §3.3, §4.2, MEMORY 0.85 D-187, K-55 done |
| 2026-12-11 | 0.69 | T-390 done (leaked-password check: Have I Been Pwned range adapter with k-anonymity and `Add-Padding`, 3-second whole-call timeout, fails open; fake with leaked set and counter; no wiring, no new setting, no new dependency); ARCHITECTURE 0.76 module tree and §8, MEMORY 0.86 D-188 |
| 2026-12-11 | 0.70 | T-085 done (`POST /api/v1/registrations`: name rules with the period, email check with `email-validator`, password 12 characters to 72 bytes, age check with today's date in Berlin, leaked-password check after the decision and before Supabase Auth, wiring in `app.state` and `core/dependencies.py`; new dependency `email-validator` 2.4.0); new task T-397 in M17 (help path for a person blocked by a false identity match; the open question moved from T-085); M17 13 tasks, total 397; ARCHITECTURE 0.77 §7.8, API_DESIGN 0.22 §1.12, RULES 0.19 §4.1, MEMORY 0.87 D-189, D-123 updated |
| 2026-12-11 | 0.71 | T-086 done (`POST /api/v1/registrations/verify`: the status change first in the request's transaction, then the code check with Supabase Auth; `400 invalid_verification_code`, `422` for a code that is not exactly 6 ASCII digits, `503` when Supabase Auth is down; no new dependency); new task T-398 in M05 after T-086 (protection per email against guessing the signup code; K-48 stays open); M05 45 tasks, total 398; API_DESIGN 0.23 §4.2, SCREENS 0.6 S-05, MEMORY 0.88 D-190, K-57 |
| 2026-12-11 | 0.72 | T-398 done (limit per email for the signup code check: 5 per 15 minutes over all IP addresses, HMAC of `email:` and the lowercase email with `RATE_LIMIT_IP_HASH_KEY`, `429 rate_limited` with `Retry-After`, fails closed; new setting `RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL`; no new dependency); SECURITY 0.31 §11, API_DESIGN 0.24 §4.2, ARCHITECTURE 0.78 module tree and §11.1, MEMORY 0.89 D-191, K-48 done, K-58 |
| 2026-12-12 | 0.73 | T-087 done (`POST /api/v1/registrations/verification-code`: always an empty `202`, a code only for a `registered` account; limit per email 3 per 15 minutes over all IP addresses with the same HMAC identifier as T-398 and its own counter, `429 rate_limited` with `Retry-After`, fails closed; Supabase Auth down → `202` with one WARNING line; new setting `RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL`; no new dependency); SECURITY 0.32 §11, API_DESIGN 0.25 §4.2, ARCHITECTURE 0.79 §11.1, MEMORY 0.90 D-192 |
| 2026-12-12 | 0.74 | T-088 done (`POST /api/v1/password-resets`: an empty `202` for every email that passes the checks, a reset email only for a `verified` or `active` account; limit per email 3 per 15 minutes over all IP addresses with the same HMAC identifier as T-398 and its own counter, `429 rate_limited` with `Retry-After`, fails closed; Supabase Auth down → `202` with one WARNING line; new setting `RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL`; no new dependency); SECURITY 0.33 §4.1 §11, API_DESIGN 0.26 §4.2, ARCHITECTURE 0.80 §11.1, MEMORY 0.91 D-193 |
| 2026-12-12 | 0.75 | T-391 done (new password through the backend: `POST /me/password`, `204`, recent login with a `password` or `otp` entry under 5 minutes old, leaked check, other sessions ended and the current one kept, `503` on a failed revoke; no new dependency); API_DESIGN 0.27 §2.1, §2.4, §3.3, §4.1, §4.3, SECURITY 0.34 §4.2, §11, MEMORY 0.92 D-194, K-59 |
| 2026-12-12 | 0.76 | New task T-399 (reactivation code storage: table `reactivation_codes`, HMAC hash with the new secret `REACTIVATION_CODE_HASH_KEY`; split from T-089, before T-089); T-089 also depends on T-399 and T-270 (email adapter), so it waits for T-269; T-089 and T-090 read MEMORY D-195; M05 46 tasks, total 399; MEMORY 0.93 D-195 |
| 2026-12-13 | 0.77 | T-399 done (reactivation code storage: table `reactivation_codes` with model, migration and repository; HMAC with the new required setting `REACTIVATION_CODE_HASH_KEY`; no new dependency); DATA_MODEL 0.20 §3.1, §4, §8, §9, ARCHITECTURE 0.81 §11.1, SECURITY 0.35 §5.5, §13, MEMORY 0.94 D-196 |
| 2026-12-13 | 0.78 | T-091 done (own account: `GET /me` with decrypted values and access level User; no `is_read_only` before T-206; no new dependency); API_DESIGN 0.28 §4.3, MEMORY 0.95 D-197 |
| 2026-12-13 | 0.79 | T-092 done (own identity change: `PATCH /me` with first name, last name and date of birth; the duplicate check again, the own row allowed, any other account `409 possible_existing_account`; a sent `null` `422 invalid_format`; the 18-year check; no new dependency); API_DESIGN 0.29 §4.3, MEMORY 0.96 D-198, K-60, K-61 |
| 2026-12-13 | 0.80 | T-093 done (address and profile completion: `PATCH /me` with the address, all three fields together; the first address of a `verified` account sets `active` and `profile_completed_at` and calls the empty trial hook in `billing.service`; no new dependency); API_DESIGN 0.30 §1.12, §4.3, MEMORY 0.97 D-199 |
| 2026-12-13 | 0.81 | T-094 done (table `user_authority_reference_numbers` with model and migration: one number per user and authority, own index on `authority_id`, two CHECKs on `reference_label`, `CASCADE` for the user, `RESTRICT` for the authority; the shared test helpers `add_and_flush` and `add_new_user` in `tests/support/database_rows.py`, now used by the users, authorities and reactivation codes table tests; no new dependency); DATA_MODEL 0.21 §3.1, §7, §8, §9, MEMORY 0.98 D-200 |
| 2026-12-13 | 0.82 | T-095 done (`GET` and `POST /me/reference-numbers` with `409 reference_number_exists` and `422 authority_not_found`; new `features/authorities/service.py`; numbers of inactive authorities listed, sorted by name with `casefold()`, then id; no new dependency); API_DESIGN 0.31 §4.3, MEMORY 0.99 D-201 |
| 2026-12-14 | 0.83 | T-096 done (`PATCH` and `DELETE /me/reference-numbers/{reference_number_id}`; another user's number or an unknown id gets `404 not_found`; numbers of inactive authorities can be changed and deleted; an empty `PATCH` body changes nothing; no new dependency); API_DESIGN 0.32 §4.3, MEMORY 1.00 D-202 |
| 2026-12-14 | 0.84 | T-109 done (`promote_user_to_admin --email`; only an `active` account becomes an admin, checked in the same WHERE; an unknown email, another status or a changed row → exit 1; already admin → exit 0 without a write; no message prints the email; no new dependency); MEMORY 1.01 D-203 |
| 2026-12-14 | 0.85 | T-110 done (`require_admin_role` and `AdminUser`: the role from `users.role`, then `aal2`, then the 8-hour limit from the smallest `amr` time; `403 forbidden`, `mfa_required` and `admin_session_expired` without `WWW-Authenticate`; the session is not revoked; no new dependency); MEMORY 1.02 D-204 |
| 2026-12-15 | 0.86 | T-111 done (table `admin_audit_logs`: shared trigger functions `reject_delete_before_retention_period()` with `'2 years'` and `reject_update()`; CHECK through the shared `build_allowed_values_check`; `RESTRICT`, two indexes, revoke from three roles, RLS not forced; mutation M11 equivalent; no new dependency); DATA_MODEL 0.22 §5, §8, §9, MEMORY 1.03 D-205 |
| 2026-12-15 | 0.87 | T-112 done (audit log helper `record_admin_action` in `admin/service.py` with `add_admin_audit_log` in `admin/repository.py`: add and flush in the caller's session, never commit; table name from the model; field changes as old and new; 7/7 mutations killed; no new dependency); DATA_MODEL 0.23 §5, MEMORY 1.04 D-206 |
| 2026-12-15 | 0.88 | T-113 done (`GET /api/v1/authorities` for users: active authorities only, sorted by `casefold()` then id, `description` null when empty; router and schemas in `features/authorities`; test helpers `save_and_commit_rows` and `save_encrypted_user_for_application` moved to `tests/support`; 5/5 mutations killed; API types regenerated; no new dependency); API_DESIGN 0.33 §4.4, MEMORY 1.05 D-207 |
| 2026-12-15 | 0.89 | T-114 done (`GET` and `POST /api/v1/admin/authorities`: all authorities sorted by `casefold()` then id; create with trimmed values, `null` for an empty description, other names equal without case refused, `409 authority_name_exists` from the unique index in a savepoint, `create` audit entry in the same transaction; knowledge source counts `0` until T-167, note added there; helpers moved to `tests/api/conftest.py` and `tests/support`; 10/10 mutations killed; API types regenerated; no new dependency); API_DESIGN 0.34 §5.2, MEMORY 1.06 D-208 |
| 2026-12-15 | 0.90 | T-115 done (`PATCH /api/v1/admin/authorities/{authority_id}`: any subset of fields, `null` refused except for `description`, unknown fields refused, no write and no audit entry when nothing changes, `404 not_found` for an unknown id, `409 authority_name_exists` from the unique index in a savepoint, `update` audit entry with only the changed fields; row read with `FOR UPDATE`; `refuse_null_value` moved to `core/schema_validators.py`; 16/16 mutations killed; API types regenerated; no new dependency); API_DESIGN 0.35 §5.2, MEMORY 1.07 D-209 |
| 2026-12-15 | 0.91 | T-116 done (`seed_initial_data` with `seed/initial_data.toml`: the six launch authorities inserted only if missing, case ignored, never changed; file checked with the admin API rules and `extra="forbid"`; no audit entry; Dockerfile copies `seed/`; 12/12 mutations killed; no new dependency); DATA_MODEL 0.24 §12, ARCHITECTURE 0.82 §5 tree, MEMORY 1.08 D-210 |
| 2026-12-15 | 0.92 | T-097 done (registration form S-04 at `/register` in the new auth layout: React Hook Form + Zod checks of D-189 in the browser, age 18 on today's Berlin date, error summary with focus, one general alert for API errors; `useCreateRegistration`; shadcn `label` and `checkbox`; new packages `react-hook-form` 7.93.0, `zod` 4.6.7, `@hookform/resolvers` 7.0.12; 23/23 mutations killed, M16 after one added test); ARCHITECTURE 0.83 §3.2 and §6, RULES 0.20 §10.2, MEMORY 1.10 D-230 |
| 2026-12-15 | 0.93 | T-097 Note added (done 2026-12-15, PR #144, MEMORY D-230); T-098 done (registration results: `/verify-code` with the email in memory, 409 info alerts with focus and links, 422 field errors by JSON pointer with the error summary, `password_rejected` at the password, `fieldErrors.too_short`; 18/18 mutations killed; no new dependency); SCREENS 0.7 S-04, MEMORY 1.11 D-231 |
| 2026-12-15 | 0.94 | T-099 done (verification code page: remembered email or an email field, one numeric code field, success alert with focus and a link to `/login`, 422 by JSON pointer with `six_digits_required`, neutral resend notice and 60 s wait; bodyless `202` gives `undefined` in the API client; 20/20 mutations killed; no new dependency); SCREENS 0.8 S-05, MEMORY 1.12 D-232, K-62 |
| 2026-12-15 | 0.95 | T-100 done (login page: Supabase Auth in the browser, one general message for every refused login, `GET /me` picks the next page, `next` only as a same-origin path, sign-out when `GET /me` fails; 28/28 mutations killed; no new dependency); SCREENS 0.9 S-03, MEMORY 1.13 D-233 |
| 2026-12-16 | 0.96 | T-101 done (Logout button in the site header, `signOut` with scope `local`; every API `401` signs out; the end of a session leads to `/login`, with `next` and `reason=session_ended` unless the user pressed Logout; 22/22 mutations killed; no new dependency); SCREENS 0.10 §2.3, MEMORY 1.15 D-234, K-63 |
| 2026-12-16 | 0.97 | T-400 added and done (own not-found page `app/not-found.tsx` with a link to `/` and its own page title; it replaces the built-in page with its dark-mode body style; 8/8 mutations killed; no new dependency); M05 has 47 tasks, total 400; SCREENS 0.11 S-25, MEMORY 1.17 D-235, K-64 |
| 2026-12-16 | 0.98 | T-102 done (password reset: request form, reset link with a token hash checked by `verifyOtp`, new password through `POST /me/password`, then logout and the "Password changed" info on the login page; own recovery email template; 20/20 mutations killed; no new dependency); SCREENS 0.12 S-06, S-03, MEMORY 1.18 D-236, K-65 |
| 2026-12-16 | 0.99 | T-104 done (route protection: `UserRouteGuard` in `app/(user)/layout.tsx` sends logged-out users to `/login?next=…` and verified accounts to `/complete-profile`; `LoggedInUserRedirect` on `/`, `/login`, `/register`; every `403 account_deleted` signs out and leads to the login info; minimal `/dashboard` and `/complete-profile` pages; 38/38 mutations killed; no new dependency); SCREENS 0.13 §1.1, S-08, S-09, MEMORY 1.19 D-237, K-63 done; ARCHITECTURE 0.84 §6 |
| 2026-12-17 | 1.00 | T-105 done (profile completion form at `/complete-profile`: address with the API rules, `PATCH /me`, answer into the cache, the guard leads to `/dashboard`; mutations fail at once when the browser is offline; 21/21 mutations killed; no new dependency); SCREENS 0.14 S-08, MEMORY 1.20 D-238, D-239, K-66; ARCHITECTURE 0.85 §6 |
| 2026-12-17 | 1.01 | T-106 done (profile page `/profile`: account card with the customer number, personal data with read view and edit form; only changed fields are sent; shared field rules, name length in code points; 34/34 mutations killed; no new dependency); SCREENS 0.15 S-13, MEMORY 1.21 D-240, K-67, K-68 |
| 2026-12-18 | 1.02 | Status `[-]` cancelled in §1; T-107 cancelled (reference numbers come from letter headers); T-094–T-096 marked superseded; new T-401, T-402 (M05), T-403–T-415 (M12: header, translation, cases), T-416–T-422 (M13: letter chat, reply from the header, composed letters, dashboard lookup); T-212, T-222, T-236, T-243, T-246, T-263, T-336, T-338 changed; milestone ranges and total 422 (MEMORY D-250–D-256) |
| 2026-12-18 | 1.03 | T-401 done (manual reference numbers removed: 4 endpoints, service, repository, schemas, errors, model, tests and helpers; a forward migration drops the table and its downgrade recreates it; the unused authority summary reads removed; 1619 tests, 100% coverage; mutation M1 not run; no new dependency); MEMORY 1.24 D-257, DATA_MODEL 0.26 §3.1, §9 |
| 2026-12-18 | 1.04 | T-402 done (shared form helpers and the field error mapping merged; `form-control-class-name.ts` and `requestApi` path parameters left out, Done when changed; 681 tests; 6 of 6 mutations killed; no new dependency); T-402 title changed to "field error mapping"; T-107 note: the path parameters wait for the first task that calls a path with parameters; MEMORY 1.25 D-258, D-256 Status |
| 2026-12-18 | 1.05 | T-392 done (Security card with the password change: new login with the current password, `POST /me/password`, the user stays logged in; 704 tests; 7 of 7 mutations killed; no new dependency); MEMORY 1.26 D-242, SCREENS 0.18 S-13 |
| 2026-12-18 | 1.06 | T-120 done (Celery app with `TASK_QUEUE_REDIS_URL` and `TASK_RESULT_REDIS_URL`, JSON only, sample task `ping`, guard against Celery's own URL variables; 1643 tests; 7 of 7 mutations killed; new packages `celery[redis]==5.7.0` and `celery-types==0.26.0`); MEMORY 1.28 D-270, ARCHITECTURE 0.89 §11.1 |
| 2026-12-18 | 1.07 | New T-423 (Design System v1.0 tokens) and T-424 (Design System v1.0 components) in M03, from the approved Design System v1.0 (DESIGN_HANDOFF 0.3); milestone range and total 424 |
| 2026-12-18 | 1.08 | T-423 done (Design System v1.1 tokens in `app/globals.css`, the brand colours follow the tokens; 713 client tests; 10 of 10 mutations killed; no new dependency); T-423 and T-424 titles say v1.1 and both read `docs/design/design-system/v1.1/`; T-424 Done when says "Implemented v1.1", and its Note adds the v1.1 sizes and the `card.tsx` coverage gap; MEMORY 1.29 D-244, UI_DESIGN 0.9, DESIGN_HANDOFF 0.4 |
| 2026-12-18 | 1.09 | T-424 done (8 components on the v1.1 tokens; token-aware `cn` in `lib/class-name-merge.ts` with an ESLint guard; `CardAction` and button size `lg` removed; 739 client tests, 100 % coverage; 10 of 10 mutations killed; no new dependency); T-424 Done when and Note updated (no Sonner; §6 "Partly implemented v1.1"); new T-425 (ErrorSummary, Badge, MidnightPanel, Skeleton, LoadingText) in M03; milestone range and total 425; MEMORY 1.30 D-245 – D-247, DESIGN_HANDOFF 0.5, UI_DESIGN 0.10, SCREENS 0.19, ARCHITECTURE 0.90 |
| 2026-12-18 | 1.10 | New task T-426 (Frontend: Site header v1.0) in M03, from the approved site header v1.0 (DESIGN_HANDOFF 0.6); depends on T-425; milestone range and total 426 |
| 2026-12-19 | 1.11 | T-425 done (MEMORY D-248) |
| 2026-12-19 | 1.12 | T-426 done (MEMORY D-249) |
| 2026-12-19 | 1.13 | New tasks T-427 (done), T-428 and T-429 in M03 (Playwright E2E of the M03 screens); T-358 narrowed to the full stack, the test users and the `deploy.yml` job, on top of T-427; milestone range and total 429 (MEMORY D-158) |
| 2026-12-19 | 1.14 | New task T-430 (Frontend: S-03 Login and the auth frame v1.0) in M03, from the approved S-03 v1.0 (DESIGN_HANDOFF 0.9); depends on T-426 and T-427; site header v1.1 needs no task (same as the code); T-428 Done-when also checks the language menu end alignment and the app name letter spacing; milestone range and total 430 |
| 2026-12-19 | 1.15 | T-430 done (S-03 Login and the auth frame v1.0); its Note lists the eight conflicts kept as built (MEMORY D-290) |
| 2026-12-19 | 1.16 | New task T-431 (Frontend: S-04 Register v1.0) in M03, from the approved S-04 v1.0 (DESIGN_HANDOFF 0.11); depends on T-430 and T-427; comes before T-428 and T-429; milestone range and total 431 |
| 2026-12-19 | 1.17 | T-431 done: S-04 Register v1.0 built, with the checkbox focus fix and the shared link look also on S-03 (MEMORY D-291) |
| 2026-12-19 | 1.18 | T-428 done: design system E2E in `design-system.spec.ts`; its Done-when now says 16 px card text under the h2, not 14 px description (the cards use `text-body`); M18 and M21 recorded as equivalent |
| 2026-12-19 | 1.19 | T-429 done: forms, loading states, axe and zoom E2E in `form-pages.spec.ts` and `loading-texts.spec.ts`; `openPageAtWidth` moved to `tests/e2e/support/page-helpers.ts` |
| 2026-12-19 | 1.20 | T-108 done: optional TOTP 2FA for users, built design-independent on Design System v1.1 (MEMORY D-292); new backend task T-432 (`aal2` on user endpoints for 2FA users) |
| 2026-12-19 | 1.21 | T-117 done: admin layout with access check, built design-independent on Design System v1.1 (MEMORY D-293); K-72, K-73 |
| 2026-12-20 | 1.22 | New tasks T-433 (Design System v2.1: tokens, fonts and theme switch), T-434 (component looks) and T-435 (form structure changes) in M03 (MEMORY D-294); the milestone table lists T-432 in M05 (50); M03 27; total 435 |
| 2026-12-20 | 1.23 | T-433 Note: "design team" (MEMORY D-296) |
| 2026-12-20 | 1.24 | T-433 done: Design System v2.1 light and dark tokens, retired tokens removed, theme shadows linked; MidnightPanel always dark navy until the S-03 v2.1 design; brand background `#F5F6FA`; the dark tokens have no switch until T-437. New tasks T-436 (Design System v2.1: fonts and type scale) and T-437 (Design System v2.1: theme switch) in M03, split from T-433; order T-433, T-436, T-437; T-434 depends on T-437; M03 29; total 437 (MEMORY D-297) |
| 2026-12-20 | 1.25 | T-436 done: Design System v2.1 fonts and type scale, Bengali line heights at least 1.6, error summary links on a 24 px line, axe waits for the document title (MEMORY D-298, K-74); T-434 note: replace font-semibold in Bengali text with the v2.1 weights; T-434 Done when: the §6 text "Partly implemented v2.1 (T-433, T-436, T-437, T-434; T-435 open)" |
| 2026-12-20 | 1.26 | T-437 done: theme switch with an own script, next-themes not used (MEMORY D-299); Done when and Note; keyboard menu focus stays on the first item (MEMORY K-75); T-434 Read: D-299, K-75 |
| 2026-12-20 | 1.27 | T-118 done: admin 2FA gate built design-independent on Design System v1.1, with the differences from the plan in the Note (MEMORY D-300) |
| 2026-12-20 | 1.28 | T-119 done: admin authorities page built design-independent on Design System v1.1, path parameters from fcc0cf4, with the differences from the plan in the Note (MEMORY D-301) |
| 2026-12-20 | 1.29 | T-369 done: browser error reporting with `@sentry/react`, browser only; Done when names `@sentry/react`; Note; T-370 Note: `connect-src` for `https://*.ingest.de.sentry.io` (MEMORY D-302) |
| 2026-12-20 | 1.30 | New tasks T-438 (logo v1.0 as favicon and app icons), T-439 (site header v2.0) and T-440 – T-447 (S-03 v2.0, S-04 v2.0, S-05 v1.0, S-06 v1.0, S-08 v1.0, S-09 v2.0, S-13 v2.1, S-25 v2.0) in M03, with a Q6 Note on the Bengali 13 px texts in T-440 – T-443; T-434 Note: site header v2.0 is T-439; M03 39; total 447 (MEMORY D-303) |
| 2026-12-21 | 1.31 | T-434 done: Design System v2.1 component looks, the 64 px header with its controls, menu focus on the checked item (MEMORY D-304, K-75) |
| 2026-12-21 | 1.32 | Design batch of 2026-12-21 (MEMORY D-305): new tasks T-448 (Design System v2.2 changes), T-449 (S-16 Admin access gate v1.1) and T-450 (visual regression with Playwright screenshot comparison) in M03; order T-435, T-448, T-450, T-438; T-435 Done when names the built state; T-439 – T-447 name site-header v2.1, S-03 v2.1, S-04 v2.1, S-05 v1.1, S-06 v1.1, S-08 v1.2, S-09 v2.1, S-13 v2.2 and S-25 v2.1 with the 21.12 rules; T-439 Note (site header design over D-304 Q2 B, Log out icon below 768 px, `--popover`); the Bengali 13 px Notes of T-440 – T-443 and the contrast Note of T-442 removed; M03 42; total 450 |
| 2026-12-21 | 1.33 | T-435 done: Design System v2.1 form structure, hints under the inputs with the shared field parts, subgrid field rows, error summary links 44 px on touch (MEMORY D-306) |
| 2026-12-21 | 1.34 | T-440 Note: the contrast on `--glass` is given by Design System v2.3 (MEMORY D-308) |
| 2026-12-21 | 1.35 | T-450 done: visual regression with screenshot baselines; "Done when" now names only the Design System states that built pages show (MEMORY D-309, K-78) |
| 2026-12-21 | 1.36 | T-438 done: logo v1.0 favicon (SVG and ICO), Apple touch icon and manifest icons, copied without the C2PA provenance block; brand tokens in light and dark; Note (MEMORY D-310) |
| 2026-12-21 | 1.37 | T-439 done: site header v2.1 with the logo mark, 1180 px content, stable hairline and flags; Note (MEMORY D-311). New task T-451 (aurora background behind the site header) in M03; M03 43; total 451 |
| 2026-12-21 | 1.38 | T-440 done: S-03 Login v2.1 with the shared auth frame (intro column, glass card, orbit rings, accent words), MidnightPanel removed, hand QA by the developer; Note (MEMORY D-312, K-80, K-81, K-82). New task T-452 (stable screenshots of admin_gate and dashboard at 375 px) in M03; M03 44; total 452 |
| 2026-12-21 | 1.39 | T-441 done: S-04 Register v2.1 on the auth frame, hand QA by the developer; Note (MEMORY D-313, K-81, K-83). T-452 widened to the admin-authorities, admin-gate and complete-profile shots at 768 px and 375 px (K-81) |
| 2026-12-22 | 1.40 | T-442 done: S-05 Verification code v1.1 on the auth frame, focus to the code field after "Send code again", hand QA by the developer; Note (MEMORY D-314, K-81). T-452 widened to the profile, admin-gate (light, Bengali, 375 px) and reset-new-password shots (K-81) and to moving the private `getVerticalGap` copies to the shared helper |
| 2026-12-22 | 1.41 | T-443 done: S-06 Reset password v1.1 on the auth frame, the QA items that Playwright can check as E2E tests, hand QA by the developer; Note (MEMORY D-315, K-81). T-452 widened to the `admin-authorities-dark-en-768` and `language-menu-light-en-1440` shots, fourteen in all (K-81) |
| 2026-12-22 | 1.42 | Design batch of 2026-12-22 (MEMORY D-316): new tasks T-453 (site header v2.2 home link), T-454 (site footer v1.0), T-455 (S-03 v2.2, S-04 v2.2 and S-05 v1.2 follow-up) and T-456 (S-13 v2.3 Security section and the shared 2FA settings) in M03; T-444 builds S-08 v1.3, T-445 S-09 v2.2, T-446 S-13 v2.3 without the Security section, T-449 S-16 v1.3 (after T-456); T-447 and T-451 name the new header and footer; T-452 comes before T-454; build order T-453, T-455, T-452, T-454, T-444, T-445, T-446, T-456, T-449, T-447, T-451; M03 48; total 456 |
| 2026-12-22 | 1.43 | T-453 done: site header v2.2 home link, hand QA by the developer passed: Note (MEMORY D-317, K-85); the sentence about the other header controls is corrected (a press on another header control while a menu is open only closes the menu); the flaky profile test of K-80 is fixed in T-453 (MEMORY D-317 P13); the four unstable closing-menu tests of K-85 are removed and checked by hand (MEMORY D-317 P17); T-452 adds the login shot `login-light-en-1024` (fifteen shots, MEMORY K-81), depends on T-440 and T-453 and comes before T-455; T-455 depends on T-452; the build order in the T-453 Note follows (MEMORY D-317 P14, P15) |
| 2026-12-22 | 1.44 | T-452 done: the test browser of the visual tests runs with `--disable-partial-raster` (start script, locally and in CI), 24 new baselines, no app change; "Done when" corrected to the decision; Note (MEMORY D-318, K-81: `login-light-en-1024` and `language-menu-light-en-1440` stay open); T-453 Note corrected |
| 2026-12-22 | 1.45 | T-455 done: S-03 v2.2, S-04 v2.2 and S-05 v1.2 built, 24 new register baselines, the CI job `visual` prints the browser log; Note (MEMORY D-319). Next: T-454 |
| 2026-12-22 | 1.46 | Leaner workflow (MEMORY D-320), no new task: §1 packages, basic pages and new findings; the eight open design tasks are four packages (T-454 + T-451, T-444 + T-445, T-446 + T-456, T-449 + T-447). T-451 now comes right after T-454 and before T-444 ("Depends on" and Notes); T-446 and T-456 share one pull request; T-241 waits for the approved S-12 sketch |
| 2026-12-22 | 1.47 | Open points of MEMORY D-320 settled, no new task: T-432 after M07 and before T-128 (Note, T-128 "Depends on"); T-089 + T-090 + T-103 are one high-risk package directly after T-270 (§1) |
| 2026-12-22 | 1.48 | T-454 and T-451 done (package 1, §1): the site footer and the aurora field on every page (MEMORY D-321) |
| 2026-12-22 | 1.49 | T-444 and T-445 done (package 2, §1): S-08 Complete profile v1.3 and S-09 Home v2.2 on the wide user page (MEMORY D-322, K-86). Next: package 3, T-446 + T-456 |
| 2026-12-22 | 1.50 | T-446 and T-456 done (package 3, §1): S-13 Profile v2.3 with the Security section and the shared 2FA settings (MEMORY D-323, K-86 done). Next: package 4, T-449 + T-447 |
| 2026-12-23 | 1.51 | T-449 and T-447 done (package 4, §1): S-16 Admin access gate v1.3 and S-25 Not found v2.1 (MEMORY D-324). The approved page designs are built and the design work pauses (MEMORY D-320). Next: M07 from T-121 |
| 2026-12-23 | 1.52 | T-121, T-122 and T-123 done (one package, §1): the event loop thread, one transaction per task and task tests in eager mode (MEMORY D-271). Next: T-124 |
| 2026-12-23 | 1.53 | T-124 and T-125 done (one package, §1): the Compose service `worker` with embedded Beat and the Beat schedule with a sample task (MEMORY D-272); Notes in T-126 and T-389. Next: T-126 |
| 2026-12-23 | 1.54 | Every task has a Part line (`frontend`, `backend` or `other`); §1: the rows "New tasks" and "Fields" explain it; the progress view TASK.md is built from it (MEMORY D-160). No status changed. Next: T-126 |
| 2026-12-23 | 1.55 | T-126 and T-127 done (one package, §1): retries, saved failures and safe second runs of background tasks (MEMORY D-273); Notes in T-219 and T-389. Next: T-389 |
| 2026-12-23 | 1.56 | T-389 done: stuck background work is sent again (MEMORY D-274); its "Done when" text says what was built; one line more in the open point of T-219; Notes in T-185, T-186, T-256 and T-416 (one task per status column). M07 is complete. Next: T-432 |
| 2026-12-23 | 1.57 | T-432 done: the API requires the second factor of a user with 2FA on every user endpoint, and the password reset asks for the code (MEMORY D-211, K-92). Next: T-128 |
| 2026-12-23 | 1.58 | T-128, T-129, T-130 and T-131 done (one package, §1): the private buckets, the storage adapter and the encrypted file storage (MEMORY D-212); Notes in T-140, T-216 (files without a row) and T-340 (size limit of one file, K-94). Next: T-132 |
| 2026-12-23 | 1.59 | T-132 and T-133 done (one package, §1): the checks of uploaded files (MEMORY D-213); T-134 and T-135 wait for a fixed Pillow (K-96); Notes in T-134, T-135, T-215 and T-220. Next: T-136 + T-137 + T-138 |
| 2026-12-23 | 1.60 | T-136, T-137 and T-138 done (one package, §1): the malware scanner as two services and its adapter (MEMORY D-214); T-137 has a new title and "Done when", because ClamAV is not in the worker image; Notes in T-135 and T-219 |
| 2026-12-23 | 1.61 | T-139 and T-140 done (one package, §1): one-time download tokens and the download endpoint (MEMORY D-215); Notes in T-216, T-235, T-266, T-267, T-268 and T-339 |
| 2026-12-23 | 1.62 | Notes in T-244 and T-276: the plan for a PDF in a frame (MEMORY D-215) |
| 2026-12-23 | 1.63 | T-143, T-144, T-145 and T-146 done (one package): tables `transactions`, `mcp_access_tokens` and `token_usages`, and recording token usage (MEMORY D-216); Notes in T-167, T-212 and T-219 |
| 2026-12-23 | 1.64 | Notes in T-353 (tokens of an evaluation run) and T-406 (inputs and settings of the translation step); §1 "Package": only the rule, no list of finished or next packages |
| 2026-12-24 | 1.65 | T-147, T-148, T-154 and T-155 done (one package): LLM interface, fake provider, prompt file loading and prompt building with data blocks (MEMORY D-075); Notes in T-142 and T-151 (`temperature`), T-231 and T-408 (comparing with the letter), T-255 and T-416 (empty chat message) |
| 2026-12-24 | 1.66 | T-159, T-160, T-163 and T-164 done (one package): tools in the LLM interface, scripted tool calls, tool format and tool registry (MEMORY D-076); Notes in T-156 (what to check per model), T-158 (name of an unknown tool), T-161 and T-162 (missing call id), T-165 and T-166 (`run_tool`, successful tools, unknown name), T-198 (`authority_id` over MCP, ids for the token usage), T-254 and T-257 (check of the preview text, `preview_was_updated`) |
| 2026-12-24 | 1.67 | T-157, T-158 and T-152 done (one package): table and recording of tool calls (MEMORY D-217), LLM client with model selection (MEMORY D-077); Notes in T-150 (measure the time limit), T-153 (fallback settings and mark, missing token counts), T-165 (record each call, test with an invented name), T-347 (trigger of 1 year), T-358 (answers of the fake AI) |
| 2026-12-24 | 1.68 | T-167, T-168 and T-169 done (one package): tables for knowledge sources, chunks and settings (MEMORY D-218); Notes in T-171 and T-172 (ASCII form of the address, `409 knowledge_source_url_exists`), T-181 (token count rounded up), T-172, T-188 and T-189 (clear `error_code` with `pending`), T-184 (one transaction, hash and time before `indexed`), T-195 (filter and HNSW index) |
| 2026-12-24 | 1.69 | T-170, T-171, T-172 and T-174 done (one package): admin API for knowledge sources and settings (MEMORY D-219); Notes in T-173 (rules for a new file, audit entry; its PDFs are stored without encryption, corrected), T-175 (check of every resolved IP address, redirects), T-176 (address of a linked PDF), T-184 and T-185 (lock the row again before saving, send the task after the commit), T-190 (clear `error_code`) |
| 2026-12-24 | 1.70 | T-173 and T-194 done (one package): PDF sources and the validation of search queries (MEMORY D-220); Notes in T-184 (the file can be gone), T-185 (malware scan before reading, migration of the CHECK), T-187 (what is already deleted), T-200 (limits and texts), T-215 (temporary files on the disk, form read before the login check, repeated fields), T-222 (use of `clean_search_queries`) |
| 2026-12-24 | 1.71 | T-215: "Done when" says that no unencrypted page of a letter is ever written to a disk, also not to a temporary file (MEMORY D-220) |
| 2026-12-24 | 1.72 | T-175 and T-176 done (one package): the crawler for official web pages and their linked PDFs (MEMORY D-221); Notes in T-177 (bytes and charset), T-178 (what is checked), T-186 (checks of crawled PDFs, skipped PDFs, 10 minutes for a crawl) and T-191 (robots.txt of two sites). New task T-457 (cause of the noise in the visual tests of CI, MEMORY K-81) with its first step |
| 2026-12-24 | 1.73 | Note in T-191: the user agent of the crawler needs an address where the owner of a site can reach us |
| 2026-12-24 | 1.74 | T-177, T-179, T-180 and T-181 done (one package): own reader on lxml, text cleaning and chunking; T-177: "Done when" without trafilatura; notes in T-178, T-182, T-184, T-186, T-191 and T-192 (MEMORY D-078) |
| 2026-12-24 | 1.75 | Notes in T-184 (the warning also says whether the page had a main part) and T-356 (many very small chunks on overview pages) |
| 2026-12-24 | 1.76 | T-199 and T-200 done (one package): the admin page for knowledge sources with its list and three forms (MEMORY D-326); Note in T-201 (what already exists) |
| 2026-12-25 | 1.77 | T-212, T-213, T-214 and T-407 done (one package): tables for letters, pages, explanations and translations (MEMORY D-222); Notes in T-134 (a page can change), T-181 (headings without text, MEMORY K-108), T-219 (clear `processing_step`) and T-409 (`letter_date` only for an uploaded letter); open point in T-404 (trigger and re-encryption) |
| 2026-12-25 | 1.78 | Note in T-178 (`clean_pages` is fixed first, with the rule for changing numbers, MEMORY K-109); open point in T-247 (trigger and re-encryption) |
| 2026-12-25 | 1.79 | T-202, T-203 and T-204 done (one package): the five billing tables and the seed of the two launch plans (MEMORY D-223); Notes in T-304 and T-308 (two paid subscriptions at the same time), T-309 (open cases of Stripe invoices) and T-192 (renamed authorities, MEMORY K-110) |
| 2026-12-25 | 1.80 | Notes in T-205, T-308, T-329 and T-330: two rules that the database does not check, so the service checks them and a test proves it (MEMORY D-223) |
| 2026-12-25 | 1.81 | Notes in T-308 and T-309: an upsert must not list the columns that a trigger keeps (MEMORY D-223) |
| 2026-12-25 | 1.82 | T-205, T-206, T-207 and T-208 done (one package): trial start, read-only status, monthly limits and the end of a trial (MEMORY D-224); `send_trial_ending_emails` moved from T-208 to T-314; Notes in T-209 (which functions to use), T-215 and T-216 (one short transaction), T-227 (short transaction, plan that ends before the recognition), T-233 and T-282 (retry and the limit), T-308 (`past_due`) |
| 2026-12-25 | 1.83 | T-215, T-216, T-217 and T-218 done (one package): upload, history and detail of a letter (MEMORY D-225); Notes in T-219 (placeholder, letters with missing files), T-408, T-409, T-230, T-280 and T-416 (fields of the detail answer), T-247 (fields of the history), T-234 and T-338 (deletion while an upload runs) |
| 2026-12-25 | 1.84 | T-209, T-235 and T-236 done (one package, with the limit for uploads at the same time): plan and usage, view of an original page, deadline of the user (MEMORY D-226); Notes in T-219 (`is_letter_scanned`), T-239 (own time limit of the page for an upload) and T-317 (where the reminders are added) |
| 2026-12-25 | 1.85 | T-210 and T-211 done (one package, with K-66 and K-105): subscription page, usage card, message after the profile completion, read-only banner (MEMORY D-327); new tasks T-458 (user-area navigation, before T-237, with K-83) and T-459 (landing page, before the launch); Notes in T-237, T-239, T-241, T-274, T-275, T-276 and T-283 (disabled actions of a read-only account); 459 tasks |
| 2026-12-25 | 1.86 | T-458 done, with K-83 and the document titles (MEMORY D-328); Notes in T-237, T-240 and T-322: each adds its item to the navigation |
| 2026-12-25 | 1.87 | New task T-460 (font files in the repository, the first work of the next frontend package, MEMORY K-114); Note in T-457 (compare the font files of old runs); 460 tasks |
| 2026-12-25 | 1.88 | T-460, T-237 and T-239 done (MEMORY D-329); T-239 comes before T-238: "remove", "up" and "down" belong to T-237, T-238 keeps rotate, crop, retake and dragging; Notes in T-135 (iPhone check), T-241 (success part), T-370 (`blob:` for images) and T-457 (fonts) |
| 2026-12-25 | 1.89 | New task T-461 (one click makes one letter, high risk, before the launch, MEMORY K-115), linked in T-239 and in the launch checklist T-382; 461 tasks |
| 2026-12-26 | 1.90 | T-461: the same files after "not arrived" or an unknown result keep their key; a test for the letter that arrives late (MEMORY K-115) |
| 2026-12-26 | 1.91 | T-238 and T-240 done (one package, MEMORY D-350); new task T-462 (letter cards of the home page, after T-241); Notes in T-219 (`/letters` loads again all the time until then) and T-241 (link from a card to its letter); total 462, the line "Total" had missed T-461 |
| 2026-12-26 | 1.92 | Notes in T-135 (cut dialog in the hand check with a real iPhone) and T-322 (two E2E files that list the menu items) |
| 2026-12-26 | 1.93 | New task T-463 (the logout request reaches the server) in M05, done in the same package (MEMORY D-351); 463 tasks |
| 2026-12-26 | 1.94 | New task T-464 (a logout never leaves the page waiting, high risk, before the launch) in M05, linked in the launch checklist T-382; 464 tasks |
| 2026-12-26 | 1.95 | T-461 done (MEMORY D-227): a refusal keeps the key; Notes in T-219 (a letter without `files_stored_at`) and T-234 (the key goes with the letter) |
| 2026-12-26 | 1.96 | T-178, T-182 and T-183 done (one package, MEMORY D-079); Notes in T-142, T-149, T-184, T-185, T-186, T-192 (encrypted seed PDFs, K-118) and T-462 (offline on the upload page) |
| 2026-12-26 | 1.97 | Notes in T-184 and T-185 (one package, error code `pdf_not_readable`, pages without text, tables written column by column) and T-192 (content of the encrypted PDFs) (MEMORY D-079, K-118, K-119) |
| 2026-12-26 | 1.98 | T-184, T-185 and T-186 done (one package, one task `index_knowledge_source`, MEMORY D-330); Notes in T-149 and T-190 (clear `content_hash` after a change of the embedding model), T-188 (failed sources stay due) and T-195 (which sources the search uses, MEMORY K-120) |
| 2026-12-26 | 1.99 | K-120 decided: "Done when" and Notes of T-195, "searchable sources" in T-197, T-223 and T-289; Notes in T-190 (old vectors) and T-201 (sources that have failed for a long time) |
| 2026-12-26 | 2.00 | T-187, T-188, T-189 and T-190 done (one package, MEMORY D-331); T-187 has a new title and "Done when" (one daily job); Notes in T-149, T-192, T-195 (only vectors of the current model, age limit), T-201 and T-219 (own worker process or queue for letters) |
| 2026-12-26 | 2.01 | Notes in T-188 (7 days after a failed run that has used tokens), T-190 and T-219 (`reindex_all_sources` not on a live system before letters have their own worker or queue) (MEMORY D-331) |
| 2026-12-26 | 2.02 | T-195, T-196 and T-197 done (one package, MEMORY D-332), each with a corrected "Done when"; Notes in T-198 and T-229 (record the tokens, own transactions of the search) and T-223 (one place for the filter) |
| 2026-12-26 | 2.03 | Notes in T-198 and T-229 (session factory) and T-222 (length of each query) (MEMORY D-332) |
| 2026-12-26 | 2.04 | T-198 and T-223 done (one package, MEMORY D-333), each with a corrected "Done when"; Notes in T-165 and T-256 (no lock while a tool runs), T-229 (session factory of the worker runtime), T-254 (step lists), T-288 (authority of an MCP client) and T-289 (searchable sources) |
| 2026-12-26 | 2.05 | T-201 done (MEMORY D-352): delete, index again, the re-crawl interval, and what the search still uses |
| 2026-12-26 | 2.06 | T-221, T-403 and T-404 done (one package, MEMORY D-334), each with a corrected "Done when"; the open point of the re-encryption is decided in T-404, T-247 and T-349 (still open in T-247: the path of a PDF); Notes in T-222, T-231, T-405 (dropped values are counted) and T-409 (limits) |
| 2026-12-26 | 2.07 | T-406, T-224 and T-228 done (one package, MEMORY D-335), each with a corrected "Done when"; T-408: "Done when" names the checks of T-406, and the open point of a very long translation; Notes in T-225, T-226, T-230, T-231 (which functions to use) and T-354 (what the code does not check) |
| 2026-12-26 | 2.08 | Notes in T-231 (a dropped due date asks the user to check the letter) and T-354 (every way to object and its time limit) (MEMORY D-335) |
| 2026-12-26 | 2.09 | T-245, T-246 and T-247 done (one package, MEMORY D-336), each with a corrected "Done when"; the open point about the path of a PDF is closed; Notes in T-234, T-281 and T-338 (delete the PDF files), T-250, T-256, T-264 and T-271 (background work, one `UPDATE`), T-251, T-254 and T-265 (`text_changed_at`), T-255 and T-258 (one open answer), T-257 (a basis without a source), T-267 (lock) and T-349 (new key for text and PDF together) |
| 2026-12-26 | 2.10 | T-248, T-253 and T-262 done (one package, MEMORY D-337), each with a corrected "Done when"; T-254: `update_reply_preview` also gets the complete list of open questions; Notes in T-250, T-256, T-257, T-263, T-264, T-416, T-417 and T-419 (which functions to use) and T-354 (what no code checks); Notes in T-266, T-267 and T-276 (the lock names the generation that the page has shown, MEMORY D-336) |
| 2026-12-26 | 2.11 | Notes in T-354 and T-416 (a chat message about danger to life, MEMORY D-337) |
| 2026-12-27 | 2.12 | T-316, T-317 and T-318 done (one package, MEMORY D-228), each with a corrected "Done when"; T-281: scheduled reminders are deleted there; Notes in T-230 and T-281 (which functions to use, lock order), T-321 (due rows, open question about the moment of the status), T-338 (cascade, lock order) and T-340 (settings, not the rows) |
| 2026-12-27 | 2.13 | Decided: T-321 sets `sent` after the provider has accepted the message, email and push separately; T-230 ends without a result when the account or the letter is gone (MEMORY D-228) |
| 2026-12-27 | 2.14 | T-263, T-286 and T-287 done (one package, MEMORY D-338, D-229), each with a corrected "Done when"; Notes in T-260 (escape every value), T-264 (functions and error codes) and T-292 (functions of the token check) |
| 2026-12-27 | 2.15 | The Note about the functions of the token check moved from T-292 to T-291, which calls them (MEMORY D-229) |
| 2026-12-27 | 2.16 | T-141, T-142, T-149 and T-150 done (one package, MEMORY D-339, D-340), the last three with a corrected "Done when"; Notes in T-151 and T-153 (no proven fallback yet), T-161 (mostly built), T-330 (cost of a letter), T-373 (four answers before real letters, MEMORY K-123) and T-408 (measured numbers) |
| 2026-12-27 | 2.17 | T-150: the time limit of a model call is 180 seconds; Notes in T-153 and T-219 (the limits around it, MEMORY D-340) and in T-250 and T-264 (not live before MEMORY K-124 is closed) |
| 2026-12-27 | 2.18 | New task T-465 in M09 (version 2 of the prompts, tested with the real model), done (MEMORY D-341); Notes in T-250 and T-264 (closed parts of K-124, a letter with open questions), T-254 (version 2 of the reply chat is not tried), T-274 (open questions are visible before the letter) and T-354 (decides again before the launch); 465 tasks |
| 2026-12-27 | 2.19 | Note in T-250: no preview by itself when no reply is needed, the user starts it (MEMORY D-341) |
| 2026-12-27 | 2.20 | T-153 and T-161 done (one package with leftovers of T-465, MEMORY D-342), both with a corrected "Done when" and "Depends on"; T-151 now depends on T-153; Notes in T-151 (what is left for the second provider), T-166 (change of the model in a loop), T-219 (missing token counts, new worst time) and T-354 (the word "ফি") |
| 2026-12-27 | 2.21 | T-165 and T-166 done (one package, MEMORY D-343); Notes in T-219 (paid calls after a cancel, fewer paid calls, closed connection, new worst time), T-254 (commit after each tool), T-256 (session for the loop, how to call it), T-325 and T-326 (incomplete token counts) |
| 2026-12-27 | 2.22 | T-251 and T-254 done (one package, MEMORY D-344), T-251 with corrected "Depends on", T-254 with a corrected "Done when"; T-377: the workers stop before the migrations, `lock_timeout`; Notes in T-255 (name of the cleaning function), T-256 (saves the preview, keys, largest request, version 2 of the prompt) and T-419 (first preview of a composed letter) |
| 2026-12-27 | 2.23 | T-255, T-256, T-257 and T-258 done (one package, MEMORY D-345), T-256 with the task name `answer_chat_message`; new task T-466 (largest number of tokens for one letter, before the launch), linked in the launch checklist T-382; Notes in T-249 (same function for the chunks), T-252, T-264, T-281 and T-416 (same lock of the letter), T-256 (not live before version 2 of the prompt), T-275 (error code, retry, length) and T-330 (measured cost, spend cap); 466 tasks |
| 2026-12-28 | 2.24 | T-466 done with a corrected title and "Done when" (MEMORY D-346); Notes in T-219 (`save_in_own_transaction`), T-250 and T-264 (never ask for the usage limit), T-256 (what is missing before the chat goes live), T-275 (new code and field), T-330 and T-382 (both values from the measured cost), T-374 and T-375 (connections, pool sizes, idle timeouts) and T-416 (same functions) |
| 2026-12-28 | 2.25 | Notes in T-219 (a save takes at most 48 seconds, how the run ends after it), T-330 and T-382 (the usage limit must fit all questions of the plan) (MEMORY D-346) |
| 2026-12-28 | 2.26 | Notes in T-256 (version 2 of the prompt is corrected and tried, but not active), T-419 (the first preview of a composed letter), T-330 and T-382 (first measured units of a chat question) and T-354 (repeat the trial with fixed counting rules) (MEMORY D-347) |
| 2026-12-28 | 2.27 | Notes in T-354 (the trial with 20 cases and its fixed rules) and T-419 (the tool with an empty preview is decided there) (MEMORY D-348) |
| 2026-12-28 | 2.28 | Notes in T-256 (nothing is left there), T-354 and T-382 (the reply chat must not go live before T-354 has passed, known points of the trial), T-275 (line breaks, list and double question) and T-330 (later measured units) (MEMORY D-348, K-126) |
| 2026-12-28 | 2.29 | Note in T-354 (a value that only the assistant has named, with its case for the evaluation) (MEMORY D-348) |
| 2026-12-28 | 2.30 | Note in T-063 (the `backend` job has 25 minutes) (MEMORY D-128) |
| 2026-12-28 | 2.31 | Notes in T-063 (three shards with 15 minutes each) and T-359 (one Allure artifact per backend shard, one report of all) (MEMORY D-163) |
| 2026-12-28 | 2.32 | T-306, T-325, T-327, T-328 and T-331 done (one package, MEMORY D-370); Notes in T-313 (drafts), T-326 (period, incomplete tokens), T-332 (tokens as "at least"), T-333 (no search at each letter, search text not in the page address, `null` values), T-334 (id of an admin) and T-368 (no query in error reports) |
| 2026-12-28 | 2.33 | T-333 and T-334 done (one package, MEMORY D-353); Note of T-334 (an entry has the id of its admin); Notes in T-332 (the period fields exist; its link in the admin rail in a low window) |
| 2026-12-29 | 2.34 | T-299 and T-322 done (one package, MEMORY D-354), T-322 without push and without a navigation item; Note in T-323 (it builds the push switch and the device list) |
| 2026-12-29 | 2.35 | Note in T-321: the settings page exists, but no reminder is sent before this task |
| 2026-12-29 | 2.36 | T-339, T-340 and T-341 done (one package, MEMORY D-371); Notes in T-234 and T-338 (end the exports), T-411, T-413 and T-416 (what the export still needs) and T-351 (several parts) |
| 2026-12-29 | 2.37 | Notes in T-338 (a rare lost file), T-347 (rows of exports after 90 days), T-351 (a list with many parts) and T-372 (measure an export with the real storage, space of the exports) (MEMORY D-371, K-128, K-129) |
| 2026-12-29 | 2.38 | T-351 done (MEMORY D-372); Note in T-372: a storage error starts an export again (MEMORY K-128) |
| 2026-12-29 | 2.39 | Note in T-457: count of the runs and the rule when the task may be cancelled (MEMORY K-81) |
| 2026-12-29 | 2.40 | T-234 (brought forward before T-233) and T-337 done (one package, MEMORY D-373); Notes in T-338 (what is still open, needed before payments), T-090 (order of a reactivation), T-344 and T-345 (empty retention date) and T-350 (answers of the route) |
| 2026-12-29 | 2.41 | Note in T-350: a slow or lost answer of `DELETE /me` is not an error |
| 2026-12-29 | 2.42 | T-249, T-250 and T-252 done (one package, MEMORY D-349), before T-230 and T-231; T-230 starts the preview when a reply is needed (moved from T-250); Notes in T-274 (text for the new `403`), T-281 and T-382 (close the routes of the reply chat too); T-350 corrected: a lost answer of `DELETE /me` is no proof of a deletion |
| 2026-12-29 | 2.43 | T-348 and T-349 done (one package, MEMORY D-374); Notes in T-134, T-135, T-219 and T-264 (set the key version of a new file, check the old path) |
| 2026-12-30 | 2.44 | T-464 done (MEMORY D-355); new task T-467 (requests to Supabase Auth have a time limit, high risk, before the launch) in M05, linked in the launch checklist T-382; 467 tasks |
| 2026-12-30 | 2.45 | T-467 done (MEMORY D-356); Note of T-382 corrected |
| 2026-12-30 | 2.46 | T-397 done (MEMORY D-375); Notes in T-089, T-090 and T-103 (never offer the account of another person) and T-379 (contact address for a blocked person); the change to a new encryption key reads in windows (MEMORY D-376) |
| 2026-12-30 | 2.47 | T-319 and T-320 done, with http-ece in place of pywebpush (MEMORY D-377); new Notes in T-321 (how to use the adapter) and T-323 (logout, the public key); T-338: the push subscriptions are done |
| 2026-12-30 | 2.48 | New Note in T-321: each reminder on its own, and a CI step that imports the real push sender in the built image |
| 2026-12-30 | 2.49 | T-323 done, its Note about a shared device corrected (MEMORY D-379); T-324: hand test on real phones; T-321: which rows of push devices may be deleted; T-382: check of the refresh token on a real Supabase server |
| 2026-12-30 | 2.50 | T-284, T-285, T-288, T-289, T-294 done; Notes for the HTTP part in T-290 – T-293 (MEMORY D-275, D-276, K-24 – K-26) |
| 2026-12-30 | 2.51 | T-290 – T-293, T-296 and T-297 done (one package, MEMORY D-277, D-278); "Done when" of T-293 corrected: only a call with a result or one of our error codes has a row; T-298: what the check with the Inspector needs; T-382: test `/mcp` behind the real proxy |
| 2026-12-30 | 2.52 | T-368 done (MEMORY D-380); T-375: waiting time of 90 seconds at a stop, second Sentry project; T-378: test error from the real server; "Done when" of T-292 corrected: a counter of their own for failed token checks |
| 2026-12-30 | 2.53 | T-379: what the privacy text says about Sentry; T-382: the `ERROR` lines of expected failures (MEMORY K-135) |
| 2026-12-30 | 2.54 | T-357, T-358 done (MEMORY D-166, K-06); Notes for T-361 (scanner, stored files, tool calls of the fake, the other worker) and T-377 (`deploy.yml` exists) |
| 2026-12-31 | 2.55 | T-359, T-360 done (MEMORY D-167, K-137) |
| 2026-12-31 | 2.56 | T-344 done (MEMORY D-381, K-34), T-365 done (MEMORY D-168); Notes in T-090, T-309, T-338, T-345, T-350 and T-379 about the last day of the identity data |
| 2026-12-31 | 2.57 | T-416 done (MEMORY D-390); Notes in T-420 (what the API gives) and T-354 (the letter chat in the evaluation) |
| 2026-12-31 | 2.58 | T-410 done (MEMORY D-382); Notes in T-411 (order, letters without a date), T-412 (`NULLS LAST`), T-413 (what is still open) and T-338 (the cases are done) |
| 2026-12-31 | 2.59 | T-409, T-411, T-412 and T-413 done (one package, MEMORY D-383); T-409 depends on T-404 and not on T-405; Notes in T-281, T-338, T-405, T-414, T-417 and T-418 |
| 2026-12-31 | 2.60 | T-417 and T-418 done (one package, MEMORY D-384, K-70); Notes in T-260, T-264, T-281, T-419 and T-422 |
| 2026-12-31 | 2.61 | T-421 done (MEMORY D-357); Notes in T-242 (link to the source letter), T-244, T-414 and T-422 (refresh the cases); the version in the header had stayed at 2.58 |
| 2026-12-31 | 2.62 | T-191 done (MEMORY D-279); T-372 and T-373 stay open, with Notes about what is missing and the list for the developer; the measurement of a large export moved from T-372 to T-375; Notes in T-192, T-374, T-375, T-376 and T-377 |
| 2026-12-31 | 2.63 | Decisions of the developer (MEMORY D-279): T-192 has a new "Done when" (web pages only from gesetze-im-internet.de, all others as our own text blocks); T-374 stays on Supabase Free, with Notes about our own backup, the retention, a warning and the pause; T-372 and T-373: the hosting is decided before T-374 |
| 2026-12-31 | 2.64 | T-192 done (MEMORY D-391, K-110, K-118); Notes in T-193 (local run, first place with real vectors) and T-382 (the text blocks are read again) |
| 2026-12-31 | 2.65 | Notes in T-192 and T-193: 61 pages and 82 sources, with § 31b SGB II (MEMORY D-391) |
| 2027-01-01 | 2.66 | T-193 stays open: its free part is done, 63 pages and 84 sources, and one more check for the local run; Notes in T-219 (`letter_unreadable`), T-378 (MEMORY K-138) and T-382 (K-135 done; has § 62 EStG been changed?) |
| 2027-01-01 | 2.67 | Note in T-193: the questions and the scripts for the local run are ready (MEMORY D-392) |
| 2027-01-01 | 2.68 | T-193 done (MEMORY D-392, K-28); Notes in T-354 (similarity limit, word search, a Bengali wording), T-330 and T-378 (closed spend cap, MEMORY K-139) and T-382 (rent debts) |
| 2027-01-01 | 2.69 | T-270 and T-314 done (MEMORY D-281), with a new "Done when" of T-314 and T-270 without T-269; new tasks T-468 (only invited people can register) and T-469 (planned jobs on a host that is off at times), 469 tasks; Notes in T-269, T-271, T-315, T-321, T-342 and, for the new plan of production, in T-374 to T-379 (MEMORY D-280) |
| 2027-01-01 | 2.70 | T-269 and T-302 to T-305 done (MEMORY D-281, D-282, K-17); the signature check of the webhook moved from the "Done when" of T-302 to T-307; Notes in T-301 (stays open), T-307, T-308 (a second subscription, SEPA, the sentence of the email) and T-338 (Stripe) |
| 2027-01-02 | 2.71 | Notes in T-301 (the payment methods on the page of the sandbox) and T-338 (a second customer at Stripe) (MEMORY D-282, K-16) |
| 2027-01-02 | 2.72 | T-307 to T-310 done (MEMORY D-283), with the real task names in T-310; Notes in T-308 (the sentence of the trial email), T-310 (the check in the sandbox), T-311 to T-313, T-338 and T-363 |
| 2027-01-02 | 2.73 | Notes in T-301 and T-310 (the check in the sandbox passed) and T-382 (the settings of Stripe before the live mode) (MEMORY D-283, K-16) |
| 2027-01-02 | 2.74 | T-338 done (MEMORY D-385), with a corrected "Done when"; Notes in T-090 (what a reactivation empties), T-345 (the customer at Stripe, the moved point about a lost file), T-350 and T-379 (no refund) and T-382 (checks before the live mode) |
| 2027-01-02 | 2.75 | T-469 done and T-470 new and done (one package, MEMORY D-284); Notes in T-321, T-342, T-343 and T-345 (every hour, everything that is due, no run is made up) and in T-378 (the scheduler is its own service) |
| 2027-01-02 | 2.76 | Note in T-378 (in production every service of the app starts again by itself, also the worker) |
