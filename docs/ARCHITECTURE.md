# Architecture

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 1.79
**Status:** Draft
**Last updated:** 2027-01-02

> This document answers **how the system is organised and built**.
> Product requirements: PRD.md · API endpoints: API_DESIGN.md · Tables and RLS: DATA_MODEL.md · RAG pipeline: RAG.md · Security details: SECURITY.md · Coding rules: RULES.md · Decision reasons: MEMORY.md · UI design: UI_DESIGN.md · Screens: SCREENS.md · Design handoff: DESIGN_HANDOFF.md
> Everything described here is built as part of the project; there is no MVP split.

---

## 1. System Overview

```
                       ┌──────────────────────────────┐
   User / Admin ─────▶ │  client_side (Next.js, PWA)  │  Netlify
   (mobile/tablet/     └──────────────┬───────────────┘
    desktop browser)                  │ HTTPS + JWT · REST /api/v1 · polling
                       ┌──────────────▼───────────────┐
           Stripe ───▶ │  server_side  (FastAPI)      │  Render web service (EU)
          (webhooks)   │  REST /api/v1 · MCP /mcp     │
  MCP clients ───────▶ └───┬───────────┬──────────┬───┘
  (token, public data)     │ enqueue   │          │
                    ┌──────▼─────┐     │          │
                    │   Redis    │     │          │   Render Key Value (EU)
                    │ broker +   │     │          │
                    │ results +  │     │          │
                    │ rate limit │     │          │
                    └──────┬─────┘     │          │
                    ┌──────▼──────────────────┐   │
                    │ Celery worker           │   │   Render background workers (EU);
                    │ Beat: own container     │   │   exactly one Beat
                    └──┬──────┬──────┬────────┘   │
                       │      │      │            │
         ┌─────────────▼┐ ┌───▼────┐ ┌▼─────────┐ ┌▼───────────────────┐
         │ LLM provider │ │Mailjet │ │ Web Push │ │ Supabase (EU)      │
         │ primary +    │ │ email  │ │ (VAPID)  │ │ Postgres+pgvector, │
         │ fallback     │ └────────┘ └──────────┘ │ Auth, Storage      │
         └──────────────┘                         └────────────────────┘
         Sentry: errors from frontend, API and worker
```

**Key principles**

1. **The frontend never talks to the database or the LLM directly.** It uses Supabase only for login/session. All business data goes through FastAPI.
2. **The API stays fast; heavy work runs in Celery.** Reading letters, reply chat answers, German letter generation and PDF rendering, ingestion and crawling, emails, deletion of files and reminders are background tasks. The frontend polls for status.
3. **The backend owns all business logic**: transactions, chat limits, draft and version locking, plan limits, token accounting, subscriptions.
4. **Authorities and plans are data, not code** (PRD §4, §9).
5. **The LLM provider is replaceable** behind one internal interface, with an automatic fallback model: primary Gemini and fallback Claude, both on Google Vertex AI in the EU; embeddings `gemini-embedding-001` (RAG §2).
6. **All user data stays in the EU.**
7. **Feature-based modules**: code is grouped by business domain, not by technical type.
8. **Asynchronous by default**: all I/O is async: FastAPI endpoints (`async def`), SQLAlchemy async with asyncpg, httpx for external APIs, async Storage and LLM adapters. Exceptions:
   - **Celery tasks** are synchronous: Celery 5.7.0 has no native `async def` task support. Each worker process therefore starts **one persistent asyncio event loop on a dedicated daemon thread** (created in the `worker_process_init` signal, after fork). Tasks are thin sync wrappers that submit the async service function to that loop with `asyncio.run_coroutine_threadsafe` and wait for the result with a timeout. API and worker share one codebase, and each worker process keeps its own database connection pool. `asyncio.run()` per task is **not** used: it fails when an event loop is already running and breaks after Celery forks worker processes.
   - **CPU-bound libraries** (WeasyPrint, Pillow) are synchronous and run only inside Celery tasks, never in the API request path. The only exception is the check of an uploaded PDF with pypdf: it runs in the API in a thread and has limits for its work, because the user needs the answer at once (SECURITY §8, MEMORY D-213).
   - **Alembic** migrations use the async engine through its async environment template.
9. **AI tools (tool calling):** in two steps the model itself decides which tool to call: **authority recognition** while reading a letter, and the **reply chat**. Our code runs the tool against our database, sends the result back to the model, and the model's answer uses it (§7.11). The explanation's retrieval stays driven by our code, so the main pipeline stays predictable and measurable (RAG §6).
10. **One tool, two exposures:** each tool is written once, in the `tools.py` of the feature that owns its data, and calls that feature's service. Our own LLM gets the tools it needs, limited by the backend to the current user and letter; the **MCP server** exposes only the tools that return public official information (§7.12, PRD §6.11).

## 2. Repository Layout (Monorepo)

```
Behoerdenbrief_Assistant_Webapp/
├── docs/                    # All project documents
├── client_side/             # Next.js frontend (PWA)
├── server_side/             # FastAPI backend + Celery worker
├── .github/workflows/       # GitHub Actions CI/CD (§13.3)
├── docker-compose.yml       # Local development stack (§12.3)
├── supabase/                # Local Supabase settings: config.toml (§12.3); no migrations here
├── .gitignore
├── .gitattributes           # Enforce LF line endings
└── .pre-commit-config.yaml  # Checks before every commit (RULES §11.3)
```

One Git repository at the root. The AI coding assistant's configuration and `.mcp.json` exist only on the developer's computer and are not part of the repository (RULES §1.6). Frontend and backend are built and deployed separately from their own folders.

## 3. Tech Stack

### 3.1 Backend

| Area | Technology | Reason (one line) |
|---|---|---|
| Language | Python 3.14 | Chosen by developer; Celery does not support 3.15 yet (MEMORY K-03) |
| Tooling | uv | Fast dependency and virtual-environment management |
| Web framework | FastAPI | Async, typed, automatic OpenAPI schema |
| File uploads | python-multipart | Required by FastAPI for `multipart/form-data` |
| Token verification | PyJWT (`pyjwt[crypto]`) | Verifies Supabase access tokens in `core/security.py` with the public keys of the project's JWKS endpoint: ES256 only, exact `iss` (SECURITY §4.3, MEMORY D-053, D-176) |
| ASGI server | Uvicorn | Standard server for FastAPI |
| Settings | pydantic-settings | Typed settings from environment variables (`core/config.py`) |
| Time zone data | tzdata | Europe/Berlin rules for `zoneinfo` on Windows and in the slim Docker image (`core/date_and_time.py`, MEMORY D-125) |
| Validation | Pydantic v2 | Request/response models, settings |
| ORM | SQLAlchemy 2 (async) | Mature ORM, fits repository layer |
| Database driver | asyncpg | Async Postgres driver for SQLAlchemy |
| Vector column type | pgvector (Python), `pgvector==0.5.1` | The type `vector` for the SQLAlchemy models; MIT licence, needs no other package (T-168, MEMORY D-218) |
| Migrations | Alembic | Versioned schema changes |
| Background jobs | Celery | Reliable task queue for long LLM, crawling, PDF and email work |
| Scheduler | Celery Beat (a container of its own, MEMORY D-284) | Periodic jobs: reminders, re-crawls, trial-end emails |
| Broker / results | Redis | One service for broker, task results and rate limiting |
| Redis client | redis (redis-py, asyncio API) | Rate limiting and one-time download tokens |
| Rate limiting | Redis-backed limiter | Per-user and per-IP limits using existing Redis |
| PDF | WeasyPrint | DIN 5008 letters from HTML/CSS templates |
| Images | Pillow + pillow-heif | Resize, rotate, re-encode (removes metadata), iPhone HEIC support |
| Encryption | `cryptography` (AES-256-GCM) | Application-level encryption of columns and files (SECURITY §5) |
| Malware scan | ClamAV 1.5, as two small services of its own: `clamav` (scans) and `clamav-updater` (downloads the signatures) | Scans every uploaded file before processing (SECURITY §8, MEMORY D-214) |
| HTTP client | httpx | Async calls to external APIs and crawling, and the fetch of the Supabase JWKS keys (main dependency, MEMORY D-176); also used in API tests |
| Web crawling | httpx + lxml | Fetch official pages and linked PDFs, robots.txt respected; lxml parses the HTML, and our own reader takes the main text without menus and footers (RAG §4, MEMORY D-078) |
| PDF checks and text extraction | pypdf | Checks uploaded PDFs for dangerous parts and counts their pages (SECURITY §8); text layer of knowledge-source PDFs with page numbers (RAG §4) |
| PDF page rendering | pypdfium2 | Renders pages of uploaded PDF letters to images before letter reading (RAG §7.7) |
| Vertex AI client | `google-genai` 3.12.0, with our own httpx client | Gemini and embeddings through one Google Cloud account. Only three modules import it (§8). It adds about 40 MB to the image. The package for Claude comes with T-151 |
| Payments | Stripe (Python SDK) | Card, PayPal, SEPA; subscriptions and invoices; no card data stored by us |
| Web Push | Web Push protocol with VAPID keys: http-ece encrypts, PyJWT signs, httpx sends | Standard browser push from our own backend; no third-party push account; one new package in place of the ten of pywebpush (MEMORY D-377) |
| Email | Mailjet | Reminder emails, reply PDFs ("Email me"), trial-end emails; also the custom SMTP server for Supabase Auth emails |
| Error monitoring | Sentry (`sentry-sdk`, without extras and integrations) | Errors from the API and the Celery worker; a report holds only allowed fields; off while `SENTRY_DSN` is empty (SECURITY §15, MEMORY D-380) |
| Lint / format | Ruff (incl. pydocstyle rules, Google convention), `pre-commit` framework | One fast tool for linting, formatting and docstring checks; hooks before every commit (RULES §11.3) |
| Type check | mypy | Catches type errors before runtime |
| Dependency audit | pip-audit (dev dependency) | Checks the locked packages against known vulnerabilities in CI (SECURITY §12, MEMORY D-129) |
| Testing | pytest, pytest-asyncio, pytest-cov, Allure (`allure-pytest`) | Unit, integration, API and task tests with coverage and readable reports (RULES §10) |

### 3.2 Frontend

| Area | Technology | Reason (one line) |
|---|---|---|
| Runtime | Node.js 26 (LTS) | Current LTS; Vitest 5 needs Node types 22 or newer (MEMORY D-107) |
| Framework | Next.js (App Router) + TypeScript (strict) | Modern React, server and client components |
| Styling | Tailwind CSS with shadcn/ui components (copied into `components/ui/` with the shadcn/ui tool, no `init`; MEMORY D-135), Base UI primitives (`@base-ui/react`), `class-variance-authority` for variants, `cn` for merging class names (set up with the Design System tokens in `lib/class-name-merge.ts`; an ESLint `no-restricted-syntax` rule allows the package only there, MEMORY D-246), and lucide icons (`lucide-react`) (UI_DESIGN §8–§9) | Accessible components that we own as code; desktop-first, responsive design |
| Server state | TanStack Query | Caching, retries, mutations and status polling in the browser |
| Forms | React Hook Form + Zod (through `@hookform/resolvers`) | Few re-renders, type-safe validation |
| i18n | next-intl, without i18n routing: the UI language is in the cookie `NEXT_LOCALE`, read on the server in `i18n/request.ts` (MEMORY D-136) | All UI text in message files (English + Bengali) |
| PWA | Web app manifest + service worker | Installable app, push notifications |
| PDF preview | Browser's built-in PDF viewer, loading the token-protected download endpoint in an embedded frame | No extra library; files stay encrypted in storage |
| API types | Generated from FastAPI OpenAPI schema with openapi-typescript (RULES §5) | Frontend breaks at build time if the API changes |
| Auth client | Supabase JS (auth only) | Login, session, password reset, 2FA |
| Payments UI | Stripe Checkout and Customer Portal (hosted by Stripe) | Payment pages handled by Stripe; less security burden |
| Lint | ESLint 10 with the Next.js configuration (`eslint-config-next`); exact versions, and TypeScript stays on 5.x (MEMORY D-155) | Already set up by create-next-app |
| Unit / component tests | Vitest + React Testing Library (with `@testing-library/dom`), `jsdom`, `@vitejs/plugin-react`, `@vitest/coverage-v8` | Fast, modern test runner with coverage (RULES §10) |
| E2E tests | Playwright (`@playwright/test`), `@axe-core/playwright`, `allure-playwright` (T-359) | Real browser tests in Chromium with phone, tablet and desktop widths and axe checks; services mocked with `page.route` (MEMORY D-158) |
| Visual regression tests | Playwright `toHaveScreenshot`; the browser runs in the official image `mcr.microsoft.com/playwright:v1.66.1`, pinned by digest (T-450) | Screenshots of the built pages compared with PNG baselines; the same Linux browser locally and in CI, so the pixels match (RULES §10.4, MEMORY D-309) |
| Error monitoring | Sentry (`@sentry/react`, browser only) | Browser errors in the same place as backend errors; off while `NEXT_PUBLIC_SENTRY_DSN` is empty (MEMORY D-302) |

### 3.3 Platform

| Area | Technology | Reason (one line) |
|---|---|---|
| Database | Supabase Postgres + pgvector | Managed Postgres in the EU; vectors next to business data |
| Database backup | Our own encrypted backup outside Supabase, planned in T-374 | The Supabase Free plan has no backups (§13.5, MEMORY D-279) |
| Auth | Supabase Auth (incl. MFA) | Login, password reset, 2FA out of the box |
| File storage | Supabase Storage (private buckets) | Same provider and region; files encrypted by the backend and streamed through the API |
| LLM | `gemini-3.8-flash` (primary) and `claude-sonnet-5-6` (planned fallback, not proven yet) on **Google Vertex AI**, multi-region `eu` | EU processing, one account and DPA, two different model makers (RAG §2, MEMORY D-339) |
| Embeddings | `gemini-embedding-001` on Vertex AI, `europe-west4` (768 dimensions) | Multilingual (German sources, German queries), EU region |
| LLM tool calling | Function calling of the Gemini and Claude models on Vertex AI, behind one provider-independent loop in `integrations/llm/` | The model decides when to call a tool; same tools for both providers (proven for Gemini, open for Claude, §13.5) |
| MCP server | Official MCP Python SDK (`mcp` 2.4.1, its low-level `Server`, MEMORY D-275), over stdio and at `/mcp` of the FastAPI app (Streamable HTTP, without sessions, §7.12) | Standard protocol for external AI clients; real services and database |
| Containers | Docker (multi-stage, slim) + Docker Compose | Same environment locally, in CI and in deployment |
| Local Supabase | Supabase CLI (installed with Scoop; pinned version in CI) | Postgres + pgvector, Auth, Storage and Mailpit locally in Docker; the same database image in CI (MEMORY D-039, D-117) |
| CI/CD | GitHub Actions | Tests, migrations and deploys in one controlled pipeline |
| Frontend hosting | Netlify | Next.js hosting from a monorepo subfolder |
| Backend hosting | Render: web service + background worker + Key Value | API, Celery and Redis on one platform in the EU |

Reasons and rejected alternatives for each major choice: MEMORY.md.

## 4. Backend Structure

### 4.1 Folder layout

```
server_side/
├── app/
│   ├── main.py                       # App factory, middleware, router registration, /health, MCP route /mcp
│   ├── command_line.py               # Developer commands, e.g. promote_user_to_admin, run_mcp_server_local
│   ├── initial_data_seed.py          # Seed data: checks seed/initial_data.toml, inserts only missing rows (DATA_MODEL §12)
│   ├── initial_knowledge_sources.py  # Seed data: the rules and the insert of the web pages and our own texts (RAG §3.2)
│   ├── tool_registry.py              # Collects the AI tools from the features' tools.py, each marked public or user_scoped; gives each step its tool list and the MCP server only the public tools; no service imports it (§7.11)
│   ├── core/                         # Cross-cutting, no business logic
│   │   ├── config.py                 # Settings from environment variables
│   │   ├── database.py               # Async engine, session, Base; read-only snapshot, and a short own transaction with a lock limit
│   │   ├── search_rules.py           # SearchRules: the numbers of the search in the sources, for knowledge and for the AI tools (MEMORY D-333)
│   │   ├── background_work.py        # Steps of background work on one row: claim with lock and start count, work, final failure (§7.9)
│   │   ├── repeated_save.py          # Saves a paid result in its own transaction and tries only the save again (§7.11)
│   │   ├── letter_usage_limit.py     # LetterUsageLimit: how much AI work one letter may use, and its unit (§7.11)
│   │   ├── security.py               # Supabase JWT verification, MFA level check, admin session age
│   │   ├── encryption.py             # AES-256-GCM with key versions; identity HMAC (SECURITY §5)
│   │   ├── key_rotation.py           # What a feature gives for the change of its files to a new encryption key (SECURITY §5.3)
│   │   ├── file_storage.py           # Builds the path, encrypts and stores a personal file, reads it back; public source PDFs as they are (SECURITY §7)
│   │   ├── uploaded_file_checks.py   # Size, real type and page count of uploaded files, with the position of the wrong file (SECURITY §8)
│   │   ├── pdf_checks.py             # Refuses PDFs with dangerous parts and counts their pages, with limits for the work (SECURITY §8)
│   │   ├── data_export_content.py    # What a feature gives for a data export, and its JSON form (§7.10)
│   │   ├── download_tokens.py        # One-time 15-minute download tokens in Redis (SECURITY §7)
│   │   ├── download_path.py          # Path of the download endpoint; hides its token in logs and error answers (SECURITY §15)
│   │   ├── public_web_address.py     # One fixed form for a web address that our server opens later; refuses local names and IP addresses (SECURITY §12)
│   │   ├── redis_client.py           # Creates the Redis client of the API (rate limits, download tokens)
│   │   ├── dependencies.py           # get_database_session, get_current_user (with the general rate limit per user), get_active_user, get_plan_user, the route rate limits (authentication, upload, chat, export), require_admin_role
│   │   ├── exceptions.py             # AppException base + global handlers (RFC 9457 Problem Details, API_DESIGN §3)
│   │   ├── rate_limit.py             # Redis-backed limiter
│   │   ├── rate_limit_groups.py      # The rate limit groups (SECURITY §11): name, value from the settings, window, rule for a Redis outage
│   │   ├── client_ip_address.py      # Finds the client IP address (TRUSTED_PROXY_COUNT) and turns it into a hashed counter identifier
│   │   ├── email_rate_limit_identifier.py  # Turns the lowercase email into a hashed counter identifier for the limit per email (SECURITY §11)
│   │   ├── general_rate_limit_middleware.py  # The general limit per IP address for every request except /health and CORS preflights
│   │   ├── hidden_values_model.py    # HiddenValuesModel: base for models with text of a user or an AI model; print and error never show a value
│   │   ├── logging.py                # Structured logging, no personal data
│   │   ├── security_headers.py       # Cache-Control no-store and security headers on every response (SECURITY §12)
│   │   ├── request_size_limit.py     # Stops request bodies larger than MAX_UPLOAD_REQUEST_MB with 413 (API_DESIGN §1.8)
│   │   ├── upload_places.py          # Limits the letter uploads that run at the same time in one process (SECURITY §11)
│   │   ├── pagination.py             # page / page_size query helper and PaginatedResponse envelope (API_DESIGN §1.6)
│   │   ├── date_and_time.py          # Injectable clock ("now" in UTC), Europe/Berlin calendar day and month, UTC range of a Berlin month (RULES §4.5)
│   │   ├── error_reports.py          # Which errors are reported, each only once; middleware, start and stop
│   │   ├── error_report_event.py     # The allow list: builds the report that leaves the server
│   │   ├── error_report_limit.py     # Reports per minute
│   │   └── sentry.py                 # Options and client of the Sentry package; loaded only with a DSN
│   ├── integrations/                 # Adapters to external systems (each with a fake)
│   │   ├── authentication/
│   │   │   ├── base.py               # AuthenticationAdapter protocol (create unconfirmed user, signup code check and resend, reset email, set password, disable and enable user, revoke sessions), session scopes, errors
│   │   │   ├── fake.py               # In-memory fake for tests
│   │   │   └── supabase.py           # Supabase Auth adapter (T-082)
│   │   ├── leaked_passwords/
│   │   │   ├── base.py               # LeakedPasswordChecker protocol (is_password_leaked)
│   │   │   ├── fake.py               # In-memory fake for tests
│   │   │   └── have_i_been_pwned.py  # Have I Been Pwned range API adapter (T-390)
│   │   ├── llm/
│   │   │   ├── base.py               # Provider-independent interface: request, result, tool calls and tool results, LlmProvider protocol, errors
│   │   │   ├── providers/            # One file per provider + fake.py for tests (scripted answers)
│   │   │   ├── client.py             # Model selection, second try, fallback, time limits
│   │   │   ├── call_results.py       # Result and final errors of a step, with every paid call
│   │   │   ├── answers.py            # Checks the form of every JSON answer and builds the JSON schema of a step (RAG §8.1)
│   │   │   ├── prompt_files.py       # Loads a prompt file by step and version (RAG §7.1)
│   │   │   ├── prompt_building.py    # Builds the user message and the tool results as data blocks and escapes untrusted text (RAG §7.2)
│   │   │   ├── tools.py              # Tool definition (name, description, input class, marks, handler), ToolScope with the token payer, ToolResources, run_tool (the only way to run a tool), StepTools (the tools of one step)
│   │   │   ├── tool_calling.py       # Tool-calling loop: model asks for a tool → handler runs → result back → final answer (max rounds)
│   │   │   └── prompts/              # Prompt templates
│   │   ├── embeddings/               # Vectors for texts behind one interface (T-182, T-183)
│   │   │   ├── base.py               # Request with task type and titles, result, limits of the model, errors
│   │   │   └── fake.py               # Fake for tests: similar texts give similar vectors
│   │   ├── storage/
│   │   │   ├── base.py               # StorageAdapter protocol (upload, download, delete), the buckets with their limits, path check, errors
│   │   │   ├── fake.py               # In-memory fake for tests
│   │   │   └── supabase.py           # Supabase Storage adapter (T-130)
│   │   ├── email/                    # Emails as plain text, also with one PDF (T-270)
│   │   │   ├── base.py               # Interface, the email with its rules and limits, the results
│   │   │   ├── addresses.py          # Check that a text is exactly one address
│   │   │   ├── mailjet.py            # Mailjet, Send API v3.1
│   │   │   └── fake.py               # Fake for tests: records what would have been sent
│   │   ├── retry_after.py            # Reads `Retry-After`, for email and Web Push
│   │   ├── web_push/                 # Web Push: address check, encryption, VAPID, real and fake sender
│   │   ├── payment/                  # Stripe: products, prices, customers, checkout, portal; the only place that imports `stripe`
│   │   ├── crawler/                  # Fetch pages and linked PDFs (T-175, T-176)
│   │   │   ├── base.py               # Interface, results, error codes and reasons
│   │   │   ├── fake.py               # Fake for tests
│   │   │   ├── web_crawler.py        # The real crawler: requests, redirects, limits, pauses
│   │   │   ├── public_ip_addresses.py # Name lookup and check that every IP address is public
│   │   │   ├── robots_rules.py       # Reads robots.txt (RFC 9309)
│   │   │   ├── site_addresses.py     # Same site, links of a page
│   │   │   └── linked_pdfs.py        # Finds the PDFs that a page links to
│   │   ├── malware_scanner/          # Malware scan behind one interface (T-138)
│   │   │   ├── base.py               # Interface, results, error
│   │   │   ├── fake.py               # Fake for tests
│   │   │   └── clamd.py              # Sends a file to clamd (service `clamav`)
│   │   └── pdf.py                    # WeasyPrint rendering
│   ├── features/                     # ⭐ Domain modules (main structure)
│   │   ├── users/                    # Registration, duplicate check, profile, settings, deletion/reactivation, admin role
│   │   ├── authorities/              # Authorities (admin CRUD, user list)
│   │   ├── cases/                    # Cases per user and authority: reference numbers and contact history from confirmed headers
│   │   ├── downloads/                # Gives out one stored file for a one-time download token
│   │   ├── file_deletion/            # Files whose rows are deleted: remembers their places and deletes them (§7.4)
│   │   ├── initial_data/             # Remembers which entries of the seed file came in once (DATA_MODEL §3.14)
│   │   ├── knowledge/                # Sources, crawling, ingestion, chunks, retrieval (RAG)
│   │   ├── letters/                  # Upload and composed letters, pages, extracted text, header versions, translation, explanation, letter chat, deadline correction
│   │   ├── replies/                  # Bengali preview, reply chat, draft, versions, download, email
│   │   ├── transactions/             # Transactions, token usage, limit checks; tool_loop_recorder.py saves the calls of a tool-calling loop, mcp_tool_call_recorder.py those of the MCP server
│   │   ├── billing/                  # Plans, trials, subscriptions, invoices, Stripe webhooks
│   │   ├── notifications/            # Reminders, push subscriptions, email and push delivery
│   │   ├── admin/                    # Read-only views: transactions, users, billing, statistics; audit log
│   │   └── mcp_access/               # MCP access tokens: admin create/revoke, token check, last use (PRD AD-14)
│   ├── mcp_server/                   # MCP server (PRD §6.11), no business logic of its own
│   │   ├── server.py                 # build_mcp_server: public tools from tool_registry, authority catalog resource, explanation prompt
│   │   ├── tool_calls.py             # One tool call: shown schema with authority_id, scope, own session, its row, errors without text
│   │   ├── call_work.py              # The work of one call in a task of its own: stopped once, then time to save the paid tokens
│   │   ├── authority_catalog.py      # The resource: active authorities with their searchable sources, as JSON
│   │   ├── topic_prompt.py           # The prompt: checks authority_name and topic and fills the prompt file
│   │   ├── local_command.py          # Serves one local client over stdio, for run_mcp_server_local
│   │   ├── http_endpoint.py          # The route /mcp: order of the checks, body limit, time limit, hands the request to the SDK
│   │   ├── browser_block.py          # Middleware: refuses every request to /mcp with an Origin header, outside CORS
│   │   ├── access.py                 # Checks the MCP access token on HTTP requests through mcp_access.service; limits per token
│   │   ├── call_places.py            # Places for parallel requests, per token and per server process
│   │   └── exceptions.py             # Why /mcp refuses a request
│   ├── key_rotation/                 # Change of all stored values and files to the current encryption key (§4.3, SECURITY §5.3)
│   │   ├── columns.py                # Finds all encrypted columns in the table metadata; changes and counts their values in small batches
│   │   ├── files.py                  # Changes and counts one file at a time: remember, store, compare, save, delete later
│   │   ├── progress.py               # Position and numbers of a run; they travel in the message of the task
│   │   └── service.py                # The steps of a run, and one short part of it
│   ├── worker/
│   │   ├── background_tasks.py       # create_background_task: retries, final failure, limits and log lines of every feature task (§7.9)
│   │   ├── celery_app.py             # Celery app, Beat schedule, TASK_MODULES: the tasks.py files that the worker loads
│   │   ├── maintenance_tasks.py      # Cross-feature maintenance: restart_stuck_background_work (§7.9), reencrypt_with_current_key, retention jobs (SECURITY §16.4)
│   │   ├── task_base.py              # Per-process event loop thread, run_async helper, DB engine per worker, error handling
│   │   ├── worker_error_reports.py   # Error reports of each child process, and of tasks after their last try
│   │   └── worker_logging.py         # Log setup of the API for the worker, task id on each line
│   └── templates/
│       └── reply_letter.html         # DIN 5008 template for WeasyPrint (fixed parts: RAG §7.6)
├── migrations/                       # Alembic
├── seed/
│   ├── initial_data.toml             # Seed data (DATA_MODEL §12)
│   └── texts/                        # Our own German texts, one file for each text block (RAG §3.2)
├── scripts/                          # Repository scripts, standard library only; not part of the Docker image
│   └── update_task_progress.py       # Builds the progress view docs/TASK.md from docs/TASKS.md (RULES §11.4)
├── tests/                            # Mirrors app/ structure (see §9)
├── clamav/                           # Image and settings of the malware scanner (§12.2)
├── Dockerfile                        # One image for API and worker (§12.2)
├── .dockerignore
├── pyproject.toml
├── uv.lock
└── .env.example
```

### 4.2 Inside a feature module

Each feature has the same files. Files a feature does not need are omitted.

```
features/letters/
├── router.py          # Endpoints (user routes; admin routes in admin_router if needed)
├── schemas.py         # Pydantic request/response models
├── models.py          # SQLAlchemy ORM models (tables of this feature)
├── service.py         # Business logic
├── repository.py      # Database queries (CRUD)
├── tasks.py           # Celery tasks (thin wrappers that call service functions)
├── dependencies.py    # Feature-specific Depends()
├── exceptions.py      # LetterNotFound, LetterLimitReached, …
├── constants.py       # Enums, status values, error codes
└── tools.py           # AI tools of this feature: definitions and handlers that call this feature's service
```

The `knowledge/` feature additionally contains `embedding.py`, `retrieval.py` and the steps from a page to its chunks. These steps are plain, synchronous functions without database and settings, so the caller runs them in a thread. `text_blocks.py` is their common form: headings, paragraphs, lists and tables in reading order. `html_extraction.py` (with `html_page_preparation.py` and `html_block_reading.py`) reads a page into blocks, `pdf_extraction.py` reads the text of each page of a PDF with the reader and the budget of `core/pdf_checks.py` and limits of its own (MEMORY D-079), `text_cleaning.py` cleans blocks, texts and PDF pages, `plain_text_blocks.py` finds the blocks of a plain text, and `text_chunking.py` (with `german_sentences.py`) builds the chunks and their header (MEMORY D-078). `embedding.py` is asynchronous: it builds the batches for chunks and queries, calls the provider and checks each answer, without the database (MEMORY D-079). `document_reading.py` puts the steps for one document together and builds the hash, also without the database. `ingestion_service.py` leads a whole indexing: it scans before it reads, checks what has changed and saves everything in one transaction (MEMORY D-330). `retrieval.py` has the one search function for the letter pipeline and the tool; it opens its own short read-only transactions with `open_read_only_snapshot` of `core/database.py`, and its SQL is in the repository (MEMORY D-332). Pipeline details: RAG.md. Its part of the service layer that counts sources is a module of its own, `source_count_service.py`: `authorities` asks it for the numbers of the admin list, and the other knowledge services ask `authorities`. The module never imports another feature, so the imports cannot run in a circle; a test checks it (MEMORY D-218). `searchable_source_service.py` is a module of its own for the same reason: it builds the rules for a searchable source and lists these sources for `authorities`, and the test proves that it never reaches `authorities`. `tool_search_service.py` is the search behind the tool `search_official_sources`: only active authorities without a letter, no weak chunks, and it saves its tokens itself (MEMORY D-333). `knowledge/tools.py` and `authorities/tools.py` hold the three public tools. The global settings have their own module too, `application_settings_service.py`: the admin routes and the job for the next crawl (T-192) read the re-crawl interval there, with one default of 30 days (MEMORY D-219). `source_reference_service.py` holds the one rule for `is_still_available` of a source that an answer has used: its chunk still exists (RAG §10). It asks once for all answers of a page (MEMORY D-344). `knowledge_block_service.py` turns saved chunk ids and search results into blocks of a prompt, and the used ones into the source list of an answer (MEMORY D-345).

The `letters/` feature has `letter_reading.py`: the request for the letter reading, the checks of its answer and the header for version 1, all pure functions without database and model call. `letter_text_comparison.py` finds a quote or a number in the text of a letter, and `printed_dates.py` finds the dates that it prints (MEMORY D-334). The next three steps have the same form, one module for each: `letter_translation.py`, `authority_recognition.py` and `letter_explanation.py` build the request and check the answer, also without database and model call. `answer_checks.py` holds what several steps need: dates, ids, the deadline, the Bengali check and the cutting of texts (MEMORY D-335). `explanation_block.py` writes the stored explanation as a block for the reply preview and the letter chat. `ownership_service.py` gives other features the letter of a user as a subquery, so they can check the owner in their own statement without the table of the letters; it never imports another feature. `explanation_facts_service.py` reads and decrypts the explanation for the tool in `letters/tools.py`, `get_letter_details` (MEMORY D-344). `chat_letter_service.py` gives the worker the letter of a chat: owner, authority, text and the chunks of the explanation (MEMORY D-345).

The `replies/` feature has one module of the same form for each step: `reply_preview.py`, with the one function for the rules of every preview text, `reply_chat_answer.py` and `german_letter.py`. Three modules hold the strict checks of the German letter: `letter_facts.py` compares dates and euro amounts with their sources, `attachment_claims.py` compares the attachments with the preview (T-465), and `template_phrases.py` removes a salutation and a closing. These modules use the pure functions of `letters/` and never reach a service, because `letters/service.py` calls `replies/service.py`; a test checks both directions (MEMORY D-337). One more pure module, `letter_filling.py`, fills the placeholders directly before the rendering. It takes the type `LetterSender` from `users/service.py`, which never reaches `replies/`, so no circle appears (T-263, MEMORY D-338). `reply_state_service.py` reads the state for `GET /letters/{letter_id}/reply`. It asks `letters/service.py`, so it is a module of its own. All its queries see one snapshot, lock nothing, and their number does not grow with the rows. `replies/tools.py` holds the tool `update_reply_preview` (MEMORY D-344). `chat_question_service.py` saves a question or a retry, `chat_answer_service.py` writes the answer in the worker, and `replies/tasks.py` holds the task `answer_chat_message` (MEMORY D-345).

Both chats of a letter share what is the same (MEMORY D-390): `chat_answer_start_service.py` checks the shared limits and saves a question with its open answer, `chat_loop_service.py` reads the snapshot and runs the loop, `chat_request.py` builds the message of the request, `chat_state_service.py` reads and builds the chat for a page, and `chat_answer_service.py` saves every answer. Only the letter chat has `explanation_chat_question_service.py`, `explanation_chat_answer_service.py` and `explanation_chat_answer.py`. The page of a letter with its chat is built in `letters/letter_response_service.py`, not in `letters/service.py`: `replies/` uses that one, so a circle would appear; a test checks it.

The `billing/` feature has `overview_service.py` for the page of the plan. It asks `transactions` for the usage, and `transactions` asks `billing/service.py` for the plan, so both in one module would be an import circle (MEMORY D-226).

`letters` and `cases` need each other: `letters/header_service.py` and `letters/service.py` call `cases`, and `cases` reads the header and the confirmation times. So of `letters`, `cases` imports only `current_header_service.py`, `header_repository.py` and the schemas of the header. The first two must never import another feature (MEMORY D-383).

The `users/` feature has `notification_settings_service.py` for the reminder settings. New days change the reminders of all letters, so it asks `letters/service.py`, which asks `notifications/service.py`. `letters/service.py` asks `users/service.py` for the days, so both in one module would be an import circle (MEMORY D-228). A test proves the import direction. The data export has the same split into two modules (§7.10, MEMORY D-371). `account_deletion_service.py` deletes an account and asks `letters/service.py` for its letters, so it is a module of its own too (MEMORY D-373).

The `file_deletion/` feature imports no other feature, so each of them can hand over files (MEMORY D-373).

### 4.3 Feature responsibilities

| Feature | Owns | Celery tasks |
|---|---|---|
| `users` | Registration with normalised duplicate check (first name + last name + date of birth), profile and profile completion, reminder preferences (email/push on/off, reminder days, default 7/3/1), soft account deletion and reactivation, admin role, data export (H-06), inactivity deletion (H-07), identity data purge after invoice retention | `disable_logins_of_deleted_accounts` (Beat, every 10 minutes), `export_user_data`, `send_inactivity_warnings` (Beat), `delete_inactive_accounts` (Beat), `purge_expired_identity_data` (Beat), `delete_expired_data_exports` (Beat, hourly) |
| `authorities` | Authority records, active flag, other names for recognition; tools `list_authorities`, `get_authority_details` (also on MCP) | — |
| `downloads` | One endpoint: a one-time download token gives one decrypted file. The feature that creates the token checks the ownership first | — |
| `file_deletion` | The places of files whose rows are deleted (`pending_file_deletions`), until the storage has deleted them (§7.4) | `delete_pending_files` (after each deletion, and Beat, hourly) |
| `cases` | Cases (Vorgänge) per user and authority, found by the HMAC of a reference number (SECURITY §5.6); their reference numbers and contact history, rebuilt from every confirmed header version; the dashboard lookup (PRD C-01–C-05) | — (runs inside the request that confirms or corrects a header) |
| `knowledge` | Knowledge sources (PDF, text, URL), crawling, chunks, embeddings, retrieval (`search_knowledge`: vector and full-text search, fusion, weak rule; it records no tokens, its caller does), one global re-crawl interval (admin setting); tool `search_official_sources` (also on MCP); authority catalog for the MCP resource | `index_knowledge_source` (all types of sources), `recrawl_due_sources` (Beat, hourly), `delete_unused_source_files` (Beat, hourly) |
| `letters` | Uploaded and composed letters, pages, extracted text, recognised authority and its change by the user (explanation created again), unsupported-authority result, letter header versions (extracted, confirmed, corrected; PRD E-11, E-12), Bengali translation with marked reference numbers (E-13), explanation, letter chat (E-14), deadline (AI value and user correction), permanent deletion; tool `get_letter_details` (own letter only) | `process_letter` (starts with the malware scan) |
| `replies` | Bengali reply preview, reply chat messages (with per-letter limit), the single current draft (German letter + PDF), locked versions (v1, v2, …), sent status, email delivery; tool `update_reply_preview` (own letter only) | `create_reply_preview`, `answer_chat_message` (both chats of a letter), `generate_german_letter`, `send_reply_letter_email` |
| `transactions` | Transaction records, token usage (including chat and every tool-calling round), tool-call log without content (`llm_tool_calls`, 1 year), monthly limit checks (calendar month): the total limit at upload, the per-authority limit after the authority is recognised | `purge_old_tool_calls` (Beat, 1 year) |
| `billing` | Plans (admin-managed, incl. chat message limit), trial start after profile completion, trial end (read-only), subscriptions, Stripe prices (new price for new subscribers on price change), invoices, payment method type, Stripe webhook handling | `process_stripe_event`, `repair_payments_of_user`, `repair_payments` (Beat, every hour), `end_payments_of_deleted_accounts` (Beat, every 10 minutes, and after each deletion of an account), `create_missing_stripe_prices` (Beat, every hour, and on demand), `send_trial_ending_emails` (Beat, every hour from 08:00 to 20:00), `expire_trials` (Beat) |
| `notifications` | Deadline reminders, push subscriptions per device, email and push delivery | `send_due_reminders` (Beat) |
| `admin` | Read-only views: transaction list (ID, authority, tokens, date), user overview (customer number, email, name, transaction and download counts, subscription status), billing overview (invoices, payment status, payment method type), aggregated statistics including knowledge-ingestion AI cost; admin audit log (every admin action, AD-13). Never any letter content or chat (PRD AD-06 to AD-10) | `purge_old_audit_logs` (Beat, 2 years) |
| `mcp_access` | MCP access tokens per partner: create (shown once, stored only as a hash, optional expiry date), revoke, last use; token check for `mcp_server` | — |

**The task `reencrypt_with_current_key`** belongs to no feature, because it changes the values of all of them. It is in `worker/maintenance_tasks.py`, its work is in `app/key_rotation/` (MEMORY D-374), and only the command `start_reencryption` starts it.
- Columns: every column of the table metadata whose name ends with `_encrypted`, so a new table is covered by itself. The text of a reply document changes together with its PDF.
- Files: `letters/key_rotation_service.py` and `replies/key_rotation_service.py` find a file, lock its row and save its new path. `key_rotation/` never knows a table of a feature.
- One part works for about 60 seconds and then sends the next part with its position and its numbers, so letters do not wait behind it. The time limit of one part is 7 minutes. A temporary problem is tried again after about 10, 20 and 40 seconds at the same place. After that the run ends, and the command starts it again; only old values are changed.
- Each search looks at the next 500 rows of a table only, in the order of the id. So no statement reads a whole large table, and a very large table cannot stop the run (MEMORY D-376).
- The run changes everything first and then counts again from the beginning. Its last log line has the numbers and says if the old key can be removed.

## 5. Layers

```
router ──▶ service ──▶ repository ──▶ database
              │
              ├──▶ other feature's service
              ├──▶ integrations/ (llm, storage, email, web_push, payment, crawler, pdf)
              └──▶ enqueue Celery task

tasks.py ──▶ run_async(service function) ──▶ worker's event loop   (tasks never contain business logic)

service ──▶ integrations/llm tool_calling loop ──▶ handler in features/*/tools.py ──▶ that feature's service
mcp_server ──▶ public handler in features/*/tools.py ──▶ that feature's service
```

| Layer | Responsibility | May call | Must not |
|---|---|---|---|
| **router** | HTTP: auth dependency, input validation via schemas, status codes | Own service | Business logic, DB access, external calls |
| **service** | Business rules, orchestration, enqueue tasks | Own repository, other features' **services**, integrations | Return HTTP responses, write raw SQL, use another feature's repository |
| **repository** | Read/write rows of its own feature's tables | DB session | Business rules, external calls |
| **tasks** | Run an async service function in the background: the work of one row via `create_background_task` from `background_tasks.py`, other tasks via `run_async` from `task_base.py` | Own service | Business logic, creating or managing event loops themselves |
| **integrations** | Talk to external systems behind a stable interface | External APIs | Business rules, DB access |
| **tools** | Describe one AI tool and its handler: call the own service with the scope (user, letter, authority) that the caller passes in, return a small result. `run_tool` (`integrations/llm/tools.py`) checks scope and input before it | Own service | Business logic, DB access, choosing their own scope from model input |
| **mcp_server** | Expose the public tools, the resource and the prompt over MCP; check the access token | Public tool handlers, `mcp_access` service | Any personal data, business logic |

**Cross-feature rule:** features talk to each other only through services, never through repositories or models of another feature.

Detailed coding rules: RULES.md.

## 6. Frontend Structure

```
client_side/
├── app/
│   ├── page.tsx                # landing page `/` (public)
│   ├── (auth)/                 # login, register, verify-code, reset-password, reactivate
│   │   ├── layout.tsx          # Passes each auth page through; each page renders AuthFrame (D-237)
│   │   └── register/           # Registration form (S-04)
│   ├── (user)/                 # dashboard, complete-profile, upload, letters (history),
│   │   │                       # letters/[id] (explanation with recognised authority, reply preview, chat,
│   │   │                       # PDF preview), profile, notifications (reminder settings), subscription
│   │   └── layout.tsx          # Route guard for every user page (UserRouteGuard, SCREENS §1.1)
│   ├── admin/                  # authorities, sources, plans, usage, users, billing, mcp-tokens,
│   │                           # audit-log (2FA required)
│   │   └── layout.tsx          # UserRouteGuard, then AdminRouteGuard; admin navigation (SCREENS S-16)
│   ├── legal/                  # impressum, datenschutz, agb
│   ├── account-deleted/        # public page after account deletion
│   ├── manifest.ts             # PWA manifest, served at /manifest.webmanifest
│   ├── icon.svg                # Favicon (SVG)
│   ├── icon.tsx                # Favicon, 32 px PNG
│   ├── apple-icon.tsx          # Apple touch icon, 180 px PNG
│   ├── icons/                  # Manifest icons as route handlers: icon-192.png, icon-512.png,
│   │                           # icon-maskable-512.png (built once at build time)
│   └── layout.tsx
├── features/                   # Mirrors backend domains
│   ├── users/                  # registration form, its Zod schema and hook; components/AuthFrame.tsx (frame of the auth pages); personal-data-field-schemas.ts (shared name, date and address rules)
│   ├── letters/                # components, hooks (TanStack Query), zod schemas
│   ├── cases/                  # lookup of the own cases on the home page, its hooks, safe phone and email links
│   ├── replies/                # Bengali preview, chat box, PDF preview, download / email actions
│   ├── profile/                # profile completion form, profile page cards, their schemas and hook
│   ├── notifications/          # reminder settings, push on this device and the list of devices
│   ├── billing/                # plan display, Stripe Checkout / Portal redirects, invoices
│   └── admin/                  # admin paths, route guard and its decision, access check hook, admin navigation
├── components/ui/              # Shared Tailwind components (Button, Card, …)
├── i18n/
│   ├── request.ts              # next-intl: UI language from the cookie, loads the messages
│   ├── locale-settings.ts      # Supported languages, default language, cookie name
│   ├── locale-cookie-action.ts # Server Action: saves the chosen UI language in the cookie
│   └── app-config.d.ts         # Message keys and languages for TypeScript
├── lib/
│   ├── api/
│   │   ├── client.ts           # fetch wrapper: base URL, JWT, error mapping
│   │   ├── download-client.ts  # Loads a file with a one-time path and saves it, without leaving the page
│   │   ├── useApiErrorText.ts  # Hook: text for an error code from messages/*.json
│   │   ├── openapi.json        # Exported OpenAPI document (generated, do not edit)
│   │   └── schema.d.ts         # Generated from openapi.json by openapi-typescript (do not edit)
│   ├── brand/
│   │   └── app-mark.tsx        # Brand colours, temporary app mark, draws the mark as PNG for all icons
│   ├── supabase.ts             # Auth client only
│   ├── public-settings.ts      # Rules of the NEXT_PUBLIC_* settings, check at the start of next dev
│   ├── device-leave.ts         # What a feature does when a user leaves this browser on purpose
│   ├── query-client.ts         # TanStack Query setup
│   ├── QueryProvider.tsx       # Gives the query client to the app (root layout)
│   ├── usePollingQuery.ts      # Hook: polls a query while its background work runs
│   ├── berlin-date.ts          # Today's date in Europe/Berlin as YYYY-MM-DD
│   ├── german-date.ts          # An ISO date shown as DD.MM.YYYY
│   ├── AuthSessionProvider.tsx # Login state, user and access token for the app (root layout)
│   ├── ServiceWorkerRegistration.tsx # Registers public/service-worker.js on every page (root layout)
│   ├── sentry/                 # Browser Sentry: start only with a DSN, options and scrubbing, account id (MEMORY D-302)
│   └── development-file-watch.ts # File polling interval of the development server in Docker (§12.3)
├── messages/
│   ├── en.json
│   └── bn.json
├── public/
│   └── service-worker.js       # Push and notification clicks only; no fetch handler, no cache
├── tests/
│   ├── unit/                   # Vitest + RTL
│   ├── e2e/                    # Playwright; support/: guard, mocks, helpers
│   ├── full-stack/             # Playwright without mocks (§9.3); support/: Mailpit, test users, clean-up
│   └── visual/                 # Screenshot compare; __screenshots__/: PNG baselines;
│                               #   support/start-browser-server.sh: browser start, local and CI (RULES §10.4)
├── playwright.config.ts        # E2E: build, start on port 3100, invented public values
├── playwright.full-stack.config.ts # Full stack: build, start on port 3100, API on port 8100
├── playwright.visual.config.ts # Visual: E2E server, browser in the Playwright image on port 3200
├── instrumentation-client.ts   # Runs before the app is interactive: starts Sentry when NEXT_PUBLIC_SENTRY_DSN is set
├── Dockerfile                  # Local development container only (§12.2)
├── .dockerignore
└── .env.example
```

**Screens:** SCREENS.md (all routes in the screen map, SCREENS §1).

**Frontend rules (summary)**

- All API calls go through `lib/api/client.ts` and TanStack Query hooks inside `features/*/hooks`.
- The access token comes from `getAccessToken()` of `useAuthSession` at the moment of each call; it is never kept in a query key or in module state (MEMORY D-146).
- Polling uses `usePollingQuery` (`lib/usePollingQuery.ts`, TanStack Query `refetchInterval`): it polls while any status of the data is `queued`, `pending` or `processing`, and not after a failed fetch or while the tab is hidden (MEMORY D-147).
- Mutations use `networkMode: "always"` (default in `lib/query-client.ts`): offline, a mutation fails at once with `network_error` and the form shows its error alert; it never waits and runs later by itself. Queries keep the TanStack default (MEMORY D-238).
- Images are compressed in the browser before upload.
- Push permission is requested only in the click on "Turn on for this device", as the first call of this click, never on first visit (MEMORY D-379).
- The service worker (`public/service-worker.js`) handles only `push` and `notificationclick`, plus `install` and `activate` for updates; it has no `fetch` handler and never caches API requests (API_DESIGN §1.3). `lib/ServiceWorkerRegistration.tsx` registers it on every page with scope `/` and `updateViaCache: "none"`; a new version takes over at once (MEMORY D-149).
- App icons are drawn in code with `ImageResponse` from `next/og`, from the one mark in `lib/brand/app-mark.tsx`; there are no icon image files in `public/` (MEMORY D-148).
- **Download with save dialog:** where the browser supports the File System Access API (`showSaveFilePicker`, mainly Chromium-based desktop browsers), the app opens a "save as" dialog; elsewhere the browser's normal download applies (on phones the file goes to Downloads / Files). Browser support must be verified during implementation. The data export does not use this dialog: it always takes the normal download of the browser (MEMORY D-372).
- A file with a one-time download path (API_DESIGN §4.7) is loaded inside the page with `downloadApiFile` (`lib/api/download-client.ts`): no access token, no cookies, only a path below `/api/v1/downloads/`, a compare with the expected size, then saved through a `blob:` address. A storage error is an `ApiError` on the page, and the download can be stopped. The path with its token never goes into an error, a log, the URL or the browser storage (MEMORY D-372).
- `next dev` checks all required `NEXT_PUBLIC_*` settings, and `NEXT_PUBLIC_VAPID_PUBLIC_KEY` when it is set, at its start (`next.config.ts`, `lib/public-settings.ts`) and stops with the names of all missing and wrong ones, never with a value. The build does not check them (§13.3, MEMORY D-151, D-372).
- No secrets in `NEXT_PUBLIC_*` variables.
- A session end loads the login page as a new page (`window.location.replace`), because Cache Components keeps hidden pages with their state (MEMORY D-237).

## 7. Main Flows

### 7.1 Letter upload → explanation (async)

```
1.  Browser: add pages (camera/file/drag & drop), preview, compress (no authority selection)
2.  POST letter with a random key in the header Idempotency-Key (MEMORY D-225, D-227):
      a. JWT, plan user and rate limit; no byte of the body is read before. Then a look for a letter of this
         user with this key: complete → 202 with this letter, nothing new; still running → 429; its server
         died (older than 4 minutes) → go on. The database transaction of these checks ends, so a slow client
         holds no connection and no lock
      a2. a free upload place (4 per server process, 1 per user; SECURITY §11, MEMORY D-226), held until step 4
         has ended → second upload of the user: 429; no place within 10 seconds: 503
      b. the form is read only into memory, never into a temporary file, within 120 seconds (else 400)
         → file size, type and page count
3.  One short database transaction, committed before any file is stored:
      a. the key of a dead upload is taken from its letter; then the new letter (status: queued) with its key.
         The unique index decides between two requests at the same moment: the second one waits, saves
         nothing and gets the answer of step 2a
      b. transactions.service: account not read-only and, for plans with a total limit, the total monthly limit
         (via billing.service; plans with a per-authority limit are checked after recognition, step 7a2)
      c. its transaction (started, authority not yet known), its pages with their final storage paths
4.  Files encrypted and stored under these paths, one time limit of 120 seconds for all files
      → failed: all files of the letter deleted, then in one transaction letter deleted and transaction failed
        (not counted) → 503. Clean-up failed too: the letter stays queued without its key, step 7 ends it
      → letter deleted by the user meanwhile, or its key taken over by a new upload: letter and files deleted
        → 404
5.  files_stored_at saved in the letter, then process_letter enqueued → respond 202 with the letter (queue not
    reachable: also 202, the letter stays queued)
6.  Browser polls letter status every few seconds
7.  Worker (process_letter):
      a. status: processing, step: scanning  → ClamAV scans every page; infected → failed (malware_detected)
                                               → images re-encoded, then encrypted and stored
      a2. status: processing, step: reading  → PDF pages rendered to images → llm vision extracts text, the letter
                              header (sender with department, officer, phone, email, address; receiver; letter date;
                              deadlines; all reference numbers) and search queries (RAG §7.5)
                            → header saved as version 1 (`extracted`, not confirmed; DATA_MODEL `letter_header_versions`)
                            → authority recognition with tool calling (§7.11), its own text-only model call on the
                              extracted text and sender address: the model calls list_authorities (and
                              get_authority_details if needed) and names the authority, or none (RAG §7.9);
                              low confidence → the user is asked to check the authority
                            → no supported authority → failed (authority_not_supported), not retryable,
                              transaction failed (not counted)
                            → per-authority monthly limit checked (plans with limit per authority) → reached →
                              failed (transaction_limit_reached), transaction failed (not counted)
                            → tokens recorded
      a3. status: processing, step: translating → llm text translates the letter text into Bengali; reference numbers
                              are marked with their exact German value (RAG §7.5) → guardrail → tokens recorded
      b. status: processing, step: analysing → knowledge.retrieval (authority filter)
                            → llm text builds structured explanation:
                              summary, deadline, required actions, whether a reply is
                              needed, sources, confidence → tokens recorded
      c. status: ready (or failed with error code; retryable failure → transaction failed, not counted;
         user retry with the same transaction, API_DESIGN §4.5)
      d. notifications.service.update_reminders schedules the reminders of the deadline, in the transaction
         that saves the result (T-230)
      e. If a reply is needed: enqueue create_reply_preview (7.2)
8.  Browser shows the header box (Confirm, Edit), the Bengali translation with bold reference numbers, the
    letter chat, and the explanation: recognised authority, deadline on top, actions, reply needed (yes/no),
    sources, disclaimer
8a. User confirms or corrects the header → letters.header_service saves it (a correction is a new version)
    → cases.case_rebuild_service rebuilds the cases, reference numbers and contacts of this letter in the
    same transaction. Locks: the user, the letter, then the cases of this user (MEMORY D-228, D-383)
9.  User corrects or adds the deadline → letters.service saves the user value
    → notifications.service reschedules the reminders in the same transaction: missing days are added,
      scheduled ones that no longer fit are deleted. New days in the settings do the same for all letters
      with a deadline after today. Both ways first lock the row of the user (MEMORY D-228)
10. User changes a wrongly recognised authority, or picks one for a letter that failed with
    authority_not_supported (API_DESIGN §4.5; not possible once a version is locked)
    → per-authority limit checked → preview, chat, draft and scheduled reminders of the letter deleted
    → letter status processing, step analysing → step 7b–7e again with the new authority
    → same transaction, not counted again (a failed transaction becomes started again)
```

### 7.2 Reply: Bengali preview → chat → German letter → download or email (async)

```
1.  POST …/reply/preview, or process_letter when a reply is needed (T-230)
      → replies/reply_preview_start_service.py saves the row as queued in the transaction of the caller
      → after the commit: enqueue create_reply_preview (§7.11, "The preview")
      → letter, explanation and its sources read; a new search only when a source is gone (RAG §6.2)
      → llm → tokens recorded → Bengali reply preview saved
2.  Reply chat (repeatable):
      User sends a message (Banglish / English / Bengali)
      → replies/chat_question_service.py locks the letter, then checks the states and the chat message
        limit of the plan
      → question and waiting answer saved → after the commit: enqueue answer_chat_message (one task for
        both chats of a letter; it chooses its service function by chat_kind)
      → tool-calling loop (§7.11) with the chat tools: search_official_sources (only the letter's authority),
        get_letter_details (only this letter), update_reply_preview (only this letter)
      → llm answers in Bengali; it says so when neither the official sources nor the letter answer the question
      → tokens of every round recorded at once; then the answer is saved together with the new preview, if
        the model called update_reply_preview and nobody has changed the preview meanwhile (preview_changed)
      → browser polls the chat and shows the answer and the updated preview
3.  The recipient and the reference block come from the current header version; an uploaded letter needs a
    confirmed header first (422 header_not_confirmed). A composed letter (PRD C-04) starts here with header
    version 1 (`case`) from the case's newest contact and numbers, and has no source letter text.
4.  User clicks "Generate letter" → enqueue generate_german_letter:
      llm writes only the German subject and body from the Bengali preview, using placeholders
      for the user's own data ({{SENDER_FULL_NAME}}, {{SENDER_ADDRESS}}, {{CITY_AND_DATE}};
      SECURITY §9.1) and never a reference number (the reference block lists them, RAG §7.6)
      → backend fills the placeholders from the decrypted profile
      → WeasyPrint renders the DIN 5008 PDF (German only) with the template's fixed parts:
        sender, recipient address, reference block, salutation, closing (RAG §7.6) → encrypted
      → stored in private bucket as the single current draft (replaces the previous draft)
      → tokens recorded → browser shows the PDF preview through a one-time download token
      The German letter is never edited directly; changes go through the chat (step 2) and step 4.
5.  Download:
      replies.service locks the draft as the next version (v1, v2, …), downloaded_at set,
      transaction status = completed
      → browser receives a one-time download token → the API decrypts and streams the PDF
        → the browser saves it (save dialog where supported, §6)
6.  Email me:
      replies.service locks the draft as the next version, emailed_at set,
      transaction status = completed → enqueue send_reply_letter_email
      → Mailjet sends the PDF as attachment to the user's registered, verified email (retried on failure)
7.  After a lock: further chat and "Generate letter" create a new draft
    → the next download or email locks it as the next version
8.  Re-downloading a locked version returns its stored PDF (never regenerated)
9.  User marks a locked version as sent with date → status = sent
```

**The letter chat** (PRD E-14, MEMORY D-390) goes the way of step 2, with these differences. `replies/explanation_chat_question_service.py` takes the same lock on the letter and refuses only a letter that is not ready or has no text; it never looks at the reply. The model gets the explanation in place of the preview and only two tools. The answer is saved without the preview. The browser polls `GET /letters/{letter_id}`. Because both chats take the same lock before they count, two questions at the same moment never go over the limit of the plan together.

### 7.3 Knowledge ingestion (admin)

```
Add source:   source (pending) → after the commit: enqueue index_knowledge_source (all types)

Worker:       PDF:  load the file → malware scan → count the pages → extract the text
              Text: the text of the row
              URL:  robots.txt check → fetch the page → scan → extract (own reader on lxml)
                    → each linked PDF, one after the other: fetch → scan → pages → extract
              → clean → chunk → change check
              → unchanged: keep the chunks; changed: embed
              → lock the row again: still there, processing, same content? → if not, save nothing
              → one transaction: chunks, content_hash, dates, counts, tokens → indexed
              → URL: next_crawl_at set from the global re-crawl interval

Failure:      infected → all chunks and the hash deleted, in the transaction of the status
              URL → next_crawl_at = in 1 day; in 7 days when the run has used tokens
                    or ended with embedding_failed

Index again:  Admin clicks "re-index" (every type) → pending → index_knowledge_source
              Celery Beat (hourly) → recrawl_due_sources → at most 5 due URL sources → pending
              → after the commit: index_knowledge_source for each (rules: RAG §10)
              Command reindex_all_sources → all sources pending, hash cleared; no task is sent,
              the job for stuck work (§7.9) finds them
              The old chunks stay until a run saves something new

Edit:         Admin changes title or text, replaces PDF or changes URL → old chunks deleted
              → source (pending) → index_knowledge_source → indexed / failed
              Refused with invalid_state while the source is processing; same values → nothing happens

Delete:       Admin confirms → source and all its chunks deleted immediately, in every status
              → after the commit: stored file deleted, with one try

Clean files:  Celery Beat (hourly) → delete_unused_source_files
              → list all files of the bucket sources → then read the paths of all rows
              → too many files without a row? → delete nothing, one ERROR line
              → files without a row, older than 24 hours → ask the database again → delete

PDF upload:   check file → check authority or source, without a lock → upload
              → new source: write row and audit entry
              → new file: lock the source, read and check it again, write; after the commit
                the old file is deleted
              An error after the upload → the new file is deleted again
```

The admin routes save the source, its chunks and the audit entry in one transaction. After the commit they send the task; a `PATCH` that changes nothing sends none. When the queue is down, the answer of the API stays the same, and the job for stuck work (§7.9) sends the task later.

One task and one `BackgroundWorkKind` serve all types, because they share the status column (RULES §4.4, MEMORY D-274, D-330). No row lock is held during a crawl, a scan, an extraction or an embedding. A source can be deleted or changed while the worker reads it. So the worker locks the row again before it saves, and compares the file path, the address or the text, the title, the authority and `content_hash` with what it has read. When anything is different, it saves nothing. Also an error of old content is never written on a changed source.

There is no task for each deleted file. One hourly job covers every way in which a file can stay without a row: a failed delete, a failed commit and an upload that the storage saved too late. Its safety rules are in SECURITY §7 (MEMORY D-331).

Extraction, cleaning and chunking run in a thread, one document after the other. The way of each document, and what happens to a linked PDF that cannot be used, is in RAG §4.

### 7.4 User deletes letter content or account

```
Letter: user confirms deletion dialog
→ letters.service (one database transaction, lock order MEMORY D-228):
    lock the account (shared) and the letter
    write the places of all page files and reply PDFs into pending_file_deletions
    lock the cases of the user (cases.service)
    delete the letter: pages, extracted text, explanation, Bengali preview, chat, draft,
    versions, reminders and its rows in the cases go with it
    delete the cases that no uploaded letter supports any more
    transaction record stays (letter reference removed; tokens and dates kept)
    end all data exports of the user (§7.10)
→ after the commit: send delete_pending_files
→ permanent, no recovery (PRD H-04); allowed in any status: a running task that no longer finds
  the letter stops without error and stores nothing (API_DESIGN §4.5)

Account: user confirms account deletion
→ users.account_deletion_service (one database transaction):
    lock the account; an admin is refused
    account status = deleted (soft delete), address deleted, profile row kept
    (email, name and date of birth remain for the duplicate check and reactivation)
    users.identity_data_retained_until = the last day on which they stay
    (core/identity_data_retention.py; billing.service gives the newest invoice)
    all letters deleted as above, all data exports ended
    all cases deleted after the letters (cases.service; the row of the user stays,
    so no cascade does it)
    push subscriptions deleted
→ transaction and invoice records stay (PRD H-05)
→ after the commit: end all sessions, disable the Supabase Auth user and save
  users.login_disabled_at, send delete_pending_files, send
  end_payments_of_deleted_accounts, delete the files of the exports

Payments of a deleted account (billing.payment_end_service, MEMORY D-385):
  sent after each deletion, and Celery Beat (every 10 minutes)
  → end_payments_of_deleted_accounts → at most 50 accounts that are due
One look at one account:
  take it (users.payment_end_next_attempt_at, now + 5 minutes)
  → find all its customers at Stripe: the saved one, and every one with our user id
  → end every open payment page → save our rows (repair_user, 7.6)
  → cancel every subscription that has not ended: at once, no last invoice, no credit
  → no payment on its way: remove every saved payment method
  → save our rows again
Next look:
  less than 2 hours after the deletion     at 2 hours
  something was done in this look          in 10 minutes
  a direct debit is on its way             in 6 hours
  temporary problem                        in 10 minutes
  refused, or an object of somebody else   in 24 hours, one ERROR
  nothing of all this                      none: users.payments_ended_at is filled
```

- The deletion never waits for Stripe. A lost task does no harm, and accounts that were deleted before this rule are due at once.
- Why 2 hours: a request for a payment page that was already running ends after 30 seconds. A link to the portal can be opened for 5 minutes and then works for about one hour after the last click, and nobody can end it. A payment page lives for 24 hours, but the first look ends it. The payment page service also checks the account again before it gives a link, and ends the page of a deleted account.
- Directly before each change, a look checks that the account is still `deleted` and still belongs to this run. The check comes after the list that the change is based on. So a subscription that somebody starts after a reactivation is never canceled.
- Only objects with our user id in their metadata are changed. A payment method stays while its customer has a running subscription of somebody else.
- No transaction is open during a call to Stripe. A refused key gives one `ERROR` and stops the run; so do 3 temporary problems in a row, as a `WARNING` each.
- Without a key, an account that never had a customer number is closed, because it never got a payment page. An account with a number waits.
- The customer stays at Stripe until the identity data is purged (T-345).
- `python -m scripts.check_stripe_account_deletion` proves the flow in the sandbox with a card and with a SEPA direct debit, without a person.

- Everything that saves new data of a user calls `keep_account_open` first in its transaction. So an upload, a new export or a new address either is saved before the deletion, which then deletes it, or it ends with `403 account_deleted` (MEMORY D-373).
- `delete_pending_files` runs after each deletion and every hour. A row goes away only after the storage has deleted its file. A row is kept for at least 1 hour and its file is deleted once more then, because an upload that was still running can store it late. A missing file is no error. A failed upload hands over its files too. The change to a new encryption key hands over its old files with a waiting time of 1 hour (`not_before`), and the job leaves them alone until then (SECURITY §5.3).

| What is down | What happens |
|---|---|
| Redis | `DELETE /me` answers `503` before any change, because its rate limit needs Redis (SECURITY §11). `DELETE /letters/{letter_id}` works. A task that cannot be sent is replaced by the next hourly run |
| Storage | The deletion is done and answers `204`. The rows stay, and each hourly run tries again. The files of exports are tried again by `delete_expired_data_exports` |
| Supabase Auth | The deletion is done and answers `204`; the API refuses the account at every request. `disable_logins_of_deleted_accounts` tries every 10 minutes while `login_disabled_at` is empty. Ending the sessions cannot be repeated, because the token of the user is not saved; a disabled user gets no new token, so the last one ends within 1 hour |
| Stripe | The deletion is done and answers `204`. `end_payments_of_deleted_accounts` tries every 10 minutes while `payments_ended_at` is empty |
| Worker dies between the file and the row | The row stays, and the next run deletes the file again |
| Worker dies while it ends payments | After 5 minutes another run may take the account. Everything that has ended already counts as a success |

### 7.5 Deadline reminders (email and push)

```
Celery Beat (hourly, the job checks the hour itself) → send_due_reminders
→ takes the scheduled rows of `reminders` with remind_on up to today, also older ones, because the
  host can be off for days (7.10). The rows were written when the deadline or the reminder days changed
  (7.1; default 7, 3 and 1 days before the deadline)
→ checks the deadline (user-corrected value if present, otherwise AI value) and the two switches again:
  a deadline that is over → canceled; several due rows of one letter → one is sent, the others canceled
→ for each user: email (if enabled) and push to every registered device (if enabled),
  generic text only, no authority name or letter details (SECURITY §14a)
→ expired or invalid push subscriptions are removed
→ reminder marked as sent (no duplicates)
```

Push flow on the device:

```
User clicks "Turn on for this device" → browser asks permission (first call of the click)
→ service worker registers a new Web Push subscription
→ subscription sent to backend (notifications feature) and stored per device
→ the switch of the account is turned on when it was off
→ each later start of the app: checks whose subscription it is; sends it again when it changed or after one day
→ backend sends push via VAPID → service worker shows notification
```

- **Push is optional.** Without the three VAPID settings (§11.1) the API and the worker start as normal: `POST /me/push-subscriptions` answers `503`, and `create_web_push_sender` gives `None`.
- **One message** (`integrations/web_push/`): a JSON text with `title`, `body` and `url`, filled with spaces to 2,048 bytes, encrypted for one browser (`aes128gcm`, RFC 8291). Every request has 2,151 bytes, so its length says nothing. All services take that size.
- **Token:** signed with ES256 (RFC 8292), only for the origin of this one push service, valid for 1 hour.
- **Result:** accepted; subscription is gone (`404`, `410`); temporary problem (`429`, `5xx`, timeout, network), with `Retry-After` of at most one day; refused (every other answer). Only "gone" deletes a subscription.
- **One browser, one user:** the app removes the subscription at a logout and when another user logs in (SECURITY §14a, MEMORY D-379). When a browser still sends the address of another user, the server moves the row (API_DESIGN §4.3). Lock order: the user, the address (advisory lock), the rows by their id (MEMORY D-228, D-377).
- The address comes from a user; its rules are in SECURITY §12.

### 7.6 Subscription, limits and payment (Stripe)

```
Trial:
  Profile completed (see 7.8) → billing.service starts trial (only once per account),
    in the same database transaction; users.service passes previous_user_id and the time
  Command start_missing_trials → trials for complete accounts that got none
  Celery Beat (every hour, 08:00 to 20:00 Berlin) → send_trial_ending_emails
    (running trial that ends in the next 3 days, no email yet, no paid subscription,
    active account) → for each user: claim in a short transaction → send without a
    transaction → save the result (MEMORY D-281)
  Celery Beat (every hour) → expire_trials → trialing → expired
  Read-only: billing.service checks the end of the trial at each request, so an account
    is read-only on time, also when expire_trials is late
  Read-only means: no new letters; history, PDFs and reminders stay available

Prices in Stripe (MEMORY D-282):
  Celery Beat (every hour) or the command create_missing_stripe_prices
  → for each current pending price of a paid plan: product → price → synced with both ids
  → temporary problem: stays pending; refused, or another amount at Stripe: failed and one
    ERROR; wrong key: the run stops and changes no row
  → a failed price is tried again only with --retry-failed

Subscribe:
  User chooses plan → our rows say: no active or past_due paid subscription
  → customer at Stripe, created once, number saved in users
  → every open session is ended, except one for the same price with enough time left
  → no running subscription at Stripe
  → this open session again, or backend creates Stripe Checkout session
  → after a creation the open sessions are listed again; only the oldest one stays
  → the running subscriptions at Stripe are read again; with one, no link is given
  → user pays on Stripe (methods: settings of the dashboard) → redirected back to
    /subscription without any result
  No database transaction is open during a call to Stripe. All calls of one click have
  30 seconds together, then the answer is 503
  Without STRIPE_WEBHOOK_SECRET the checkout answers 503: nobody pays while nobody listens

From Stripe to us (MEMORY D-283):
  POST /api/v1/billing/webhook → signature over the raw bytes → customer number and event id
    to the worker → 200. Work lost: 503, and Stripe sends the event again
  → task process_stripe_event → all subscriptions and invoices of this customer are read at
    Stripe, without an open transaction
  → one short transaction: account locked → another worker has saved since the question:
    the answer is thrown away and Stripe is asked again → rows changed, trial expired,
    event saved in stripe_events
  The content of an event is never used, saved or logged. Order and copies do not matter

  State at Stripe                  Our state       Access
  active                           active          yes, also while a SEPA payment is on the way
  past_due, unpaid, paused         past_due        7 days from past_due_since, only with a
                                                   paid invoice of this subscription
  canceled                         canceled        no
  incomplete, incomplete_expired   no row          no
  trialing, unknown                not changed     not changed, one ERROR

Repair (the same function):
  Celery Beat (every hour, minute 19) → repair_payments → at most 200 accounts with a
    customer number, the longest waiting first: a running subscription in every run, the
    others every 6 hours. It stops after 3 temporary problems in a row or a refused key
  GET /billing/subscription → repair_payments_of_user, only without a paid plan and at most
    once a minute for each user, so a user who comes back from Stripe waits only a moment

Manage:
  User opens "manage subscription" → backend creates Stripe Customer Portal session
  → user changes payment method or cancels on Stripe → webhook updates our records

Invoices:
  Stripe creates the invoices → invoice IDs and links are stored from webhooks
  → listed and downloadable on the app's subscription page

Limits:
  transactions.service asks billing.service for the current plan and counts the
  transactions of the calendar month in Berlin (per authority or total, as set by admin);
  counting restarts on the 1st of each month, no carry-over
  Total limit: checked at the upload. Per-authority limit: checked after the recognition,
  in the month of the upload
  Each check takes a lock per user until the end of the database transaction. The caller
  creates or changes the transaction row in the same short one, so two uploads at once
  never share the last free place

Plan price change (admin):
  billing.service creates a new Stripe price → used only for new subscriptions
  → existing subscriptions keep their old price
```

### 7.10 Data export, inactivity and retention

```
Data export: user requests → enqueue export_user_data → one or more ZIP files built (each at
             most 40 MiB), encrypted, stored in the exports bucket → user downloads each part
             with a one-time token → deleted after 7 days
Inactivity:  Beat (hourly) → send_inactivity_warnings (30 and 7 days before 3 years without login)
             → delete_inactive_accounts → same as account deletion (7.4)
Retention:   Beat (hourly) → purge_expired_identity_data (on the day after
             identity_data_retained_until, which the deletion has saved, 7.4: delete
             email, name, date of birth; keep identity_hash), purge_old_audit_logs (2 years),
             delete_expired_data_exports (first it deletes the used and ended permissions of
             allow_shared_identity, 7.8), delete old Stripe events (1 year)
Deletion:    Beat (hourly) → delete_pending_files; Beat (every 10 minutes)
             → disable_logins_of_deleted_accounts, end_payments_of_deleted_accounts
             (all three: 7.4)
```

**All planned jobs** (`BEAT_SCHEDULE` in `app/worker/celery_app.py`, MEMORY D-284). The host can be off at any time, and Beat never makes up a missed run. So every job takes everything that is due, and no job has one fixed time of the day. Times are minutes of each hour, Berlin time.

| Job | When | What is due | After a pause | Two runs at once |
|---|---|---|---|---|
| `restart_stuck_background_work` | every 5 minutes | Open work that nobody changed for 15 minutes | The oldest 100 of each kind first, the rest 5 minutes later | Safe: each row goes to one run |
| `disable_logins_of_deleted_accounts` | 2, 12, 22, … | Deleted accounts whose login is not disabled yet | 20 accounts per run | Safe: a locked account is left out |
| `end_payments_of_deleted_accounts` | 7, 17, 27, … | Deleted accounts whose next look is due | 50 accounts per run | Safe: an account is taken for 5 minutes |
| `expire_trials` | 1 | Trials whose end has passed | All in one step. The access has ended on time anyway (§7.6) | Safe: the second run finds nothing |
| `send_trial_ending_emails` | 8, from 08:00 to 20:59 | Running trials that end in the next 3 days, without an email | 10 emails per run. A trial that ended during the pause gets no email | Safe: a trial is taken for 50 minutes |
| `create_missing_stripe_prices` | 14 | Prices with the status `pending` | All | Safe: Stripe is asked first, and the keys are the same |
| `repair_payments` | 19 | Accounts not compared for 50 minutes, without a subscription 6 hours | 200 accounts per run, the longest waiting first | Safe: an older answer is thrown away. It costs double calls |
| `delete_pending_files` | 41 | Files whose rows are deleted | All | Safe: a missing file is a success |
| `delete_expired_data_exports` | 46 | Exports whose time is over; rests of ended ones after 1 hour; used and ended permissions | All | Safe: a missing file is a success |
| `delete_unused_source_files` | 51 | Files without a source, older than 24 hours | All. With too many, nothing is deleted and one `ERROR` is written in every run until a person has looked (SECURITY §7) | Safe: a missing file is a success |
| `recrawl_due_sources` | 56 | Web pages whose next crawl is due | 5 pages per run, the longest waiting first | Safe: each page goes to one run |

- A run that ends in the middle does no harm: what was not finished is still due in the next run.
- No two jobs have the same minute, because the worker has two processes and letters need them too. `repair_payments` can take 22 minutes, so no other hourly job starts in this time.
- A new job follows the same rules. A job that may act only at some hours checks the hour itself, because a run can wait in the queue.
- How Beat is watched: §12.3.

The data export (MEMORY D-371):

- `users/data_export_service.py` starts, lists and ends exports and never imports `letters`, so the deletion of a letter can call `end_all_exports_of_user`. `users/data_export_build_service.py` builds the files; only `users/tasks.py` imports it. Each feature gives its own data through its `export_service.py`, field by field.
- The work reads letter by letter and holds at most one part and one source file. One letter stays in one part when it fits.
- No file stays behind: the row in `data_export_files` is committed before its file is stored. A run that fails deletes its own files; the next start first deletes the files of the start before; `delete_expired_data_exports` (hourly) deletes the files of exports that are over, and of failed or ended ones after 1 hour. When the storage is down, the next run goes on.
- The last transaction locks the exported letters and then the exports. A letter that was deleted meanwhile makes the work start again, and an export that was ended meanwhile does not become `ready`.

The state at Stripe is the single source of truth for a paid subscription. A webhook or the hourly repair only says when to read it; a redirect alone never activates a subscription. Each Stripe event is handled once.

### 7.7 Authentication and admin access

```
Browser logs in via Supabase Auth → JWT
→ every API call: Authorization: Bearer <JWT>
→ core/security.py verifies JWT → current user + role (user / admin) + MFA level
→ get_current_user, on every endpoint that needs a login: rate limit per user, session age, account status,
  then 2FA: a token that is not aal2 is refused when the user has a verified factor (auth.mfa_factors in the
  same Postgres, read only) → 403 mfa_required; only then the last activity is written (MEMORY D-211)
→ admin routes use require_admin_role: admin role AND completed 2FA (MFA level aal2) required
Stripe webhook endpoint: no JWT; authenticated by Stripe signature only

Admin role:
  Developer runs inside the server container:
    uv run python -m app.command_line promote_user_to_admin --email <email>
  → role stored on the profile → admin must enrol 2FA before the admin panel opens
```

### 7.8 Registration, profile completion and trial

```
1. User enters email, first name, last name, date of birth, password
2. POST to backend (users.service), not directly to Supabase:
   a. Normalise first name, last name (Unicode NFC, casefold, ü→ue, ö→oe, ä→ae,
      ß→ss, other accents removed, hyphen and period → space, apostrophes
      removed, single spaces, trimmed; MEMORY D-123, D-189) + date of birth →
      HMAC → compare with stored identity_hash values
   b. Match with an account that is not deleted or purged (registered, verified
      or active), or email used by another account → 409 with a general message
                                   ("you may already have an account; log in or reset password");
                                   no email address is ever returned
      Match with deleted account → reactivation flow (step 5)
      Match with purged account  → new account without trial, linked to the purged one
                                   (DATA_MODEL §5)
      No match                   → backend creates the Supabase Auth user (unconfirmed)
                                   and the profile row (status: registered)
3. Supabase Auth sends the signup verification code by email (custom SMTP: Mailjet)
4. User enters the code → verified with Supabase Auth → status: verified → user logs in
5. Reactivation: code sent to the account's email → verified → Auth user re-enabled,
   status: verified (address deleted with the account, entered again), no trial
6. User completes the profile (address) → status: active → billing.service starts the trial
   (only once per account)
```

Duplicate check and status changes happen only in the backend. Only an HMAC of the normalised name and date of birth is stored, in `users.identity_hash` (SECURITY §5.4, MEMORY D-042).

**False match (T-397, MEMORY D-375):** two real people can have the same name and date of birth. The blocked person writes to us, the developer checks the case outside the app and runs `allow_shared_identity --email <email>`. Then this email can register one time in the next 14 days. In step 2b the open permission takes the place of the `409`; an email that is already used stays refused. The permission is used up in the transaction that saves the account, so a registration that fails leaves it open. The new account is a new person with the normal trial. The answers never show that permissions exist.

### 7.9 Task and status model

All async work uses the same status values so the frontend can poll it the same way:

`queued → processing (step detail) → ready | failed`

Reply objects:

| Object | Statuses |
|---|---|
| Draft (one per letter at a time) | generation: `queued → processing → ready | failed`; replaced by the next generation |
| Version | `locked → sent` (created from the draft on download or email) |
| Chat message answer | `queued → processing → ready | failed` |

Failed tasks store an error code (not the error text with personal data). Retries: automatic for temporary errors (LLM timeout, network, storage, email, push); none for validation errors, also not for `invalid_llm_output`.

**Paid model calls of one step in the worst case** (MEMORY D-342): 3 calls (§8) in each run, and 4 runs by itself (1 and 3 retries), so 12. When workers also die or messages are lost, a task has at most 6 starts, so 18. A step with a tool-calling loop has 9 calls in each run, so 36 and 54 (§7.11, MEMORY D-343). A user who starts a failed letter again starts this from the beginning.

**One start of a task** (`create_background_task`, RULES §4.2, §4.4, MEMORY D-273). Each step is one transaction:

```
message with the id
  → (a) claim: take the lock, read the row
        gone, done, failed, or another run has the lock → end, no error
        started 6 times already                         → failed, internal_error
        else: processing, start count + 1, commit
  → (b) work: take the lock again, call the service function, set the final status, commit
  → temporary error → the same message again after about 10, 20, 40 seconds
  → other error, or no retry left → (c) failed + error code
```

- **Lock:** a Postgres advisory lock for the kind of work and its id. It ends with the transaction or the connection, so a dead worker never keeps it.
- **A worker process dies:** Celery puts the message back at once (`acks_late`, `reject_on_worker_lost`), and the row starts again.
- **The whole worker dies:** the job for stuck work (below) sends the task again after about 15 to 20 minutes. Redis also gives the old message out again, after the visibility timeout of 1 hour. A process takes only one message at a time, so none waits behind a long task while this time runs.
- **Limits:** our own limit (at most 30 minutes) rolls the work back and sets `failed`. Celery's hard limit, 30 seconds later, only stops a process that hangs.
- **Longest task:** `index_knowledge_source` has a limit of 1,700 seconds. The longest way, a web page with 10 PDFs, needs at most 1,555: the crawl with the work between its documents (600), the scan of the last document (185), its text (50), the embeddings (600) and the save (120).
- **Failure function:** a task can give a function that runs at step (c) in the same transaction as `failed`. The indexing uses it to record the tokens that were already paid, to delete the chunks of an infected source and to set the next crawl (MEMORY D-330, D-331). It does not run when step (a) sets `failed` after 6 starts.
- **The content has changed:** when a service finds that its row now has other content, the work ends without an error and without a save, and the new content has its own task.

**Stuck work** (`restart_stuck_background_work`, every 5 minutes, MEMORY D-274). A row can stay open, for example when Redis is down after the commit, or the database is down at step (c). For each kind of work, the job does this:

```
one transaction: the 100 oldest rows that are open and were not changed for 15 minutes
  → try the lock of each row; taken → somebody works on it, leave it alone
  → free → set only updated_at, commit
then: send the same task again, one WARNING per row
```

- The job never changes the status or the start count. The next start at step (a) decides: it works, ends without work, or sets `failed` after 6 starts.
- A row that only waits in a long queue is sent again too. The second message finds the work done, or finds that another run has the lock, and ends.
- An error in one kind is one `ERROR`, and the other kinds go on. A row whose message was not sent is found again after 15 minutes.

### 7.11 Tool-calling loop

```
Celery task takes the step's tools (StepTools) from tool_registry and passes them to its service
→ service (letters: reading step · replies: chat) builds the request:
  prompt + data blocks + the step's tools + the scope (for whom: user, letter, authority, who pays)
  + the resources (with what: own session, session factory, clock, embedding model, search rules,
  encryption keys);
  while the loop runs, it holds no lock and has no uncommitted transaction row (MEMORY D-333)
→ integrations/llm/tool_calling.py:
    1. model call with the tool definitions
    2. model returns a final answer → done
       model asks for one or more tools → for each: StepTools finds the tool, only in this step's list
         → run_tool checks the scope and the input, then calls the handler
         → handler calls its feature's service with the caller's scope
           (never with ids chosen by the model), returns a small result
         → results sent back to the model as JSON in a data block → step 1 again
    3. at most LLM_MAX_TOOL_ROUNDS (5) rounds; then the model must answer without tools: it still
       sees the tool definitions, but may not call one (otherwise the step fails with invalid_llm_output)
→ every model call of a round, also a failed one, is saved in token_usages before the tools of this round run
→ every tool call is saved in llm_tool_calls after it ran: tool name, round, success, duration; never input or result
→ fallback (§8): when the fallback model has answered a round, the loop stays on it until its end (T-166)
→ the client removes the signature of a tool call before the call goes to another provider or model
```

**Limits of one loop** (T-165, T-166, MEMORY D-343). The model decides how often we pay, so every number is fixed:

| What | Limit |
|---|---|
| Rounds | `LLM_MAX_TOOL_ROUNDS` (5) with tools, then one without. A tool call in the last round is invalid output |
| Failed model calls | 3 are forgiven in all rounds together; the next one ends the loop. So one loop makes at most 6 + 3 = **9 paid model calls** |
| Tools of one answer | The first 5 run, one after the other, in the order of the model. Each further one gets `invalid_tool_input`. So one loop runs at most **25 tools** |
| Text of the tool results | 60,000 characters in all rounds together, errors included. When a round reaches it, the next round is the last one, without tools. No result is cut, so the last round can go above it (largest sum: RAG §7.8) |
| The same call again | The same tool with the same input does not run again after a run that gave an output. The model gets a short result that it already has this answer. It is no error, takes one of the five places and leaves only a log line without the input. After an error, the call runs again. Only `update_reply_preview` runs again (MEMORY D-348) |
| Time | 600 seconds for everything. A model call gets the smaller of its own limit and what is left. With less than 60 seconds, the next round is the last one, without tools. With less than 30 seconds, no round and no tool starts, and the loop ends with `llm_unavailable` |
| Cost limit of the caller | Optional. The caller gives a function (`is_cost_limit_reached`), so the loop knows no limit and no prices. It is asked before every further round with tools, for at most 5 seconds. When the limit is reached, the next round is the last one, without tools. When the check itself fails, the loop writes a warning and treats the limit as reached (MEMORY D-346) |
| With the retries of a task | 4 runs: 36 model calls and 100 tools. With all 6 starts of one background work: 54 and 150 |

**The caller of the loop:**

- It gives a session that is **not** in a transaction, or the loop refuses to start. A tool can only read with it: every transaction that it starts there is read-only (`allow_only_reading` in `core/database.py`), and the loop rolls it back after each tool, also after a success. So no transaction is open while a model works. After the loop, the caller can write with the session again (MEMORY D-344).
- What a tool wants to change, it gives back as its output. The caller saves it together with the answer in one transaction, so a failed loop changes nothing (T-256).
- It gives a recorder. `TransactionToolLoopRecorder` in `features/transactions` saves each round and each tool in a short transaction of its own with a lock timeout of 5 seconds, so a rollback of the caller loses no cost. The search tool saves its own tokens; the loop never saves them again.
- Its check of the final answer also gets the results of the successful tools, for example the ids of the found chunks. The loop returns them too.
- It never saves the calls of the loop itself: a final error of the loop comes without its saved calls.
- An unexpected error of a tool ends the loop and goes to the caller. It is never sent to the model.

**A chat answer** (`replies/chat_answer_service.py`, T-256, MEMORY D-345):

1. One short read-only snapshot reads the letter, the chunks, the preview, the earlier messages, the id of the transaction and whether the usage limit of the letter is reached. Without a preview or at the limit, no model is asked, and the answer ends as `failed`.
2. The loop runs with a session of its own. The transaction of step (b) in §7.9 stays open meanwhile. It holds only the advisory lock, no row lock, and it writes nothing. The session factory comes from the task module (`get_worker_session_factory` in `worker/task_base.py`), because `core` and the services never import the worker.
3. The save step has a short transaction of its own. It locks the letter, then the answer, then the preview, always in this order. It checks that the answer still exists, is `processing` and belongs to this start, and that the preview is unchanged when the model wrote a new one. Then it saves everything together.

- The task has 660 seconds: 600 for the loop and 60 to read and to save.
- One answer uses up to 4 database connections of the worker at the same time: the work, the loop, a tool or its search, and the saved cost. The connection of the work is idle inside its transaction for up to 10 minutes. When it is cut, no paid answer is lost: the answer is saved in its own transaction, and a new start of the task finds `ready` and asks no model. The idle timeouts of the real database are checked with `SHOW` (T-374).

**The preview** (`replies/reply_preview_service.py`, T-250, MEMORY D-349). It has no tools, but it works like a chat answer:

1. One short read-only snapshot reads the preview, the letter, the explanation, the chunks that still exist and the id of the transaction. When something is missing, the work ends before anything costs money.
2. The sources (RAG §6.2) and the model step. No row is locked, and no transaction is open except the one that holds the advisory lock of the work. A new search saves its own tokens.
3. The cost of all calls of the model step is saved in a transaction of its own, before the result, also after a failed step (`transactions/model_call_recorder.py`). When this save fails for good, one `ERROR` line keeps the numbers, and the work ends as `failed` with `internal_error`; the model is not asked again.
4. The save locks the letter, then the preview by its id. It checks that the preview still exists, is `processing` and belongs to this start. Text, open questions, `text_changed_at` and `ready` are one `UPDATE`. A deleted letter, preview or account ends the work quietly. A new preview of the same letter is never touched.

| Part of the time limit | Seconds |
|---|---|
| New search (`SOURCE_SEARCH_TIME_LIMIT_SECONDS`) | 60 |
| All calls of the model step (`REPLY_PREVIEW_MODEL_TIME_LIMIT_SECONDS`). A fixed number, because `LLM_TIMEOUT_SECONDS` can be changed; with its default of 180 it is twice this value (RAG §8.1) | 360 |
| Saving the cost, all tries | 48 |
| Saving the preview, all tries | 48 |
| Reserve: reading, the cost of a stopped search, checking the answers, the end of the work | 60 |
| **Task `create_reply_preview`** | **576** |

- A temporary error of the provider starts the whole task again, at most 4 runs. Each run can pay a search and up to 3 model calls.
- Known limit: a retry by hand sets the start count back to 0. An old run that still hangs could then see its own number again and save its text. It is a preview of the same letter, so nothing wrong is shown.

**Saving a paid result** (`core/repeated_save.py`, MEMORY D-346). The chat answer and the preview use it; the numbers below are those of the chat answer. After a temporary problem only the save runs again, never the model:

- Four tries with pauses of 1, 3 and 8 seconds. Each try has a new transaction, waits at most 2 seconds for a lock and has 7 seconds in all, also to open its connection. Closing a hanging connection can take 2 seconds more. So a save takes at most 48 of the 60 seconds (4 × 9 + 12).
- Temporary are a lost or refused connection, no free connection, a time limit, a stopping server, a deadlock and a lock that was not free in time. Every other error goes through at once.
- When a commit worked but its confirmation was lost, the next try finds the end of the first one and stops.
- When no try works, the answer ends as `failed` with `internal_error`. The task does not start again by itself, because it would pay again. When also this cannot be saved, the row stays open and the job for stuck work (§7.9) starts it again. In this case, and when the worker process dies before the save, an answer can still be paid twice.
- An answer that ends as `failed` in the save step first frees the advisory lock of its run. Otherwise a quick retry of the user would find the lock and stop.
- After the save, the service rolls back the session of the work (it waits 2 seconds, and closing a hanging connection can take 2 more) and ends the run. For a good answer this comes only after the commit. So no later query waits on a dead connection until the 660 seconds are over. A problem here is only a warning. A saved answer ends with the reason `result_saved` and the log line "A background task has saved its result".
- Known limits: when the connection of the work is dead without a signal, Postgres can keep its advisory lock for some time. A quick retry then finds the lock and waits for the job for stuck work (§7.9). And each try to save can get another dead connection from the pool, so several of them can use up all four tries.

**Usage limit of one letter** (T-466, MEMORY D-346). It protects against one letter that costs without end:

- Unit: input tokens + 5 × output tokens, because an output token costs five times as much. All rows of `token_usages` of the letter count: every step and both chats. A model call without complete counts counts with at least `LETTER_USAGE_ASSUMED_UNITS_PER_UNCLEAR_CALL`. A search counts only with its real tokens, because it is tiny. A failed call that Google surely does not charge has 0 tokens and complete counts (§8), so an outage does not close a chat.
- Reached means: used units >= `LETTER_USAGE_LIMIT_UNITS`. Three checks: in the request of a question or a retry, as the last check and under the lock of the letter; in the worker before the first model call; and between the rounds of the loop.
- The preview and the German letter never ask. So the user always gets a result. **One exception** (T-252, MEMORY D-349): when the user tries a `failed` preview again, the request checks the calls of the preview alone (`operation_type = reply_preview`) against the same limit, with the same unit and the same rule for unclear calls. Otherwise a letter whose answer is always invalid could be paid without end. The first preview never asks, and the chats, the search and the work on the letter never block a preview.
- One round can still go over the limit. After the last check below the limit, one loop makes at most 5 more calls: the rest of the round, the last round without tools and the 3 forgiven failures. The largest request has about 274,000 input tokens (RAG §7.8) and 16,000 output tokens, which is 354,000 units. So the largest excess of the reply chat is about 5 × 354,000 = **1,770,000 units**, about 2.90 USD with the prices of MEMORY D-339. The letter chat sends the explanation (at most about 97,500 characters) in place of the preview and its questions (9,000). So its largest request has about 362,500 input tokens, and its largest excess is about 5 × 442,500 = 2,212,500 units. Each chat can have one open answer, and both can start below the limit at the same moment. So the largest excess of one letter is about **3,980,000 units**, about 6.60 USD (T-416, MEMORY D-390). All of these are upper bounds from estimated sizes, with every text at its limit; a normal question has less than a tenth of such a request. A call without complete counts can have cost more than its assumed value.
- About **19 to 45 normal questions** fit under the limit, an estimate: a letter with 3 pages has used about 212,500 units before the chat (78,000 input + 5 × 26,900 output, MEMORY D-339), so 1,287,500 are left. A question has about 16,000 input tokens and 2,500 output tokens in each round. With one round this is 28,500 units, so 45 questions; with one tool and a second round of 24,500 input tokens it is 65,500, so 19. Both default values stay estimates until T-330.

| Step | Tools | Scope set by the backend |
|---|---|---|
| Authority recognition (reading) | `list_authorities`, `get_authority_details` | Active authorities only |
| Letter chat | `search_official_sources`, `get_letter_details` | The letter's user, the letter, the letter's authority |
| Reply chat | `search_official_sources`, `get_letter_details`, `update_reply_preview` | The letter's user, the letter, the letter's authority |

**Who imports whom:** `tool_registry.py` imports the features' `tools.py`, and these import their service. A service that imports the registry would close a circle, so **no service imports `tool_registry.py`**. The Celery task (or `mcp_server`) takes the tools from the registry and passes them on (MEMORY D-076).

Tool definitions, input schemas and the prompt rules for tool use: RAG.md.

### 7.12 MCP server

```
External AI client (e.g. a desktop AI assistant or an AI coding tool)
  HTTP: POST /mcp  with  Authorization: Bearer <MCP access token>
    → browser_block.py: every request with an Origin header refused (403), before CORS and every counter
    → access.py: token hash looked up via mcp_access.service (not revoked, not expired) → last use updated
      → limits per token, first the minute, then the day (SECURITY §10a.2, §11)
    → http_endpoint.py: body of at most 64 KB → a place (call_places.py) → the SDK handles the MCP request
      → the place is given back → the answer is sent
  stdio: python -m app.command_line run_mcp_server_local  (a local process started by the client
    on the same machine, for development and tests only; no token, so it refuses to start when APP_ENV is production)
→ tools: list_authorities, get_authority_details, search_official_sources
   (the same handlers as in §7.11, public data only; a tool that needs an authority gets an extra
    MCP parameter authority_id, which the server checks and puts into the scope, RAG §6.3)
→ resource: authority catalog (active authorities with their sources: title, URL, last indexed date)
→ prompt: "explain an official topic of an authority in simple Bengali"
→ results contain only public official information; never users, letters, chats, replies (PRD MC-04)
→ every MCP tool call logged in llm_tool_calls (caller mcp_http with the token, or mcp_local)
→ the search tool itself records the query embedding in token_usages as mcp_query (with the token for HTTP)
```

- **One builder:** `build_mcp_server` makes the same server for both ways. The caller gives a function that tells the id of the access token of a call. For stdio it is always `None`; over HTTP a missing id is an error and never `None`.
- **HTTP:** `/mcp` is an own route and no mount, because a mount answers with a redirect. The SDK runs without a session and gives plain JSON. Its session manager can run only once, so each start of the app builds a new one in the lifespan (`McpHttpEndpoint.run`). At the stop, Uvicorn first waits for the running requests, then the MCP server ends, then the connections close, also when one of these steps fails. Without a started lifespan only `/mcp` fails.
- **Time limit and closed connections:** the endpoint does not cancel the SDK but the work of the tool (`CallWork`), once. So the SDK can still answer in order, the paid tokens are saved, and the place is given back only after the work has ended. The answer of the SDK is kept until then, so a slow reader holds no place.
- **Rows:** each finished tool call has one row in `llm_tool_calls`, in a short transaction of its own after the session of the tool is closed. When it cannot be saved, the client still gets its result, and one log line keeps the values.
- **Sessions:** each tool call and each read of the catalog has a session of its own, read-only and closed at the end, also after an error or a cancel. No connection is in use while the embedding model works. A cancelled call has 10 seconds to save the tokens it has paid.
- **Protocol versions:** the SDK serves the current version (2026-07-28, no handshake) and older clients that send `initialize`.
- **stdio:** standard output has only protocol messages, and every log line goes to standard error (`configure_logging(settings, log_stream=sys.stderr)`). The process ends when the client closes standard input.
- **Tracing and logs of the SDK** are off (SECURITY §10a.2, MEMORY D-275).

## 8. External Services

| Service | Used for |
|---|---|
| LLM provider (vision) | Reading letter photos and PDFs, extracting the sender address |
| LLM provider (text) | Authority recognition with tool calling, explanation, Bengali preview, chat answers with tool calling, German letter |
| LLM fallback provider | Automatic switch when the primary fails |
| Embedding model | Vectors for chunks and queries |
| Supabase Postgres + pgvector | Business data and vectors (own backup planned in T-374) |
| Supabase Auth | Users, sessions, verification codes, password reset, 2FA |
| Have I Been Pwned (Pwned Passwords range API) | Leaked-password check at registration and password change; only the first 5 characters of the SHA-1 hash are sent (SECURITY §4.1, MEMORY D-170) |
| Supabase Storage | Letter pages, reply PDFs, source PDFs, data exports; four private buckets (SECURITY §7, MEMORY D-212) |
| Redis (Render Key Value) | Celery broker, rate limiting. Task results are ignored: nothing reads them, and no error text gets into Redis (MEMORY D-273) |
| Stripe | Checkout, Customer Portal, prices, subscriptions, invoices, webhooks. API version fixed in our code; at most 10 seconds for each try; a call is repeated (at most 2 times) only with an idempotency key. The key has our ids and the current minute, because Stripe repeats also an answer `500` for about a day (MEMORY D-282). Webhooks: in live mode Stripe repeats an event for up to 3 days, in a sandbox 3 times in a few hours, so the repair of §7.6 finds what was lost (MEMORY D-283) |
| Mailjet | Reminder emails, reply PDFs ("Email me"), trial-end emails, Supabase Auth emails (SMTP) |
| Web Push services (browser vendors) | Delivering push notifications to installed PWAs |
| Official websites | Crawled knowledge sources; only public pages, after the robots.txt check, without cookies or login data (SECURITY §12, MEMORY D-221) |
| Sentry | Error monitoring (frontend, API, worker) |
| External AI clients (MCP) | Partners' AI clients that use the public tools, the resource and the prompt through `/mcp` with an access token |

**LLM fallback:** `integrations/llm/client.py` calls the primary model, then makes at most one second try on it, then one try on the fallback model, never more than three calls. Only a temporary error that is no time limit and an invalid answer get the second try; a time limit, a refused request and a refused or cut answer go directly to the fallback (table: RAG §8.1). All calls of a step together have twice `LLM_TIMEOUT_SECONDS`. The fallback is optional (§11.1). The caller gives the function that reads and checks the answer, because the check belongs to the try; it runs in a thread. Every started call comes back with its token usage, also in the final error (`integrations/llm/call_results.py`), and the calling service records it on the transaction (knowledge ingestion is recorded on the knowledge source instead, DATA_MODEL §3.4). Changing provider or model is a configuration change by the developer (PRD AI-02). Until T-151 no real fallback model is proven (T-153, MEMORY D-342, K-01).

**Google Cloud:** `integrations/google_cloud.py` builds the client and names every error in our own words. Only this module, `llm/providers/vertex_gemini.py` and `embeddings/vertex_gemini.py` import the package of Google; a test checks it. A client belongs to one event loop: each loop gets its own, the worker closes it at the end of a task and the API when it stops. The package makes one try and follows no redirect (MEMORY D-340). Google charges only for requests with the status 200 ([prices](https://cloud.google.com/vertex-ai/generative-ai/pricing)). So a model call that got a 4xx or 5xx answer is saved with 0 tokens and complete counts (`is_free_failure`). 408, 499 and 504 are not in this rule, because Google can charge for a long answer that ended this way. They, our own time limit, a cut connection and an error of the sign-in stay incomplete (MEMORY D-346).

**Fake integrations:** every adapter in `integrations/` has a fake version that calls no real service (e.g., `llm/providers/fake.py` gives the answers that the test has set, in order, also tool calls; without a script it gives one invented answer per step, `fake_step_answers.py`, MEMORY D-166; the fake email adapter only records what would have been sent). Which version runs is chosen by configuration (e.g., `LLM_PROVIDER=fake`). Used in automated tests, CI and E2E (see §9 for exceptions).

**Email** (`integrations/email/`, MEMORY D-281): one request sends one email to one person. Without the three settings of §11.1, `create_email_sender` gives `None` and email is off. The result is a value: accepted; temporary problem, with `Retry-After` of at most one day and a mark when the limit of our account is reached (`429`); this email refused; our account refused. A time limit counts as a temporary problem, so a second email is possible. Mailjet can drop a second email with the same `CustomCampaign` (`DeduplicateCampaign`), but this was not tried yet. The adapter makes one try and has a time limit of 30 seconds.

What data is sent to each external service and how long they keep it: SECURITY.md.

## 9. Testing Strategy

### 9.1 Overview

| Level | Tool | What is tested | Runs in CI |
|---|---|---|---|
| Backend unit | pytest | Services and business rules with fake repositories and fake integrations | Every push and PR |
| Backend integration | pytest | Repositories and migrations against a real Postgres + pgvector | Every push and PR |
| Backend API | pytest + httpx | Every endpoint: success, validation errors, auth, permissions | Every push and PR |
| Celery task | pytest (eager mode) | Tasks run synchronously: status transitions, retries, failure handling | Every push and PR |
| Frontend unit / component | Vitest + RTL | Components, hooks, form validation | Every push and PR |
| E2E | Playwright | Screens in a real browser with mocked services (MEMORY D-158); full user flows on the real stack without mocks (MEMORY D-166) | Every push and PR (`frontend-e2e` job, 4 shards); full stack: `deploy.yml` after a green CI run on `main` |
| Visual regression | Playwright screenshots | Built pages, the Design System states they show and focus states against PNG baselines, light and dark, English and Bengali (RULES §10.4, MEMORY D-309) | Every push and PR (`visual` job) |
| MCP | pytest + MCP client from the SDK | Tools, resource and prompt over HTTP and stdio; token checks; no personal data | Every push and PR |
| LLM / RAG evaluation | Separate script | Accuracy and authority recognition on real anonymised letters of all launch authorities | No (run manually) |

### 9.2 Backend

**Unit tests** (`tests/unit/features/<feature>/`)

- Test `service.py` functions with fake repositories and fake integrations.
- Must cover all business rules:
  - Registration: name normalisation, duplicate check (active and deleted accounts), no email address in duplicate responses, reactivation without trial.
  - Trial and billing: trial starts only after profile completion and only once, trial end makes the account read-only, monthly limit per calendar month (per authority and in total), price change applies only to new subscriptions, subscription status from webhook events.
  - Reply: chat message limit, chat answer vs. preview update, one draft at a time (new generation replaces it), lock on download and on email, version numbering only on lock, next version after a lock, sent status, no direct edit of the German letter.
  - Letters: deadline correction reschedules reminders; transaction cannot be deleted.
  - Admin: admin role requires completed 2FA; admin cannot read letter content or chat.
  - Tools: every handler uses the scope from the caller, never ids from the model; another user's letter cannot be reached; public tools return no personal data.
  - Tool-calling loop: tool results go back to the model; the final answer uses them; the loop stops after `LLM_MAX_TOOL_ROUNDS`; unknown tool names and invalid tool input are answered with an error result, not a crash.
  - Authority recognition: unsupported authority → `authority_not_supported`, transaction not counted; per-authority limit after recognition; authority change deletes preview, chat and draft and is refused once a version is locked.
  - Others: reminder day selection, re-crawl due calculation, status transitions.

**Integration tests** (`tests/integration/`)

- Run repositories against a **separate test database** (`behoerdenbrief_assistant_webapp_testdb`) in the local Supabase (in CI: the Supabase database container, MEMORY D-116). It is an exact copy of the application database structure, created by running the same Alembic migrations, with `pgvector` enabled.
- Tables are emptied **before each test**: the fixture `test_database_session` in `tests/conftest.py` runs one `TRUNCATE … RESTART IDENTITY CASCADE` on all tables in `public` except `alembic_version`. The development database (`postgres`) is never touched by tests.
- The migrations run once per test run (`upgrade head`). Between two tests the TestDB is always at `head`: migration tests start with `downgrade base` and end with `upgrade head`, so no result depends on the test order (RULES §10.2).
- The TestDB has no Supabase schema `auth`. After the migrations, the test setup creates `auth.mfa_factors` there with only the columns that the app reads (`tests/support/mfa_factors.py`), and empties it before each test. No app code and no migration knows this table (MEMORY D-211).
- Postgres and pgvector are needed here, and a Redis for the tests of the Redis code (the rate limiter); Supabase Auth and Storage are not used in integration tests.
- The Redis tests use the Redis database named in `TEST_REDIS_URL`: a database from 1 to 15, never database 0, which the app uses locally. The check of the settings refuses database 0 and the same host, port and database as `REDIS_URL`. The fixture `test_redis_client` in `tests/conftest.py` empties the database with `FLUSHDB` before each test and refuses again if the database of the client is not 1 to 15. The app itself gets an invented `REDIS_URL` in `tests/conftest.py` that never connects, so only these tests touch a real Redis. Locally you start Redis with `docker compose up -d redis`; in CI it is a service container (MEMORY D-180).
- Cover: CRUD per repository, vector similarity search with pgvector, migration up/down.

**API tests** (`tests/api/`)

- `httpx.AsyncClient` against the FastAPI app.
- Auth dependency overridden with test users (normal user, admin with 2FA, admin without 2FA, other user, read-only user).
- For each endpoint: success, invalid input (422), not logged in (401), wrong role or missing 2FA (403), other user's resource (404), limit reached, read-only account.
- Stripe webhook endpoint: valid signature accepted, invalid signature rejected, duplicate event ignored.
- `/health` returns 200.
- Authority change endpoint: active authorities only, refused after a lock, not counted again.
- MCP access-token admin endpoints: create (token shown once), list, revoke.
- The rules of the rate limiter and its `429` answer are tested with an in-memory counter store and a fixed clock; only the Redis store itself is tested against a real Redis (MEMORY D-180). For all other tests, `tests/conftest.py` gives the app an in-memory counter store (the fixture `use_in_memory_rate_limit_counter_store`); a test that needs the real store has the marker `real_rate_limit_store` (MEMORY D-181).

**Celery task tests** (`tests/tasks/`)

- Celery runs in eager mode (`task_always_eager`): tasks execute synchronously inside the test, no worker or Redis needed.
- Task tests are written as **synchronous** tests; the test setup starts the same event-loop thread that `worker_process_init` starts in production.
- Each task is tested end-to-end with fake integrations.
- Cover per task:
  - `process_letter`: queued → processing (scanning, reading, analysing) → ready; infected test file (EICAR) → failed with `malware_detected`; authority recognised through scripted tool calls; unsupported authority → failed with `authority_not_supported`; explanation and sender address saved; tokens recorded for every model call; reminders scheduled; preview task enqueued when a reply is needed.
  - `create_reply_preview`: Bengali preview saved; tokens recorded.
  - `answer_chat_message`: scripted tool calls run and their results reach the model; preview updated only through `update_reply_preview`; "nothing found" answer when the search returns nothing; tokens of every round recorded.
  - `generate_german_letter`: German-only PDF stored as the single draft; previous draft replaced; tokens recorded.
  - `send_reply_letter_email`: email with PDF attachment sent to the registered address; retried on failure.
  - `index_knowledge_source`: every type pending → indexed; chunks stored; unchanged content keeps chunks; no file is read before a clean scan; nothing is saved when the source is gone or changed.
  - `recrawl_due_sources`: exactly the due web pages, at most 5, the oldest first; no hourly loop when the worker always dies; two jobs, or a job and an admin, at the same moment.
  - `delete_unused_source_files`: a file that a row names is never deleted, also when files and rows change in the middle of the job (random test); the safety brake; only the bucket `sources`.
  - `send_due_reminders`: only letters on the user's reminder days; corrected deadline used; email and push sent according to settings; invalid push subscriptions removed; no duplicates.
  - `expire_trials`: only ended trials become `expired`, a second run changes nothing, the log holds only the number (T-208).
  - `send_trial_ending_emails`: correct users selected, at each border of the time; each user gets one email, also with two runs at once; a late run never overwrites a newer one; each result of the sender; no lock is held during the call (T-314).
  - `process_stripe_event`, `repair_payments`: our rows match the state at Stripe.
  - `end_payments_of_deleted_accounts`: every state of a subscription, a page or a customer that appears late, objects of somebody else, two workers at once, a reactivation in the middle, a direct debit on its way.
  - `delete_pending_files`: all stored files removed, once more after 1 hour; the rows stay on storage errors. After the deletion of an account that has everything, no text, file or path is left, and a second account is compared row by row. Every table is on the list of deleted or kept tables.
  - `disable_logins_of_deleted_accounts`: outage, missing user, one failure beside others, a reactivation at the same time.
  - Failure paths: an LLM time limit goes directly to the fallback, a busy provider gets a second try first (RAG §8.1); permanent error sets status `failed` with an error code.
- Retries, lock, start count and final failure are tested once for all tasks, with the example in `tests/support/example_background_work.py`: a real table that the fixture `example_work_database` creates in the TestDB and drops again. It also shows how a feature builds its own task. These tests call `task.apply(..., throw=False)`, so a retry runs at once and does not end the test.
- Tasks still contain no business logic (§5); these tests verify wiring, status handling and retries.

**MCP tests** (`tests/mcp/`)

- An MCP client from the SDK connects over HTTP (against the test app) and over stdio (starting `run_mcp_server_local`).
- Cover: the tools, the resource and the prompt are listed and work against the test database; missing, wrong and revoked tokens are refused; rate limit; no response contains personal data; the order of all checks; parallel calls, the time limit and cut connections.
- HTTP tests start the lifespan with `run_mcp_http_test` (`tests/support/mcp_http.py`). It is no fixture, because the SDK must be stopped by the task that has started it. One test starts a real Uvicorn process and stops it while a call runs.

**Rules**

- No real LLM, email, push, Stripe or crawling calls in backend automated tests.
- Test data uses invented names and addresses; never real letters.
- Allure results of each CI run stored as artifacts, one per shard (RULES §10.3).
- **Shards:** the CI runs these tests in three parts at the same time (§13.3). `pytest --shard 2/3` collects all tests and keeps the files of one part (`tests/support/suite_shards.py`); without the option every test runs. A test file is never divided. Each shard calculates the same split from the collected tests: a test that uses the TestDB or the test Redis counts more than another one, and the heaviest file goes first to the lightest shard. No list of times is stored. `scripts/check_test_shards.py` compares the result files of all shards and fails when a test is missing, ran twice or did not pass (MEMORY D-163). Locally, shards run one after the other, because they share one TestDB.
- Coverage target and naming conventions: RULES.md.

### 9.3 Frontend

**Unit / component tests** (`tests/unit/`)

- Vitest + React Testing Library.
- Cover: upload component (add, reorder, remove, rotate, crop pages), form validation (Zod schemas), polling hook stops on final status, deadline display and correction, Bengali preview and chat box, PDF preview, download and "Email me" actions, locked version shown as read-only, sent marking, reminder settings, push permission flow, plan, remaining transactions and read-only banner, language switch, and the message key check (`messages/en.json` and `messages/bn.json` have the same keys in both directions and no empty text).
- API calls are mocked at the `lib/api/client.ts` level.

**E2E tests** (`tests/e2e/`)

- Two kinds. With mocks (`tests/e2e/`, T-427 – T-429): Playwright in Chromium against `next build` plus `next start` on port 3100 with invented public values; `page.route` mocks answer Supabase Auth and the API, typed with the generated API types, and a guard fails every unmocked request (MEMORY D-158). When a test ends by its time limit, a second fixture adds `standstill-evidence` to the Playwright report: whether page and browser still answer, and where the page stands (MEMORY D-164). Without mocks (`tests/full-stack/`, T-358, MEMORY D-166): the next points.
- **Full-stack tests:** `playwright.full-stack.config.ts` builds the web app for port 3100. It talks to the stack of `docker-compose.full-stack-tests.yml` (§12.3) and to the local Supabase. One worker, no retries, phone, tablet and desktop width.
- **External services in the full-stack tests:** Supabase Auth and Storage are **real** (the local Supabase, started with `supabase start`, locally and in CI); the AI model is **fake**; Google and Sentry are off. **Push:** the push functions of the browser are fake (`installFakePush`, the same as in the mocked tests); the API has an invented public pair of VAPID keys, so it accepts a device; the worker has none, so nothing is sent (MEMORY D-168). Stripe **test mode** comes with T-363. The containers have no name server, so no outside name can be reached; a fixed IP address is not blocked, and the app uses none.
- Verification codes come from the local Mailpit (HTTP API on port 54324): the newest email to exactly this address, with a time limit of 15 seconds. This also proves that the email is really sent (MEMORY K-06).
- **Test users** have the address `e2e-<run id>-<number>@full-stack-tests.example.com`. `scripts/full_stack_clean_up.py` deletes exactly these users with their rows, logins, emails and entries in the log of Supabase Auth: before each run (what an interrupted run has left) and after it, also after a failed test. It runs in the server container of the test stack and refuses everything except `APP_ENV=test` with the local database and the local Supabase. Its command `count` gives the number and a fingerprint of the rows of every table; `push-devices <address>` gives the number of push devices of one test user.
- **Start data:** the free trial needs the seeded trial plan (DATA_MODEL §12). `deploy.yml` adds it after the migration. Locally the run only reads it and stops with a clear text when it is missing.
- Built scenarios: 1 (T-360) and 8 (T-365, with a second browser of the same user), with the phone in the Bengali UI, tablet and desktop in English; the texts come from `messages/`.
- A trace holds session tokens, so CI makes none; only screenshots of failed tests and the checked Allure results are uploaded (RULES §10.3).
- Viewports: mobile phone, tablet (iPad) and desktop.
- Scenarios:
  1. Register → duplicate blocked for same normalised name + date of birth → verification code → login → complete profile → trial active.
  2. Upload TK letter → recognised authority shown → explanation → correct deadline → Bengali preview → chat question answered → chat change updates preview → generate letter → PDF preview → download → version v1 locked → mark as sent.
  3. After v1: chat change → generate → "Email me" → version v2 locked; fake email received with PDF.
  4. Chat message limit reached → message blocked with explanation.
  5. Monthly limit reached → upgrade message → subscribe via Stripe test mode → limit lifted.
  6. Trial expired → read-only: upload blocked, history and PDFs available.
  7. Delete letter content → content and chat gone, transaction still counted.
  8. Reminder settings saved; push permission requested only after enabling push.
  9. Admin without 2FA cannot open the admin panel; with 2FA can.
  10. Admin adds authority, PDF, text and URL sources → status becomes indexed; re-crawl works.
  11. Admin edits a plan price → existing subscription keeps old price; new subscription uses new price.
  12. Admin pages show no letter content or chat.
  13. Wrongly recognised authority changed by the user → explanation created again; preview and chat start fresh; letter counted once.
  14. Admin creates an MCP access token (shown once) → an MCP client lists tools and searches official sources → admin revokes the token → the client is refused.

**Visual regression tests** (`tests/visual/`)

- Playwright `toHaveScreenshot` against the same build and port as the E2E tests (`playwright.visual.config.ts`); only the browser runs in the official Playwright image, pinned by digest, on 127.0.0.1:3200 with host networking, so the screenshots are the same on the developer's machine and in CI (MEMORY D-309).
- `tests/visual/support/start-browser-server.sh` starts the browser inside the image, the same locally and in CI, with the switch `--disable-partial-raster`: the browser then always redraws whole tiles, and a late change on a page leaves no different edges (MEMORY D-318). The script stops with an error when it does not find the browser file.
- 90 tests with 272 PNG baselines: 11 pages at 1440, 1024, 768 and 375 px; 11 states (login error alert, register field errors, language menu, theme menu, profile loading, account error, personal data form, password form with 2FA, turn off 2FA, admin check error, ended admin session) at 1440 and 375 px; these in light and dark, in English and Bengali; 4 focus states on the login page as small clips at 1440 px, in light and dark. Motion is off, and the browser clock stands on a fixed day in 2026, so the year in the footer never changes.
- Compare: threshold 0 and at most 25 changed pixels per screenshot. How a task updates a baseline: RULES §10.4.

### 9.4 LLM and RAG evaluation

Run manually with the real LLM against a fixed set of anonymised letters of all launch authorities; measures the PRD success criteria (deadline and action accuracy, authority recognition, honest "nothing found" answers). Method and metrics: RAG.md.

## 10. Code Quality

| Area | Tool | When |
|---|---|---|
| Python lint | `ruff check` | Pre-commit hook and CI |
| Python format | `ruff format --check` | Pre-commit hook and CI |
| Python types | mypy | Pre-commit hook and CI |
| TypeScript lint | ESLint | CI (and IDE) |
| TypeScript types | `tsc --noEmit` (strict) | CI |
| API types in sync | Regenerate `openapi.json` and `schema.d.ts`; CI fails if either changed | CI |
| Progress view in sync | `update_task_progress.py --check`; CI fails if `docs/TASK.md` does not fit `docs/TASKS.md` | CI |
| Docker image builds | `docker build` of `server_side` | CI |
| Coverage | pytest-cov ≥ 80 % backend, Vitest coverage ≥ 70 % frontend (RULES §10.1) | CI (fails below) |

## 11. Configuration

Only variable **names** are listed. Values live in `.env` files locally (never committed), in the hosting providers' secret settings, and in GitHub Actions secrets. Each app has a committed `.env.example`.

### 11.1 server_side (API and worker)

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development` / `test` / `production` |
| `LOG_LEVEL` | Logging level |
| `CORS_ALLOWED_ORIGINS` | Frontend URLs allowed to call the API, comma-separated (`http://localhost:3000,https://…`) |
| `FRONTEND_BASE_URL` | Used for Stripe redirect URLs and links in emails, and the frame-ancestors value of inline downloads (SECURITY §12) |
| `DATABASE_URL` | Postgres connection string (application database); locally the `postgres` database of the local Supabase (MEMORY D-039) |
| `TEST_DATABASE_URL` | Postgres connection string of `behoerdenbrief_assistant_webapp_testdb` in the local Supabase (tests only) |
| `SUPABASE_URL` | Supabase project URL with only scheme, host and port (no path); also gives the JWKS address for token verification (MEMORY D-053, D-176). Required. Local values on Windows and in Docker: README "Local development" |
| `SUPABASE_JWT_ISSUER` | The exact `iss` value of Supabase access tokens, `<project address>/auth/v1`, for example `http://127.0.0.1:54321/auth/v1` locally. Required. Its own setting, not built from `SUPABASE_URL` (SECURITY §4.3, MEMORY D-176) |
| `SUPABASE_SECRET_KEY` | Secret API key (`sb_secret_…`) for server-side Storage and Auth admin access; sent only in the `apikey` header; never exposed to the frontend. Required; must start with `sb_secret_` (MEMORY D-052, D-183) |
| `SUPABASE_PUBLISHABLE_KEY` | Publishable API key (`sb_publishable_…`) for the public Auth calls of the backend: sign-up, code check, new code, reset email and logout. Required; must start with `sb_publishable_` (MEMORY D-173, D-183) |
| `REDIS_URL` | Redis connection of the rate limiter. Required. Scheme `redis` or `rediss`, a host and a valid port, the database in the path (for example `/0`); kept as a secret. Local values on Windows and in Docker: README "Local development" (MEMORY D-180) |
| `TEST_REDIS_URL` | Redis database for the Redis tests only. Optional. The path must name a database from 1 to 15, no query, and not the same host, port and database as `REDIS_URL`, `TASK_QUEUE_REDIS_URL` or `TASK_RESULT_REDIS_URL`; the tests empty this database before each test (§9.2, MEMORY D-180, D-270) |
| `TASK_QUEUE_REDIS_URL` | Redis connection of the Celery task queue (broker). Required. Same form as `REDIS_URL`: scheme `redis` or `rediss`, a host and a valid port, the database in the path; kept as a secret. Locally database 1: `redis://127.0.0.1:6379/1` on Windows, `redis://redis:6379/1` in Docker. Not named `CELERY_BROKER_URL`, because Celery reads that variable itself before the value the app gives it (MEMORY D-270) |
| `TASK_RESULT_REDIS_URL` | Redis connection of the Celery task results (result backend). Our tasks ignore their results, so nothing is stored there today (MEMORY D-273). Required. Same rules as `TASK_QUEUE_REDIS_URL`; locally database 2. `create_celery_app` refuses to start when one of Celery's own variables `CELERY_BROKER_URL`, `CELERY_BROKER_READ_URL`, `CELERY_BROKER_WRITE_URL` or `CELERY_RESULT_BACKEND` is set, because Celery would use it instead of the checked URLs (fail closed; the message names only the variables) (MEMORY D-270) |
| `LLM_PROVIDER` | Primary provider name: `vertex_gemini` (`fake` in tests and local development; refused when `APP_ENV` is `production`). Optional: the app starts without it, but no model can be used. With `vertex_gemini`, the next five settings are needed at the first use of a model; an error names only the missing variables (MEMORY D-077, D-340) |
| `GOOGLE_CLOUD_PROJECT` | Google Cloud project for Vertex AI (kept as a secret, never in a log or an error) |
| `GOOGLE_CLOUD_LOCATION` | Where the primary model runs: `eu`. Only `eu`, `europe-west1`, `europe-west3` and `europe-west4` are allowed; the chosen model does not exist in `europe-west3` (MEMORY D-339) |
| `GOOGLE_CLOUD_CREDENTIALS_JSON` | Service account credentials (secret): the whole key file as one line. Its form is checked at the start |
| `LLM_MODEL_VISION` | Model for reading letters: `gemini-3.8-flash` |
| `LLM_MODEL_TEXT` | Model for every other step: translation, authority recognition, explanation, preview, chats and German letter: `gemini-3.8-flash` |
| `LLM_FALLBACK_PROVIDER` | Fallback provider name. Optional, empty by default: then there is no fallback. This one and the two fallback models are all set or none; with a half set the app does not start, and the error names only the variables. The same holds for a fallback with the same provider **and** the same model as the primary one, compared for vision and for text alone; the same provider with another model is allowed (MEMORY D-343). Today `vertex_gemini` or `fake` (refused in production); `vertex_claude` comes with T-151 (T-153, MEMORY D-342) |
| `LLM_FALLBACK_LOCATION` | Vertex AI EU region where the fallback Claude model is offered. The code reads it from T-151 on; a `vertex_gemini` fallback uses `GOOGLE_CLOUD_LOCATION` |
| `LLM_FALLBACK_MODEL_VISION` | Fallback model for reading letters. Optional, see `LLM_FALLBACK_PROVIDER` |
| `LLM_FALLBACK_MODEL_TEXT` | Fallback model for every other step. Optional, see `LLM_FALLBACK_PROVIDER` |
| `LLM_TIMEOUT_SECONDS` | Time limit of one model call in seconds. All calls of one step together (second try and fallback) have twice this time, so 360 seconds by default (T-153, MEMORY D-342). Optional, default 180, must be larger than 0. It also counts for one request of the embedding model. Measured in T-150: 60 is too short for a letter with 10 full pages (MEMORY D-077, D-340) |
| `LLM_MAX_TOOL_ROUNDS` | Maximum tool-calling rounds per AI step, §7.11. Optional, default 5, from 1 to 5: more would break the largest number of paid calls (MEMORY D-343) |
| `TOOL_SEARCH_RESULTS_LIMIT` | Chunks returned by `search_official_sources` (4), RAG §6.3. Optional; the app starts only with 1–20. The query limit `TOOL_SEARCH_QUERY_MAX_CHARACTERS` (500) is no setting but a constant in the code (SECURITY §10a, MEMORY D-333) |
| `EMBEDDING_MODEL` | Embedding model name. Optional, default `gemini-embedding-001`; the provider comes from `LLM_PROVIDER` |
| `EMBEDDING_LOCATION` | Where the embedding model runs. Optional, default `europe-west4`, because the model is not offered in `eu`. The same list as for `GOOGLE_CLOUD_LOCATION` (MEMORY D-339) |
| `CHUNK_TARGET_TOKENS`, `CHUNK_MAX_TOKENS`, `CHUNK_OVERLAP_TOKENS` | Chunking (500 / 800 / 75, RAG §5.2). Optional. The app does not start when the overlap is not smaller than the target, the target is larger than the maximum, or the maximum is over 1,900 (MEMORY D-078) |
| `RETRIEVAL_TOP_K`, `RETRIEVAL_CANDIDATES_PER_METHOD`, `RRF_K`, `RETRIEVAL_MIN_SIMILARITY` | Retrieval (6 / 20 / 60 / 0.50, RAG §6). Optional; the app starts only with 1–50 / 1–200 / 1–1000 / 0–1, and the candidates are never fewer than the top K |
| `REPLY_CHAT_HISTORY_MESSAGES` | Chat messages sent as history (optional, from 1 to 50, default 10; T-253), RAG §7.3. The largest length of a user message is a constant in the code, not a setting (RAG §8.3, MEMORY D-345) |
| `LETTER_USAGE_LIMIT_UNITS` | How much AI work one letter may use before its chats close, in input tokens + 5 × output tokens (§7.11). Optional, default 1,500,000, larger than 0. An estimate until T-330 (T-466, MEMORY D-346) |
| `LETTER_USAGE_ASSUMED_UNITS_PER_UNCLEAR_CALL` | What a model call without complete counts has used at least, in the same unit (§7.11). Optional, default 50,000, larger than 0. An estimate until T-330 (T-466, MEMORY D-346) |
| `PROMPT_VERSION_LETTER_READING`, `PROMPT_VERSION_TRANSLATION`, `PROMPT_VERSION_AUTHORITY_RECOGNITION`, `PROMPT_VERSION_EXPLANATION`, `PROMPT_VERSION_EXPLANATION_CHAT`, `PROMPT_VERSION_REPLY_PREVIEW`, `PROMPT_VERSION_REPLY_CHAT_ANSWER`, `PROMPT_VERSION_GERMAN_LETTER`, `PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC` | Active prompt file per step (RAG §7.1). Each one is added by the task that writes the first prompt file of its step (MEMORY D-075). `PROMPT_VERSION_LETTER_READING` (T-221), `PROMPT_VERSION_TRANSLATION` (T-406), `PROMPT_VERSION_AUTHORITY_RECOGNITION` (T-224), `PROMPT_VERSION_EXPLANATION` (T-228), `PROMPT_VERSION_REPLY_PREVIEW` (T-248), `PROMPT_VERSION_REPLY_CHAT_ANSWER` (T-253), `PROMPT_VERSION_EXPLANATION_CHAT` (T-416), `PROMPT_VERSION_GERMAN_LETTER` (T-262) and `PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC` (T-289) exist now. Each is optional; the default is 2 for translation, explanation, reply preview and German letter (T-465, MEMORY D-341), also 2 for the reply chat, and 1 for the others. Neither of the two chats may go live before T-354 has passed (MEMORY D-348, D-390). The app does not start when the file of the version is missing (MEMORY D-334, D-335, D-337) |
| `ENCRYPTION_KEYS` | Application-level encryption keys by version (letter content, chat, personal profile data); old versions stay for reading. Format `1:<base64 key>,2:<base64 key>`: version 1–255, each key 32 random bytes in standard base64. Required (MEMORY D-121) |
| `ENCRYPTION_KEY_CURRENT_VERSION` | Key version used for new encryption; must be one of the versions in `ENCRYPTION_KEYS`. Required. After a change, `reencrypt_with_current_key` converts older values |
| `IDENTITY_HASH_KEY` | Secret key for the HMAC identity hash used by the duplicate check (DATA_MODEL.md). One key of 32 random bytes in standard base64, no versions; must not be equal to any key in `ENCRYPTION_KEYS`. Required. Permanent: replaced only if it leaked (SECURITY §5.4, MEMORY D-124) |
| `RATE_LIMIT_IP_HASH_KEY` | Secret key for the HMAC of client IP addresses in the rate limit counters, so Redis never holds an address. Also used for the HMAC of `email:` and the lowercase email in the limits per email of the signup code check, of the signup code resend and of the password reset request, so Redis never holds an email (MEMORY D-191, D-192, D-193). One key of 32 random bytes in standard base64, no versions; must not be equal to `IDENTITY_HASH_KEY` or to any key in `ENCRYPTION_KEYS`. Required (SECURITY §11, MEMORY D-181) |
| `REACTIVATION_CODE_HASH_KEY` | Secret key for the HMAC of reactivation codes, so the database never holds a code (SECURITY §5.5, MEMORY D-195). One key of 32 random bytes in standard base64, no versions; must not be equal to `IDENTITY_HASH_KEY`, `RATE_LIMIT_IP_HASH_KEY` or any key in `ENCRYPTION_KEYS`. Required (MEMORY D-196) |
| `CASE_REFERENCE_HASH_KEY` | Secret key for the HMAC that finds a case by its reference number (SECURITY §5.6, MEMORY D-252). One key of 32 random bytes in standard base64, no versions; must not be equal to `IDENTITY_HASH_KEY`, `RATE_LIMIT_IP_HASH_KEY`, `REACTIVATION_CODE_HASH_KEY` or any key in `ENCRYPTION_KEYS`. Required, without a default (MEMORY D-382) |
| `MAX_UPLOAD_MB` | Upload size limit (10) |
| `MAX_PAGES_PER_LETTER` | Page limit per letter (10) |
| `MAX_UPLOAD_REQUEST_MB` | Size limit of a whole upload request (30, API_DESIGN §1.8) |
| `ADMIN_SESSION_MAX_HOURS` | Admin session limit (8) |
| `DATA_EXPORT_RETENTION_DAYS` | Days a data export stays available (7) |
| `IDENTITY_DATA_RETENTION_YEARS_AFTER_INVOICE` | Optional (8, allowed 8–20): how many years after the year of the newest invoice the identity data of a deleted account stays (SECURITY §16.4) |
| `IDENTITY_DATA_RETENTION_DAYS_AFTER_DELETION` | Optional (90, allowed 1–365): how many days after the deletion the identity data stays at least |
| `INACTIVITY_DELETION_DAYS` | Days without login before deletion (1095) |
| `MALWARE_SCANNER_HOST` | Host name of the malware scanner (`clamav`; optional; letters, digits, `.`, `_` and `-`) |
| `MALWARE_SCANNER_PORT` | Port of the malware scanner (3310; optional) |
| `RATE_LIMIT_PER_MINUTE_USER` | Requests per user per minute (60; optional, above 0; SECURITY §11) |
| `RATE_LIMIT_PER_MINUTE_IP` | Requests per IP per minute (120; optional, above 0) |
| `RATE_LIMIT_AUTHENTICATION_PER_15_MINUTES_IP` | Registration, code, reset, reactivation attempts per IP (10; optional, above 0). Also the value for failed MCP token checks, which have a counter of their own |
| `RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL` | Signup code checks per email, counted over all IP addresses (5; optional, above 0; SECURITY §11, MEMORY D-191) |
| `RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL` | Requests for a new signup code per email, counted over all IP addresses (3; optional, above 0; SECURITY §11, MEMORY D-192) |
| `RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL` | Password reset requests per email, counted over all IP addresses (3; optional, above 0; SECURITY §11, MEMORY D-193) |
| `RATE_LIMIT_UPLOADS_PER_HOUR_USER` | Letter uploads per user per hour (20; optional, above 0) |
| `RATE_LIMIT_CHAT_PER_MINUTE_USER` | Chat messages per user per minute (10; optional, above 0) |
| `RATE_LIMIT_EXPORTS_PER_DAY_USER` | Data export requests per user per day (3; optional, above 0) |
| `TRUSTED_PROXY_COUNT` | How many proxies in front of the API add an entry to `X-Forwarded-For`. Optional, 0 or more, default 0: the address of the direct connection is used and the header is ignored. With N above 0, the client IP address is the N-th entry from the right (SECURITY §11, MEMORY D-181; the production value is checked in K-54) |
| `RATE_LIMIT_MCP_PER_MINUTE_TOKEN`, `RATE_LIMIT_MCP_PER_DAY_TOKEN` | MCP requests per access token. Optional, default 30 per minute and 1,000 per day (from 00:00 UTC); larger than 0, SECURITY §10a.2, §11; failed token checks use the value of `RATE_LIMIT_AUTHENTICATION_PER_15_MINUTES_IP`, but have a counter of their own |
| `CRAWLER_USER_AGENT` | User agent sent when crawling (`Behoerdenbrief-Assistant/1.0`; optional). It starts with the product name, which is compared with the groups in robots.txt |
| `CRAWLER_TIMEOUT_SECONDS` | Time for one request of the crawler with name lookup and redirects, without the pauses (20; optional, above 0). The limit for a whole crawl is a constant, 10 minutes (MEMORY D-221) |
| `STRIPE_SECRET_KEY` | Secret key of Stripe. Optional: without it payments are off, both payment routes answer `503`, and production writes one warning at the start. Only a key of the test mode is accepted (`sk_test_` or `rk_test_`), in every environment; every other value stops the start. This changes before a public launch (MEMORY D-280, D-282) |
| `STRIPE_WEBHOOK_SECRET` | Checks the signature of each event of Stripe. Optional, only the form `whsec_…`; every other value stops the start. Without it the webhook and the checkout answer `503`, the portal stays open, and production writes one warning when `STRIPE_SECRET_KEY` is set (MEMORY D-283) |
| `VAPID_PUBLIC_KEY` | Web Push public key. All three `VAPID_…` settings are set or none; without them push is off. A half set, a broken key or a pair that does not fit stops the start |
| `VAPID_PRIVATE_KEY` | Web Push private key; both keys come from `create_vapid_keys` (§12.2) |
| `VAPID_SUBJECT` | Contact for the push services: `mailto:…` or `https://…` |
| `MAILJET_API_KEY` | Mailjet API key, a secret. All three settings for email are set or none; without them email is off, and production then writes one warning at the start. A half set or a broken value stops the start |
| `MAILJET_API_SECRET` | Mailjet API secret |
| `EMAIL_SENDER_ADDRESS` | The one address that sends our emails, without a name. Mailjet must have confirmed it |
| `SENTRY_DSN` | Sentry project for the API and the worker, a project of its own. Optional: empty or only spaces means off, and production then writes one warning at the start. Only `https://<key>@o<number>.ingest.de.sentry.io/<number>` (EU region); anything else stops the start (MEMORY D-380) |
| `RENDER_GIT_COMMIT` | Set by Render itself, never by us. Its first 7 characters name the release in an error report; a value that is no commit id counts as missing |

Supabase Auth's custom SMTP (Mailjet) is configured in the Supabase dashboard, not through these variables.

### 11.2 client_side

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | FastAPI base URL |
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase URL (auth only) |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Publishable key (`sb_publishable_…`, auth only, MEMORY D-052) |
| `NEXT_PUBLIC_VAPID_PUBLIC_KEY` | Web Push public key for subscribing, the same as `VAPID_PUBLIC_KEY` of the server; optional: without it the page says that push is not available |
| `NEXT_PUBLIC_SENTRY_DSN` | Sentry project for frontend |
| `NEXT_PUBLIC_POLL_INTERVAL_MS` | Status polling interval in milliseconds; required, a whole number from 1000 to 60000 (MEMORY D-147) |
| `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS` | File polling interval of the development server in milliseconds; set only by `docker-compose.yml` for the `client` service (`1000`), never in `.env.local`; a whole number from 100 to 60000; not set means no polling (MEMORY D-126) |

> `NEXT_PUBLIC_*` values are visible in the browser. Never put secrets there.

### 11.3 GitHub Actions secrets

| Secret | Used by |
|---|---|
| `STRIPE_TEST_SECRET_KEY`, `STRIPE_TEST_WEBHOOK_SECRET` | E2E (Stripe test mode) |
| `PRODUCTION_DATABASE_URL` | Alembic migrations before deploy |
| `RENDER_DEPLOY_HOOK_API`, `RENDER_DEPLOY_HOOK_WORKER` | Triggering Render deploys |
| `NETLIFY_BUILD_HOOK` | Triggering the Netlify build |

Backend tests and E2E use a local Supabase inside the CI runner, so they need no Supabase secret (MEMORY D-116).

Production runtime secrets (LLM keys, Stripe live keys, Mailjet, VAPID, Sentry, encryption key) are stored only in Render and Netlify settings, never in GitHub.

## 12. Docker and Local Setup

### 12.1 Prerequisites

Git, Docker Desktop, Node.js, uv, the Supabase CLI (installed with Scoop, MEMORY D-117) and the firewall rule for its ports (README, MEMORY K-39), a Stripe account in test mode, Stripe CLI (only to forward webhooks locally; `winget install --id Stripe.StripeCli --exact`, then `stripe login` in the browser. Before the first login, allow the access once in the dashboard under "MCP and CLI access". So no key is typed or stored in a file of the repository. Its container cannot log in this way, MEMORY D-283).

### 12.2 Docker images

**`server_side/Dockerfile`** (one image for API and worker; used locally, in CI and on Render)

| Stage | Content |
|---|---|
| `builder` | Python slim base image; uv installed; `uv sync --frozen --no-dev` installs dependencies from `uv.lock` into a virtual environment (dependency layer cached separately from source code) |
| `runtime` | Python slim base image (same Python version); system libraries required by WeasyPrint (Pango and its font/text dependencies) and fonts for the DIN 5008 letter; virtual environment and application code copied from `builder`; runs as a **non-root user**; no build tools inside |

- Python version: 3.14 (MEMORY K-03).
- The image does not contain any secrets; configuration comes from environment variables.
- The process is chosen by the start command:

| Role | Command |
|---|---|
| API | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers` (with `--reload` only in local development). The flag stops Uvicorn from reading `X-Forwarded-For` itself; the API reads it with `TRUSTED_PROXY_COUNT` (SECURITY §11, MEMORY D-181). `docker-compose.yml` starts the API with the same flag. |
| Worker | `celery -A app.worker.celery_app worker --concurrency=2`, locally and in production. Two processes, because the default is one per CPU core; `LOG_LEVEL` sets the level of the log lines (MEMORY D-272) |
| Beat | `celery -A app.worker.celery_app beat`, a container of its own, locally and in production. Its scheduler is set in the app and keeps the plan only in memory, so the command names no file (MEMORY D-284) |
| Health check of Beat | `python -m app.worker.beat_sign_of_life`, started by Docker every 30 seconds inside the container of Beat. It ends Beat when its last sign of life is older than 2 minutes (§12.3) |
| Migrations | `alembic upgrade head` |
| Seed data | `python -m app.command_line seed_initial_data` (DATA_MODEL §12) |
| Missing trials | `python -m app.command_line start_missing_trials` (complete accounts without a trial get one; §7.6) |
| Missing last days of identity data | `python -m app.command_line set_missing_identity_data_periods` (deleted accounts without `identity_data_retained_until` get it, counted from `deleted_at`; run it once after the deployment of T-344; a second run changes nothing; an account without `deleted_at` is reported and stays as it is; MEMORY D-381) |
| Key rotation | `python -m app.command_line start_reencryption` (enqueues `reencrypt_with_current_key`, §4.3). Only after two deploys, in the order of SECURITY §5.3. Exit code 1 when Redis cannot be reached; then nothing was started |
| Re-index | `python -m app.command_line reindex_all_sources` (every source is embedded again, and this costs money; not on a live system before letters have their own worker or queue; RAG §10) |
| RAG evaluation | `python -m app.command_line run_rag_evaluation --dataset <path>` (RAG §9) |
| Admin role | `python -m app.command_line promote_user_to_admin --email <email>` |
| False identity match | `python -m app.command_line allow_shared_identity --email <email>` (§7.8, SECURITY §5.4). First check the case by hand. A second call renews the permission. Exit code 1 when the email is not valid or has an account; then nothing was changed. No output shows the email |
| Keys for Web Push | `python -m app.command_line create_vapid_keys` prints a new pair once and saves nothing. The output holds a secret: run it only in your own terminal, never in CI or into a log. A new pair ends all subscriptions of the old one (§7.5) |
| Test email | `python -m app.command_line send_test_email` checks the Mailjet settings with one fixed text. It asks for the recipient in the terminal. Nothing is sent without `--really-send` (sandbox of Mailjet; it does not check everything, for example not the sender address) |
| Prices in Stripe | `python -m app.command_line create_missing_stripe_prices` does the hourly job now and prints only counts. `--retry-failed` first gives every failed price a new chance; repair the reason before |
| Check of the payments | Only inside the container of the server, because the address of the database works only there. The image has no scripts, so copy them first: `docker compose exec -T server mkdir -p /tmp/payment`, then `docker compose cp server_side/scripts server:/tmp/payment/`, then `docker compose exec -T -e PYTHONPATH=/tmp/payment:/app server python -m scripts.check_stripe_sandbox`. It runs the real steps once in the sandbox of Stripe for one invented local user (`@example.test`): prices twice, one payment page, which payment methods it offers, its end, and the portal. It pays nothing, prints only our own words, counts, and yes or no, and accepts only a test key in development |
| Check of the payments in our rows | `python -m scripts.check_stripe_payments follow` or `pay`, in the container of the server as above. `follow` needs nobody: a test clock of Stripe lets the months pass. Stop the worker and the listener before it, because they would save the same customer with the real time. `pay` needs a person, a terminal and the listener of §12.4; it prints the link of each payment page only in this terminal (MEMORY D-283) |
| Check of the payments of a deleted account | `python -m scripts.check_stripe_account_deletion`, in the container of the server as above. It needs nobody and takes up to ten minutes, because a direct debit of the sandbox needs some minutes. Do not start it shortly before minute 19, when `repair_payments` runs. It works only with its own three invented accounts (MEMORY D-385) |
| Local MCP server | `python -m app.command_line run_mcp_server_local` (§7.12). An MCP client starts it; by hand it only waits for messages. Exit code 1 in production and when a setting is wrong. A search with the real embedding model costs money |
| OpenAPI export | `python -m app.command_line export_openapi_schema` (writes `client_side/lib/api/openapi.json` for type generation, RULES §5) |

**`server_side/clamav/Dockerfile`** (the malware scanner; MEMORY D-214)

- The official image `clamav/clamav`, variant `_base` (without signatures), with exact version and digest, plus our `clamd.conf`, `freshclam.conf`, `start-clamd.sh` and `check-clamd.sh`. It runs as the user `clamav` of the image and holds no secret. The worker image contains no ClamAV, so the program that reads hostile files never runs next to our keys.
- One image, two commands: `start-clamd.sh` (default) waits until the three signature files `main`, `daily` and `bytecode` are there and then starts `clamd`; `freshclam --daemon --foreground --stdout` downloads the signatures. The start script of the official image is not used, because it stays alive when `clamd` dies.
- Health check `check-clamd.sh`: after a failed reload clamd runs without signatures and does not recover. The check notices this and ends clamd, so the container starts again.
- Dependabot updates only the digest. A new ClamAV version is changed by hand, because Dependabot cannot read a tag with `_base`.

**`client_side/Dockerfile`** (local development only; Netlify builds the frontend itself)

- Node 26 LTS slim base image (`node:26.15.1-trixie-slim`, MEMORY D-107); only `package.json` and `package-lock.json` are copied, then `npm ci`; the code comes from the Compose mount; runs as the image's non-root user `node`; `npm run dev` on port 3000; no secrets in the image (MEMORY D-126).

**`.dockerignore`** in both folders excludes `.venv`, `node_modules`, `.next`, `.env*`, `.idea`, test reports and Git data.

### 12.3 docker-compose.yml (local development)

| Service | Build / image | Command | Port | Notes |
|---|---|---|---|---|
| `redis` | Official `redis` image | default | 6379 | Healthcheck with `redis-cli ping` |
| `server` | `./server_side` | API with `--reload` | 8000 | `env_file: server_side/.env`; source code mounted as volume for auto-reload; `server_side/seed` mounted read-only at `/app/seed`, so a seed command in the container reads the current files; `depends_on: redis (healthy)`; healthcheck on `/health` |
| `worker` | `./server_side` (same image) | The command of §12.2 (two processes) | — | `env_file: server_side/.env`; source mounted read-only, no reload: after a change of backend code `docker compose restart worker beat`; `depends_on: redis (healthy)`; a fixed `container_name`; `stop_grace_period: 30s`; no healthcheck, because nothing waits for it (MEMORY D-272) |
| `beat` | `./server_side` (same image) | The Beat command of §12.2 | — | Settings, mount and `depends_on` as for `worker`. Exactly one instance: the fixed `container_name` refuses `--scale beat=2`. `init: true` and `restart: unless-stopped`: when Beat ends, its container ends and Docker starts it again. Healthcheck over the sign of life (below) |
| `client` | `./client_side` | `npm run dev` | 3000 | `env_file: client_side/.env.local`; `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS: "1000"` (file polling, MEMORY D-126); port only on `127.0.0.1`; source mounted; `node_modules` and `.next` kept in the container (anonymous volumes); `init: true`; `depends_on: server (healthy)`; healthcheck on `/` with `node` |
| `clamav` | `./server_side/clamav` | `start-clamd.sh` | — | Scans files for the worker on port 3310, which is not published. Only in the network `malware_scan`; volume `clamav_signatures` read-only; `/tmp` in memory; limit 2 GiB; healthcheck with our `check-clamd.sh` |
| `clamav-updater` | `./server_side/clamav` (same image) | `freshclam --daemon --foreground --stdout` | — | Checks for new signatures 24 times a day. Only in the network `malware_signature_download`; volume `clamav_signatures` writable; limit 1 GiB; the health check of the image is off, because it asks `clamd` |

How Beat is watched (MEMORY D-284):

- Beat looks at its plan at least every 30 seconds. Before each look it writes a sign of life: a small file in `/tmp` of its container.
- Docker runs the health check every 30 seconds. Is the sign older than 2 minutes, the check ends Beat with SIGKILL, and Docker starts the container again. A new Beat gets the same 2 minutes for its first sign.
- So a Beat that ends is back after some seconds, and a Beat that hangs after about 2 to 3 minutes. The first line after such a start is the warning `Beat starts again`.
- When Redis is away for longer than 2 minutes, Beat is started again too. A run whose time passes in between is skipped, and the next run takes what is due (§7.10).

Networks (MEMORY D-214): every service is in the default network, except the two scanner services.

| Network | Services | Internet |
|---|---|---|
| default | `redis`, `server`, `worker`, `beat`, `client` | yes |
| `malware_scan` | `worker`, `clamav` | no (`internal: true`) |
| `malware_signature_download` | `clamav-updater` | yes |

- `internal: true` is needed: a separate network alone hides only the names of the other services, not their addresses.
- Both scanner services run without capabilities, with `no-new-privileges`, a read-only file system, `init: true` and `restart: unless-stopped`, so a container ends with its process and starts again. They have no `env_file`.
- No service waits for the scanner. Without it a scan is tried again later.

The browser on the developer's computer runs the frontend code, so `NEXT_PUBLIC_API_BASE_URL` and `NEXT_PUBLIC_SUPABASE_URL` keep the addresses `http://127.0.0.1:8000` and `http://127.0.0.1:54321`, also when the frontend runs in Docker. The `client` service therefore needs no `host.docker.internal`.

Database, Auth, Storage and Mailpit come from the local Supabase, started with `supabase start` from the repository root (settings in `supabase/config.toml`). Our containers reach it through `host.docker.internal`; on Linux the `server` service needs `extra_hosts` `host.docker.internal:host-gateway` (MEMORY K-39). Its database server has two databases: `postgres` (DevelopmentDB) and `behoerdenbrief_assistant_webapp_testdb` (TestDB) (MEMORY D-039).

**Stack of the full-stack tests** (`docker-compose.full-stack-tests.yml`, MEMORY D-166): an own project with its own Redis, API (127.0.0.1:8100) and worker beside the development stack. Only the local Supabase is shared, with the database `postgres`, because the app reads `auth.mfa_factors` there. An own Redis is an own task queue, and the worker runs without Beat, so it touches no row of the developer. Compose reads only the two Supabase keys from outside; the encryption and hash keys are invented and public, and so is the pair of VAPID keys, which only the API gets and never the worker (MEMORY D-168). The limits per IP address are higher.

### 12.4 Start locally

```
1. Clone the repository
2. Start the local Supabase:  supabase start   (prints the local URL and keys)
3. Create the TestDB once (command in the README, T-033)
4. server_side/.env.example → server_side/.env      (fill in the local values)
5. client_side/.env.example → client_side/.env.local (fill in the local values)
6. Only for push messages, once: uv run --directory server_side python -m app.command_line create_vapid_keys
   → VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY and your own VAPID_SUBJECT (mailto:…) into server_side/.env,
     NEXT_PUBLIC_VAPID_PUBLIC_KEY (the same public key) into client_side/.env.local
7. From the root:  docker compose up --build
8. Run migrations: docker compose exec server alembic upgrade head
9. Seed data:     docker compose exec server python -m app.command_line seed_initial_data
   (TK, plans, prices, re-crawl interval, TK URL sources; the worker then crawls the sources)
10. Register in the app, then make yourself admin: docker compose exec server python -m app.command_line promote_user_to_admin --email <email>
   → set up 2FA
11. Forward Stripe webhooks, in an own terminal without a log file. The command prints the
    webhook secret: put it into server_side/.env as STRIPE_WEBHOOK_SECRET, then create the
    server and worker containers again. The secret stays the same after a restart:
    stripe listen --forward-to localhost:8000/api/v1/billing/webhook --events
    customer.subscription.created,customer.subscription.updated,customer.subscription.deleted,
    customer.subscription.paused,customer.subscription.resumed,invoice.finalized,
    invoice.updated,invoice.paid,invoice.payment_failed,invoice.voided,
    invoice.marked_uncollectible   (one line, no space after a comma)
    Start it before you pay: events that come while no listener runs are not sent again by
    themselves. The next event of this customer or the hourly repair then brings the state.
12. Open:
     Frontend:          http://localhost:3000
     API docs:          http://localhost:8000/docs
     Supabase Studio:   http://localhost:54323
     Mailpit (emails):  http://localhost:54324
```

**Notes**

- `supabase start` creates the four storage buckets of `supabase/config.toml` only for a new data volume. A local Supabase from before needs `supabase seed buckets` once (README, MEMORY D-212).
- Celery does not officially support Windows; it always runs inside Docker.
- Docker Desktop on Windows does not pass file change events into containers, so the `client` service checks the files every second (about 3 % of one CPU core when idle; MEMORY D-126). Running the frontend natively (`npm run dev`) is an acceptable alternative; stop the container first (`docker compose stop client`), because both use port 3000.
- After a change in `client_side/package.json`, start with `docker compose up --build -V`, so the `client` service gets a new `node_modules` volume.
- Service workers and push notifications require HTTPS, except on `localhost`.
- Useful commands (tests, lint, type generation) are listed in RULES.md.

## 13. Deployment and CI/CD

**For now (developer, 2027-01-01, MEMORY D-280):** there is no public launch. Production is for about 5 to 10 invited people and runs with Docker on a host of the developer, which can be switched off at times. It is a separate copy beside the development, with its own self-hosted Supabase from the official Docker setup, new secrets and its own volumes. The development stack of the Supabase CLI is never reachable from outside. Access goes only through a tunnel, with an own domain. Stripe stays in test mode. The tables below describe the later step with rented platforms; T-374 to T-378 are written again before they start.

### 13.1 Targets

| Part | Platform | Region | Source | Start command |
|---|---|---|---|---|
| Frontend (PWA) | Netlify | Global CDN (no user data stored) | `client_side/` | Netlify Next.js build |
| API | Render web service (Docker) | Any EU region; API, worker and Key Value in one Render region (MEMORY D-054) | `server_side/Dockerfile` | Uvicorn (§12.2); health check path `/health`; `/docs` and `/openapi.json` disabled in production |
| Worker | Render background worker (same Docker image) | Same Render region as the API | `server_side/Dockerfile` | The worker command of §12.2 |
| Beat | A second Render background worker (same Docker image) | Same Render region as the API | `server_side/Dockerfile` | The Beat command of §12.2; **exactly one instance** (Beat must not run twice). It needs the watch of §12.3: a start after every end and the health check. A planned run whose time passes during a deploy is skipped, and the next run takes what is due (MEMORY D-284, K-89) |
| Redis | Render Key Value | Same Render region as the API | Managed | — |
| Database, Auth, Storage | Supabase (production project, Free plan, no built-in backups) | Any EU region; the existing project is in `eu-west-1` (MEMORY D-054) | Managed | — |
| Payments | Stripe (test mode everywhere for now, MEMORY D-280; live mode in production only with a public launch) | — | Managed | — |
| Error monitoring | Sentry | EU data region if available | Managed | — |

**Automatic deploys on Render and Netlify are switched off.** Deploys are started only by GitHub Actions (§13.3).

### 13.2 Environments

| Environment | Database | External services |
|---|---|---|
| `development` | Local Supabase, database `postgres` | Real or fake LLM; Stripe test mode; real Mailjet optional |
| `test` (automated backend tests) | Local Supabase, database `behoerdenbrief_assistant_webapp_testdb`; in CI the Supabase database container (`supabase db start`) | All fakes |
| `e2e` (CI and local E2E) | Local Supabase (Auth, Storage, Mailpit, database `postgres`); in CI started with `supabase start` | Supabase local, LLM fake, emails in Mailpit, Google / Sentry / push off; Stripe test mode from T-363 |
| `production` | For now an own self-hosted Supabase (MEMORY D-280); later perhaps the cloud project `Behoerdenbrief_Assistant_WebApp_ProductionDB` | All real; Stripe test mode for now |

### 13.3 CI/CD pipeline (GitHub Actions)

Workflow files in `.github/workflows/`. Branch strategy and pull request rules: RULES.md.

```
ci.yml — on every pull request to main and every push to main:
  every checkout step has its own limit of 3 minutes
  backend-checks job (runs in server_side/, in parallel with the other jobs; 10 minutes;
      no database, no Redis):
    uv sync --locked
    → pip-audit on all packages of uv.lock (fails on any known vulnerability)
    → ruff check → ruff format --check → mypy
    → check the task progress view (docs/TASK.md fits docs/TASKS.md, RULES §11.4)
  backend-tests job (runs in server_side/, 3 shards at the same time, 15 minutes each;
      a failed shard does not stop the others, MEMORY D-163):
    reserve the local Supabase ports 54320–54329 on the runner (MEMORY K-93)
    → uv sync --locked
    → supabase db start (pinned Supabase CLI) → create TestDB; each shard has its own
    → Redis service container (same image version as docker-compose.yml), one per
      shard; TEST_REDIS_URL names its database 15
    → pytest --shard <n>/<total>: the test files of this shard (§9.2), migrations
      applied first, no coverage limit here
    → Allure results uploaded, one artifact per shard (allure-results-<n>; also when
      tests fail; kept 14 days)
    → list of the tests and coverage file uploaded (backend-shard-<n>)
  backend job (after backend-checks and backend-tests, always; 5 minutes):
    fail unless both ended with exactly `success` (MEMORY D-163)
    → download the lists and coverage files of all shards
    → check_test_shards.py: fail unless every collected test ran in exactly one shard;
      prints the number of all tests
    → combine the coverage of all shards, fail below 80 %
  frontend-checks job (runs in client_side/, in parallel with the other jobs; 10 minutes):
    npm ci → npm audit --audit-level=high → eslint → next typegen → tsc --noEmit
    → vitest with coverage ≥ 70 % → next build (no NEXT_PUBLIC_* values needed)
    → uv sync --locked (server_side/) → regenerate API types from OpenAPI
    → fail if openapi.json or schema.d.ts changed
  frontend-e2e job (runs in client_side/, 4 shards at the same time, 15 minutes each;
      default number of workers, no retries; a failed shard does not stop the others,
      MEMORY D-325, D-163):
    npm ci → install the Chromium headless shell (cached)
    → Playwright E2E, one quarter of the tests (own build with invented public values)
    → search the Allure results for secrets (counts only) → upload them, one artifact
      per shard (e2e-allure-results-<n>; also when tests fail; kept 14 days)
    → report and results uploaded on failure, one artifact per shard, 7 days
  frontend job (after frontend-checks and frontend-e2e, always; 5 minutes; no checkout):
    fail unless both ended with exactly `success` (MEMORY D-325)
  visual job (runs in client_side/, in parallel with the other jobs; 15 minutes):
    npm ci → start the browser server (official Playwright image, pinned by
      digest, host networking, 127.0.0.1:3200, start-browser-server.sh as on
      the developer's machine) → wait for its port; container log always
    → print the processor model and whether it has avx2 and avx512f (T-457)
    → npm run test:visual (own build; screenshots compared with the baselines)
    → report and results uploaded on failure, 7 days (RULES §10.4)
  docker job (runs in server_side/, in parallel with the other jobs):
    docker build (proves the production image builds; nothing is pushed)
    → start the container with APP_ENV=production and public test values
    → wait up to 30 s for GET /health (proves the image starts; fails
      with the container log otherwise)
    → build the malware scanner image and start clamd with our clamd.conf and
      one own signature; it must find one harmless text and pass another one;
      without signature files clamd must not start (no real signatures are
      downloaded)
    → check the start and health scripts of the scanner with stand-ins
  Dependabot (.github/dependabot.yml, a separate file, not a job of ci.yml):
    weekly update pull requests (Monday 06:00 Europe/Berlin, 7-day cooldown)
    for uv, npm, GitHub Actions, Docker and Docker Compose; minor and patch
    grouped per ecosystem; its pull requests run ci.yml like any other

deploy.yml — after a successful ci.yml run of a push to main; the e2e job also on a
pull request that changes this workflow, the test stack, the full-stack tests or supabase/:
  e2e job (20 minutes, no GitHub secret, not a required check):
    check out the commit that CI has checked
    → supabase start (output hidden, because it holds keys)
    → docker compose up (docker-compose.full-stack-tests.yml) → alembic upgrade head
    → seed_initial_data (the trial needs a plan)
    → Playwright without mocks: phone, tablet, desktop
    → search the Allure results for secrets → upload them (full-stack-allure-results,
      also when tests fail, 14 days) and the screenshots of failed tests
  migrate job (after e2e; comes with T-377):
    stop the workers (an old one cannot save its cost after a new required column)
    → alembic upgrade head against PRODUCTION_DATABASE_URL, with a lock_timeout (T-377)
    → seed_initial_data against PRODUCTION_DATABASE_URL (inserts only missing rows)
  deploy job (after migrate; comes with T-377):
    call RENDER_DEPLOY_HOOK_API and RENDER_DEPLOY_HOOK_WORKER
    call NETLIFY_BUILD_HOOK
```

**Rules**

- A pull request into `main` can be merged only when the jobs `backend`, `frontend` and `docker` of `ci.yml` are green and the branch is up to date with `main` (branch ruleset `main`, MEMORY D-154). `frontend` stands for `frontend-checks` and `frontend-e2e`: it always runs and is green only if both succeeded (MEMORY D-325). `backend` stands for `backend-checks` and `backend-tests` in the same way, and it also proves that no test was lost and that the coverage is reached (MEMORY D-163). `visual` is not a required check.
- The number of shards stands only in the `matrix` of `ci.yml`; the commands take the total from `strategy.job-total`.
- Nothing is deployed if any check, E2E test or migration fails.
- Because migrations run before the new code starts, every migration must be **backward-compatible** with the currently running version (add first, remove in a later release).
- Allure and Playwright reports are kept as workflow artifacts.
- One Allure report of all backend shards (PowerShell, with the GitHub and Allure command-line tools): `gh run download <run id> --pattern "allure-results-*" --dir allure-shards`, then `allure serve (Get-ChildItem allure-shards -Directory).FullName`. Allure takes several folders at once, so nothing is merged by hand. The report shows fewer results than pytest, with and without shards (MEMORY K-103).
- One Allure report of all mocked E2E shards: the same two commands with `--pattern "e2e-allure-results-*" --dir e2e-allure-shards` and that folder. The full-stack tests: `--name full-stack-allure-results --dir full-stack-allure`, with the run id of `deploy.yml`, then `allure serve full-stack-allure`. After a local run the results are in `client_side/allure-results/e2e` and `client_side/allure-results/full-stack`; each run first deletes the results of the run before.
- The Redis image version in `docker-compose.yml`, `docker-compose.full-stack-tests.yml` and `ci.yml` (`services.redis.image`) is the same; `pinned-versions.test.ts` compares them, and also the Node.js and Supabase CLI versions of both workflows. Dependabot changes only the compose file, so a Redis update changes both files in one pull request (MEMORY D-180).

### 13.4 Health and operations

- `GET /health` returns 200 when the API is running (used by Render and Docker healthchecks). It exposes no data.
- Database backups: nobody makes them for us, neither on a host of our own (MEMORY D-280) nor on the Supabase Free plan. Our own encrypted backup of the database and of the letter files, outside the host, is planned in T-374, before the first real user (§13.5).
- Errors from frontend, API and worker go to Sentry, without personal data except the account id (SECURITY §15). The API starts its reports when the server starts (not in `create_app`), the worker in each child process. Commands and the local MCP server send none. Beat (a container of its own, §12.3), the main process of the worker, and a child that is killed send none either (MEMORY D-380).

### 13.5 Notes and open checks

- **Budget (PRD §12: low budget, free tiers preferred):** use free tiers wherever possible. For now production runs on a host of the developer (MEMORY D-280); the next sentences are about the later step with rented platforms. A paid plan is needed for the API, the worker and Key Value (Render says that its free sizes are not for production). For Supabase production stays on the Free plan (MEMORY D-170): no backups, 500 MB for the database, 1 GB for files and a pause after one week with too little use. The developer accepted these risks; T-374 plans our own backup and a warning (MEMORY D-279). The prices are at the end of this section (T-372).
- **Python version (checked):** Celery 5.7.0 lists Python 3.10–3.14, not 3.15, so the project uses Python 3.14 (MEMORY K-03). Check again when a Celery release lists 3.15.
- **ClamAV:** built as two services, `clamav` and `clamav-updater` (§12.3, MEMORY D-214). Open is the hosting: both need the same volume, and on Render a disk belongs to one service only. The three choices are compared at the end of this section; the developer decides before T-374 (MEMORY K-98).
- **WeasyPrint in Docker:** confirm the exact system packages required by the current WeasyPrint version on the chosen slim base image.
- **Stripe payment methods:** the documentation allows PayPal and SEPA direct debit for subscriptions in Germany (MEMORY K-16), and both were paid in the sandbox on 2027-01-02. For the live mode, PayPal needs an approval, and a subscription must not be canceled after the last failed try (MEMORY D-283, T-382).
- **Supabase MFA for admins:** confirm how the MFA assurance level (aal2) is read from the JWT in current Supabase docs.
- **Push on iPhone/iPad:** web push on iOS works only for PWAs added to the home screen; confirm current iOS/Safari requirements.
- **Save dialog:** confirm current browser support of the File System Access API (`showSaveFilePicker`).
- **Mailjet:** data in Frankfurt and Belgium, at most 15 MB for the whole request after Base64, 200 emails per day on the free plan (MEMORY K-11, K-17). Open: the sending domain (SPF, DKIM, DMARC, T-269). Supabase Auth emails use Mailjet through Supabase's custom SMTP settings.
- **Signup verification code (K-05):** done; the "Confirm signup" template sends the 6-digit `{{ .Token }}`, and the backend checks it with `POST /auth/v1/verify` (T-072, MEMORY D-173). Open: the production email rate limit (K-47) and protection against code guessing (K-48).
- **E2E verification codes:** done; they come from the local Mailpit (MEMORY K-06).
- **Retention after account deletion:** email, name and date of birth are kept for the period of SECURITY §16.4 (MEMORY D-381); the legal basis must be stated in the Datenschutzerklärung. Open before the launch: one question for a lawyer or tax adviser (MEMORY K-34).
- **Crawling:** respect robots.txt and each site's terms of use (result for each seed site: RAG §3.2); JavaScript-heavy pages may not be crawlable (PDF upload and text blocks remain available).
- **Regions:** Render has the region Frankfurt, Sentry stores in Frankfurt, Supabase may use any EU region (MEMORY D-054, K-10).
- **Supabase JWT:** decided: public keys from the JWKS endpoint (MEMORY D-053); claim names still open (K-04).
- **Local Supabase (K-39):** done; the first run of the `e2e` job in `deploy.yml` confirms `host.docker.internal` on Linux (MEMORY K-39).
- **Deploy hooks and disabling auto-deploy:** Render has both in the settings of a service. On Netlify "Stopped builds" also stops the build hooks; an ignore command that always ends with 0 stops only the builds of a push (MEMORY K-12, T-376).
- **Tool calling on Vertex AI:** confirm that the chosen Gemini and Claude models on Vertex AI support function calling (authority recognition is text-only, RAG §7.9; the chat is text-only), and how tool definitions are passed in the current SDK (MEMORY K-23). Proven for Gemini with the authority recognition on 2026-12-27; still open for Claude.
- **MCP SDK:** done (MEMORY K-24, D-277). Before each update of `mcp`, read its changes and check three things: the default parts that `server.middleware.clear()` removes, the Streamable HTTP manager, and that no new method keeps a request open.
- **MCP clients and access tokens:** done (MEMORY K-25): most clients can send a fixed bearer token, but not every one. The README names the supported clients (T-300).

**Hosting: three choices (T-372, read on 2026-12-31). For now production runs on a host of the developer (MEMORY D-280); choice B is the next step when people use the app regularly (MEMORY D-279, K-98).** The memory is measured (MEMORY D-214, K-98, K-113): API about 600 MiB, worker about 2.2 GB, `clamav` 1,344 MiB, `clamav-updater` 823 MiB, one container with both 1,624 MiB. Sources: [Render prices](https://render.com/pricing), [Render disks](https://render.com/docs/disks), [Render projects](https://render.com/docs/projects), [Hetzner CPX](https://www.hetzner.com/cloud/regular-performance/), [Hetzner CX](https://www.hetzner.com/cloud/cost-optimized/), [netcup](https://www.netcup.com/de/server/vps), [ClamAV memory](https://docs.clamav.net/manual/Installing/Docker.html).

| | A: everything on Render | B: one EU host with Compose | C: Render, scanner on another EU host |
|---|---|---|---|
| Parts and size | API 2 GB (25 $), worker 4 GB (85 $), Key Value 256 MB (10 $), one scanner container 2 GB (25 $) or 4 GB (85 $), disk 0.25 $ per GB | API, worker, Redis and both scanner services on one server with 8 GB; the measured peaks together are about 4.8 GiB, without Redis and the system | API 2 GB (25 $), worker 4 GB (85 $), Key Value 256 MB (10 $); both scanner services on a server with 4 GB |
| Price per month, without the workspace plan | 145 $ plus disk; 205 $ plus disk with the memory that ClamAV asks for (at least 3 GiB) | netcup VPS 1000 G12.5 (4 vCPU, 8 GB) 16.68 €, with 19 % VAT; or Hetzner CPX32 (4 vCPU, 8 GB) in Nuremberg 35.99 €, without VAT | 120 $ plus netcup VPS 500 G12.5 (4 GB) 9.50 €, with 19 % VAT; or Hetzner CPX22 (4 GB) in Nuremberg 19.99 €, without VAT |
| Workspace plan of Render | Pro, 25 $ | None | Pro, 25 $ |
| The developer looks after | Almost nothing; the memory of the scanner | The server: updates, firewall, TLS, restarts, monitoring, deploys | A small server and the protected connection to it |
| Security (MEMORY D-214) | The part that reads hostile files has internet, and by default it reaches every service of the workspace in the region. A border around an environment does not help, because worker, scanner and Key Value must reach each other. Needed: a password for internal connections of Key Value | The two networks of D-214 stay as they are built. Check them again on the Linux server. The secrets of the app are on a server that we look after | The scanner reaches nothing of ours, but letters travel over the internet to a second provider. clamd needs an encrypted connection with a login in front of it |
| Changes in the tasks | T-375: one scanner service with a disk, new start script for both programs | T-375 becomes the server; T-377 deploys with SSH instead of the Render hooks; T-374 can use the direct connection when the server has IPv6; T-376 stays | T-375: a second host and the protected connection; T-377: a second deploy |

- Workspace plan of Render: Hobby (0 $) is described for personal projects and prototypes, Pro (25 $) for teams with production apps. The price page does not forbid production on Hobby, but we plan with Pro. The size of each service is paid on top of both.
- Hetzner, line CX: CX33 (4 vCPU, 8 GB) costs 8.99 € with IPv4, without VAT. Hetzner writes that the number of these servers is limited, and on the day of reading it could not be ordered.
- Hetzner, line CPX: Finland is cheaper than Germany: CPX32 30.49 € instead of 35.99 €, CPX22 16.99 € instead of 19.99 €.
- The page of Hetzner without a login showed every cloud plan as "currently unavailable", also CPX. netcup showed an order button. So the sums use netcup; check Hetzner in the account before the decision.
- netcup prints two prices for each plan. The one with VAT (16.68 € and 9.50 €) is used here. The lower one (14.50 € and 8.26 €) stands at the term of 12 months and fits the discount of 13 % that the page names for it. The region is chosen at the order: Nuremberg or Vienna, not "Manassas/USA" or Singapore.
- This table does not count a second worker for the letters (T-219). It needs more memory in every choice.
- **Recommendation, not a decision: B, with Hetzner when a plan can be ordered there, else with netcup.** It keeps the separation of D-214, holds all data of the server in the EU and costs the least. The price for it is the care of a server. Who does not want that takes A with 4 GB for the scanner.

**Smallest sensible launch, per month** (netcup with 19 % VAT; Hetzner and Mailjet without VAT; Render and Supabase add taxes where the law asks for it; the price pages of Netlify, Sentry and Stripe do not say it). Dollars and euros are not added together.

| Fixed | A | B (netcup) | C (netcup) |
|---|---|---|---|
| Render workspace Pro | 25 $ | – | 25 $ |
| API, 2 GB | 25 $ | – | 25 $ |
| Worker, 4 GB | 85 $ | – | 85 $ |
| Key Value, 256 MB | 10 $ | – | 10 $ |
| Scanner on Render | 25 $ (2 GB) or 85 $ (4 GB), plus 0.25 $ per GB of disk | – | – |
| Server | – | 16.68 € (8 GB) | 9.50 € (4 GB) |
| Supabase Free (MEMORY D-170) | 0 $ | 0 $ | 0 $ |
| Netlify Personal | 9 $ | 9 $ | 9 $ |
| Sentry Developer, Mailjet Free | 0 | 0 | 0 |
| **Sum** | **179 $ or 239 $, plus disk** | **9 $ + 16.68 €** | **154 $ + 9.50 €** |
| Optional: Supabase Pro, 25 $ more | 204 $ or 264 $, plus disk | 34 $ + 16.68 € | 179 $ + 9.50 € |

The calculation:

- A: 25 + 25 + 85 + 10 + 25 + 0 + 9 = 179 $; with 4 GB for the scanner 25 + 25 + 85 + 10 + 85 + 0 + 9 = 239 $.
- B: 0 + 9 = 9 $, and 16.68 € for the server. With Hetzner CPX32 it is 35.99 € (Nuremberg) or 30.49 € (Finland) in place of 16.68 €, without VAT.
- C: 25 + 25 + 85 + 10 + 0 + 9 = 154 $, and 9.50 € for the server. With Hetzner CPX22 it is 19.99 € or 16.99 € in place of 9.50 €, without VAT.

Not in the sums: the domain, and the space for our own backup (T-374).

Costs per use: Google models (MEMORY D-339); Stripe 1.5 % + 0.25 € for a standard EEA card, 0.35 € for SEPA direct debit, 0.2 % + 0.10 € plus the fee of PayPal for PayPal, and 0.7 % of the subscriptions for Billing; Render 0.15 $ per GB of traffic over 25 GB with Pro (over 5 GB with Hobby). Supabase Free has 5 GB of traffic and no paid extra; with Pro 0.0213 $ per GB of files over 100 GB and 0.09 $ per GB of traffic over 250 GB.

## 14. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-18 | 0.1 | First draft |
| 2026-11-19 | 0.2 | Rewritten from developer decisions: feature modules, Celery + Redis, polling, testing strategy, CI/CD, code quality; separate test database |
| 2026-11-19 | 0.3 | Aligned with PRD 0.2: implementation priority, budget note, lock only after successful PDF, admin transaction and user views, suggested reply content in explanation, German-only PDF, source edit/delete and user deletion flows, change log |
| 2026-11-19 | 0.4 | Added "asynchronous by default" principle; Celery tasks run async services through an `asyncio.run` wrapper |
| 2026-11-19 | 0.5 | Replaced `asyncio.run` wrapper with a per-worker-process event loop thread (verified: no native async in Celery 5.6; `asyncio.run` breaks with running loops and forked workers); Python 3.15 compatibility note |
| 2026-11-19 | 0.6 | Aligned with PRD 0.3 (full scope): removed MVP/Should/Later split and implementation priority section; added `billing` and `notifications` features, Stripe Checkout/Portal/webhooks, Web Push with PWA, email reminders with user settings, URL crawling with scheduled re-crawl, LLM fallback models, account deletion, fake integrations, extended tests and configuration |
| 2026-11-19 | 0.7 | Developer decisions: Stripe-hosted pages, one global re-crawl interval, user-chosen reminder days (default 7/3/1), Mailjet (also as Supabase SMTP), pywebpush, trafilatura, admin chooses per-authority or total limits; registration flow with normalised duplicate check, verification code, trial after profile completion, soft deletion and reactivation |
| 2026-11-19 | 0.8 | Aligned with PRD 0.5: new reply flow (Bengali preview, reply chat, German letter as PDF preview only, single draft, lock on download or email, email delivery); deadline correction; admin role via command with mandatory 2FA; calendar-month limits, read-only after trial, price change only for new subscribers, Stripe invoices; complete Docker section (multi-stage slim image, commands, compose services, healthchecks); Beat embedded in the worker (one instance); complete CI/CD (jobs, secrets, migrations before deploy, deploy hooks, auto-deploy off); E2E with real Supabase Auth/Storage and Stripe test mode; `/health`; Supabase backups |
| 2026-11-19 | 0.9 | Aligned with DATA_MODEL 0.1: admin user overview includes customer number, email and name; `IDENTITY_HASH_KEY`; initial data created by admin in the admin panel |
| 2026-11-19 | 0.10 | Seed data (DATA_MODEL §10): `seed/initial_data.yaml`, `seed_initial_data` command after migrations locally and in CI; `recrawl_due_sources` hourly and picks up seeded sources; `create_missing_stripe_prices` task |
| 2026-11-19 | 0.11 | Aligned with DATA_MODEL 0.3: letter status `processing` with step; admin audit log; ingestion token costs; encryption key versions with `ENCRYPTION_KEYS`, `ENCRYPTION_KEY_CURRENT_VERSION` and re-encryption task |
| 2026-11-19 | 0.12 | Aligned with SECURITY 0.1: encryption and download-token modules, files encrypted in storage and streamed by the backend (no signed URLs), ClamAV scan step, placeholders for profile data in the German letter, data export and retention jobs (§7.10), new configuration values, pip-audit, npm audit and Dependabot, `/docs` disabled in production |
| 2026-11-19 | 0.13 | Registration matching a purged identity creates a new account without trial |
| 2026-11-19 | 0.14 | Reminder content is generic (SECURITY §14a) |
| 2026-11-19 | 0.15 | Aligned with RAG 0.1: Gemini and Claude on Vertex AI (EU), `text-multilingual-embedding-002`, pypdf, Google Cloud and RAG configuration values, re-index and evaluation commands |
| 2026-11-19 | 0.16 | Aligned with RAG 0.2: pypdfium2 for PDF letters, extended letter reading, fallback also on invalid output, chat history and message length settings, template parts of the German letter |
| 2026-11-19 | 0.17 | Aligned with DESIGN 0.1: Problem Details error handlers, letter retry and failed transactions, reactivation returns to `verified` |
| 2026-11-19 | 0.18 | Aligned with DESIGN 0.2: `MAX_UPLOAD_REQUEST_MB`, service worker without API caching, letter deletion during processing |
| 2026-11-20 | 0.19 | Aligned with RULES 0.1: pytest-cov, allure-pytest, allure-playwright, Vitest coverage, pre-commit framework, Ruff docstring checks, coverage thresholds in CI |
| 2026-11-20 | 0.20 | Aligned with RULES 0.2: openapi-typescript and `export_openapi_schema` command |
| 2026-11-20 | 0.21 | Tech stack: pydantic-settings, asyncpg, redis client, python-multipart, PyJWT (developer approval) |
| 2026-11-21 | 0.22 | LLM tool calling and MCP (PRD 0.14): principles 9–10; tech stack (tool calling, MCP SDK); `tool_registry.py`, `integrations/llm/tools.py` and `tool_calling.py`, `tools.py` per feature, `mcp_access` feature, `mcp_server/`; tools per feature; layers for tools and MCP; flow 7.1 with authority recognition, unsupported authority, per-authority limit after recognition and authority change; chat with tools (7.2); new flows 7.11 (tool-calling loop) and 7.12 (MCP server); external services, testing (unit, API, task, MCP tests, E2E 13–14, evaluation), `LLM_MAX_TOOL_ROUNDS`, open checks |
| 2026-11-21 | 0.23 | Aligned with DATA_MODEL 0.10: `llm_tool_calls` log and `purge_old_tool_calls` job, token round numbers, optional expiry of MCP access tokens, authorities' other names. |
| 2026-11-21 | 0.24 | Aligned with SECURITY 0.7: MCP `Origin` check (403), stdio not in production, `RATE_LIMIT_MCP_PER_MINUTE_TOKEN`, `RATE_LIMIT_MCP_PER_DAY_TOKEN`, `TOOL_SEARCH_QUERY_MAX_CHARACTERS` |
| 2026-11-21 | 0.25 | Aligned with RAG 0.3: authority recognition as its own text-only call with a low-confidence check by the user (§7.1), `TOOL_SEARCH_RESULTS_LIMIT`, `PROMPT_VERSION_AUTHORITY_RECOGNITION` |
| 2026-11-21 | 0.26 | Aligned with DESIGN 0.4: authority change also for a letter failed with `authority_not_supported` (§7.1 step 10) |
| 2026-11-21 | 0.27 | Aligned with RULES 0.4: command `run_mcp_server_local` (was `run_mcp_server_stdio`), caller `mcp_local`; tools marked `public` or `user_scoped` in `tool_registry.py` |
| 2026-11-21 | 0.28 | Aligned with MEMORY 0.4: tool-calling check in §13.5 without images (recognition is text-only), link to K-23 |
| 2026-11-21 | 0.29 | Final review: total limit at upload only for plans with a total limit (§7.1 step 3); MCP query tokens recorded as `mcp_query`; `PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC`; the assistant's settings and `.mcp.json` in the repository layout |
| 2026-11-22 | 0.30 | §2 and §12: the AI coding assistant's configuration and `.mcp.json` removed from the repository layout; they stay local (MEMORY D-036) |
| 2026-11-22 | 0.31 | §7.12: neutral example of an external AI client; change log 0.29 reworded (MEMORY D-101) |
| 2026-11-22 | 0.32 | §3.1, §12.2, §13.5: Python 3.14, because Celery does not support 3.15 yet (MEMORY K-03) |
| 2026-11-22 | 0.33 | References to the API design document changed to `API_DESIGN.md` and `API_DESIGN §` (MEMORY D-105) |
| 2026-11-22 | 0.34 | §2: `.pre-commit-config.yaml` in the repository layout (MEMORY D-106) |
| 2026-11-23 | 0.35 | §3.2: Node.js 26 runtime; test packages `@testing-library/dom`, `jsdom`, `@vitejs/plugin-react` (developer approval, MEMORY D-107) |
| 2026-11-23 | 0.36 | §4.1: core/security_headers.py added (MEMORY D-111) |
| 2026-11-23 | 0.37 | §11.1: format of CORS_ALLOWED_ORIGINS (MEMORY D-112) |
| 2026-11-23 | 0.38 | §4.1: core/request_size_limit.py added (MEMORY D-113) |
| 2026-11-23 | 0.39 | §4.1: core/pagination.py added (MEMORY D-114) |
| 2026-11-25 | 0.40 | §3.1, §11, §13: Supabase in any EU region, production in the same region as Render (MEMORY D-037); Session pooler for the local `DATABASE_URL` (MEMORY D-038); `SUPABASE_SERVICE_ROLE_KEY` renamed to `SUPABASE_SECRET_KEY` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` to `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, also the GitHub secrets (MEMORY D-052); token verification with JWKS public keys, `SUPABASE_JWT_SECRET` and `DEVELOPMENT_SUPABASE_JWT_SECRET` removed (MEMORY D-053) |
| 2026-11-26 | 0.41 | §2, §3.3, §9.2, §9.3, §11, §12, §13.2, §13.3, §13.5: local Supabase with two databases for development and tests, one cloud project for production (MEMORY D-039); CI with the Supabase database container, no Supabase secrets in CI (MEMORY D-116); Supabase CLI with Scoop (MEMORY D-117); §13.1, §13.5: Supabase and Render each in any EU region (MEMORY D-054) |
| 2026-11-26 | 0.42 | §12.1, §12.3, §13.5: results of K-39 (`host.docker.internal`, firewall rule for the local Supabase ports) |
| 2026-11-28 | 0.43 | §9.2: tables emptied before each test with `TRUNCATE` in the `test_database_session` fixture; migrations once per test run; the TestDB is at `head` between two tests (T-039) |
| 2026-11-29 | 0.44 | §11: format of `ENCRYPTION_KEYS` (`version:base64 key`, versions 1–255, 32-byte keys); both encryption settings required (T-042, MEMORY D-121) |
| 2026-11-29 | 0.45 | §7.8: full name normalisation rule (accents removed, hyphen → space, apostrophes removed; MEMORY D-123); only the HMAC `identity_hash` is stored, not separate normalised columns (T-044, MEMORY D-042) |
| 2026-11-29 | 0.46 | §11.1: format and rules of `IDENTITY_HASH_KEY` (T-045, MEMORY D-124) |
| 2026-11-29 | 0.47 | §3.1: package `tzdata` for the Europe/Berlin time zone data; §4.1: `core/date_and_time.py` added (T-046, MEMORY D-125) |
| 2026-12-01 | 0.48 | Header: pointers to UI_DESIGN.md and SCREENS.md; §3.2: styling with shadcn/ui components, Base UI primitives and lucide icons, desktop-first responsive design (MEMORY D-130, D-132); §6: routes of SCREENS §1 named (landing page, letter history, complete-profile, notifications, admin mcp-tokens and audit-log, account-deleted) and pointer to SCREENS.md; §11.1: `FRONTEND_BASE_URL` also gives the frame-ancestors value of inline downloads (SECURITY §12, MEMORY D-059) |
| 2026-12-01 | 0.49 | §3.2: packages of the shadcn/ui components named: `@base-ui/react`, `class-variance-authority`, `cn`, `lucide-react`; setup without `init` (T-048, MEMORY D-135) |
| 2026-12-01 | 0.50 | §3.2: next-intl without i18n routing, UI language in the cookie `NEXT_LOCALE`; §6: folder `i18n/` added (T-049, MEMORY D-136) |
| 2026-12-01 | 0.51 | §6: `i18n/locale-cookie-action.ts` added; §9.3: unit tests also cover the language switch and the message key check (T-050, MEMORY D-139) |
| 2026-12-01 | 0.52 | §6: `lib/QueryProvider.tsx` added next to `lib/query-client.ts` (T-051, MEMORY D-141) |
| 2026-12-01 | 0.53 | §6: `lib/api/useApiErrorText.ts` added (T-053, MEMORY D-143) |
| 2026-12-02 | 0.54 | §6: `lib/AuthSessionProvider.tsx` added; rule: the access token comes from `getAccessToken()` per call (T-056, MEMORY D-146) |
| 2026-12-02 | 0.55 | §6: `lib/usePollingQuery.ts` added; polling rule: active statuses `queued`, `pending`, `processing`, no polling after a failed fetch or in a hidden tab; §11.2: `NEXT_PUBLIC_POLL_INTERVAL_MS` is required, 1000–60000 ms (T-057, MEMORY D-147) |
| 2026-12-02 | 0.56 | §6: icon files in `app/` (`icon.svg`, `icon.tsx`, `apple-icon.tsx`, `icons/`) and `lib/brand/app-mark.tsx` added; `public/icons/` removed, `public/` keeps `service-worker.js`; rule: app icons drawn in code (T-058, MEMORY D-148) |
| 2026-12-02 | 0.57 | §6: `lib/ServiceWorkerRegistration.tsx` added; service worker rule: only `push` and `notificationclick` (plus `install`, `activate`), no `fetch` handler, registered on every page, update at once (T-059, MEMORY D-149) |
| 2026-12-02 | 0.58 | §6: `lib/development-file-watch.ts` added; §11.2: `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS` (set only by Docker Compose); §12.2: client image `node:26.14.0-trixie-slim`, only the package files and `npm ci`, non-root user `node`; §12.3: `client` row with polling, port on `127.0.0.1`, anonymous volumes, `init`, healthy `server`, healthcheck, and the browser addresses; §12.4: polling note and `--build -V` after package changes (T-060, MEMORY D-126) |
| 2026-12-03 | 0.59 | §13.3: `ci.yml` runs on pull requests to `main` and pushes to `main`; `uv sync --locked` instead of `--frozen` (T-062, MEMORY D-127) |
| 2026-12-03 | 0.60 | §9.2: CI stores the Allure results, not a report; §13.3: one pytest run for all backend tests after `supabase db start` and the TestDB, coverage ≥ 80 %; Allure results uploaded also when tests fail, kept 14 days (T-063, MEMORY D-128) |
| 2026-12-03 | 0.61 | §3.1: pip-audit as dev dependency; §13.3: pip-audit checks all packages of `uv.lock` and fails on any known vulnerability (T-064, MEMORY D-129) |
| 2026-12-03 | 0.62 | §13.3: frontend job generates the Next.js route types (`next typegen`) before `tsc --noEmit`; Vitest with coverage ≥ 70 % (T-065, MEMORY D-150) |
| 2026-12-03 | 0.63 | §10: the API types check compares `openapi.json` and `schema.d.ts`; §13.3: `next build` needs no `NEXT_PUBLIC_*` values, and the frontend job installs the backend packages (`uv sync --locked`) for the OpenAPI export (T-066, MEMORY D-151) |
| 2026-12-03 | 0.64 | §13.3: the docker job builds the server image without pushing it and smoke tests `GET /health` with `APP_ENV=production` and public test values (T-067, MEMORY D-152) |
| 2026-12-03 | 0.65 | §13.3: Dependabot moved below the jobs, because it is not a job; adds Docker Compose, Monday 06:00 Europe/Berlin, a 7-day cooldown and grouped minor and patch updates (T-068, MEMORY D-153) |
| 2026-12-03 | 0.66 | §13.3: a pull request into `main` merges only when `backend`, `frontend` and `docker` are green and the branch is up to date (T-069, MEMORY D-154) |
| 2026-12-04 | 0.67 | §3.2: ESLint 10 with exact versions; TypeScript stays on 5.x (T-395, MEMORY D-155) |
| 2026-12-04 | 0.68 | §13.5: signup verification code checked; open checks K-47 and K-48 (T-072, MEMORY D-173) |
| 2026-12-05 | 0.69 | §3.1: PyJWT row with ES256 only and exact `iss`; httpx also fetches the JWKS keys and is a main dependency; §11.1: `SUPABASE_URL` without a path, required, with a reference to README "Local development"; new required setting `SUPABASE_JWT_ISSUER` (T-075, MEMORY D-176) |
| 2026-12-06 | 0.70 | §4.1: `core/dependencies.py` also has `get_active_user` and `get_plan_user` (T-077, MEMORY D-178) |
| 2026-12-09 | 0.71 | §9.2: Redis tests on a real Redis (database 1 to 15 from `TEST_REDIS_URL`, two guards against emptying database 0), rate limiter rules tested with an in-memory store; §11.1: `REDIS_URL` required with its form, new `TEST_REDIS_URL`; §13.3: Redis service container in the backend job and the rule that the Redis version is equal in compose and CI (T-079, MEMORY D-180) |
| 2026-12-09 | 0.72 | Module tree: `rate_limit_groups.py`, `client_ip_address.py`, `general_rate_limit_middleware.py` and the rate limit checks in `dependencies.py`; §9.2: an in-memory counter store for every test; §11.1: defaults of the six `RATE_LIMIT_*` settings, new `TRUSTED_PROXY_COUNT` and `RATE_LIMIT_IP_HASH_KEY`; §12.2: `--no-proxy-headers` for the API (T-080, MEMORY D-181) |
| 2026-12-10 | 0.73 | Module tree: `integrations/authentication/` with `base.py`, `fake.py` and `supabase.py` (T-082) (T-081, MEMORY D-182) |
| 2026-12-10 | 0.74 | §11.1: `SUPABASE_SECRET_KEY` required with the prefix `sb_secret_`; new required setting `SUPABASE_PUBLISHABLE_KEY` with the prefix `sb_publishable_` (T-082, MEMORY D-183) |
| 2026-12-11 | 0.75 | §7.8: the 409 match covers an account that is not deleted or purged (registered, verified or active) and an email used by another account, as API_DESIGN §4.2 (T-084, MEMORY D-186) |
| 2026-12-11 | 0.76 | Module tree: `integrations/leaked_passwords/` with `base.py`, `fake.py` and `have_i_been_pwned.py`; §8: row for Have I Been Pwned (T-390, MEMORY D-188) |
| 2026-12-11 | 0.77 | §7.8: a hyphen and a period become a space in the name normalisation (T-085, MEMORY D-189) |
| 2026-12-11 | 0.78 | Module tree: `email_rate_limit_identifier.py`; §11.1: new setting `RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL` (5), `RATE_LIMIT_IP_HASH_KEY` also for the email identifier (T-398, MEMORY D-191) |
| 2026-12-12 | 0.79 | §11.1: new setting `RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL` (3), `RATE_LIMIT_IP_HASH_KEY` also for the email identifier of the signup code resend (T-087, MEMORY D-192) |
| 2026-12-12 | 0.80 | §11.1: new setting `RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL` (3), `RATE_LIMIT_IP_HASH_KEY` also for the email identifier of the password reset request (T-088, MEMORY D-193) |
| 2026-12-13 | 0.81 | §11.1: new required setting `REACTIVATION_CODE_HASH_KEY` (T-399, MEMORY D-196) |
| 2026-12-15 | 0.82 | §5 tree: `app/initial_data_seed.py` and `seed/initial_data.toml` (TOML instead of YAML) (T-116, MEMORY D-210) |
| 2026-12-15 | 0.83 | §3.2: `@hookform/resolvers` named in the Forms row; §6: `app/(auth)/layout.tsx`, `app/(auth)/register/`, `features/users/` and `lib/berlin-date.ts` added (T-097, MEMORY D-230) |
| 2026-12-16 | 0.84 | §6: `app/(user)/layout.tsx` with the route guard; a session end loads the login page as a new page (T-104, MEMORY D-237); auth layout passes pages through, AuthFrame (D-237) |
| 2026-12-17 | 0.85 | §6: `features/profile/` (profile completion form) and `lib/german-date.ts` in the tree; rule: mutations use `networkMode: "always"` (T-105, MEMORY D-238) |
| 2026-12-17 | 0.86 | §6: shared personal data rules in features/users, profile page in features/profile (T-106, MEMORY D-240) |
| 2026-12-18 | 0.87 | §4: new feature `cases`; `users` without reference numbers; `letters` with header versions, translation, letter chat and composed letters; §7.1: header saved as version 1, step `translating`, Confirm and Edit; §7.2: recipient and reference block from the current header, composed letters; §11.1: new required setting `CASE_REFERENCE_HASH_KEY` (MEMORY D-250–D-256) |
| 2026-12-18 | 0.88 | Header: pointer to DESIGN_HANDOFF.md (MEMORY D-241) |
| 2026-12-18 | 0.89 | §11.1: `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` renamed to `TASK_QUEUE_REDIS_URL` and `TASK_RESULT_REDIS_URL` (required, Redis form, secret; local databases 1 and 2); the app refuses to start when one of Celery's own URL variables is set; `TEST_REDIS_URL` must not equal them (MEMORY D-270) |
| 2026-12-18 | 0.90 | §3.2: `cn` is set up with the Design System tokens in `lib/class-name-merge.ts`; an ESLint `no-restricted-syntax` rule allows the package only there (T-424, MEMORY D-246) |
| 2026-12-19 | 0.91 | §3.2 E2E row with axe; §6 `playwright.config.ts`; §9.1, §9.3 E2E in two stages (mocked services now, full stack in T-358); §13.3 Playwright steps in the `frontend` job (T-427, MEMORY D-158) |
| 2026-12-19 | 0.92 | §6: `app/admin/layout.tsx` and the contents of `features/admin/` (T-117, MEMORY D-293) |
| 2026-12-20 | 0.93 | §3.2: error monitoring with `@sentry/react`, browser only, off while `NEXT_PUBLIC_SENTRY_DSN` is empty; §6: `instrumentation-client.ts` and `lib/sentry/` (T-369, MEMORY D-302) |
| 2026-12-21 | 0.94 | §12.2: client image `node:26.15.0-trixie-slim` (MEMORY D-159) |
| 2026-12-21 | 0.95 | §3.2 visual regression row; §6 `tests/visual/` and `playwright.visual.config.ts`; §9.1 visual row, §9.3 visual regression tests; §13.3 new `visual` job (T-450, MEMORY D-309) |
| 2026-12-22 | 0.96 | §6, §9.3, §13.3: `start-browser-server.sh` starts the browser of the visual tests with `--disable-partial-raster`, the same locally and in CI (T-452, MEMORY D-318) |
| 2026-12-22 | 0.97 | §13.3: the `visual` job prints the browser container log after a successful start too (T-455, MEMORY D-319) |
| 2026-12-22 | 0.98 | §9.3: 70 visual tests with 232 baselines, new state "account error" (T-444, MEMORY D-322) |
| 2026-12-22 | 0.99 | §9.3: 82 visual tests with 256 baselines, three new states of `/profile` (T-456, MEMORY D-323); the browser clock stands on a fixed day since T-454, it does not stop at the test start |
| 2026-12-22 | 1.00 | §13.3: the `frontend` job has 15 minutes, its E2E tests run with the default 2 workers (MEMORY D-323) |
| 2026-12-23 | 1.01 | §9.3: 90 visual tests with 272 baselines, two new states of the admin gate (T-449, MEMORY D-324) |
| 2026-12-23 | 1.02 | §9.1, §13.3: the `frontend` job is split into `frontend-checks`, `frontend-e2e` (3 shards) and the last job `frontend`, which stays the required check (MEMORY D-325) |
| 2026-12-23 | 1.03 | §1 principle 8: the Celery version is 5.7.0; it still has no native async tasks (T-121, MEMORY D-271) |
| 2026-12-23 | 1.04 | §12.2, §12.3, §13.1: the real worker command and the Compose service `worker`; §4.1: `worker/worker_logging.py` (T-124, T-125, MEMORY D-272) |
| 2026-12-23 | 1.05 | §4.1: folder `scripts/` with `update_task_progress.py`; §10, §13.3: the `backend` job checks the progress view `docs/TASK.md` (MEMORY D-160) |
| 2026-12-23 | 1.06 | §7.9: the steps of one task start, lock, crashes and limits; §4.1: `core/background_work.py`, `worker/background_tasks.py`; §5 row "tasks"; §8, §11.1: task results are ignored; §9.2: the example of background work (T-126, T-127, MEMORY D-273) |
| 2026-12-23 | 1.07 | §7.9: the job for stuck background work; §4.1: `TASK_MODULES` in `celery_app.py`, `restart_stuck_background_work` in `maintenance_tasks.py` (T-389, MEMORY D-274) |
| 2026-12-23 | 1.08 | §7.7: the checks of `get_current_user` in their order, with the second factor of users with 2FA; §9.2: `auth.mfa_factors` in the TestDB (T-432, MEMORY D-211) |
| 2026-12-23 | 1.09 | §4.1: `core/file_storage.py` and the package `integrations/storage/`; §8: data exports in Supabase Storage; §11.1: the four `STORAGE_BUCKET_` values removed, the names are an enum; §12.4: how a local Supabase gets the buckets (T-128 – T-131, MEMORY D-212); §13.3: the `backend` job reserves the database ports (MEMORY K-93) |
| 2026-12-23 | 1.10 | §1: the PDF check of an upload runs in the API in a thread; §3.1: pypdf also checks uploads; §4.1: `core/uploaded_file_checks.py` and `core/pdf_checks.py` (T-132, T-133, MEMORY D-213) |
| 2026-12-23 | 1.11 | The malware scanner as two services with their own networks, no longer in the worker image: §3.1, §4.1, §11.1 (`MALWARE_SCANNER_HOST`, `MALWARE_SCANNER_PORT` replace `CLAMAV_DATABASE_DIRECTORY`), §12.2, §12.3, §13.3, §13.5 (T-136 – T-138, MEMORY D-214) |
| 2026-12-23 | 1.12 | §4.1, §4.3: feature `downloads`, `core/download_path.py` and `core/redis_client.py`; §11.1: `DOWNLOAD_TOKEN_TTL_SECONDS` removed, the 15 minutes are a constant (T-139, T-140, MEMORY D-215) |
| 2026-12-24 | 1.13 | §4.1: `integrations/llm/prompt_files.py` and `prompt_building.py`; §8: the fake LLM provider gives the answers of the test; §11.1: `PROMPT_VERSION_TRANSLATION` and `PROMPT_VERSION_EXPLANATION_CHAT` new, the setting of the reply chat is now `PROMPT_VERSION_REPLY_CHAT_ANSWER`, and when a prompt version setting is added (T-147, T-148, T-154, T-155, MEMORY D-075) |
| 2026-12-24 | 1.14 | §7.11: the Celery task, not the service, takes the tools of a step from `tool_registry.py`, and why; `run_tool` checks scope and input before the handler; tool definitions stay in the last round; §4.1, §5: `base.py`, `prompt_building.py`, `tools.py` and `tool_registry.py`; §8: the fake can ask for tools (T-159, T-160, T-163, T-164, MEMORY D-076) |
| 2026-12-24 | 1.15 | §11.1: `LLM_PROVIDER`, `LLM_MODEL_VISION`, `LLM_MODEL_TEXT` and `LLM_TIMEOUT_SECONDS` (default 60) exist in the code and are optional until T-149; `fake` is refused in production; §8: authority recognition uses the text model, not the vision model (T-152, MEMORY D-071, D-077) |
| 2026-12-24 | 1.16 | §3.1: new package pgvector (Python); §4.2: `source_count_service.py` of `knowledge`, without an import circle to `authorities`; §11.1: `EMBEDDING_DIMENSION` is no setting any more, the 768 is a constant in the code (T-167, T-168, MEMORY D-218) |
| 2026-12-24 | 1.17 | §4.1: `core/public_web_address.py`; §4.2: `application_settings_service.py` of `knowledge`; §7.3: when a source can be changed and deleted, one transaction, and what the worker checks before it saves (T-171, T-172, T-174, MEMORY D-219) |
| 2026-12-24 | 1.18 | §7.3: the order of a PDF upload, and stored files are deleted after the commit (T-173, MEMORY D-220) |
| 2026-12-24 | 1.19 | §4.1: package `integrations/crawler/`; §8: row "Official websites"; §11.1: `CRAWLER_USER_AGENT` and `CRAWLER_TIMEOUT_SECONDS` are optional (T-175, T-176, MEMORY D-221) |
| 2026-12-24 | 1.20 | §13.3: the `visual` job prints the processor model, `avx2` and `avx512f` before the tests (T-457, MEMORY K-81) |
| 2026-12-24 | 1.21 | §3.1, §7.3: our own reader on lxml instead of trafilatura; §4.2: the modules from a page to its chunks; §11.1: the three chunk settings are optional and are checked at the start (T-177, T-179 – T-181, MEMORY D-078) |
| 2026-12-25 | 1.22 | §7.6, §12.2: trial in the transaction of the completed profile, command `start_missing_trials`, time of `expire_trials`, read-only does not wait for the job, how the limits are checked; §4.3, §7.6, §9.2: `send_trial_ending_emails` belongs to T-314 (T-205 – T-208, MEMORY D-224) |
| 2026-12-25 | 1.23 | §7.1: new order of the upload (access before the body, rows before files, clean-up after a failure); §12.3: the folder `server_side/seed` is shared with the `server` container (T-215 – T-218, MEMORY D-225) |
| 2026-12-25 | 1.24 | §4.1: `core/upload_places.py`; §4.2: `billing/overview_service.py`, without an import circle to `transactions`; §7.1: upload place and time for the body (T-209, MEMORY D-226) |
| 2026-12-26 | 1.25 | §7.1: the key of an upload, looked for before the body, saved before the limit, and `files_stored_at` at the end (T-461, MEMORY D-227) |
| 2026-12-26 | 1.26 | §4.1: `integrations/embeddings/`; §4.2: `pdf_extraction.py` and `embedding.py` of `knowledge/` (T-178, T-182, T-183, MEMORY D-079) |
| 2026-12-26 | 1.27 | §4.2, §4.3, §7.3: one task `index_knowledge_source` instead of `ingest_source` and `crawl_source`, sent after the commit, and its way from the file to the chunks; §7.9: its time limit with the sum, the failure function, changed content; §11: default of `EMBEDDING_MODEL` (T-184 – T-186, MEMORY D-330) |
| 2026-12-26 | 1.28 | §4.3, §7.3, §9.2: one daily job `delete_unused_source_files` instead of a task `delete_source_files` for each file, the hourly job, `reindex` and the command; §7.9: what the failure function of the indexing does; §12.2: the command costs money (T-187 – T-190, MEMORY D-331) |
| 2026-12-26 | 1.29 | §7.3: 7 days until the next try after a failed run that has used tokens; §12.2: the command is not for a live system before letters have their own worker or queue (T-188, T-190, MEMORY D-331) |
| 2026-12-26 | 1.30 | §4.2, §4.3: `retrieval.py`, its own read-only transactions, and who records the tokens; §11.1: limits of the four retrieval settings (T-195 – T-197, MEMORY D-332) |
| 2026-12-26 | 1.31 | §7.11: the letter chat in the table, who pays and the resources of a tool, no lock while the loop runs; §7.12: the MCP parameter `authority_id`, the search tool records its tokens itself; §11.1: limits of `TOOL_SEARCH_RESULTS_LIMIT`, the query limit is a constant (T-198, T-223, MEMORY D-333) |
| 2026-12-26 | 1.32 | §4.1: `core/search_rules.py`, the own transaction in `core/database.py`, what `integrations/llm/tools.py` holds; §4.2: `searchable_source_service.py`, `tool_search_service.py` and the two `tools.py` files (T-198, T-223, MEMORY D-333) |
| 2026-12-26 | 1.33 | §4.1: `core/hidden_values_model.py` and `integrations/llm/answers.py`; §4.2: `letter_reading.py` and `letter_text_comparison.py` of `letters/`; §11.1: `PROMPT_VERSION_LETTER_READING` (T-221, MEMORY D-334) |
| 2026-12-26 | 1.34 | §4.2: `letter_translation.py`, `authority_recognition.py`, `letter_explanation.py` and `answer_checks.py` of `letters/`; §11.1: the prompt version settings of these three steps (T-406, T-224, T-228, MEMORY D-335) |
| 2026-12-26 | 1.35 | §4.2: `explanation_block.py` of `letters/` and the step modules of `replies/`; §11.1: the prompt version settings of the three reply steps and the limits of `REPLY_CHAT_HISTORY_MESSAGES` (T-248, T-253, T-262, MEMORY D-337) |
| 2026-12-27 | 1.36 | §4.2: `users/notification_settings_service.py`, without an import circle to `letters`; §7.1: reminders change in the same transaction, scheduled ones are deleted; §7.5: the daily job works on the saved rows, also older ones (T-316 – T-318, MEMORY D-228) |
| 2026-12-27 | 1.37 | §4.2: `letter_filling.py` of `replies/` and its import of `users/service.py` (T-263, MEMORY D-338) |
| 2026-12-27 | 1.38 | §1, §3: the chosen models and `google-genai` 3.12.0; §8: the connection to Google Cloud; §11.1: when the settings of the models are needed, new `EMBEDDING_LOCATION`, the measured time; §13.5: tool calls proven for Gemini (T-142, T-149, T-150, MEMORY D-339, D-340) |
| 2026-12-27 | 1.39 | §11.1: the default of `LLM_TIMEOUT_SECONDS` is 180 (T-150, MEMORY D-340) |
| 2026-12-27 | 1.40 | §4.2: `attachment_claims.py` of `replies/`; §11.1: the default version of four prompts is 2 (T-465, MEMORY D-341) |
| 2026-12-27 | 1.41 | §8: second try, fallback and the time for all calls of a step; §7.9: paid calls in the worst case; §7.11: signatures stay with their model; §9.2: failure paths; §11.1: the optional settings of the fallback (T-153, MEMORY D-342) |
| 2026-12-27 | 1.42 | §7.11: the limits of one loop and what its caller must do; §7.9: paid calls of a step with a loop; §4.1: `tool_loop_recorder.py`; §11.1: `LLM_MAX_TOOL_ROUNDS` from 1 to 5, a fallback that is another model (T-165, T-166, MEMORY D-343) |
| 2026-12-27 | 1.43 | §7.11: limit for the text of the tool results, the same call runs once, a tool can only read with the session of the loop; §4.2: `reply_state_service.py`, `ownership_service.py`, `explanation_facts_service.py`, `source_reference_service.py` and two `tools.py` files; §13.3: the workers stop before the migrations (T-251, T-254, T-377, MEMORY D-344) |
| 2026-12-27 | 1.44 | §7.2, §7.11: the way of a chat answer, its locks, its time and its connections; §4.2: `knowledge_block_service.py`, `chat_letter_service.py`, `chat_question_service.py`, `chat_answer_service.py`; one task `answer_chat_message` for both chats; §11.1: the largest length of a message is no setting (T-255 – T-258, MEMORY D-345) |
| 2026-12-28 | 1.45 | §7.11: a chat answer is saved in its own transaction with a few tries, the usage limit of a letter with its checks and its largest excess; §8: which failed calls are free; §11.1: two optional settings; §4.1: `repeated_save.py`, `letter_usage_limit.py` (T-466, MEMORY D-346) |
| 2026-12-28 | 1.46 | §7.11: a save takes at most 48 seconds, the run ends directly after the save, two known limits of dead connections (T-466, MEMORY D-346) |
| 2026-12-28 | 1.47 | §3.2: Playwright image v1.66.1; §12.2: client image `node:26.15.1-trixie-slim` (MEMORY D-162) |
| 2026-12-28 | 1.48 | §7.11: only `update_reply_preview` runs again when the model repeats a call (T-256, MEMORY D-348) |
| 2026-12-28 | 1.49 | §11.1: the default prompt version of the reply chat is 2 (T-256, MEMORY D-348) |
| 2026-12-28 | 1.50 | §9.1, §9.2, §13.3: the backend tests run in three shards with a proof that none is lost, the E2E tests in four; time limits; one Allure report of all shards (MEMORY D-163) |
| 2026-12-29 | 1.51 | §7.10: how a data export is built, why no file stays behind, what a deletion does; §4.1: `data_export_content.py`; §4.2: two modules of the export; §4.3: time of `delete_expired_data_exports` (T-339 – T-341, MEMORY D-371) |
| 2026-12-29 | 1.52 | §6: `lib/api/download-client.ts` (a file is loaded and saved inside the page) and `lib/public-settings.ts` (`next dev` checks the required public settings at its start) (T-351, MEMORY D-372) |
| 2026-12-29 | 1.53 | §9.3: evidence of an E2E test that runs out of time (MEMORY D-164) |
| 2026-12-29 | 1.54 | §7.4: how a letter and an account are deleted, and what happens when a service is down; §4.1, §4.3: feature `file_deletion`; §4.2: `account_deletion_service.py`; §7.10, §9.2: the two jobs (T-234, T-337, MEMORY D-373) |
| 2026-12-29 | 1.55 | §7.2: how a preview starts; §7.11: the work on a preview, its time limit of 576 seconds, and the usage limit for a new try of a failed preview (T-249, T-250, T-252, MEMORY D-349) |
| 2026-12-29 | 1.56 | §4.1: package `key_rotation/` and `core/key_rotation.py`; §4.3: the task `reencrypt_with_current_key`, its parts and times; §7.4: files with a waiting time; §12.2: the command (T-348, T-349, MEMORY D-374) |
| 2026-12-30 | 1.57 | §7.8, §7.10, §12.2: help path for a false identity match with the command `allow_shared_identity` (T-397, MEMORY D-375); §4.3: the change to a new encryption key reads each table in windows (MEMORY D-376) |
| 2026-12-30 | 1.58 | Web Push with http-ece in place of pywebpush (tech stack, §7.4, §7.5, §11.1); §12.2, §12.4: command `create_vapid_keys` (T-319, T-320, MEMORY D-377) |
| 2026-12-30 | 1.59 | §6: when the permission is asked, `lib/device-leave.ts`, the optional public key; §7.5: push flow on the device, one browser for one user; §11.2: `NEXT_PUBLIC_VAPID_PUBLIC_KEY` is optional (T-323, MEMORY D-379) |
| 2026-12-30 | 1.60 | §3, §4.1, §7.12: the MCP server on the low-level class of the SDK, no FastMCP; sessions, protocol versions and stdio; §11.1: `PROMPT_VERSION_MCP_EXPLAIN_OFFICIAL_TOPIC` exists; §12.2: command `run_mcp_server_local`; §13.5: two checks done (T-284, T-285, T-288, T-289, T-294, MEMORY D-275, D-276) |
| 2026-12-30 | 1.61 | §3, §4.1, §7.12: the MCP server over HTTP: own route, lifespan, order of the checks, time limit, rows of the calls; §9.2: its tests; §11.1: the two MCP limits are optional; §13.5: what to check before an update of `mcp` (T-290 – T-293, T-296, T-297, MEMORY D-277, D-278) |
| 2026-12-30 | 1.62 | §3, §4.1, §13.4: Sentry for the API and the worker with an allow list; §11.1: form of `SENTRY_DSN`, new `RENDER_GIT_COMMIT` (T-368, MEMORY D-380) |
| 2026-12-30 | 1.63 | §6, §8, §9.1, §9.3, §12.3, §13.2, §13.3, §13.5: the full-stack tests, their own stack, the clean-up of the test users, `deploy.yml` with the `e2e` job (T-357, T-358, MEMORY D-166) |
| 2026-12-31 | 1.64 | §9.3, §13.3: scenario 1 of the full-stack tests with the start data; Allure results of the Playwright tests, searched before the upload, and one report of all shards (T-359, T-360, MEMORY D-167) |
| 2026-12-31 | 1.65 | §7.4, §7.10, §11.1, §12.2, §13.5: the last day of the identity data of a deleted account, its two settings and the command `set_missing_identity_data_periods` (T-344, MEMORY D-381); §9.3, §12.3: scenario 8 of the full-stack tests and push in the test stack (T-365, MEMORY D-168) |
| 2026-12-31 | 1.66 | The letter chat: §4.2: what both chats share and the new modules; §7.2: its way; §7.11: the largest excess of one letter with two chats; §11.1: `PROMPT_VERSION_EXPLANATION_CHAT` exists (T-416, MEMORY D-390) |
| 2026-12-31 | 1.67 | §7.4: the deletion of an account takes the cases after the letters; §11.1: `CASE_REFERENCE_HASH_KEY` is required now (T-410, MEMORY D-382) |
| 2026-12-31 | 1.68 | §4.2: how `letters` and `cases` use each other; §7.1: the services and locks of step 8a; §7.4: a deleted letter takes the cases without an uploaded letter with it (T-409, T-411, T-413, MEMORY D-383) |
| 2026-12-31 | 1.69 | §6: `features/cases/` in the client tree (T-421, MEMORY D-357); the version in the header had stayed at 1.67 |
| 2026-12-31 | 1.70 | §13.5: three hosting choices with prices, the sum for a launch, and the answers about regions, deploy hooks, Mailjet and Stripe (T-372, MEMORY D-279) |
| 2026-12-31 | 1.71 | §13.5: the sums again with Supabase Free, the workspace plan of Render and a server that can be ordered, with the calculation; the lines CX and CPX of Hetzner; backup rows and §13.4: no built-in backups on the Free plan (T-372, T-374, MEMORY D-279) |
| 2026-12-31 | 1.72 | §5 tree: `initial_knowledge_sources.py`, the feature `initial_data/` and `seed/texts/`; the deployment does not change (T-192, MEMORY D-391) |
| 2027-01-01 | 1.73 | §4.1, §8, §11.1, §12.2: email adapter and the command `send_test_email`; §4.3, §7.6, §9.2: `send_trial_ending_emails` runs every hour (T-270, T-314, MEMORY D-281); §13: production for a few invited people on a host of the developer (MEMORY D-280) |
| 2027-01-01 | 1.74 | §4.1, §4.3, §7.6, §8, §11.1, §12.2: payment adapter, the hourly job for prices and its command, how a payment page is opened, the check of the sandbox; §13: test mode everywhere for now (T-302 to T-305, MEMORY D-280, D-282) |
| 2027-01-02 | 1.75 | §7.6, §8: the minute in the keys for Stripe and the second look after a new session; §12.2: the check of the payments runs inside the container (MEMORY D-282) |
| 2027-01-02 | 1.76 | §4.3, §7.6, §8, §9.2, §11.1: the webhook, the states, the 7 days and the hourly repair; §12.1, §12.2, §12.4: the listener and the second check of the payments (T-307 to T-310, MEMORY D-283) |
| 2027-01-02 | 1.77 | §12.1, §12.4: the right name of the Stripe CLI in winget, its access in the dashboard, and events without a listener; §13.5: SEPA and PayPal were paid in the sandbox (MEMORY D-283, K-16) |
| 2027-01-02 | 1.78 | §4.3, §7.4, §7.10, §9.2, §12.2: the payments of a deleted account end, with a second look after 2 hours and a check in the sandbox (T-338, MEMORY D-385) |
| 2027-01-02 | 1.79 | §7.10: a table of all planned jobs, which now all run every hour or more often; §1, §3, §12.2, §12.3, §13.1: Beat is a service of its own, without a schedule file and with a sign of life; §4.3, §7.3, §7.5, §7.6: the same (T-469, T-470, MEMORY D-284) |
