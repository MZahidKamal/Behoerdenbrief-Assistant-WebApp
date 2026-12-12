# MEMORY

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.91
**Status:** Draft
**Last updated:** 2026-12-12

> This document answers **which decisions were made and why**, which checks are still open, and what was learned.
> The **rules themselves** live in the other documents (PRD, ARCHITECTURE, DATA_MODEL, SECURITY, RAG, API_DESIGN, RULES, UI_DESIGN, SCREENS). An entry here gives only the decision in one line, the reason, the rejected alternatives, and where the details are. If an entry and a document disagree, the document wins and the entry is corrected (with approval).

---

## 1. How to Use This File

| Rule | Detail |
|---|---|
| Read | Before a task, read the entries of the areas the task touches, so that a decided question is not opened again |
| Add | A new decision is added only after the developer approved it (RULES §1.2): next free id of its area, date, decision, reason, alternatives, details |
| Change | Entries are never deleted. A replaced decision gets `Status: superseded by D-xxx`; the new entry names the old one |
| Open checks | When an item in §3 is checked, set its status to `done`, write the result and the date; if the result changes a document, propose that change (RULES §1.2) |
| Ids | Decisions `D-xxx` (number ranges per area), open checks `K-xx`, lessons `L-xx`. Other documents and pull requests may refer to these ids |

Entry format:

```
### D-xxx · YYYY-MM-DD · Title
- Decision: …
- Reason: …
- Alternatives: … (rejected)
- Details: <document §section>
```

An entry without a `Status` line is active. "Alternatives: not compared" means no other option was discussed at the time; "not recorded" means the options discussed were not written down.

## 2. Decision Log

### 2.1 Product (D-001 – D-019)

#### D-001 · 2026-11-18 · Product idea
- Decision: Build the Behördenbrief Assistant: Bengali speakers in Germany photograph an official letter, get a Bengali explanation, shape a reply in Bengali and receive a German DIN 5008 letter.
- Reason: A real, recurring problem the developer knows first-hand; sellable (the project is graded on this); needs LLM and RAG, which are the learning goals.
- Alternatives: Other project ideas (rejected).
- Details: PRD §1–§3

#### D-002 · 2026-11-18 · Launch authority and authorities as data
- Decision: Launch with TK only; all other authorities are added later by admin as data (authority + knowledge sources), without code changes. Ausländerbehörde comes last, after a legal check.
- Reason: The developer has many TK letters for the test set; adding authorities as data keeps the product extensible.
- Alternatives: All target authorities at launch (rejected).
- Details: PRD §4, AD-01–AD-05; RAG §3
- Status: superseded by D-017 (launch authorities); "authorities as data" stays valid

#### D-003 · 2026-11-19 · Full scope, no phases
- Decision: Everything in PRD §6 is built now; no MVP / later split, no time limit.
- Reason: Developer decision; the product must be complete.
- Alternatives: MVP with later phases; a 7-day plan (both rejected).
- Details: PRD §6

#### D-004 · 2026-11-19 · Languages
- Decision: UI in English and Bengali; AI answers always in Bengali; input in Banglish, English or Bengali; the German letter contains no Bengali.
- Reason: Target group; the letter goes to a German authority.
- Alternatives: Further UI languages such as Urdu and Arabic (removed).
- Details: PRD §4, R-13; RAG §7.4

#### D-005 · 2026-11-19 · Reply flow through Bengali preview and chat
- Decision: The user shapes the reply through a Bengali preview and a chat; the German letter is generated from the preview and shown only as a PDF; it is never edited directly.
- Reason: Users cannot write correct German; they stay in control in their own language; direct edits could break the German letter.
- Alternatives: Editable German text editor (rejected).
- Details: PRD R-01–R-05; ARCHITECTURE §7.2

#### D-006 · 2026-11-18 · Lock on download or email
- Decision: Download or "Email me" locks the draft as the next version (v1, v2, …); a locked PDF never changes and is never regenerated.
- Reason: A reliable record of exactly what the user received and sent.
- Alternatives: Always editable (rejected); a version on every generation (rejected: too many versions nobody sent).
- Details: PRD R-06–R-09; DATA_MODEL §5

#### D-007 · 2026-11-18 · No admin access to letter content
- Decision: Admin can never see letters, images, explanations, chat, previews or replies — not even with the user's consent.
- Reason: Letters contain health and social data; trust of the target group; smaller attack surface.
- Alternatives: Support access with user consent (rejected).
- Details: PRD AD-10; SECURITY §3

#### D-008 · 2026-11-19 · Business model and admin-set plans
- Decision: Free trial, then a monthly subscription (initially €4.99); every plan value (price, trial length, limit, per-authority or total, chat limit) is set by admin; limits reset per calendar month; a price change applies only to new subscribers.
- Reason: Prices can follow the measured AI cost per transaction without code changes.
- Alternatives: Fixed values in code; a fixed limit per authority (both rejected).
- Details: PRD §9, AD-11, B-01–B-09

#### D-009 · 2026-11-19 · Read-only after the trial
- Decision: Without an active trial or subscription the account is read-only: no new letters and no AI work on existing letters; viewing, downloading, locking an existing draft and settings stay available.
- Reason: AI work costs money; existing results stay accessible.
- Alternatives: Block only new uploads (rejected).
- Details: PRD B-09; API_DESIGN §2.2

#### D-010 · 2026-11-19 · One trial per person
- Decision: Duplicate check on normalised first name + last name + date of birth; trial only after profile completion; deleted accounts are kept deactivated and can be reactivated without a new trial; a person whose data was purged gets a new account without trial.
- Reason: Prevent repeated free trials with new email addresses.
- Alternatives: Email-only check (rejected: new email = new trial). Reusing the purged row (the developer's first choice) was not possible because the new Supabase Auth user has a new id; implemented as a new row with `previous_user_id`.
- Details: PRD A-07–A-10; ARCHITECTURE §7.8; DATA_MODEL §5

#### D-011 · 2026-11-19 · Retry of failed letters
- Decision: A letter that failed for a technical reason can be retried in the same transaction; such failures do not count towards the monthly limit. Malware and unreadable letters are not retryable and keep counting.
- Reason: Users should not pay for technical errors.
- Alternatives: Upload again as a new transaction (rejected).
- Details: PRD E-08; API_DESIGN §4.5; DATA_MODEL §11

#### D-012 · 2026-11-19 · Minimum age 18
- Decision: Registration requires an age of at least 18.
- Reason: Paid contract and explicit consent for health data (legal check open, K-35).
- Alternatives: No age limit (rejected).
- Details: PRD A-01; API_DESIGN §1.12

#### D-013 · 2026-11-19 · Generic reminder texts
- Decision: Email and push reminders contain only generic text and a link; no authority, subject or amount.
- Reason: Lock screens and shared inboxes can be seen by others.
- Alternatives: Detailed reminders (rejected).
- Details: PRD N-04; SECURITY §14a

#### D-014 · 2026-11-19 · Outdated draft and sending again
- Decision: If the preview changed after a draft was generated, the draft is marked outdated (warning, lock still allowed); a locked version can be emailed again without a new version.
- Reason: Avoid sending an old text by mistake without blocking the user; recover from failed emails.
- Alternatives: Block locking of outdated drafts; automatic email retries only (both rejected).
- Details: PRD R-05, R-07; API_DESIGN §4.6

#### D-015 · 2026-11-19 · What a transaction is
- Decision: A transaction is one letter's whole journey; it starts at upload (tokens are spent from then on), includes all chat tokens, and is never deleted. The app's customer number is never printed on letters.
- Reason: Fair counting against the plan limit and clear cost per letter; the customer number is internal.
- Alternatives: Start the transaction at German letter generation (rejected: AI cost starts at upload).
- Details: PRD §5, R-12, A-05; DATA_MODEL `transactions`

#### D-016 · 2026-11-21 · LLM tool calling and an MCP server in scope
- Decision: The project adds LLM tool calling (authority recognition and the reply chat) and an MCP server for external AI clients; the existing letter-scoped reply chat is the project's LLM chat. No other new features are added for grading.
- Reason: Both are graded requirements of the final course project and core skills the developer wants to learn; they fit the product without changing its purpose.
- Alternatives: A separate general chat (rejected, the reply chat already covers it); further extra features (rejected by the developer).
- Details: PRD §3–§4, AI-03, §6.11; ARCHITECTURE §1 (principles 9–10)

#### D-017 · 2026-11-21 · Six launch authorities
- Decision: Launch with TK, Jobcenter, Agentur für Arbeit, Wohngeldstelle, Wohnungsamt and Familienkasse; Familienkasse is one authority for Kindergeld and Kinderzuschlag; for the local offices (Jobcenter, Wohngeldstelle, Wohnungsamt) only nationwide general information is used. AOK and Ausländerbehörde come later (Ausländerbehörde last, after a legal check).
- Reason: The developer receives letters from all of these and can build the test set; AI recognition needs more than one authority to be meaningful; one office = one authority; local rules cannot be covered for every city.
- Alternatives: TK only (D-002, replaced); Kindergeld and Kinderzuschlag as two authorities (rejected); local sources per city (rejected).
- Details: PRD §4; RAG §3

#### D-018 · 2026-11-21 · AI recognises the authority
- Decision: No authority is chosen at upload; the AI recognises it with tools. Unsupported → the user is told and nothing is counted. Low confidence → the user is asked to check. The user can change a wrong authority (or pick one after a wrong "not supported") in the same transaction, not counted again, not after a lock; preview, chat and draft are removed. The total limit is checked at upload, the per-authority limit after recognition.
- Reason: Less work for the user, and a meaningful tool-calling use case; the two-step limit check is needed because the authority is unknown at upload.
- Alternatives: User selects the authority before upload (old U-08, replaced); stopping unsure letters as unsupported (rejected); new upload as the only fix for a wrong "not supported" (rejected).
- Details: PRD U-08, E-09, E-10, B-07; ARCHITECTURE §7.1; RAG §7.9; API_DESIGN §4.5

#### D-019 · 2026-11-21 · Honest "nothing found"
- Decision: When the official sources contain nothing relevant, the explanation shows a fixed Bengali sentence and the chat says so (`answer_basis = not_found`) instead of guessing.
- Reason: A wrong answer given with confidence is worse than no answer; graded as an honesty criterion.
- Alternatives: Let the model write the sentence in the explanation (rejected for consistency).
- Details: PRD E-05, R-02, §11; RAG §8.2

### 2.2 Architecture and Platform (D-020 – D-039)

#### D-020 · 2026-11-19 · Monorepo
- Decision: One repository with `docs/`, `client_side/`, `server_side/`, Git at the root; the AI coding assistant runs from the root.
- Reason: One place for code and documents; the assistant sees everything; one CI.
- Alternatives: Separate repositories for frontend and backend (rejected).
- Details: ARCHITECTURE §2

#### D-021 · 2026-11-19 · Next.js frontend
- Decision: Next.js (App Router, TypeScript strict), Tailwind, TanStack Query, next-intl, PWA.
- Reason: Developer decision; replaces the first Vue setup.
- Alternatives: Vue (replaced).
- Details: ARCHITECTURE §3, §6

#### D-022 · 2026-11-19 · Feature modules with layers
- Decision: Backend organised by feature (`features/<name>/router, service, repository, …`) with router → service → repository; features talk only through services; external systems behind adapters with fakes.
- Reason: Clear ownership per feature; business logic testable with fakes; matches the developer's preferred structure.
- Alternatives: Folders by technical type (`routers/`, `services/`) (rejected).
- Details: ARCHITECTURE §4–§5; RULES §4

#### D-023 · 2026-11-19 · Celery, Redis and polling
- Decision: Heavy work runs in Celery with Redis; Beat runs inside the single worker (`-B`); the frontend polls normal `GET` endpoints.
- Reason: LLM calls, crawling and PDF rendering take too long for a request; scheduled jobs are needed; polling is simpler than push channels.
- Alternatives: FastAPI background tasks; WebSockets or server-sent events (rejected).
- Details: ARCHITECTURE §1, §7.9; API_DESIGN §1.7

#### D-024 · 2026-11-19 · Async everywhere, event-loop thread in Celery
- Decision: All I/O code is async; each Celery worker process runs one persistent event loop on a daemon thread, and tasks submit service functions with `run_coroutine_threadsafe` through `run_async`.
- Reason: Celery 5.6 has no native async tasks; `asyncio.run` per task breaks with running loops and forked workers (verified).
- Alternatives: `asyncio.run` per task (rejected, see L-03); synchronous code everywhere (rejected).
- Details: ARCHITECTURE §1 principle 8, §5

#### D-025 · 2026-11-19 · Hosting and services
- Decision: Supabase (Postgres + pgvector, Auth with MFA, Storage; Frankfurt), Render (API, worker, Key Value; Frankfurt), Netlify (frontend), GitHub Actions (CI and deploy with auto-deploy off), Sentry.
- Reason: EU hosting, free or low-cost tiers, few platforms; deploys only after tests pass.
- Alternatives: Cloudinary for files (replaced by Supabase Storage); other clouds not compared.
- Details: ARCHITECTURE §3, §13
- Status: Supabase region part superseded by D-037 and D-054; Render region part superseded by D-054

#### D-026 · 2026-11-19 · Email and push
- Decision: Mailjet for app emails and as custom SMTP for Supabase Auth; Web Push with VAPID through pywebpush.
- Reason: One email provider for all mails; push from our own backend without a third-party push account.
- Alternatives: Not compared in detail.
- Details: ARCHITECTURE §3, §7.5

#### D-027 · 2026-11-19 · Stripe hosted pages
- Decision: Stripe Checkout and Customer Portal (card, PayPal, SEPA); invoices from Stripe; webhooks are the only source of subscription status.
- Reason: Card and bank data never enter the app; less code and less compliance work.
- Alternatives: Own payment forms (rejected).
- Details: PRD B-03–B-06; ARCHITECTURE §7.6; SECURITY §14

#### D-028 · 2026-11-19 · PDF rendering
- Decision: WeasyPrint renders the German letter from an HTML DIN 5008 template.
- Reason: Layout as HTML/CSS template; Python library that runs in the worker.
- Alternatives: Not compared.
- Details: ARCHITECTURE §3; RAG §7.6

#### D-029 · 2026-11-19 · Test environment
- Decision: Integration tests use a separate database `behoerdenbrief_testdb` in the Supabase development project; E2E uses real Supabase Auth and Storage and Stripe test mode, all other services fake; Allure reports.
- Reason: Real Postgres + pgvector behaviour without touching development data; E2E close to production without paid or external side effects.
- Alternatives: Fake integrations everywhere in E2E (rejected: Stripe and Auth flows would be untested).
- Details: ARCHITECTURE §9
- Status: superseded by D-039 (local TestDB) and D-116 (CI)

#### D-030 · 2026-11-19 · Python version
- Decision: Python 3.15 with uv; fall back to 3.14 if Celery does not support 3.15 (K-03).
- Reason: Current Python; Celery support not yet confirmed.
- Alternatives: Not compared.
- Details: ARCHITECTURE §3, §13.5
- Status: fallback applies — Python 3.14 (K-03, 2026-11-22)

#### D-031 · 2026-11-19 · Seed data and Stripe objects
- Decision: A seed command (run after migrations, also in CI deploys) writes the initial rows (TK, plans, prices, settings, TK URL sources) and never overwrites existing rows; the worker creates missing Stripe products and prices; the worker's periodic re-crawl picks up the new sources.
- Reason: Stripe keys stay only in Render, not in CI; CI needs no access to the task broker; admin changes are never lost.
- Alternatives: Seed command calls Stripe and enqueues crawls directly (rejected).
- Details: DATA_MODEL §12; ARCHITECTURE §13

#### D-032 · 2026-11-19 · Local development
- Decision: Docker Compose runs Redis, API, worker and frontend; database, Auth and Storage come from the Supabase development project (no local database container).
- Reason: Same Supabase features (Auth, Storage, pgvector) as production without running them locally.
- Alternatives: Local Postgres container (rejected).
- Details: ARCHITECTURE §12
- Status: superseded by D-039 (local Supabase)

#### D-033 · 2026-11-21 · Tool-calling design
- Decision: One provider-independent loop (`integrations/llm/tool_calling.py`), at most 5 rounds (`LLM_MAX_TOOL_ROUNDS`); tools defined once, one handler per tool in the owning feature's `tools.py`, collected by `tool_registry.py` and marked `public` or `user_scoped`; the scope always comes from the backend; errors return as results. Only authority recognition and the chat use tools; explanation retrieval stays code-driven.
- Reason: Same behaviour on both models and in the fallback; no data outside the caller's scope; one implementation serves both the AI steps and MCP.
- Alternatives: Model-driven retrieval for the explanation (rejected: less predictable); separate MCP implementations (rejected).
- Details: ARCHITECTURE §4.3, §7.11; RAG §7.8; RULES §6a

#### D-034 · 2026-11-21 · MCP server
- Decision: An MCP server built with the official MCP Python SDK (FastMCP), mounted in the FastAPI app at `/mcp` (Streamable HTTP) and available as a local process (`run_mcp_server_local`, stdio transport, development and tests only); three public tools, the authority catalog resource and one prompt; never personal data.
- Reason: Uses the real services and database without a second deployment; public data only keeps privacy simple.
- Alternatives: A separate MCP service (rejected: extra deployment); MCP access to the user's own letters (rejected: privacy, out of scope).
- Details: PRD §6.11; ARCHITECTURE §7.12; API_DESIGN §6

#### D-035 · 2026-11-21 · AI coding assistant configuration
- Decision: The repository contains the assistant's permission settings (project permissions, approved by the developer) and `.mcp.json` with our local MCP server (no secrets), so that the assistant itself can use the project's public MCP tools.
- Reason: The developer learns working with an AI coding assistant in this project; safe permissions and dogfooding the MCP server help both.
- Alternatives: No project settings; `.mcp.json` kept out of Git (both rejected).
- Details: RULES §1.6; ARCHITECTURE §2
- Status: superseded by D-036 (the files stay local and are not committed)

#### D-036 · 2026-11-22 · AI assistant configuration stays local
- Decision: The AI coding assistant's files (project instructions, permission settings) and `.mcp.json` stay only on the developer's computer and are not committed. The assistant's files are excluded in `.git/info/exclude`, `.mcp.json` in `.gitignore`. Commit messages, pull request texts, branch names and code comments do not name the assistant's product. Older commits stay as they are.
- Reason: Developer decision: the public repository should not show which AI assistant was used to build it. A rule in `.gitignore` would name the files in public; `.git/info/exclude` is local.
- Alternatives: Keeping the files in Git (D-035, replaced); rewriting the Git history to remove older mentions (rejected: needs a force push to the protected `main`, and old pull request pages stay on GitHub); ignore rules in `.gitignore` (rejected).
- Details: RULES §1.6; ARCHITECTURE §2

#### D-037 · 2026-11-25 · Supabase in any EU region
- Decision: Supabase projects may be in any EU region; Frankfurt is not required. The development project is in `eu-west-1` (Ireland). The production project is in the same region as Render, so database queries stay fast. Other services keep their regions (D-025).
- Reason: Developer decision. The rule that matters is that user data stays in the EU (ARCHITECTURE §1 principle 6); every EU region meets it. In production, a database in another region than the API would add network time to every query.
- Alternatives: Frankfurt only (rejected: not needed for data protection); any EU region also for production (rejected: slower queries).
- Details: ARCHITECTURE §13; K-10
- Status: superseded — development part by D-039, production rule by D-054

#### D-038 · 2026-11-25 · Session pooler for the development database
- Decision: Locally, `DATABASE_URL` is the Supabase Session pooler connection string (port 5432).
- Reason: The direct connection often needs IPv6, which many home networks and Docker setups do not have; the Session pooler works over IPv4. Session mode keeps one database connection per client connection, so asyncpg's prepared statements work.
- Alternatives: Direct connection (rejected: often IPv6 only); Transaction pooler, port 6543 (rejected: breaks asyncpg's prepared statements).
- Details: ARCHITECTURE §11.1; T-034
- Status: superseded by D-039 (local database, no pooler)

#### D-039 · 2026-11-26 · Local Supabase for development and tests; one cloud project for production
- Decision: Development and tests run on a local Supabase, started with the Supabase CLI (`supabase start`, `project_id = "behoerdenbrief_assistant_webapp"`): Postgres with pgvector, Auth, Storage and Mailpit in Docker. Its database server has two databases: `postgres` (DevelopmentDB) and `behoerdenbrief_assistant_webapp_testdb` (TestDB). Our Docker Compose (API, worker with ClamAV, Redis, frontend) connects to it. Local Auth settings and storage buckets are in the committed `supabase/config.toml`; `db.major_version` matches the production project. Alembic stays the only migration tool; `supabase/migrations/` is not used. The Supabase Cloud has one project only: the existing project in `eu-west-1`, renamed to `Behoerdenbrief_Assistant_WebApp_ProductionDB` in T-374 (D-054). All names use ASCII `Behoerdenbrief`.
- Reason: Developer decision. Local work costs nothing, works offline and never touches production data; settings as code are the same on every computer and in CI. One stack is enough, because tests need only Postgres and pgvector. Docker and Postgres names cannot contain `ö`.
- Alternatives: Cloud development project with a test database in it (D-029, D-032, replaced); two local Supabase projects at the same time (rejected: needs the experimental `supabase stack` feature); a plain Postgres container (rejected: no Supabase roles, no Auth and no Storage).
- Details: ARCHITECTURE §9, §12, §13.2; DATA_MODEL §9

### 2.3 Data and Security (D-040 – D-059, D-170 – D-209)

#### D-040 · 2026-11-19 · Application-level encryption
- Decision: Letter content, personal data and stored files are encrypted with AES-256-GCM in the application (key versions, rotation); repositories encrypt and decrypt; admin queries never read encrypted columns.
- Reason: Special-category data; protection even if the database or storage is exposed; supports D-007.
- Alternatives: Relying only on provider disk encryption (rejected).
- Details: SECURITY §5; RULES §4.1

#### D-041 · 2026-11-19 · Downloads through the backend
- Decision: No signed storage URLs; the backend checks ownership, issues a one-time 15-minute token and streams the decrypted file.
- Reason: Files are encrypted, so storage cannot serve them; PDFs must stay available like invoices; signed URLs can leak and be reused.
- Alternatives: Supabase signed URLs (rejected).
- Details: SECURITY §7; API_DESIGN §1.8

#### D-042 · 2026-11-19 · Identity hash
- Decision: The duplicate check compares an HMAC-SHA256 of the normalised identity with its own secret key.
- Reason: Duplicate check without searching decrypted names; survives purging of identity data.
- Alternatives: Not compared.
- Details: SECURITY §5.4; DATA_MODEL `users`

#### D-043 · 2026-11-19 · Placeholders instead of profile data
- Decision: The LLM writes the German letter with placeholders; the backend fills the user's own data when rendering.
- Reason: Data minimisation: the LLM never receives the profile.
- Alternatives: Sending profile data to the LLM (rejected).
- Details: SECURITY §9.1; RAG §7.6

#### D-044 · 2026-11-19 · Backend-only database access
- Decision: RLS deny-all on every table; only the backend role accesses the database; the frontend never talks to the database or storage.
- Reason: All rules in one place (backend); no data exposure through the public Supabase key.
- Alternatives: Frontend access with RLS policies (rejected).
- Details: DATA_MODEL §8; SECURITY §6–§7

#### D-045 · 2026-11-19 · Retention and deletion
- Decision: Letter deletion is immediate and permanent; account deletion is a soft delete that keeps email, name and date of birth until the invoice retention ends, then only the identity hash remains; 3-year inactivity deletion; data export kept 7 days.
- Reason: Right to erasure balanced with legal retention duties and trial-abuse prevention.
- Alternatives: Hard delete of the account (rejected: duplicate check and invoices).
- Details: PRD H-04–H-07; SECURITY §16.4

#### D-046 · 2026-11-19 · Explicit consent and malware scanning
- Decision: Explicit consent for health and social data at registration; every uploaded file is scanned by ClamAV and processing fails closed.
- Reason: Art. 9 DSGVO; uploads are untrusted files.
- Alternatives: Not compared.
- Details: SECURITY §8, §16.2

#### D-047 · 2026-11-19 · Admin access
- Decision: The admin role is granted only by the developer with a server command; admin needs 2FA (`aal2`); admin sessions end after 8 hours; every admin change and every view of user or billing data is written to an audit log that cannot be deleted early.
- Reason: The admin panel is powerful; strong protection and traceability.
- Alternatives: Admin role set in the admin panel; optional 2FA for admin (both rejected).
- Details: PRD AD-12, AD-13; SECURITY §4; API_DESIGN §5

#### D-048 · 2026-11-21 · Recognised and effective authority, tool-call log
- Decision: `letters` keeps the AI's `recognised_authority_id` (never changed) next to the effective `authority_id`, plus the recognition confidence; the transaction follows the effective authority. Every tool call (ours and MCP) is logged in `llm_tool_calls` without input or result, kept 1 year.
- Reason: Wrong recognitions can be counted without reading letters; debugging and statistics without storing content.
- Alternatives: Overwriting the recognised authority (rejected); no tool-call log (rejected); logging tool content (rejected for privacy).
- Details: DATA_MODEL §3.4, §3.5, §5; SECURITY §15, §16.4

#### D-049 · 2026-11-21 · MCP access tokens and MCP protection
- Decision: Admin creates tokens per partner (32 random bytes, shown once, stored as SHA-256 hash with an 8-character prefix, optional expiry, revoked but never deleted); the same `401` for every bad token; 30 requests per minute and 1,000 per day per token, failed checks 10 per 15 minutes per IP; requests with an `Origin` header refused; search queries at most 500 characters and never stored; the local process refuses to start in production.
- Reason: Simple bearer access for partners with cost and misuse limits; no information leak about tokens; no browser-based attacks.
- Alternatives: OAuth for MCP (rejected: too complex for the project); no token (rejected).
- Details: SECURITY §10a.2, §11; DATA_MODEL §3.11; API_DESIGN §5.9, §6

#### D-050 · 2026-11-21 · Cost of MCP searches
- Decision: The query embedding of every MCP search is recorded in `token_usages` as `mcp_query`, linked to the MCP access token (none for the local command); the statistics show MCP tokens per access token.
- Reason: MCP use costs money and must be visible per partner.
- Alternatives: Not recording MCP cost (rejected).
- Details: DATA_MODEL `token_usages`, §5; API_DESIGN §5.6

#### D-051 · 2026-11-22 · Public GitHub repository
- Decision: The GitHub repository is public; `main` is protected by the branch ruleset `protect-main` (pull request required, squash merge only, no force push, no deletion, empty bypass list); secret scanning and push protection are on; fork pull request workflows need approval. Since 2026-12-03, the ruleset `main` replaces `protect-main` and also requires the CI checks (D-154). After the project is finished, the repository becomes private (D-171).
- Reason: On GitHub Free, a private personal repository has no protected branches, no secret scanning and no push protection; a public repository has all three for free. Security does not depend on hidden code, and secrets are never in Git (SECURITY §13). The full history was checked for secrets before the change.
- Alternatives: Private repository with GitHub Pro (protected branches, but still no secret scanning); private repository on GitHub Free without protection (both rejected by the developer).
- Details: RULES §11.1; SECURITY §12

#### D-052 · 2026-11-25 · Supabase secret and publishable API keys
- Decision: The backend uses a Supabase secret API key (`sb_secret_…`) in `SUPABASE_SECRET_KEY` instead of the legacy `service_role` key (`SUPABASE_SERVICE_ROLE_KEY`, renamed everywhere). Only the backend sends it, and only in the `apikey` header. The frontend uses the publishable key (`sb_publishable_…`) in `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` instead of the legacy anon key (`NEXT_PUBLIC_SUPABASE_ANON_KEY`, renamed everywhere).
- Reason: Supabase deprecates the legacy `anon` and `service_role` keys by the end of 2026. A secret key can be revoked and replaced on its own, and Supabase refuses it from browsers.
- Alternatives: Legacy `anon` and `service_role` keys (rejected: deprecated).
- Details: ARCHITECTURE §11; SECURITY §7, §13

#### D-053 · 2026-11-25 · Token verification with the JWKS public keys
- Decision: `core/security.py` verifies Supabase access tokens with the public keys from `<SUPABASE_URL>/auth/v1/.well-known/jwks.json` (current key: ES256, P-256). There is no shared JWT secret; `SUPABASE_JWT_SECRET` and `DEVELOPMENT_SUPABASE_JWT_SECRET` are removed.
- Reason: The project's current signing key is asymmetric; the legacy HS256 secret is only a previously used key. Public keys are not secret, so nobody can make fake tokens with them, and there is one secret less to protect.
- Alternatives: Shared HS256 secret (rejected: legacy, a leak allows fake tokens); asking Supabase Auth about every token (rejected: one network call per request).
- Details: SECURITY §4.3; K-04

#### D-054 · 2026-11-26 · Supabase and Render in any EU region
- Decision: Production Supabase and Render may each be in any EU region; they do not need the same region or city. Render's web service, background worker and Key Value stay together in one Render region. The existing cloud project in `eu-west-1` (Ireland) becomes the production project in T-374 and is renamed `Behoerdenbrief_Assistant_WebApp_ProductionDB`. Netlify stays for the frontend.
- Reason: Developer decision. Data protection needs only the EU (ARCHITECTURE §1 principle 6), and the project already exists. Render's services talk over Render's private network only inside one region (to confirm in K-10). Accepted trade-off: if Supabase and Render are in different regions, every database query takes more network time.
- Alternatives: Production Supabase in the same region as Render (D-037, replaced); Frankfurt for all services (D-025, replaced).
- Details: ARCHITECTURE §13.1, §13.5; K-10

#### D-055 · 2026-11-27 · Naming convention for database constraints
- Decision: `Base.metadata` in `core/database.py` has a fixed naming convention: `pk_<table>`, `fk_<table>_<column>_<referred table>`, `uq_<table>_<column>`, `ix_<table>_<column>`, `ck_<table>_<name>`.
- Reason: Alembic needs stable constraint names to find and drop a constraint in a later migration; without a convention Postgres chooses names that differ from what the models expect.
- Alternatives: Postgres default names (rejected: autogenerate cannot drop unnamed constraints reliably); naming each constraint by hand (rejected: easy to forget).
- Details: DATA_MODEL §10

#### D-056 · 2026-11-27 · Database session dependency commits before the response
- Decision: Routes get their session only through the type `DatabaseSession` in `core/dependencies.py` (`Depends(get_database_session, scope="function")`). It commits after the route ends and **before** the response is sent; any exception rolls back and is raised again. Rule for dependencies that use the session: a normal dependency without `yield` (for example `get_current_user`, T-076) may use `DatabaseSession` freely; a dependency **with** `yield` that uses it must also declare `scope="function"`, otherwise FastAPI stops at start with `DependencyScopeError`. Never use `Depends(get_database_session)` directly: only the same dependency with the same scope gives one shared session per request.
- Reason: With FastAPI's default scope `"request"`, the code after `yield` runs after the response is sent, so a failed commit could not become a 500 and the user would see a false success. The engine is created in `create_app` and closed in the app's lifespan.
- Alternatives: Default scope `"request"` (rejected: commit after the response); commit in each service (rejected: RULES §4.2, one transaction per request).
- Details: RULES §4.2; FastAPI docs "Dependencies with yield", "Early exit and scope"

#### D-057 · 2026-11-27 · After-commit callbacks
- Decision: Services register background work with `run_after_commit(session, callback)` (`core/database.py`); callbacks are async functions without arguments, stored in `session.info`. Only `commit_and_run_after_commit_callbacks` commits (used by `get_database_session` and later `run_async`, T-122); it runs the callbacks in order after a successful commit. A failed commit or a rollback throws them away. A failing callback is logged at error level (with traceback, no personal data) and the next callbacks still run; the response stays a success, because the data is saved. Work whose task never started or never finished is restarted by T-389.
- Reason: RULES §4.2 (enqueue only after the commit). Async callbacks can enqueue without blocking the event loop (RULES §4.3). A 500 after a saved commit would be wrong, and a user retry could create a duplicate.
- Alternatives: SQLAlchemy `after_commit` event (rejected: sync only, so enqueuing would block the event loop); raising the callback error as a 500 (rejected: the data is already saved).
- Details: RULES §4.2; TASKS T-389

#### D-058 · 2026-11-28 · No automatic Data API rights on new tables
- Decision: The first migration (T-038) removes the default rights that the role `postgres` gives `anon`, `authenticated` and `service_role` on new tables, sequences and functions in `public` (`ALTER DEFAULT PRIVILEGES … REVOKE ALL`). So new tables start without Data API rights in every database: development, TestDB, CI and production. `supabase/config.toml` also sets `auto_expose_new_tables = false` for fresh local setups. This is a second lock; the main lock stays in every table migration: RLS on, no policies, rights revoked from `anon` and `authenticated` (DATA_MODEL §8). Exception to RULES §9: the downgrade of this migration does not give the rights back, because that would open new tables again; the rest of the downgrade works.
- Reason: A table whose migration forgets the revoke is still closed. The config setting alone did not change the existing local database (a restart kept the rights, checked 2026-11-28), and it does not reach other databases; a migration works the same everywhere and is tested. The default rights of `supabase_admin` cannot be changed by `postgres` and stay; they only affect tables made in the Supabase Dashboard, which we do not use. The revoke in each table migration is still needed, because default rights can change outside our code (for example a Supabase update). Supabase changed its own default the same way (new projects from 2026-05-30, all projects from 2026-10-30). The TestDB had no default rights before (checked 2026-11-28).
- Alternatives: Keep `true` (rejected: new tables open in development, different from the TestDB and production); only the config setting (rejected: it did not change the existing database and does not reach the TestDB or production); `supabase db reset` (rejected: deletes the TestDB and fixes only one computer); a revoke once by hand (rejected: RULES §9); a downgrade that gives the rights back (rejected: it opens new tables again).
- Details: DATA_MODEL §8, §9; TASKS T-038, T-374

#### D-059 · 2026-12-01 · PDF preview in a frame
- Decision: Inline responses of `GET /downloads/{download_token}` (PDF preview, original page view) send `frame-ancestors` with the frontend origin (`FRONTEND_BASE_URL`); attachment downloads and every other API response keep `frame-ancestors 'none'`. The frontend CSP allows the API origin as a frame source. On phones the screen also offers "open in a new tab". This replaces the CSP rule of D-111 for inline downloads only.
- Reason: PRD R-04 shows the draft inside the app. A new tab breaks the one-time token on reload and takes the user out of the app. Framing only by our own origin keeps the clickjacking protection.
- Alternatives: Preview only in a new tab (rejected: a reload burns the one-time token, and the user leaves the app); framing allowed for all API responses (rejected: it removes the clickjacking protection from every response).
- Details: SECURITY §7, §12; ARCHITECTURE §11.1; SCREENS §9 SC-O6; MEMORY D-111

#### D-170 · 2026-12-03 · Supabase Free plan: leaked-password check and 30-day session limit in the backend
- Decision: Production stays on the Supabase Free plan. The backend rejects leaked passwords with a Have I Been Pwned range check: only the first 5 characters of the SHA-1 hash leave the server (k-anonymity), with the header `Add-Padding: true`; a password is leaked when its count is at least 1; timeout 3 seconds, no retry; if the service fails or is too slow, the password is allowed and a warning without any password data is logged. Every new password goes through the backend: registration (T-085) and `POST /me/password` (T-391) for the reset link and the settings page; the browser no longer sets passwords with Supabase Auth. The backend ends a user session when the authentication time in the token is 30 days old or more (`401 session_expired`, and the Supabase session is revoked), like the 8-hour admin limit. `supabase/config.toml` has no `[auth.sessions]` time-box, so local behaves like production.
- Reason: Developer decision: no paid Supabase plan. Supabase offers the leaked-password check and the session time-box only on Pro and above; TOTP MFA is free on all plans (Supabase docs, checked 2026-12-03). Fail open, because the 12-character minimum still applies and an outage of an outside service must not block registration. A check only at registration or only in the browser would leave a gap.
- Alternatives: Pro plan (rejected: monthly cost); check only at registration (rejected: the reset link and the settings page would skip it); check in the browser before `updateUser` (rejected: can be skipped); fail closed with `503` (rejected: an outside outage blocks registration); the backend stores the first time it sees each `session_id` (rejected for now: needs storage; used only if T-071 shows that the authentication time changes on token refresh).
- Details: SECURITY §4.1–§4.2; TASKS T-071, T-085, T-101, T-102, T-390 – T-393; MEMORY K-04, K-08

#### D-171 · 2026-12-03 · Repository becomes private after the project is finished
- Decision: The GitHub repository stays public until the project is finished. After the project is finished, the developer switches it to private.
- Reason: Developer decision: protecting the code for business and production use.
- Alternatives: not compared.
- Details: MEMORY D-051; TASKS T-394

#### D-172 · 2026-12-04 · Authentication time from the `amr` claim
- Decision: The backend takes the authentication time from the `amr` claim of the Supabase access token. The 30-day user limit and the 8-hour admin limit use the smallest timestamp in `amr` (the session start). The 5-minute recent login uses only the timestamp of the `password` entry. The MFA level is the `aal` claim (`aal1`, `aal2`).
- Reason: Developer decision after the T-071 run with real local tokens: a token refresh keeps the `amr` timestamps, `session_id` and `aal` and changes only `iat` and `exp`, also after the TOTP step; the TOTP step keeps `session_id` and the `password` timestamp and adds a `totp` entry; a new password login has a new `session_id` and a new `password` timestamp; the session from the sign-up email code has only an `otp` entry; the tokens have no `auth_time` claim.
- Alternatives: the `password` timestamp for all three limits (not chosen: the session from the sign-up email code has no `password` entry); the newest `amr` timestamp (not chosen: a new TOTP step in the same session would move the 8-hour admin limit); storing the first time the backend sees each `session_id` (D-170; not needed, because a refresh keeps the `amr` timestamps).
- Details: SECURITY §4.2; API_DESIGN §2.4; TASKS T-071, T-075, T-393; MEMORY D-170, K-04

#### D-173 · 2026-12-04 · Signup code from Supabase Auth, checked with `POST /auth/v1/verify`
- Decision: The "Confirm signup" email of Supabase Auth sends the 6-digit code (`{{ .Token }}` in `supabase/templates/confirmation.html`). The backend creates the user with `POST /auth/v1/signup` and the publishable key; Supabase sends the email. The backend checks the code with `POST /auth/v1/verify` (`type` `signup`) and the publishable key. It never returns or logs the tokens of the session that this call returns, and ends that session at once with `POST /auth/v1/logout?scope=local`; the user then logs in with the password. "Send the code again" uses `POST /auth/v1/resend` with `type` `signup`. No own code and no Mailjet fallback.
- Reason: Developer decision after the T-072 run against the local Supabase (emails in Mailpit): the email has the subject "Your confirmation code" and a 6-digit code; sign-up returns no session; a password login before confirming gets `400 email_not_confirmed`; the right code gets `200` with a session and a confirmed email; a wrong code, a used code and a code tried after 10432 seconds (`otp_expiry` 3600) all get `403 otp_expired` ("Token has expired or is invalid"); a resend after 61 seconds sends a new email with a different code, the old code then gets `403 otp_expired` and the new code `200`; `type` `email` also confirmed a sign-up code (`200`); after the logout (`204`) the refresh token gets `400 refresh_token_not_found` and `GET /auth/v1/user` with the access token gets `403 session_not_found`, while the backend's own JWKS check (D-053) does not ask Supabase, so for the backend the access token stays valid until it expires (not tested in the run; it follows from D-053); locally 5 emails in about one minute were all sent, although `email_sent = 2`.
- Alternatives: the browser calls `verifyOtp` itself (not chosen); own code in our database, sent with Mailjet (not chosen); creating the user with the Admin API and the secret key (not tested); not ending the session (not chosen); returning the tokens to the frontend (not chosen); `scope=global` for the logout (not chosen).
- Details: ARCHITECTURE §7.8, §13.5; API_DESIGN §4.2; TASKS T-072; MEMORY D-053, D-170, K-05, K-47, K-48

#### D-174 · 2026-12-05 · Table `users`: defaults, extra checks, rights and trigger
- Decision: `users.id` has no default (always the Supabase Auth user id). `customer_number` gets its default from the sequence `public.users_customer_number_sequence` (START 1, MAXVALUE 999999, NO CYCLE, OWNED BY the column), with CHECK `^C-[0-9]{6}$`. `account_status` has no default. Extra CHECKs: identity data present when not purged; `identity_hash` present when not purged; email lowercase and at most 254 characters; `previous_user_id <> id`. The reminder-days CHECK covers at least one value, no `NULL` value and values 1–60. No CHECK on `deleted_at`. The partial index on `identity_data_retained_until` uses `WHERE account_status = 'deleted'`. Rights on the table and the sequence are revoked from `anon`, `authenticated` and `service_role`; RLS is enabled, not forced. Status values are `StrEnum`s in `features/users/constants.py`. The model declares columns, defaults, unique constraints, the foreign key, the CHECKs and the indexes; an integration test compares it with the migrated TestDB (`compare_metadata`; replaced by `alembic check` in T-074, D-175), and a second test compares the CHECK names. Trigger name: `set_updated_at_on_users`.
- Reason: Developer decision in T-073 (answers to Q1–Q13). Each rule is tested in `tests/integration/features/users/test_users_table.py`; each of the 24 failure variants failed its target test.
- Alternatives (all not chosen): `customer_number`: a default through a function `public.next_customer_number()` that allows more than 6 digits (CHECK `^C-[0-9]{6,}$`); the backend makes the number from the sequence, with no column default. `users.id`: default `gen_random_uuid()`. `account_status`: default `'registered'`. Reminder days: also a "distinct values" check through a helper function `public.array_has_distinct_values(integer[])`; only the range 1–60. Partial index: `WHERE deleted_at IS NOT NULL`; `WHERE identity_data_retained_until IS NOT NULL`. `deleted_at`: a CHECK `account_status NOT IN ('deleted', 'purged') OR deleted_at IS NOT NULL`. Revoke: only from `anon` and `authenticated`; the same plus `FORCE ROW LEVEL SECURITY`; no revoke on the sequence. Constants: no `constants.py` yet. Model: columns only; the full model without the compare test. Trigger name: `users_set_updated_at`. Tests: a flat file `tests/integration/test_users_table.py`.
- Details: DATA_MODEL §1, §3.1, §7, §8, §9; TASKS T-073; MEMORY D-055, D-058, K-49

#### D-175 · 2026-12-05 · Table `authorities`: checks, helper function, rights, trigger and model imports
- Decision: `is_active` has no default. `display_name` is unique without case: a unique index on `lower(display_name)` instead of a unique constraint. The API limits are also CHECKs: `display_name` 1–100 characters, `description` 1–1,000 characters when not `NULL`, at most 20 `alternative_names`, each 1–100 characters and not `NULL`. `display_name`, `description` and each alternative name have no space at the start or end (`btrim`, only the normal space). An empty `description` is not allowed; the API turns `""` into `null` for `description`, and the API trims the texts before saving. The checks of each alternative name use the helper function `public.text_array_values_are_trimmed_with_length_between(text[], integer, integer)` (`IMMUTABLE`, `search_path = ''`), created in the migration, dropped in the downgrade. "No duplicates (case ignored)" in `alternative_names` stays in the API only. Rights on the table are revoked from `anon`, `authenticated` and `service_role`; `EXECUTE` on the helper function is revoked from `PUBLIC`, `anon`, `authenticated` and `service_role`; RLS is enabled, not forced. Trigger name: `set_updated_at_on_authorities`. No index on `is_active`. No delete-blocking trigger; `reject_delete()` stays for T-143. No `constants.py` (no status values). `app/database_models.py` imports every feature's `models.py`; `migrations/env.py` imports it. The shared test `tests/integration/test_database_models.py` runs `alembic check` against the migrated TestDB; it replaces the `compare_metadata` test of T-073; `tests/integration/conftest.py` does not import `app.database_models`.
- Reason: Developer decision in T-074 (answers to Q1–Q14). Each rule is tested in `tests/integration/features/authorities/test_authorities_table.py` and `tests/integration/test_database_models.py`; each of the 25 failure variants failed its target test. Failure variant P23 showed that `alembic check` compares the `lower()` index. Postgres gives `EXECUTE` on a new function to `PUBLIC`; the default-rights revoke of D-058 does not change this. If the later backend role (DATA_MODEL §8) is not the owner of the helper function, it needs `EXECUTE` on it.
- Alternatives (all not chosen): Model imports: each table test file imports every other feature's models; each table test compares only its own tables. Model test: the `compare_metadata` test in a shared file, with `tests/integration/conftest.py` importing `app.database_models`; the users compare test kept and a second one added for authorities. `is_active`: default `false`; default `true`. CHECKs: only `display_name` not empty and no `NULL` in `alternative_names`; no CHECKs. `display_name`: a plain unique constraint (case matters) with a check without case in the service; both the unique constraint and the `lower()` unique index. `description`: `''` and `NULL` both allowed; `NOT NULL` with default `''`. Length of each alternative name: a plain CHECK that joins the names with a control character and tests them with one regular expression; only in the API. Spaces: only the API trims; `btrim(value, E' \t\n\r')`. Revoke on the table: only `anon` and `authenticated`. `EXECUTE` on the helper function: revoked only from the three named roles; no revoke. Trigger name: `authorities_set_updated_at`. `is_active` index: a plain index; a partial index `WHERE is_active`. Deletes: create `reject_delete()` now and attach it to `authorities`.
- Details: DATA_MODEL §3.2, §7, §8, §9, §10; API_DESIGN §1.12; TASKS T-074; MEMORY D-058, D-174, K-49

#### D-176 · 2026-12-05 · Access token check in `core/security.py`
- Decision: The backend accepts only tokens with `alg` ES256 and a `kid` that is a non-empty text. It checks the signature with the public key of that `kid`, `aud` `authenticated`, and `iss` exactly equal to the new setting `SUPABASE_JWT_ISSUER`; `exp`, `sub`, `aud` and `iss` must be present. PyJWT's own time checks are off; our code checks `exp` with the injected `Clock` and without leeway: from the second of `exp` the token is expired. `iat` and `nbf` are not checked. `role` must be `authenticated`; it is checked but not returned. `is_anonymous` must be `false`, `aal` must be `aal1` or `aal2`, and `sub` and `session_id` must be UUIDs in their normal text form. `amr` must be a non-empty list of `{method, timestamp}` with at most one `password` entry. The result returns the `amr` list, `session_started_at` (the smallest `amr` timestamp, D-172) and `password_authenticated_at` (`None` if there is no `password` entry). Keys: from `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`; only public EC P-256 keys with a `kid`, and with `alg` ES256 and `use` `sig` when these are present. They are kept in memory for 10 minutes and never used after that. An unknown `kid` starts a new fetch at most once every 30 seconds; if that fetch fails, the old keys stay in use while they are fresh. After a failed fetch, the next fetch waits 30 seconds. Timeout 3 seconds, no retry. One lock, so requests at the same time cause one fetch. An invalid token gets `401 invalid_token`; keys that cannot be fetched give `503 service_unavailable`. The client gets only the general title as `detail`; which check failed is kept in a separate `reason` field that is never sent. For a refused token, `verify_access_token` writes one INFO log line with the reason, never the token or a claim value; a failed fetch writes one WARNING line with the error type, and nothing more is logged for `503`. `SUPABASE_URL` may have only a scheme, a host and a port. `SUPABASE_JWT_ISSUER` is its own required setting and is not built from `SUPABASE_URL`, because inside Docker the API reaches Supabase at another address than the `iss` in the tokens; it must look like `https://host/auth/v1` or `http://host:port/auth/v1`, with a valid port. Packages: `pyjwt[crypto]` added as a main dependency, and `httpx` moved from the dev group to the main dependencies; both are written with `>=` like the other packages (K-45 stays open).
- Reason: Developer decision in T-075. The T-071 token had the claims `aal`, `amr`, `app_metadata`, `aud`, `email`, `exp`, `iat`, `is_anonymous`, `iss`, `phone`, `role`, `session_id`, `sub` and `user_metadata`; `sub` was a UUID, `role` was `authenticated` and `iss` was `http://127.0.0.1:54321/auth/v1`. All T-071 tokens had `alg` ES256, the `kid` of the local JWKS key, a valid signature and `aud` `authenticated`, and no `auth_time` claim (TASKS T-071). Each rule is tested in `tests/unit/core/test_security.py` and `tests/unit/core/test_config.py` with test tokens signed by a key made in the test, without network; each of the 30 failure variants failed its target test.
- Alternatives (all not chosen): the reason as `detail` for the client; a second log line for `503` in `verify_access_token`; no wait after a failed fetch; `==` pins in `pyproject.toml` (K-45); building the issuer from `SUPABASE_URL`; the newest or the oldest `password` timestamp when there are two `password` entries; PyJWT's own time checks with the system time.
- Details: SECURITY §4.3; ARCHITECTURE §11.1; README "Local development"; TASKS T-071, T-075; MEMORY D-053, D-172, K-04, K-39

#### D-177 · 2026-12-05 · Current user: `get_current_user`, errors, headers and tests
- Decision: `get_current_user` in `core/dependencies.py` reads the header with FastAPI's `HTTPBearer(auto_error=False)`: a missing header, another scheme than `Bearer` (any letter case) or an empty token → `401 authentication_required`, and no key is fetched. The token is checked by the one `SupabaseAccessTokenVerifier` that `create_app` stores in `app.state.access_token_verifier`; it uses the one `SystemClock` in `app.state.clock`, which `get_clock` returns (`Clock` is `runtime_checkable` for this check). The account is loaded with `get_user_by_id` in `features/users/repository.py`. No `users` row, or status `registered` → `401 invalid_token`; `deleted` or `purged` → `403 account_deleted`; only `verified` and `active` pass, and any new status is refused until a task allows it. The dependency returns `AuthenticatedUser(user, access_token)`; routes use the type `CurrentUser`. `AppException` has a fixed, read-only class value `headers` that the handler sends; both `401` errors send `WWW-Authenticate: Bearer` without parameters, while `403` and `503` send none. `AuthenticationRequiredError` and `AccountDeletedError` are in `core/security.py`. Each refused account (no row, `registered`, `deleted`, `purged`) writes one INFO line with a fixed reason, without user id, session id, email or token (RULES §8). The API tests in `tests/api/test_current_user.py` use the TestDB, a fake key server and a route that exists only in their fixture; two tests prove that `create_app` never adds it. The test key and signing helpers moved to `tests/support/access_tokens.py`.
- Reason: Developer decision in T-076 (answers to Q1–Q12). FastAPI 0.165.0: `get_authorization_scheme_param` strips the text after the scheme, so `HTTPBearer(auto_error=False)` returns `None` for `Bearer` with only spaces. Each rule is tested in `tests/api/test_current_user.py`, `tests/api/test_problem_details.py`, `tests/integration/features/users/test_users_repository.py`, `tests/unit/core/test_dependencies.py` and `tests/unit/test_main.py`; each of the 22 failure variants failed its target test.
- Alternatives (all not chosen): no row → `403 account_deleted` or `404 not_found`; `registered` → a new code `403 account_not_verified`, or allowed; return only `User`, or two dependencies for token and user; the verifier from an `lru_cache` function, or built per request; reading the header by hand without an OpenAPI scheme; `HTTPBearer(auto_error=True)`; no `WWW-Authenticate` header, or one with `error="invalid_token"`; `session.get(User, id)` in the dependency, or a users service; `AccountDeletedError` in `features/users/exceptions.py`, or both errors in `core/exceptions.py`; API tests with a fake repository, or unit tests plus a few API tests; copying the token helpers, or a second helper; tests that call the dependency without a route, or a real `GET /api/v1/me` now; log lines with the user id, or no log line.
- Details: API_DESIGN §2.2, §3.3; SECURITY §4.3; RULES §8; TASKS T-076; MEMORY D-056, D-125, D-172, D-176

#### D-178 · 2026-12-06 · Access levels Active user and Plan user: dependencies, errors and tests
- Decision: `get_active_user` in `core/dependencies.py` takes `CurrentUser` and lets only the status `active` pass; any other status (today only `verified`) gets `403 profile_incomplete` and one INFO line "The request was refused (The profile is not complete yet.)" without user id, session id, email or token. Routes use the type `ActiveUser`. `get_plan_user` takes `ActiveUser`, so the order is token → account → profile → plan, and a `verified` account on a Plan user route gets `403 profile_incomplete`, not `account_read_only`. Until T-206 it is a placeholder that lets every active user pass; routes use the type `PlanUser`. Both dependencies are `async def`. `ProfileIncompleteError` and `AccountReadOnlyError` (both `403`, no `WWW-Authenticate`) are in `core/security.py` next to `AccountDeletedError`; `AccountReadOnlyError` is defined now and is raised only from T-206. The shared fixtures of the API tests are in `tests/api/conftest.py` (`access_level_client` with routes under `/test-only` for the current user, the active user, the plan user and `AccountReadOnlyError`), and the shared values and helpers are in `tests/support/authenticated_requests.py`.
- Reason: Developer decision in T-077 (answers to Q1–Q8). API_DESIGN §2.2 defines a Plan user as an Active user with a `trialing` or `active` subscription, so each level builds on the one below. Each rule is tested in `tests/api/test_access_levels.py`; each of the 8 failure variants failed its target tests. Failure variant M6 showed that a read-only refusal writes no log line; T-206 decides about that line and its test.
- Alternatives (all not chosen): the errors in `core/exceptions.py` or `features/users/exceptions.py`; `AccountReadOnlyError` only in T-206; `account_read_only` for a `verified` account on a Plan user route; no log line for `profile_incomplete`; the new tests in `test_current_user.py`; importing the helpers from `tests/api/conftest.py`, or copying them into both test files.
- Details: API_DESIGN §2.2, §3.3; ARCHITECTURE §4.1; RULES §8; TASKS T-077, T-206; MEMORY D-177

#### D-179 · 2026-12-06 · Last activity: when and how `last_login_at` is written
- Decision: `get_current_user` in `core/dependencies.py` gets the injected `Clock` through `get_clock`. After all status checks it writes `users.last_login_at` = now when the stored value is empty or older than now minus `LAST_ACTIVITY_UPDATE_INTERVAL`. This is `timedelta(days=1)`, a constant in `features/users/constants.py`, not a setting. A value exactly 24 hours old is still fresh. The check first runs on the loaded row, so a fresh value sends no query. Only an outdated value calls `update_last_login_at` in `features/users/repository.py`, which sends one conditional `UPDATE users … WHERE id = :id AND (last_login_at IS NULL OR last_login_at < :outdated_before)` and never commits. The write is part of the request's transaction, so it is rolled back when the request fails later (for example `403 profile_incomplete`). No log line is written. Every access level (User, Active user, Plan user) gets it through `CurrentUser`. No code relies on the update changing the loaded `User` object; the tests read the row again with a new session (`read_last_activity` in `tests/support/authenticated_requests.py`).
- Reason: Developer decision in T-078 (answers to Q1–Q6, all A). API_DESIGN §2.5 says "older than one day" and "at most one write per user per day". ARCHITECTURE §11 does not list this value, so RULES §4.1 does not ask for a setting. Each rule is tested in `tests/api/test_last_activity.py` (14 cases) and `tests/integration/features/users/test_users_repository.py` (4 new cases). Each of the 7 failure variants failed exactly its target tests, on their own assertions.
- Alternatives (all not chosen): 24 hours or more (`<=`); a change of the Berlin calendar day; setting only the ORM attribute; a conditional `UPDATE` on every request; a separate short transaction that commits at once; a separate dependency that each route must add; a setting in `core/config.py`; a DEBUG log line.
- Details: API_DESIGN §2.5; DATA_MODEL `users`; RULES §4.1, §4.2, §8, §10.2; TASKS T-078, T-342, T-343; MEMORY D-056, D-125, D-177, D-178

#### D-180 · 2026-12-09 · Rate limiter: fixed windows in Redis, switch for Redis down, Redis settings and tests
- Decision: `core/rate_limit.py` counts requests in fixed windows. A `RateLimit` has a `name` (not empty, no `:`), a `limit` and `window_seconds` (both larger than 0) and the switch `allow_requests_when_store_unavailable`, which has no default, so every limit must choose. `RateLimiter.check_rate_limit(rate_limit, identifier)` takes the window number from the injected `Clock` (not from Redis) and adds 1 to the counter `rate_limit:<name>:<window number>:<identifier>`. One Redis transaction runs `INCR` and `EXPIRE … NX`: the expiry is the window length and is set only for a new counter. A count above the limit raises `RateLimitExceededError`: `429 rate_limited`, title "Too many requests", and `Retry-After` with the seconds until the window ends, rounded up. For this, `AppException` got `get_response_headers()` (default: the class value `headers`), which the error handler uses. When Redis cannot be reached, answers too slowly (1 second to connect and for each answer) or refuses the command, the store raises `RateLimitStoreUnavailableError`, so no Redis error type leaves the store. The limiter writes one WARNING line with the limit name and the value of the switch, never the identifier, and then the switch decides: `true` lets the request pass (fail open); `false` gives `503 service_unavailable` (fail closed). `create_app` makes the Redis client from `REDIS_URL` without connecting, stores the limiter in `app.state.rate_limiter` (`get_rate_limiter` in `core/dependencies.py`) and closes the client when the app stops, also when closing the database fails first. No route uses the limiter yet (the groups come in T-080). Settings: `REDIS_URL` is required (scheme `redis` or `rediss`, a host and a valid port; kept as a secret). `TEST_REDIS_URL` is optional and only for tests: its path must name a database from 1 to 15, it has no query or fragment, and it must not have the same host, port and database as `REDIS_URL` (the password does not count); no error message shows a value. A second guard in `tests/support/redis_test_database.py` runs `FLUSHDB` only when the client's own database is 1 to 15. `tests/conftest.py` sets `REDIS_URL` to `redis://127.0.0.1:1/0`, where nothing listens, so only the Redis tests reach a real Redis. Package `redis` 8.2.0 (exact version, uploaded 2026-11-23, older than 7 days, D-153). CI: the backend job has a Redis service container (`redis:8.12.0-alpine`) and `TEST_REDIS_URL=redis://127.0.0.1:6379/15`; the other jobs use an invented `REDIS_URL`. Rule: the Redis image version in `docker-compose.yml` and in `ci.yml` (`services.redis.image`) must be the same. Dependabot changes only the compose file, so a Redis update changes both files in one pull request (like the other versions in `ci.yml`, D-153).
- Reason: Developer decision in T-079 (answers to Q1–Q7: Q1 C, Q2 C, Q3 A, Q4 A, Q5 A, Q6 A, Q7 A). Q1 C: the rules and the `429` answer are tested with an in-memory counter store and a fixed clock; only the Redis store (`tests/integration/test_redis_rate_limit_counter_store.py`) and the guard of the test database (`tests/integration/test_redis_test_database.py`) run against a real Redis. Q2 C: each limit chooses fail open or fail closed. Developer decision during T-079: the tests must never empty database 0 or the database of `REDIS_URL`; this is guarded by the settings check, by a second check before `FLUSHDB`, and by the unreachable `REDIS_URL` in `tests/conftest.py`; the two URLs are compared by host, port and database. Tests: 788 passed with 100% coverage; pip-audit found no known vulnerabilities; each of the 26 failure variants failed its target tests, each with at least one failure on its own assertion or `pytest.raises`.
- Alternatives (all not chosen): tests only with fakeredis; tests only with a real Redis; always fail open; always fail closed; sliding window counter; sliding log; optional `REDIS_URL`; a `REDIS_TIMEOUT_SECONDS` setting; an optional headers argument for every `AppException`; deciding the IP keys now; comparing `TEST_REDIS_URL` and `REDIS_URL` as raw text.
- Details: SECURITY §11; ARCHITECTURE §9.2, §11.1, §13.3; API_DESIGN §1.9; README "Local development"; TASKS T-079, T-080; MEMORY D-153, D-179

#### D-181 · 2026-12-09 · Rate limit groups: client IP address, hashed IP keys and the general limits
- Decision: `core/rate_limit_groups.py` builds `RateLimitGroups` with `build_rate_limit_groups(settings)`. It has six limits, each with a value from the settings, a window and a Redis-down switch (D-180): `general_ip` 120 per 60 seconds, fail open; `general_user` 60 per 60 seconds, fail open; `authentication` 10 per 900 seconds, fail closed; `upload` 20 per 3,600 seconds, fail closed; `chat` 10 per 60 seconds, fail closed; `export` 3 per 86,400 seconds, fail closed, a fixed window from 00:00 UTC. The six `RATE_LIMIT_*` settings are optional, with the SECURITY §11 values as defaults, and must be larger than 0. The windows and switches are fixed in code. `core/client_ip_address.py` finds the client IP address. With the setting `TRUSTED_PROXY_COUNT` (default 0, not negative) at 0, it uses the address of the direct connection and ignores `X-Forwarded-For`. With N larger than 0, it uses the N-th entry from the right of all `X-Forwarded-For` headers, joined in the order they were sent. A missing header, too few entries, or an entry that is not an IP address (also one with a port) gives no address. The counter identifier is the HMAC-SHA256 of the address with the new required secret `RATE_LIMIT_IP_HASH_KEY` (32 random bytes, standard base64; must not be equal to `IDENTITY_HASH_KEY` or to any key in `ENCRYPTION_KEYS`), as 64 hexadecimal characters, so Redis never holds an address. An IPv6 address counts as its /64 network, and an IPv4-mapped IPv6 address counts as the plain IPv4 address. Without an address, the identifier is `unknown` (one shared counter) and one WARNING line without an address is written. `GeneralRateLimitMiddleware` (ASGI) checks `general_ip` for every HTTP request except `/health`. `create_app` adds it first, so it runs inside the security header, CORS, request size and request id middleware, and CORS answers preflights before it. `create_app` stores the groups, `TRUSTED_PROXY_COUNT` and the key in `app.state`. `get_current_user` checks `general_user` by user id after the token check and before the database read. `core/dependencies.py` has `check_authentication_rate_limit` (by client IP identifier), `check_upload_rate_limit` and `check_chat_rate_limit` (by user id, after the plan check), and `check_export_rate_limit` (by user id, after the login check). No route uses them yet. Uvicorn starts with `--no-proxy-headers` in `server_side/Dockerfile` and in `docker-compose.yml`, so only our code reads `X-Forwarded-For`. In tests, the autouse fixture `use_in_memory_rate_limit_counter_store` in `tests/conftest.py` gives the app an in-memory counter store; a test marked `real_rate_limit_store` keeps the real one. CI sets a fixed test value for `RATE_LIMIT_IP_HASH_KEY`. No new package.
- Reason: Developer decision in T-080 (answers to Q1 to Q9, all A). Developer decision during T-080: there is no `X-Request-ID` response header, so a unit test in `tests/unit/test_main.py` checks the middleware order (option A). Developer decision during T-080: `docker-compose.yml` also starts the API with `--no-proxy-headers` (option A, commit a395ee9), so local and production start the API the same way. The fail-closed groups protect against code guessing (K-48), and letter reading, chat answers and exports run as background tasks with Redis as the broker (ARCHITECTURE §1, §7.10, §8), so they could not run during an outage anyway. Tests: 893 passed with 100.00% coverage. Each of the 28 failure variants (M1–M27, M18b) failed its target tests, each with at least one failure on its own assertion or `pytest.raises`; pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Uvicorn's own proxy handling with `--forwarded-allow-ips`; the leftmost `X-Forwarded-For` entry; the raw IP address in Redis; SHA-256 without a key; reusing `IDENTITY_HASH_KEY`; each IPv6 address counted alone; counting CORS preflights; the general per-IP limit as a dependency on each route; a rolling 24-hour window for exports; required `RATE_LIMIT_*` settings; windows and switches as settings.
- Details: SECURITY §11, §13; ARCHITECTURE §4.1, §9.2, §11.1, §12.2; API_DESIGN §1.9, §3; README; TASKS T-080; MEMORY D-112, D-180, K-48, K-54

#### D-182 · 2026-12-10 · Auth adapter interface and fake
- Decision: `app/integrations/authentication/base.py` has `AuthenticationAdapter`, a `typing.Protocol` marked `@runtime_checkable`, with eight async methods: `create_unconfirmed_user(email, password) -> UUID`, `verify_signup_code(email, code)`, `resend_signup_code(email)`, `send_password_reset_email(email)`, `set_user_password(user_id, new_password)`, `disable_user(user_id)`, `enable_user(user_id)` and `revoke_sessions(access_token, scope)`. `SessionRevocationScope` has `current_session`, `other_sessions` and `all_sessions`. `verify_signup_code` ends the session of the code check inside the adapter and returns nothing (D-173). Passwords and access tokens are `SecretStr`. The errors are plain exceptions with the base `AuthenticationAdapterError`: `AuthenticationServiceUnavailableError`, `VerificationCodeInvalidError` (one error for a wrong, expired or used code), `PasswordRejectedError`, `EmailAlreadyRegisteredError` and `AuthenticationUserNotFoundError`. Services turn them into `AppException`s; no message holds an email, a password, a code or a token. `fake.py` has `FakeAuthenticationAdapter`: users, codes and sent emails in memory; codes count up from `000001`, so a resend gives a new code and the old one stops working; `expire_signup_code(email)` for tests; `is_unavailable` makes every method raise the unavailable error; `rejected_passwords`; it records ended code-check sessions, reset emails and revoked sessions. No app wiring and no new setting; the first route task adds the dependency. A method for the reactivation code waits for T-089. T-082 decides, with the real Supabase answers, what happens for an invalid or expired access token in `revoke_sessions` and for an email that is already registered. No new package.
- Reason: Developer decision in T-081 (answers to Q1 to Q11, all A). The interface keeps Supabase out of the services, so services can be tested with the fake (ARCHITECTURE §8, RULES §4.1). The code-check session never leaves the adapter (D-173). `@runtime_checkable` lets a test check with `isinstance` that the fake has every method of the interface. Tests: 43 tests in `tests/unit/integrations/authentication/test_fake_authentication_adapter.py`; all 936 tests passed with 100.00% coverage. Each of the 23 mutations (M1–M23) failed its target tests on their own assertion or with "DID NOT RAISE" from `pytest.raises`. For M9 (the returned user id) and M11 (the first signup code), only the target test counts; the other failed tests count as extra only. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): one file `integrations/authentication.py`; the fake in `tests/support/`; `abc.ABC`; only the methods named in the task, without resend; a reactivation code method now; only `revoke_all_sessions_of_user(user_id)`; three separate revoke methods; returning the code-check tokens to the service; `AppException` subclasses in the adapter; plain `str` for passwords and tokens; random codes with a clock; an `AUTHENTICATION_PROVIDER` setting now.
- Details: ARCHITECTURE §4.1, §8; API_DESIGN §2.1, §4.2; SECURITY §4.1–§4.2; TASKS T-081, T-082, T-087, T-089, T-391, T-393; MEMORY D-170, D-173

#### D-183 · 2026-12-10 · Supabase auth adapter: keys, answers of Supabase Auth and errors
- Decision: `app/integrations/authentication/supabase.py` has `SupabaseAuthenticationAdapter(supabase_url, publishable_key, secret_key, http_transport=None)`, which implements the eight methods of D-182. Each call makes a new `httpx.AsyncClient` with a timeout of 10 seconds (a constant) and no retry. The public Auth calls send the publishable key in the `apikey` header: `POST /auth/v1/signup`, `/verify` (`type` `signup`), `/resend` (`type` `signup`), `/recover` (no `redirect_to`) and `/logout?scope=…`. The admin calls (`PUT /auth/v1/admin/users/{id}`) send the secret key only in the `apikey` header, without `Authorization`. `revoke_sessions` sends the user's access token as `Authorization: Bearer`, with the scope `local`, `others` or `global` for `current_session`, `other_sessions` or `all_sessions`. `disable_user` sets `ban_duration` `876000h`; `enable_user` sets `none`. The adapter reads `error_code` from the error body. Answers: sign-up `200` with an empty `identities` list, or `422` with `email_exists` or `user_already_exists` → `EmailAlreadyRegisteredError`. `422 weak_password` (sign-up and set password) → `PasswordRejectedError`. `403 otp_expired` on the code check → `VerificationCodeInvalidError`. `404 user_not_found` on an admin call → `AuthenticationUserNotFoundError`. `429` on `resend` or `recover` → return normally with one INFO line "Supabase Auth sent no new email for now". `403` with `session_not_found` or `bad_jwt` on `revoke_sessions` → done, with one INFO line "There was no session left to end". The code is right but ending its session fails → one WARNING line with only the error type, and the method returns normally. Every other answer (also `429` on sign-up, another `422` code, or a body without a valid user id or access token) and every `httpx.HTTPError` → `AuthenticationServiceUnavailableError`, with one WARNING line with operation name, status and error code. No log line has an email, a password, a code, a token or the answer body. New required settings `SUPABASE_PUBLISHABLE_KEY` and `SUPABASE_SECRET_KEY` (`SecretStr`) must start with `sb_publishable_` and `sb_secret_`; the error message never shows the value. CI uses invented values. No app wiring, and no new package.
- Reason: Developer decision in T-082 (answers to Q1 to Q11, all A; Change 1 A, Change 2 confirmed, Change 3 A). Probe against the local Supabase (2026-12-10): admin calls with only `apikey: <secret key>` `200`; `apikey` and Bearer `200`; the publishable key `403 not_admin`; Bearer only `401 no_authorization`. Sign-up `200` with the user at the top level; the same unconfirmed email again within 60 seconds `429 over_email_send_rate_limit`; a confirmed email again `422 user_already_exists`; the answer `200` with an empty `identities` list was not seen (Change 1: the check stays). Weak password `422 weak_password` on sign-up and on the admin call. Wrong code `403 otp_expired`; right code `200` with a session; logout `local`, `others` and `global` `204`; an ended session `403 session_not_found`; a broken token `403 bad_jwt` (Change 2: only these two `403` answers count as done). `resend` and `recover` `200` also for an unknown email, and `429 over_email_send_rate_limit` when sent again at once. Ban `876000h` `200`, login while banned `400 user_banned`, ban `none` `200`, login again `200`. Unknown admin user `404 user_not_found`. Error body keys `code`, `error_code` and `msg`. The adapter phase (15 steps with the real adapter) matched every expected answer. Change 3: a test proves that a `429` on sign-up raises unavailable. Tests: 67 cases in `tests/unit/integrations/authentication/test_supabase_authentication_adapter.py` and 6 in `tests/unit/core/test_config.py`; all 1009 tests passed with 100.00% coverage. Each of the 33 failure variants (M1 to M33) failed its target tests, on their own assertion or with "DID NOT RAISE" from `pytest.raises`. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: the secret key for every call; creating the user with the Admin API and the secret key, then `/resend`. Q2: settings without a prefix check; keys only as constructor arguments now. Q3: one shared client made in `create_app`. Q4: 3 seconds. Q5: only the `422` codes; never raising `EmailAlreadyRegisteredError`. Q6: raising unavailable. Q7: raising unavailable for `429`. Q8: a new error `AccessTokenRejectedError` in `base.py`; raising unavailable; also counting `401`. Q9: deleting the Supabase user. Q10: `redirect_to` with `FRONTEND_BASE_URL` now. Q11: only one run of the adapter after the code; a pytest integration test with a marker that CI skips. Change 1: only the `422` codes. Change 3: no test for `429` on sign-up.
- Details: ARCHITECTURE §8, §11.1; SECURITY §13; API_DESIGN §4.2; README "Local development"; TASKS T-082, T-084, T-102, T-393; MEMORY D-052, D-170, D-173, D-182, K-55, K-56

#### D-184 · 2026-12-10 · 30-day user session limit in get_current_user
- Decision: `get_current_user` in `core/dependencies.py` checks the session after the token check and after the general limit per user, and before the account is read. The session start is `VerifiedAccessToken.session_started_at`, the smallest `amr` time (D-172). If it is 30 days or more before "now" from the injected clock (`USER_SESSION_LIFETIME = timedelta(days=30)` in `core/security.py`, a constant, no setting), the request gets `401 session_expired` (`SessionExpiredError` in `core/security.py`, with `WWW-Authenticate: Bearer`), also for a deleted account. Before that it writes one INFO line "The request was refused (The session is older than 30 days.)" and ends the current Supabase session with `revoke_sessions(token, current_session)`. If that fails with an `AuthenticationAdapterError`, the answer stays `401 session_expired`, with one WARNING line with only the error type. `create_app` stores one `SupabaseAuthenticationAdapter` in `app.state.authentication_adapter`; `get_authentication_adapter` reads it and raises `RuntimeError` when it is not an `AuthenticationAdapter`. The API tests put `FakeAuthenticationAdapter` there. No new package.
- Reason: Developer decision in T-393 (answers to Q1 to Q7, all A). The check before the database read means an expired session costs no query, and the request is still counted for the limit per user. Only a token that was just checked is revoked, so it is not expired (K-56). Tests: 9 cases in `tests/api/test_session_limit.py` (one second before, at and after 30 days; the oldest `amr` entry; the revoke; a failed revoke; a deleted account; the limit count; the log line), 3 in `test_dependencies.py` and 1 in `test_main.py`; all 1022 tests passed with 100.00% coverage. Each of the 17 mutations (M1 to M17) failed its target tests, on their own assertion or with "DID NOT RAISE" from `pytest.raises`. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): the session check right after the token check, before the limit per user; the session check after the account checks, after the database read; `503 service_unavailable` when ending the Supabase session fails; a new adapter for every request from `get_settings()`, replaced in tests with `dependency_overrides`; `401 session_expired` without `WWW-Authenticate`; a setting `USER_SESSION_MAX_DAYS` in place of the constant; no log line for a refused session; a manual run against the local Supabase with an expired token to close K-56.
- Details: SECURITY §4.2, §4.3, §11; API_DESIGN §2.2, §3.3; TASKS T-101, T-393; MEMORY D-170, D-172, D-177, D-183, K-56

#### D-185 · 2026-12-10 · Users repository: encryption, row id and results
- Decision: `features/users/repository.py` gets `create_user(database_session, new_user, encryption_keys)`, `get_decrypted_user_by_id(database_session, user_id, encryption_keys)`, `update_user_identity(database_session, user_id, identity, identity_hash, encryption_keys)` and `update_user_address(database_session, user_id, address, encryption_keys)`; other queries come with the tasks that need them. Inputs and results are frozen data classes in `repository.py`: `NewUser`, `UserIdentity`, `UserAddress` and the flat `DecryptedUser` with every column as a plain value. `get_user_by_id` stays unchanged and returns the ORM `User` for the status checks of `get_current_user`, without decryption. The keys are a parameter on each function (D-121). First name, last name, date of birth (ISO text, D-122) and address line, postal code and city are encrypted with the text column helpers and the associated data `column|users|<column>|<row id>`. The row id is set once from `NewUser.id`, the Supabase Auth user id that the caller gets from `create_unconfirmed_user` (DATA_MODEL §1, D-174, D-182), and the same value is used for `users.id` and every associated data. A write never decrypts what it just wrote: its result is built from the plain values it was given, and only unchanged columns are decrypted from the row. Updates load the row with `get_user_by_id`, set the attributes and flush; no row gives `None`. A purged account (no identity columns) or a missing address gives `None` for those fields. The caller computes the identity hash (D-124) and runs the duplicate check; the repository does not catch `IntegrityError`, and the caller passes the email in lowercase. Tests: an unlock helper in the test file decrypts a raw column with the table and column names written out and the stored row id, and returns `None` on `DecryptionFailedError`, so a wrong associated data fails on the test's own assert; the start rows of the read and update tests are encrypted by a test helper, not by `create_user`.
- Reason: Developer decision in T-083 (answers to Q1 to Q8, all A). Developer additions during T-083: the row id comes from `NewUser.id` (not `uuid4()` in the repository), and the associated data (table, column, row id) must be checked by mutations that fail on the test's own assert. RULES §4.1: services work with plain values. Building the result from the plain values means a wrong associated data cannot make the repository raise right after writing. Tests: 11 integration tests in `tests/integration/features/users/test_users_repository.py`; all 1033 tests passed with 100.00% coverage, and pip-audit found no known vulnerabilities. Each of the 30 mutations (M1 to M30, including the table name, the column names and the row id in the associated data) failed its target tests on their own assertion; for M23, M26 and M28 the planned extras were corrected during the run (M23: T2, T7, T8, T10; M26: T8, T10; M28: T7, T10).
- Alternatives (all not chosen): Q1: also lookups by identity hash and email and a status update now; one general `update_user(**fields)`. Q2: the ORM `User` plus a separate decrypt function; a Pydantic model in `schemas.py`. Q3: replacing `get_user_by_id` with a decrypting version. Q4: a `UsersRepository` class with session and keys. Q5: `update(User)…returning(User)`. Q6: the repository builds the identity hash. Q7: a new `UserAlreadyExistsError`. Q8: a new test file; a shared key helper in `tests/support/`. Also: decrypting the just-written row for the result; `uuid4()` in the repository for the row id.
- Details: RULES §4.1, §4.2; DATA_MODEL §1, §3.1, §5; SECURITY §5.2, §5.3; ARCHITECTURE §5, §7.8; TASKS T-083, T-084, T-085, T-092, T-093; MEMORY D-121, D-122, D-124, D-174, D-177, D-182

#### D-186 · 2026-12-11 · Registration decision: checks, result, errors and repository protocol
- Decision: `decide_registration(database_session, email, identity, *, users_repository, identity_hash_key)` in `features/users/service.py` only reads and decides; T-396 creates the account. It lowercases the email, normalises the names and the date of birth (D-123) and builds the identity hash with the `SecretBytes` key from the settings (D-124). The identity is checked first, then the email. A match with a `deleted` account → `ReactivationAvailableError` (`409 reactivation_available`). A match with any other status except `purged` (today `registered`, `verified` and `active`; a status added later also blocks) → `PossibleExistingAccountError` (`409 possible_existing_account`). A `purged` match is allowed and gives its id as `previous_user_id`. Then a used email (also the email of a deleted account) → `PossibleExistingAccountError`. An allowed registration returns the frozen `RegistrationDecision(email, identity_hash, previous_user_id)`. The errors are in `features/users/exceptions.py` with the short titles "Possible existing account" and "Reactivation available"; the codes are in `UsersErrorCode` in `constants.py`. Each refusal writes one INFO line "A registration was refused." with only `extra={"refusal_reason": …}` (`RegistrationRefusalReason`: `identity_matches_account`, `identity_matches_deleted_account`, `email_is_used`); no email, name, hash or id. A name that is empty after normalisation raises `ValueError`, so T-085's validation must stop it first. The service gets the repository as the `typing.Protocol` `UsersRepository` with two methods: the real caller passes the module `app.features.users.repository` (PEP 544), and the tests pass `FakeUsersRepository` in `tests/support/fake_users_repository.py`, which compares exactly and never checks unique columns. The new repository functions `get_user_by_identity_hash` and `get_user_by_email` return the ORM `User`. No new package.
- Reason: Developer decision in T-084 (answers to Q1 to Q7, all A). Developer decisions during T-084: the smaller "decide only" scope, with the new task T-396 for creating the account; short titles like the other errors, in place of the sentence titles of Q6 A. API_DESIGN §4.2 blocks "an account that is not deleted". Checking the identity first keeps the reactivation offer when the email matches too, and an unknown status fails closed. Proof of the protocol: the module-level `REAL_USERS_REPOSITORY: UsersRepository = repository` in `test_registration_service.py` makes mypy check the module against the protocol, and `mypy app tests` passed. Tests: 19 unit tests and 4 repository integration tests; all 1056 tests passed with 100.00% coverage. Each of the 21 mutations (M1 to M21) failed its target tests, on their own assertion or with "DID NOT RAISE", with only the planned extras. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): T-084 also creating the Supabase user and the row. Q1: a wrapper class around the repository module; each lookup as its own function parameter. Q2: treating `registered` differently. Q3: email first. Q4: lowercasing in the T-085 schema. Q5: an outcome enum for all four cases. Q6: no log line; the errors defined in T-085; full sentences as titles. Q7: a list of allowed statuses.
- Details: ARCHITECTURE §4.2, §5, §7.8; DATA_MODEL §5, §11; API_DESIGN §3.5, §4.2; RULES §4.1, §7, §8; TASKS T-084, T-085, T-396; MEMORY D-123, D-124, D-174, D-185, K-55

#### D-187 · 2026-12-11 · Account creation at registration: order, purge hash, errors and K-55
- Decision: `register_user(database_session, email, password, identity, *, users_repository, authentication_adapter, identity_hash_key, encryption_keys, clock)` in `features/users/service.py` is the one service call of `POST /registrations` (T-085). It runs `decide_registration` (D-186), then `create_unconfirmed_user(registration_decision.email, password)`, then, after a purge, `clear_identity_hash_of_purged_user`, then `create_user` with the Supabase user id as row id, status `registered` and `previous_user_id`; both consent times are one `clock.now()`. The adapter errors become: `EmailAlreadyRegisteredError` → `PossibleExistingAccountError` (`409 possible_existing_account`) with one INFO line "A registration was refused." and `refusal_reason` `email_is_registered_in_authentication`; `PasswordRejectedError` → the new `PasswordRejectedError` in `features/users/exceptions.py` (`422 password_rejected`, `UsersErrorCode.PASSWORD_REJECTED`, title "Password rejected"); `AuthenticationServiceUnavailableError` → the new `RegistrationServiceUnavailableError` (`503 service_unavailable`, title "Service unavailable", like `TokenVerificationUnavailableError`). The adapter module is imported as `authentication_base`, so the two password error names do not clash. The new repository function `clear_identity_hash_of_purged_user(database_session, user_id)` sends `UPDATE users SET identity_hash = NULL WHERE id = :id AND account_status = 'purged'` at once, before the insert, so the unique hash never exists twice; both writes are in the request's one transaction. If the insert fails after the Supabase user exists, the error goes up, the request rolls back and the unconfirmed Supabase user stays (the adapter has no delete method). The `UsersRepository` protocol and `FakeUsersRepository` get `clear_identity_hash_of_purged_user` and `create_user`; the fake records `created_users` and `recorded_operations`. No new package.
- Reason: Developer decision in T-396 (answers to Q1 to Q7: Q1 A; Q2 A, confirmed by the probe; Q3 to Q7 A). K-55 probe against the local Supabase (2026-12-11, raw requests only, because `supabase/config.toml` has `email_sent = 2` per hour): a sign-up of an invented unconfirmed email gave `200`; a second sign-up of the same email after 65 seconds with another password gave `200` with the same user id and one identity; the test user was deleted (`remaining=0`). So a new try heals a Supabase user without a row. RULES §4.1: one service call per route. Developer decisions during T-396: test names in the form `test_<action>_<result>_when_<condition>`; the guard test I3 (clear, then create with the same hash, one commit) without a mutation; the comment of the new refusal reason cites D-183, not K-55. Tests: 19 unit test cases in `tests/unit/features/users/test_account_creation_service.py` and 3 repository integration tests; all 1078 tests passed with 100.00% coverage. Each of the 21 mutations (M1 to M21) failed its target test on its own assertion. Extras: M8 T6; M15 to M18 the matching mapping test; M20 and M21 I3 with `IntegrityError` (recorded before the run); for M14 the extras T11 and T13[password_rejected] ("DID NOT RAISE": the rejected password is no longer sent) were corrected during the run. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: leaving K-55 open. Q2: catching `IntegrityError` and answering `409`; a new adapter method `delete_user` to undo the Supabase user. Q3: a separate `create_registered_account(decision, …)` with two service calls in the router. Q4: a general `ServiceUnavailableError` in `core/exceptions.py`. Q5: no log line. Q6: the caller passes both consent times; tests in `test_registration_service.py`. Q7: clearing through the ORM object and the flush order.
- Details: ARCHITECTURE §7.8, §8; DATA_MODEL §5; API_DESIGN §3.3, §4.2; RULES §4.1, §4.2, §8; TASKS T-084, T-085, T-396; MEMORY D-183, D-185, D-186, K-55

#### D-188 · 2026-12-11 · Leaked-password check: Have I Been Pwned adapter, fake and fail open
- Decision: `app/integrations/leaked_passwords/base.py` has `LeakedPasswordChecker`, a `typing.Protocol` marked `@runtime_checkable`, with one method `async is_password_leaked(password: SecretStr) -> bool`. `have_i_been_pwned.py` has `HaveIBeenPwnedLeakedPasswordChecker(http_transport=None)`: SHA-1 of the UTF-8 password (`usedforsecurity=False`) in upper-case hex; only the first 5 characters go to `GET https://api.pwnedpasswords.com/range/{prefix}` with `Add-Padding: true` and `User-Agent: Behoerdenbrief-Assistant`; each call opens its own `httpx.AsyncClient`. The password is leaked when its suffix is listed with a count of 1 or more; the whole answer is read; empty lines are skipped; a line that is not `SUFFIX:COUNT` with ASCII digits makes the whole answer broken. Base URL, User-Agent and the 3-second timeout are module constants; the timeout constant is read at call time and used for `asyncio.timeout` (the whole call) and for `httpx` (each step); no retry. The adapter fails open itself: a status other than 200 (also 301), `httpx.HTTPError`, `TimeoutError` or `BrokenRangeAnswerError` returns `False` and logs one WARNING "Leaked-password check failed; the password is allowed" with only the `extra=` fields `operation` (`check_leaked_password`) and `status_code` or `error_type`; no bare `Exception` is caught; no log line has the password, the hash, the prefix or the answer body. `fake.py` has `FakeLeakedPasswordChecker(leaked_passwords=None)`: it copies the set and counts the checks in `checked_password_count`. No app wiring and no new setting; T-085 adds the wiring and uses the fake in tests, CI and E2E. No new package (`httpx` is already a dependency).
- Reason: Developer decision in T-390 (answers to Q1 to Q11: Q1 to Q9 A, Q10 B, Q11 A). D-170: k-anonymity, `Add-Padding: true`, count of at least 1, 3 seconds, no retry, fail open with a warning. Developer decisions during T-390: catch only the three named errors; the WARNING has `extra=` fields only; the constant names have no `PASSWORD` in them (ruff S105): `HAVE_I_BEEN_PWNED_OPERATION_NAME` and `LEAK_CHECK_STORY`; the module-tree comments match their neighbours; A7 and A8 read the headers with `.get(...)`, so a missing header fails on its own assertion; A20 runs over all four failure paths with a second public SHA-1 example, because the word "password" is in the log message and in the adapter's file path. Tests: 33 test cases in `tests/unit/integrations/leaked_passwords/test_have_i_been_pwned_leaked_password_checker.py` and 5 in `test_fake_leaked_password_checker.py`, with `httpx.MockTransport` or without any network; all 1116 tests passed with 100.00% coverage. Each of the 28 mutations (M1 to M28) failed its target tests on its own assertion; for M13 the extra A3 was recorded before the run. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: no row in ARCHITECTURE §8; Q2: a setting `LEAKED_PASSWORD_API_BASE_URL`; Q3: a neutral User-Agent or the default User-Agent of httpx; Q4: the httpx timeout only or a setting; Q5: the adapter raises `LeakedPasswordServiceUnavailableError`, and every caller allows the password; Q6: a setting `LEAKED_PASSWORD_CHECKER` now; Q7: a new package; Q8: skipping broken lines; Q9: the fake without a counter; Q10: the branch `feat/t-390-leaked-password-check`; Q11: counting an empty line as broken.
- Details: ARCHITECTURE §8; SECURITY §4.1, §15; RULES §4.1, §8; TASKS T-085, T-390, T-391; MEMORY D-170, D-182, D-183

#### D-189 · 2026-12-11 · Registration endpoint: field rules, age check in the router, leak check order and wiring
- Decision: `POST /api/v1/registrations` (`operation_id` `create_registration`, `201` with `{"next_step": "enter_verification_code"}`) is in `features/users/router.py`; `create_app` adds the router with the prefix `/api/v1`; the authentication rate limit group is a route dependency and runs before the body errors, so every attempt counts. `RegistrationRequest` in `features/users/schemas.py` has `extra="forbid"`: `first_name` and `last_name` are trimmed, 1 to 50 characters, NFC, and hold only Latin letters (Unicode name starts with `LATIN `), the space, the 4 hyphens and 3 apostrophes of D-123 and the ASCII period, with at least one Latin letter, else `invalid_format`; `email` is trimmed, at most 254 characters (`too_long`), checked with `email_validator.validate_email(email, check_deliverability=False, allow_smtputf8=False)` (`invalid_format`), kept in its normalised form and lowercased by the service (D-174); `password` is a `SecretStr` with at least 12 characters (`password_too_short`) and at most 72 UTF-8 bytes (`too_long`); both consents are `StrictBool` and must be `true` (`consent_required`; text or a number gives `invalid_format`); `date_of_birth` accepts only ISO text `YYYY-MM-DD` (`invalid_format`). The age check is in the router: today's Berlin date from the app clock; `get_latest_allowed_date_of_birth(today)` gives the day 18 years back (`MINIMUM_AGE_IN_YEARS = 18` in `constants.py`), and on 29 February it gives 28 February; a later date of birth, also one in the future, raises `RequestValidationError` with `minimum_age_not_met`. D-123 step 5: the ASCII period becomes a space, so `Md. Rahim`, `Md.Rahim` and `Md Rahim` give one hash. `register_user` gets `leaked_password_checker`; the check runs after `decide_registration` and before `create_unconfirmed_user`; a leaked password logs one INFO line with `refusal_reason` `password_is_leaked` and raises `PasswordRejectedError` (`422 password_rejected`). `create_app` stores `HaveIBeenPwnedLeakedPasswordChecker()`, `settings.identity_hash_key` and `EncryptionKeys.from_settings(settings)` in `app.state`; `core/dependencies.py` reads them with `get_leaked_password_checker`, `get_identity_hash_key` and `get_encryption_keys`, which check the type and raise `RuntimeError`. The router passes the repository module directly (D-186). No new setting. New package `email-validator==2.4.0`, which brings `dnspython` 2.9.2; both are older than 7 days (D-153).
- Reason: Developer decision in T-085 (answers to Q1 to Q10: Q1 A, and the 409 help path moves to the new T-397; Q2: the period is allowed and becomes a space; Q3 is decided in T-397; Q4 to Q9 A; Q10 the branch `feat/T-085-registration-endpoint`; `extra="forbid"`: yes). API_DESIGN §1.12: at least 18 years old. bcrypt in Supabase Auth uses only the first 72 bytes of a password. No real identity hash exists yet, because POST /registrations first exists in T-085, so the D-123 change needs no new computation. Developer decisions during T-085: `email-validator` pinned with `==`, like `redis==8.2.0`; A8 writes the existing account through the repository; tests read optional values with `.get(...)`; S2 checks the field errors before `model_validate`. All 1241 tests passed with 100.00% coverage. Each mutation M1 to M39 failed its target tests on its own assertion or with "DID NOT RAISE"; M39 was split into M39a and M39b; M40 was dropped, because its error would reach the test client as a crash. Extras recorded before the run: A6 for M23; L3 and L4 for M29. M21 was made in `schemas.py`, because `constants.py` had no clean copy. The M38 API run crashed on `ck_users_email_lowercase` and does not count; M38 was proved with `test_account_creation_service.py`. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: everything in T-085; Q2: no period, or the period allowed and kept by D-123 (two identity hashes), or only ASCII letters A–Z with the space, hyphen and apostrophe; Q4: the leaked-password check inside `register_user` before `decide_registration`, or in the router before `register_user`; Q5: a validator with `date.today()`, or a new `AppException` in the service; Q6: a setting `LEAKED_PASSWORD_CHECKER` now, or the keys read with `Depends(get_settings)` in the route; Q7: the rate limit checked inside the route body; Q8: no package and our own strict email check; Q9: no maximum password length; Q10: `feat/t-085-registration-endpoint` or `feat/t-085-post-registrations`.
- Details: ARCHITECTURE §7.8, §8; API_DESIGN §1.12, §4.2; SECURITY §4.1, §11, §13, §16.2; RULES §4.1; TASKS T-085, T-397; MEMORY D-123, D-153, D-170, D-174, D-186, D-187, D-188

#### D-190 · 2026-12-11 · Registration verification: status change before the code check, code format and refusals
- Decision: `POST /api/v1/registrations/verify` (`operation_id` `verify_registration`, `200` with `{"account_status": "verified"}`) is in `features/users/router.py`, with the authentication rate limit group as a route dependency (SECURITY §11). `RegistrationVerificationRequest` in `features/users/schemas.py` has `extra="forbid"`; `email` has the rules of D-189; `code` must be exactly 6 ASCII digits (`[0-9]{6}`, because `\d` also matches other digits such as Bengali digits), else `422 validation_failed` with `invalid_format`, and nothing outside is called. `verify_registration(database_session, email, code, *, users_repository, authentication_adapter)` in `features/users/service.py` lowercases the email (D-174) and reads the row with `get_user_by_email`; no row → `InvalidVerificationCodeError` (`400 invalid_verification_code`, `UsersErrorCode.INVALID_VERIFICATION_CODE`, title "Invalid verification code"). Then the new repository function `update_account_status(database_session, user_id, current_status, new_status) -> bool` sends one `UPDATE users SET account_status = 'verified' WHERE id = :id AND account_status = 'registered' RETURNING id` in the request's transaction; no changed row → `400 invalid_verification_code` without a call to Supabase Auth. Only then `verify_signup_code` runs: `VerificationCodeInvalidError` → `400 invalid_verification_code`; `AuthenticationServiceUnavailableError` → `RegistrationServiceUnavailableError` (`503 service_unavailable`; its docstring now also names the code check). An error rolls the status change back, because `get_database_session` rolls back and raises again. So Supabase Auth never confirms an email whose row cannot change. One gap stays: Supabase Auth confirms, and then the commit fails → `500` (K-57). Each refusal writes one INFO line "A registration verification was refused." with only `refusal_reason` (`RegistrationVerificationRefusalReason`: `no_account`, `account_not_awaiting_verification`, `verification_code_invalid`); no email, code or id. A refusal without a Supabase call answers faster than one with a call; this is accepted. The `UsersRepository` protocol and `FakeUsersRepository` get `update_account_status`. Tests: the fixtures `registration_application` and `registration_client` and a plain `fake_leaked_password_checker` moved to `tests/api/conftest.py`; `test_registrations.py` keeps its own `fake_leaked_password_checker` as an override; `read_problem_code` and `read_field_errors` moved to `tests/support/problem_details.py`. Protection per email against guessing the code is T-398; K-48 stays open. No new setting and no new package.
- Reason: Developer decision in T-086 (answers to Q1 to Q10: Q1 B, with the remaining gap recorded as K-57; Q2 to Q6 A; Q7 C, the new task T-398; Q8 to Q10 A). Developer decision during T-086: the test helpers move to `tests/support/problem_details.py` with public names (option A). Proof X1: `get_database_session` in `core/dependencies.py` (lines 85–111) calls `rollback()` and raises again on any exception, and commits only at the end. D-186: `POST /registrations` already shows that an email is used (`409`, `email_is_used`), so the timing difference shows nothing new. Supabase Auth has its own limit `token_verifications = 30` in `supabase/config.toml` (line 218). Tests: 3 repository integration tests, 11 unit test cases in `tests/unit/features/users/test_registration_verification_service.py` and 21 API test cases in `tests/api/test_registration_verification.py`; all 1276 tests passed with 100.00% coverage. Each of the 19 mutations (M1 to M19) failed its target test, 18 on its own assertion and M7 with "DID NOT RAISE", with only the planned extras. Before the run, M18 was changed to an added log line with the email, and M19 to a change of one branch. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: Supabase Auth first with the risk accepted, or the status change first plus a repair in `get_current_user` (would change D-177); Q2: always calling Supabase Auth, or an artificial delay; Q3: any text sent to Supabase Auth (`400`), or any short text with the format checked in the service (`400` without Supabase Auth); Q4: a new `VerificationServiceUnavailableError`, or a general error in `core/exceptions.py`; Q5: `mark_registered_user_as_verified`, or setting the ORM attribute in the service; Q6: no log line; Q7: only the limit per IP address, or a limit per email now; Q8: copying the fixtures, or the new tests in `test_registrations.py`; Q9: no docs change; Q10: `feat/T-086-verify-registration-code`; helpers: a copy in each test file.
- Details: ARCHITECTURE §7.8; API_DESIGN §4.2; SECURITY §11; SCREENS S-05; RULES §4.1, §4.2; TASKS T-086, T-398; MEMORY D-173, D-174, D-177, D-183, D-186, D-187, D-189, K-48, K-57

#### D-191 · 2026-12-11 · Registration verification: limit per email against guessing the signup code
- Decision: `verify_registration` in `features/users/service.py` checks a limit per email right after it lowercases the email (D-174) and before `get_user_by_email`: `rate_limiter.check_rate_limit(verification_code_rate_limit, build_email_identifier(lowercase_email, rate_limit_hash_key))`. The service gets `rate_limiter`, `verification_code_rate_limit` and `rate_limit_hash_key` as keyword arguments. The router passes them from `get_rate_limiter`, `get_rate_limit_groups` (group `verification_code_email`) and the new `get_rate_limit_hash_key` in `core/dependencies.py`, which reads `app.state.rate_limit_ip_hash_key` and raises `RuntimeError` when it is not bytes. The new module `core/email_rate_limit_identifier.py` has `build_email_identifier(lowercase_email, rate_limit_hash_key)`: the HMAC-SHA256 of `email:` and the lowercase email (UTF-8) with `RATE_LIMIT_IP_HASH_KEY`, as 64 hexadecimal characters. So Redis never holds an email, and an email never gives the same value as an IP address. The new group `verification_code_email` in `core/rate_limit_groups.py` takes its limit from the new setting `RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL` (default 5, larger than 0), has a 15-minute window and fails closed (`503 service_unavailable`). Every request that passes the body check is counted, for every email, also an email without an account and also a right code, so a `429` never shows whether an account exists. At the limit the answer is `429 rate_limited` with `Retry-After`. The limit per IP address of the authentication group stays as a route dependency. Remaining risk: anyone who knows an email can send 5 wrong codes and block the code check for that email until the 15-minute window ends; the real user then waits or asks for a new code. Accepted, because the window is short and it stops code guessing. The Supabase Auth limit per server IP address is the open check K-58. No new secret and no new package.
- Reason: Developer decision in T-398 (answers to Q1 to Q9: all A; Q5 with the remaining risk recorded here; Q7 as the new open check K-58). Developer decision during T-398: the email helper keeps UTF-8. The signup code has 6 digits (1,000,000 values) and is valid for 3600 seconds (D-173). Before T-398, only the authentication group (10 per 15 minutes per IP address) protected `POST /registrations/verify` (D-181, D-190), so many IP addresses gave many guesses for one email. `RateLimiter.check_rate_limit` already handles the window, `429` with `Retry-After` and the rule for a Redis outage (D-180). Supabase Auth has its own limit `token_verifications = 30` in `supabase/config.toml` (line 218). Tests: all 1295 tests passed with 100% coverage. Each of the 15 mutations (M1 to M15) failed its target test, 14 on their own assertion and M15 with "DID NOT RAISE". M1 had one extra failure that the first trace did not list; the developer accepted it with the corrected list. All other mutations had only the planned extras. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: a route dependency that reads the request body, or the check in the router body; Q2: a new secret `RATE_LIMIT_EMAIL_HASH_KEY`, or `IDENTITY_HASH_KEY`; Q3: 10 per hour, or 3 per 15 minutes; Q4: `400 invalid_verification_code`, or `429` without `Retry-After`; Q5: only refused codes, or only requests that reach Supabase Auth; Q6: fail open; Q7: raise the local `token_verifications` now and require the same in production, or both K-58 and that, or accept the risk and record nothing; Q8: group `registration_code_email`; Q9: `feat/T-398-signup-code-guessing-protection`.
- Details: ARCHITECTURE §11.1 and module tree; API_DESIGN §4.2; SECURITY §11; TASKS T-398; MEMORY D-173, D-174, D-180, D-181, D-190, K-48, K-58

#### D-192 · 2026-12-12 · Registration: resend of the signup code without revealing accounts
- Decision: `POST /api/v1/registrations/verification-code` (`operation_id` `resend_registration_verification_code`, function `resend_registration_code`) is in `features/users/router.py`, with the authentication rate limit group as a route dependency (SECURITY §11); it always answers an empty `202` (`response_class=Response`). `VerificationCodeResendRequest` in `features/users/schemas.py` has `extra="forbid"` and `email` with the rules of D-189. `resend_registration_verification_code(database_session, email, *, users_repository, authentication_adapter, rate_limiter, verification_code_resend_rate_limit, rate_limit_hash_key)` in `features/users/service.py` lowercases the email (D-174) and checks a limit per email before `get_user_by_email`, with `build_email_identifier` (D-191) but its own counter: the new group `verification_code_resend_email` in `core/rate_limit_groups.py`, limit from the new setting `RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL` (default 3, larger than 0), 15-minute window, fail closed (`503 service_unavailable`). Every request that passes the body check is counted, for every email, also an email without an account; at the limit `429 rate_limited` with `Retry-After`. No row, or a status other than `registered` → nothing is sent and one INFO line "A new signup code was not sent." with only `skip_reason` (`VerificationCodeResendSkipReason`: `no_account`, `account_not_awaiting_verification`). Otherwise `resend_signup_code` runs; `AuthenticationServiceUnavailableError` → the answer stays `202`, nothing is sent, and one WARNING line with only the error type. Nothing is written to the database. Remaining risk: only a `registered` account causes the call to Supabase Auth, so its answer can take longer; accepted. Tests: the new `tests/support/email_rate_limit_counter_keys.py` (`build_expected_email_counter_key`, built without the app helper, also used by the T-398 unit and API tests) and the new `tests/support/client_addresses.py` (`open_client_from_address`, `build_expected_retry_after`, moved from the T-398 API test file); the new API test file stores its account with `build_user`, because `save_user` has no email parameter. No new secret and no new package.
- Reason: Developer decision in T-087 (answers to Q1 to Q6: Q1 A, Q2 A, Q3 A, Q4 B, Q5 A, Q6 B). Q3: `POST /registrations` already answers `409 possible_existing_account` when the email is already used (API_DESIGN §4.2, MEMORY D-186), so the time adds little, and the limits per IP address and per email make probing slow. Developer decision during T-087: the test with the limit per IP address uses a new email for each of its 11 requests. The Supabase adapter turns every `httpx.HTTPError` into `AuthenticationServiceUnavailableError`, so the resend raises nothing else. Tests: 14 unit test cases in `tests/unit/features/users/test_verification_code_resend_service.py` and 15 API test cases in `tests/api/test_registration_verification_code_resend.py`; all 1327 tests passed with 100% coverage. Each of the 19 mutations (M1 to M19) failed its target test, 18 on their own assertion and M18 with "DID NOT RAISE", with only the planned extras; before the run the developer corrected the extras of M18 (U7 added), and A10 was removed from M3, M11 and M18 after a check of the authentication group. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: at the limit `202` and nothing sent, or only the limit per IP address and the email limit of Supabase Auth, or the shared counter `verification_code_email`; Q2: `503 service_unavailable` (only for a `registered` account), or a call to Supabase Auth for every email with `503` for every email on an outage; Q3: the resend in a FastAPI background task after the answer, or a fixed minimum answer time, or a call to Supabase Auth for every email; Q4: all four helpers moved to `tests/support/registration_verification_helpers.py`, or new, different helpers for all four in the new file; Q5: only the new API test uses the helper, or the new API test builds the key itself; Q6: all three API helpers moved to `tests/support/`, or new, different helpers for all three in the new file.
- Details: ARCHITECTURE §11.1; API_DESIGN §4.2; SECURITY §11; TASKS T-087; MEMORY D-173, D-174, D-180, D-181, D-186, D-189, D-190, D-191

#### D-193 · 2026-12-12 · Password reset request without revealing accounts
- Decision: `POST /api/v1/password-resets` (`operation_id` `request_password_reset`, function `request_password_reset_email`) is in `features/users/router.py`, with the authentication rate limit group as a route dependency (SECURITY §11); it always answers an empty `202` (`response_class=Response`). `PasswordResetRequest` in `features/users/schemas.py` has `extra="forbid"` (also a new password is refused; it is set later with `POST /me/password`, D-170) and `email` with the rules of D-189. `request_password_reset(database_session, email, *, users_repository, authentication_adapter, rate_limiter, password_reset_rate_limit, rate_limit_hash_key)` in `features/users/service.py` lowercases the email (D-174) and checks a limit per email before `get_user_by_email`, with `build_email_identifier` (D-191) but its own counter: the new group `password_reset_email` in `core/rate_limit_groups.py`, limit from the new setting `RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL` (default 3, larger than 0), 15-minute window, fail closed (`503 service_unavailable`). Every request that passes the body check is counted, for every email, also an email without an account; at the limit `429 rate_limited` with `Retry-After`. An allow list (`PASSWORD_RESET_ALLOWED_ACCOUNT_STATUSES`: `verified`, `active`): no row, or any other status, also one added later → nothing is sent and one INFO line "A password reset email was not sent." with only `skip_reason` (`PasswordResetSkipReason`: `no_account`, `account_cannot_log_in`). Otherwise `send_password_reset_email` runs; `AuthenticationServiceUnavailableError` → the answer stays `202`, nothing is sent, and one WARNING line with only the error type. Nothing is written to the database. Remaining risk: only a `verified` or `active` account causes the call to Supabase Auth, so its answer can take longer; accepted. Tests: the new `tests/support/account_rows.py` (`create_login_and_account_row`, `LOGIN_PASSWORD`, moved from the T-087 API test file). No new secret and no new package.
- Reason: Developer decision in T-088 (answers to Q1 to Q6: Q1 A, Q2 A, Q3 A, Q4 A, Q5 A, Q6 A). Q4: `POST /registrations` already answers `409 possible_existing_account` when the email is already used (API_DESIGN §4.2, MEMORY D-186), and the limits per IP address and per email make probing slow. Tests: 17 unit test cases in `tests/unit/features/users/test_password_reset_service.py` and 18 API test cases in `tests/api/test_password_resets.py`; all 1365 tests passed with 100% coverage. Each of the 24 mutations (M1 to M24) failed its target test, 22 on their own assertion and M2 and M21 with "DID NOT RAISE", with only the planned extras. pip-audit found no known vulnerabilities.
- Alternatives (all not chosen): Q1: every status except `deleted` and `purged` (so `registered` too), or no status check (every email goes to Supabase Auth, Supabase decides); Q2: no limit per email (only the limit per IP address and the email limit of Supabase Auth), or the shared counter `verification_code_resend_email`, or a limit like Q2 A but at the limit `202` and nothing sent; Q3: `503 service_unavailable` when Supabase Auth is down; Q4: the adapter call in a FastAPI background task after the answer, or a fixed minimum answer time; Q5: the helper stays private and the new test file builds rows with its own, different helper; Q6: branch `feat/T-088-password-resets-endpoint`.
- Details: ARCHITECTURE §11.1; API_DESIGN §4.2; SECURITY §4.1, §11; TASKS T-088; MEMORY D-170, D-174, D-186, D-189, D-191, D-192

### 2.4 AI and RAG (D-060 – D-079)

#### D-060 · 2026-11-19 · Models on Vertex AI in the EU
- Decision: Gemini on Vertex AI in Frankfurt as primary model; Claude on Vertex AI in an EU region as fallback; both through one Google Cloud account.
- Reason: EU data processing, one contract and DPA, automatic fallback to a different model family.
- Alternatives: Direct provider APIs outside the EU (rejected for data location).
- Details: RAG §2; SECURITY §9.2

#### D-061 · 2026-11-19 · Embedding model
- Decision: `text-multilingual-embedding-002` (768 dimensions) on Vertex AI Frankfurt.
- Reason: Multilingual (German sources and queries), available in the EU region, small vector size.
- Alternatives: Not recorded.
- Details: RAG §2; DATA_MODEL §6

#### D-062 · 2026-11-19 · Hybrid retrieval
- Decision: Vector search plus German full-text search, merged with Reciprocal Rank Fusion, top 6 chunks, no reranker.
- Reason: Official German terms need exact matches, meaning needs vectors; a reranker only if the evaluation fails.
- Alternatives: Vector search only; reranker from the start (both rejected).
- Details: RAG §6

#### D-063 · 2026-11-19 · Chunking
- Decision: Structure-aware chunking (~500 target, 800 max, ~75 overlap tokens), never across sections, legal paragraphs kept whole.
- Reason: One rule with its conditions per chunk; no answers built on half a rule.
- Alternatives: Fixed-size chunks (rejected).
- Details: RAG §5

#### D-064 · 2026-11-19 · Search queries from the LLM
- Decision: The letter-reading step writes 2–3 German search queries without personal data; they are validated and stored encrypted for later re-retrieval.
- Reason: Better retrieval than searching with the raw letter; personal data stays out of the search.
- Alternatives: Searching with the full letter text (rejected).
- Details: RAG §6

#### D-065 · 2026-11-19 · Prompt files and structure
- Decision: One versioned prompt file per step as system prompt; untrusted data only in delimited blocks in the user message; every call stores the prompt version.
- Reason: Resistance to prompt injection; traceable and comparable prompt changes.
- Alternatives: Jinja2 templates with data mixed into the instructions (rejected).
- Details: RAG §7.1–§7.2

#### D-066 · 2026-11-19 · Uncertainty rule
- Decision: The "I am not sure" message appears when retrieval is weak or the model reports low confidence or poor readability.
- Reason: Honest output when sources or the photo are not good enough.
- Alternatives: Not compared.
- Details: RAG §8.2

#### D-067 · 2026-11-19 · Chat context
- Decision: The chat gets the last 10 messages, the current preview, the letter and the explanation's chunks; it does not run its own retrieval.
- Reason: Limits cost; answers stay based on the same sources as the explanation.
- Alternatives: Full chat history; a new retrieval per message (both rejected).
- Details: RAG §7.3
- Status: superseded by D-072 (the chat can search with a tool)

#### D-068 · 2026-11-19 · German letter: LLM part and template part
- Decision: The LLM writes only subject and body; the template adds sender, recipient, reference block, salutation and closing.
- Reason: Fixed parts never contain AI mistakes.
- Alternatives: The LLM writes the whole letter (rejected).
- Details: RAG §7.6

#### D-069 · 2026-11-19 · PDF handling
- Decision: Uploaded PDF letters are rendered to page images (pypdfium2) before reading; knowledge-source PDFs use only their text layer (pypdf), without OCR.
- Reason: Same input type for both models; official PDFs normally have a text layer, and scanned ones can be added as text blocks.
- Alternatives: Sending PDFs directly to the models (rejected).
- Details: RAG §4, §7.7

#### D-070 · 2026-11-19 · Evaluation
- Decision: 20 anonymised TK letters with gold answers; a letter counts as correct only if deadline and all required actions are correct; target ≥ 80 % of letters.
- Reason: Matches the PRD success criterion; repeatable check before every model or prompt change.
- Alternatives: Measuring deadline and actions separately (rejected).
- Details: RAG §9; PRD §11
- Status: superseded by D-073 (dataset for all launch authorities and tool use); the letter-accuracy rule stays

#### D-071 · 2026-11-21 · Authority recognition step
- Decision: Recognition is its own text-only model call after letter reading (letter text and sender address, tools `list_authorities` and `get_authority_details`, prompt `authority_recognition_v1`, operation type `authority_recognition`); admin-editable other names per authority help the model; target ≥ 95 % correct.
- Reason: Cheaper than sending the images again in every tool round; costs visible separately; other names make letterheads easier to match.
- Alternatives: Tools inside the vision call (rejected: images in every round); no separate operation type (rejected).
- Details: RAG §3.1, §7.9; DATA_MODEL `authorities`, `token_usages`

#### D-072 · 2026-11-21 · Chat with tools
- Decision: The chat still gets the letter, the current preview, the last 10 messages and the explanation's chunks directly, and can call `search_official_sources` (4 results, letter's authority only, `found: false` when nothing relevant), `get_letter_details` and `update_reply_preview`; the preview changes only through the tool; each answer stores `answer_basis` and its sources, which the user sees. Replaces D-067.
- Reason: Questions outside the explanation's chunks can be answered from official sources; honest "not found" answers; fewer rounds than fetching everything through tools.
- Alternatives: Everything through tools (rejected: more rounds and cost); keeping the chat without search (D-067, replaced).
- Details: RAG §6.2–§6.3, §7.5, §7.8; API_DESIGN §4.6

#### D-073 · 2026-11-21 · Evaluation for six authorities and tool use
- Decision: 42 anonymised letters (6 per launch authority, 2 unsupported, 2 without matching source, 2 prompt injection) and 12 gold chat questions; targets: letter accuracy ≥ 80 %, authority recognition ≥ 95 %, unsupported 2/2, honest "nothing found" 6/6, chat tool use 8/8. A new authority gets 6 letters before activation. Replaces D-070.
- Reason: Covers every launch authority and the new tool behaviour with measurable targets.
- Alternatives: 4 or 10 letters per authority (rejected: too unreliable / too much work); chat checked only with the fake model (rejected).
- Details: RAG §9; PRD §11

#### D-074 · 2026-11-21 · Seed sources for the launch authorities
- Decision: Nationwide official pages per authority as seed sources (TK pages, arbeitsagentur.de for Jobcenter, Agentur für Arbeit and Familienkasse, BMWSB and the Wohngeldgesetz for Wohngeld, the federal administration portal and the Wohnraumförderungsgesetz for the Wohnberechtigungsschein). Since 1 July 2026 the Jobcenter benefit is Grundsicherungsgeld (formerly Bürgergeld).
- Reason: Official and current information; local rules are out of scope (D-017).
- Alternatives: More pages per authority now (rejected: admin adds them later); TK only at launch (rejected).
- Details: RAG §3.2

### 2.5 API (D-080 – D-089)

#### D-080 · 2026-11-19 · API conventions
- Decision: REST under `/api/v1`, snake_case JSON, ISO 8601 UTC timestamps, page-number pagination, one multipart upload with all pages (30 MB), `Cache-Control: no-store`.
- Reason: Matches Python names and the generated frontend types; simple admin tables; personal data is never cached.
- Alternatives: camelCase; cursor pagination; page-by-page upload (all rejected).
- Details: API_DESIGN §1

#### D-081 · 2026-11-19 · Error format RFC 9457
- Decision: Problem Details (RFC 9457) with the extensions `code` and `errors`.
- Reason: Developer wanted an industry standard; the `code` extension still lets the frontend translate errors.
- Alternatives: Own simple `{"error": {…}}` format (first recommended for simplicity, rejected).
- Details: API_DESIGN §3

#### D-082 · 2026-11-19 · Auth split between browser and backend
- Decision: Login, logout, token refresh and MFA run in the browser with Supabase Auth; registration, verification code, reset request and reactivation run through the backend.
- Reason: The duplicate check, status changes and rate limits must be enforced by the backend.
- Alternatives: Verifying the code directly in the browser (rejected).
- Details: API_DESIGN §2.1, §4.2

#### D-083 · 2026-11-21 · API for authority change and MCP
- Decision: `POST /letters/{letter_id}/authority-change` (plan user, an action separate from `PATCH`); letter fields for recognition confidence, change time, `can_change_authority` and `official_sources_found`; admin endpoints for MCP access tokens with `POST …/revoke`; statistics for recognition, tool calls and MCP calls; `/mcp` outside `/api/v1` with its own access level and rate-limit group; HTTP errors of `/mcp` as Problem Details.
- Reason: Keeps the read-only-allowed `PATCH` separate from AI work; tokens are never deleted; one error format for every HTTP error.
- Alternatives: `authority_id` in `PATCH /letters/{letter_id}` (rejected); `DELETE` for revoke (rejected: misleading); SDK default error bodies (rejected).
- Details: API_DESIGN §4.5, §5.6, §5.9, §6

### 2.6 Development Workflow (D-090 – D-129, D-150 – D-169)

#### D-090 · 2026-11-19 · Documents first
- Decision: All documents in `docs/` are written in English before any code, without duplication, and every decision is asked with options.
- Reason: The AI coding assistant works from complete, consistent documents; the developer stays in control.
- Alternatives: Writing documents during coding (rejected).
- Details: PRD §14

#### D-091 · 2026-11-20 · AI coding assistant permissions
- Decision: The assistant creates branches, commits and opens pull requests; the developer reviews and merges. Every change to `docs/`, every new decision and every new dependency needs the developer's approval first.
- Reason: Learning project; the developer controls every decision and document.
- Alternatives: The developer does all Git work; the assistant updates documents on its own (both rejected).
- Details: RULES §1.2, §11
- Status: merging superseded by D-115 (the assistant also merges, with permission per command); the approval rule for docs, decisions and dependencies stays valid

#### D-092 · 2026-11-20 · Git workflow
- Decision: Feature branches `feat/T-012-…`, squash merge, Conventional Commits.
- Reason: `main` stays deployable; readable history linked to tasks.
- Alternatives: Commits directly to `main`; Gitflow; free commit messages (all rejected).
- Details: RULES §11

#### D-093 · 2026-11-20 · Code quality
- Decision: mypy strict; ESLint as the only TypeScript check (no Prettier); coverage at least 80 % backend and 70 % frontend; test names `test_<action>_<result>_when_<condition>`; Allure for pytest and Playwright.
- Reason: Early error detection; readable test reports.
- Alternatives: Default mypy; Prettier; 90/80 % or no threshold (all rejected).
- Details: RULES §4.6, §5, §10

#### D-094 · 2026-11-20 · Documentation in code
- Decision: Docstrings (Google style, JSDoc) and comments everywhere, in easy English (CEFR A2–B1); test functions have no docstring.
- Reason: The developer wants to read and learn from every part of the code.
- Alternatives: Docstrings only where needed (rejected).
- Details: RULES §3
- Status: superseded by D-108

#### D-095 · 2026-11-20 · Allowed abbreviations
- Decision: The full-word naming rule applies, with a fixed list of technical abbreviations (`id`, `url`, `pdf`, `llm`, …).
- Reason: These terms are already used in every document; writing them out would hurt readability.
- Alternatives: No exceptions (rejected).
- Details: RULES §2

#### D-096 · 2026-11-20 · Values proposed by the assistant, accepted together
- Decision: The developer accepted all values that the AI coding assistant had proposed while writing the documents. They stay as written and can be changed later like any decision:
  - RAG: knowledge PDFs only through their text layer (pypdf), at most 10 linked PDFs per URL, RRF k = 60, 20 candidates per method, weak-retrieval threshold 0.50 (to be calibrated), evaluation targets (RAG §4, §6, §9.3).
  - Data: calendar months in Europe/Berlin, customer and transaction numbers never reset, reminder days 1–60, data export kept 7 days and at most 3 per day, inactivity warnings 30 and 7 days before deletion, Stripe events kept 1 year, seed writes database rows only (DATA_MODEL §1, §12; SECURITY §11, §16.4).
  - Architecture: Uvicorn, the browser's own PDF viewer, Supabase Admin API for E2E codes (ARCHITECTURE §9.3, §12).
  - API: chat message at most 1,000 characters, email at most 254 characters in lowercase, problem type URL `<FRONTEND_BASE_URL>/problems/<code>`, page size 20 (max 100), account deletion confirmation `delete_my_account`, admin user search by customer number or email, re-crawl interval 1–365 days (API_DESIGN §1, §3, §4, §5).
- Reason: Reasonable defaults; reviewed by the developer as a list.
- Alternatives: Confirming each value later (rejected).
- Details: the sections named above

#### D-097 · 2026-11-20 · Small tasks and a learning flow
- Decision: Every task in TASKS.md covers one idea (~30–60 minutes reading, ~150 changed lines); the assistant explains the idea and plan before coding (waits for OK) and explains the result and manual testing after coding, in Bengali.
- Reason: The developer is new to FastAPI, Next.js, AI, RAG, system design, CI/CD and Docker and wants to understand every step.
- Alternatives: Larger tasks of 1–2 hours (first version of TASKS.md, replaced); separate learning-only tasks outside the project (rejected); explanations only after coding or in English (rejected).
- Details: TASKS §1; RULES §1.1a
- Status: language of the explanations superseded by D-100; the rest stays valid

#### D-098 · 2026-11-21 · Working rules for tools and MCP
- Decision: The assistant asks the developer before any new tool, any change of a tool's input or scope, adding a tool to a step, and any new MCP tool, resource or prompt; tool handlers have the tool's name, input schemas are `<ToolName>ToolInput`; MCP is checked by hand with the MCP Inspector (local only).
- Reason: Tools decide what data the model and external clients can reach; this is a security decision.
- Alternatives: Asking only before MCP changes (rejected); no manual MCP check (rejected).
- Details: RULES §1.2, §1.5, §2, §6a

#### D-099 · 2026-11-21 · Abbreviation `mcp` and renamed names
- Decision: `mcp` joins the allowed abbreviations (D-095); "stdio" is not used in code names (`run_mcp_server_local`, caller `mcp_local`); `letters.ai_deadline` is renamed `extracted_deadline`.
- Reason: Keep the full-word naming rule without exceptions that are not on the list.
- Alternatives: Adding `stdio` or `ai` to the list (rejected).
- Details: RULES §2; DATA_MODEL `letters`

#### D-100 · 2026-11-21 · Task explanations in English
- Decision: The assistant writes the explanations before and after every task in easy English, not in Bengali. Code, docstrings, comments, commits and pull requests stay in English as before.
- Reason: Developer decision; matches the developer's user-level rule "always answer in English".
- Alternatives: Explanations in Bengali (D-097, replaced for the language part).
- Details: RULES §1.1a

#### D-101 · 2026-11-22 · Neutral name for the coding assistant in documents
- Decision: The documents call the coding assistant "the AI coding assistant" (or "the assistant"), never by its product name; examples of external MCP clients are neutral. Names of AI models that the product itself uses (for example the fallback model, D-060) stay as they are.
- Reason: Continues D-036: the public repository should not show which AI assistant was used to build it. The product's own models must stay named, so that the documents, settings and processor list stay correct.
- Alternatives: Leaving the documents unchanged; also making the product's model names neutral (both rejected by the developer).
- Details: RULES §1; all documents

#### D-102 · 2026-11-22 · Ruff rule set
- Decision: Ruff lint uses the rule groups `E`, `W`, `F`, `I`, `B`, `UP`, `S`, `D` (Google convention) and `DTZ`; line length 88; in `tests/` only `D103` (test function docstring) and `S101` (`assert`) are ignored.
- Reason: `D` and `DTZ` are required by RULES §3.2 and §4.5; the other groups find real bugs, sort imports, keep Python syntax modern and find security problems early.
- Alternatives: Only `D`, `DTZ` and Ruff's default rules (rejected: too few bug and security checks).
- Details: RULES §1.5, §3.2, §4.5; `server_side/pyproject.toml` `[tool.ruff]`

#### D-103 · 2026-11-22 · Pydantic plugin for mypy
- Decision: mypy runs in strict mode with the Pydantic plugin (`pydantic.mypy`); the plugin's extra options stay off.
- Reason: Without the plugin, mypy reports a missing argument for every settings class created without arguments (values come from environment variables); this would need `# type: ignore` in `core/config.py`. The plugin ships with pydantic, so no new package is needed.
- Alternatives: Plain mypy strict without the plugin (rejected).
- Details: RULES §4.6; `server_side/pyproject.toml` `[tool.mypy]`

#### D-104 · 2026-11-22 · pytest-asyncio auto mode; Allure and mypy
- Decision: pytest-asyncio runs in `auto` mode (every `async def` test runs without a marker, one event loop per test). Allure has no type hints: mypy allows calls into `allure` and `allure_commons` (`untyped_calls_exclude`), but not Allure decorators, so tests set the story with `allure.dynamic.story("<PRD id>")` inside the test.
- Reason: Almost all backend code is async, so a marker on every test would only repeat itself. The call exclusion keeps mypy strict fully on for tests without `# type: ignore` in every file.
- Alternatives: `strict` mode with `@pytest.mark.asyncio` on each test; turning off `disallow_untyped_decorators` for `tests.*` to allow `@allure.story` (both rejected).
- Details: RULES §4.6, §10.3; `server_side/pyproject.toml` `[tool.pytest.ini_options]`, `[tool.mypy]`

#### D-105 · 2026-11-22 · API design document renamed
- Decision: The API design document is named `API_DESIGN.md` (renamed with `git mv`, so Git keeps its history); all references say `API_DESIGN.md` and `API_DESIGN §`, and the document list at the top of this file and the link text in `README.md` say `API_DESIGN`. Old change-log rows ("Aligned with DESIGN 0.x") stay as written, because they record history.
- Reason: Developer decision; the file name now shows that the document describes the API.
- Alternatives: Not compared.
- Details: `docs/API_DESIGN.md`; all documents

#### D-106 · 2026-11-22 · Pre-commit hook details
- Decision: `.pre-commit-config.yaml` lives at the repository root. Ruff and mypy run as local hooks through `uv run` in `server_side/` and check the whole backend. The `ruff format` hook fixes files and stops the commit. `.env` files (except `.env.example`) are blocked. Files larger than 500 KB are blocked (`check-added-large-files`, version pinned).
- Reason: Hooks use the same tool versions as `uv.lock`, CI and the IDE. Fixing is faster, and the developer still sees each change before staging it again. 500 KB is the tool default and is enough for code, documents and small test files.
- Alternatives: `ruff format --check` only (rejected); a 1 MB limit (rejected).
- Details: RULES §11.3; `.pre-commit-config.yaml`

#### D-107 · 2026-11-23 · Node.js version for the frontend
- Decision: The frontend uses Node.js 26 (LTS); `@types/node` in `client_side/package.json` matches it (`^26`).
- Reason: Vitest 5 does not support the Node 20 types that create-next-app set (`^20`), so the test setup (T-013) could not be installed. Node 26 is the current LTS and is already used on the developer's computer; the frontend Dockerfile (T-060) and CI (M04) use the same version.
- Alternatives: Node 24 (older LTS; local and CI would differ); installing with `--force` or `--legacy-peer-deps` (rejected: ignores the conflict).
- Details: ARCHITECTURE §3.2; `client_side/package.json`

#### D-108 · 2026-11-23 · Docstrings only where needed; a comment before each block
- Decision: Google-style docstrings only on public modules, packages, classes, functions and methods; private helpers (`_name`) and magic methods need none (the arguments of `__init__` go in the class docstring); test functions still have none. Inside a function, a short comment of 1–3 lines in easy English (CEFR A2–B1) comes before each logical block and says what it does and why (one line for an obvious block, 2–3 lines when the reason needs it); no comment on every line. Blank lines as `ruff format` sets them; the formatter stays on. Ruff ignores `D105` and `D107`. In `client_side/`, JSDoc only on exported functions, hooks, components and types, with the same comment rule; the existing frontend code is changed in T-387.
- Reason: Developer decision. Docstrings on every small helper only repeat the code; a comment per block explains each step where the reader needs it.
- Alternatives: Docstrings and comments everywhere (D-094, replaced); always 2–3 comment lines (rejected: a second line often repeats the first); a comment on every line (rejected); turning off the formatter for custom blank lines (rejected).
- Details: RULES §3.2, §3.3, §5; `server_side/pyproject.toml` `[tool.ruff.lint]`

#### D-109 · 2026-11-23 · Only Swagger UI as API documentation
- Decision: The API documentation is only Swagger UI at `/docs` with `/openapi.json`, and both are off in production. ReDoc (`/redoc`) is off in every environment.
- Reason: Developer decision. One docs page is enough; every extra page is more surface. Without `/openapi.json`, ReDoc would show nothing in production anyway.
- Alternatives: ReDoc outside production like `/docs` (rejected).
- Details: SECURITY §12; `server_side/app/main.py`

#### D-110 · 2026-11-23 · Pointers for request parts; codes for other HTTP statuses
- Decision: In `422 validation_failed`, body fields have a JSON pointer into the body (`/password`, `/items/0`); other request parts start with their name (`/query/page`, `/path/letter_id`). An `HTTPException` with a status not listed in API_DESIGN §3.3 gets the HTTP status name in snake_case as `code` (`405 method_not_allowed`).
- Reason: Developer decision. One response can mix body and query errors, so they must not look the same; status names are stable, and the frontend has a fallback text for unknown codes.
- Alternatives: The same pointer for all request parts (rejected: `?page=0` and a body field `page` would look the same); adding every new code to §3.3 by hand (rejected).
- Details: API_DESIGN §3.1, §3.3; `server_side/app/core/exceptions.py`

#### D-111 · 2026-11-23 · Security header values of the API
- Decision: HSTS `max-age=63072000; includeSubDomains` without `preload`, in every environment; CSP `default-src 'none'; frame-ancestors 'none'` on every API response except Swagger UI (`/docs`, `/docs/oauth2-redirect`), which exists only outside production; `Permissions-Policy: camera=(), microphone=(), geolocation=()`. The headers live in `core/security_headers.py`, used by the middleware and by the `500` handler.
- Reason: Developer decision. Two years of HSTS follows OWASP; `preload` is hard to undo and needs a domain decision. The strict CSP is the OWASP rule for JSON APIs, but it breaks Swagger UI. The API never needs a device. A separate module avoids a circular import between `main.py` and `exceptions.py`.
- Alternatives: HSTS only in production (rejected: browsers ignore it over plain HTTP anyway); a relaxed CSP for Swagger UI (rejected: more rules to keep for a page that production does not have); the middleware in `main.py` (rejected: circular import).
- Details: SECURITY §12; ARCHITECTURE §4.1; `server_side/app/core/security_headers.py`
- Status: CSP part for inline downloads superseded by D-059 (inline responses of `GET /downloads/{download_token}` send `frame-ancestors` with the frontend origin); the rest stays valid

#### D-112 · 2026-11-23 · CORS rules of the API
- Decision: `CORS_ALLOWED_ORIGINS` is required and comma-separated; each origin must be exactly `http(s)://host[:port]` (no `*`, no path). Starlette's `CORSMiddleware` with methods `GET, POST, PATCH, DELETE`, request headers `Authorization, Content-Type`, exposed header `Retry-After`, no credentials; it runs inside the security headers middleware. The `500` handler adds `Access-Control-Allow-Origin` for allowed origins itself.
- Reason: Developer decision. A comma list is easy to type in hosting settings; a wrong origin must stop the app. Without the permission on `500`, the browser hides the answer and the frontend sees only a network error.
- Alternatives: A JSON list (rejected: easy to get wrong); accepting a network error for `500` answers (rejected).
- Details: SECURITY §12; ARCHITECTURE §11.1; `server_side/app/main.py`, `server_side/app/core/config.py`, `server_side/app/core/exceptions.py`

#### D-113 · 2026-11-23 · Own request size limit middleware
- Decision: An own plain ASGI middleware (`core/request_size_limit.py`) enforces `MAX_UPLOAD_REQUEST_MB` (default 30, 1 MB = 1024 × 1024 bytes) on every request body: first by `Content-Length`, then by counting the bytes. It raises `RequestBodyTooLargeError`, a subclass of Starlette's `HTTPException(413)` and not of `AppException` (an exception to RULES §2); the `HTTPException` handler returns `413 request_too_large`.
- Reason: Developer decision. FastAPI's built-in `max_body_size` answers with plain text and outside our middleware when a route does not read the body (no Problem Details, no security headers, no CORS). FastAPI turns every error during body reading into `400`, except an `HTTPException`.
- Alternatives: FastAPI's built-in `max_body_size` (rejected: the gap above); an `AppException` (rejected: it becomes a wrong `400`).
- Details: API_DESIGN §1.8, §3.3; ARCHITECTURE §4.1; `server_side/app/core/request_size_limit.py`

#### D-114 · 2026-11-23 · Pagination helper
- Decision: `core/pagination.py` holds `PaginationParameters` (`offset`, `limit`, `is_beyond_last_page`), the dependency `get_pagination_parameters` and the generic `PaginatedResponse[ItemType]`. The limits of API_DESIGN §1.6 are constants, not settings. An empty list has `total_pages` 0. Repositories count first and load items only if the page exists, so a huge `page` never reaches the database as a giant `OFFSET`.
- Reason: Developer decision. 0 pages is exact for an empty list. Checking the page first avoids a database error (`500`) without an upper limit on `page` in the API contract.
- Alternatives: `total_pages` 1 for an empty list (rejected: not exact); an upper limit for `page` (rejected: changes the API contract).
- Details: API_DESIGN §1.6, §1.11; ARCHITECTURE §4.1; `server_side/app/core/pagination.py`

#### D-115 · 2026-11-23 · The assistant also merges pull requests
- Decision: The assistant does all Git and GitHub work, including the squash merge of pull requests and the clean-up of branches. Before each command (branch, commit, push, pull request, merge, update of `main`, branch deletion) it asks the developer and waits for the permission. `gh pr merge` is never in the allowed permissions. Before deleting a branch, the assistant checks on GitHub that the pull request is merged and that `main` has the same content. Approval of every `docs/` change, new decision and new dependency stays as in D-091.
- Reason: Developer decision. Merging in the browser failed several times; doing it in the same session with one permission per command is faster and keeps the developer in control.
- Alternatives: The developer merges (D-091, replaced); allowing `gh pr merge` without asking (rejected).
- Details: RULES §1.2, §1.3, §11.1

#### D-116 · 2026-11-26 · CI tests use the Supabase database container
- Decision: The backend CI job installs the Supabase CLI with `supabase/setup-cli` (pinned version), starts only the database with `supabase db start`, creates the TestDB and runs pytest against it. The E2E job starts the full local Supabase with `supabase start`. CI needs no Supabase secret.
- Reason: The Supabase database image has pgvector and the roles `anon` and `authenticated`, which our migrations need (DATA_MODEL §8). CI and the developer's computer use the same image.
- Alternatives: Plain `pgvector/pgvector` image (rejected: no Supabase roles, so the RLS migrations fail); a cloud test database with a secret (rejected: D-039).
- Details: ARCHITECTURE §11.3, §13.3

#### D-117 · 2026-11-26 · Supabase CLI as a developer tool
- Decision: The Supabase CLI is installed on the developer's computer with Scoop; it is not a project package. CI uses a pinned version. The version is written in the README.
- Reason: It is a command-line tool like the Stripe CLI, not code that the app imports; a pinned version makes CI runs repeatable.
- Alternatives: npm dev dependency in `client_side/` (rejected: the tool serves the whole repository, not only the frontend).
- Details: ARCHITECTURE §3.3, §12.1

#### D-118 · 2026-11-27 · Smart App Control off during development
- Decision: Smart App Control is off on the developer's computer during development. Microsoft Defender Antivirus stays on. After development, the developer turns Smart App Control on again (the developer tested that it can be turned on again without a reset).
- Reason: Smart App Control blocks unsigned compiled files that the project needs: SQLAlchemy's `.pyd` files ("An Application Control policy has blocked this file"; a reinstall and a fresh download did not help) and pre-commit hook launchers (WinError 4551). Production (Render, Netlify) and CI (Linux) are not affected.
- Alternatives: Pure-Python SQLAlchemy without compiled extensions (rejected: slower everywhere, only to work around one computer); tests only in the Linux container (rejected: slower daily work); wait until Windows trusts the files (rejected: uncertain).
- Details: README "Local development"

#### D-119 · 2026-11-28 · Allure story when no PRD id applies
- Decision: Every test sets an Allure `story`. When no PRD id applies, the story is the document rule that the test checks (for example `RULES §9`). Shared code, the app setup and migrations use the feature label `server`. The migration round-trip test (T-040) is the example.
- Reason: Many tests (migrations, middleware, security headers) check a document rule, not a PRD requirement. With the rule as the story, every test in the Allure report shows why it exists.
- Alternatives: No story when no PRD id applies (rejected: tests without a story are mixed together in the report); a new feature label `database` for migration tests (rejected: `server` is already used for all shared code).
- Details: RULES §10.3

#### D-120 · 2026-11-29 · Unexpected errors are not `AppException`
- Decision: `AppException` subclasses are only for expected business problems that the API answers with Problem Details. Errors that mean something is broken (a value that fails decryption, a wrong key) subclass `Exception`, so they reach the `500 internal_error` handler and Sentry. The first one is `DecryptionFailedError` in `core/encryption.py` (T-041).
- Reason: A failed decryption means tampering or a wrong key. The team must be told (Sentry), and the user must get no detail about it (SECURITY §5.2, §12).
- Alternatives: `DecryptionFailedError(AppException)` with `status = 500` (rejected: it is handled like an expected error and may not reach Sentry).
- Details: RULES §2, §7

#### D-121 · 2026-11-29 · Format and use of the encryption keys
- Decision: `ENCRYPTION_KEYS` is a comma list of `version:base64 key` (version 1–255, each key 32 random bytes in standard base64); `ENCRYPTION_KEY_CURRENT_VERSION` names one of these versions. Both settings are required, so the app never starts without encryption. Code gets the keys as an `EncryptionKeys` object passed in by the caller; the encryption functions never read the settings themselves. Every environment has its own keys: the production key is new and never the same as a local or test key.
- Reason: The comma list has the same style as `CORS_ALLOWED_ORIGINS` and is easy to paste into Render. A missing key is found at start, not at the first letter. Passed-in keys keep tests free of global settings (RULES §4.1). A shared key would let a leaked local key read production data.
- Alternatives: A JSON object (rejected: harder to type in a Render field); optional until the first encrypted table (rejected: the app could run without encryption); reading `get_settings()` inside `encrypt_bytes` (rejected: a hidden global, harder to test).
- Details: ARCHITECTURE §11, SECURITY §5.2–§5.3

#### D-122 · 2026-11-29 · Associated data and empty values for column and file encryption
- Decision: The associated data is UTF-8 text with `|` between the parts and a domain prefix: `column|<table>|<column>|<row uuid>` for columns and `file|<bucket>|<storage path>` for files. The column helpers accept `None` and return `None`, for nullable columns. JSON values are written with `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`. Dates (for example the date of birth) are turned into ISO text by the repository and use the text helper; there is no date helper. When decryption fails, the helper logs one error line with only the table, column and row id (columns) or the bucket and storage path (files), and raises `DecryptionFailedError` again. Storage paths hold only ids (SECURITY §7), so the path may be logged.
- Reason: The prefix makes sure a column value and a file can never have the same associated data. The bucket binds a file to its bucket, so a file copied to another bucket under the same path cannot be decrypted. Table and column names never contain `|`, so the text can only be read one way. Handling `None` in the helpers makes every repository work the same. Compact JSON with real UTF-8 keeps Bengali text small. Logging only ids follows SECURITY §5.2 and §15.
- Alternatives: No prefix (rejected: a column and a file could in theory have the same associated data); only the storage path for files (rejected: a file would still decrypt after a copy to another bucket); repositories check `None` themselves (rejected: easy to forget); a separate date helper (rejected: ISO text is enough and keeps the module small).
- Details: SECURITY §5.2, §7, §15; RULES §4.1

#### D-123 · 2026-11-29 · Normalisation of names for the identity hash
- Decision: `normalise_name` in `features/users/identity_normalisation.py` runs these steps in this exact order: (1) Unicode NFC; (2) `casefold()`; (3) German rules `ü→ue`, `ö→oe`, `ä→ae`, `ß→ss`; (4) Unicode NFKD and drop all combining marks, so other accents are removed (`é→e`, `ç→c`, `ñ→n`); (5) a hyphen becomes a space (`-`, `‐` U+2010, `‑` U+2011, `–` U+2013), and so does the ASCII period `.` (updated by D-189), and apostrophes (`'`, `’`, `ʼ`) are removed; (6) every run of whitespace (also tabs and line breaks) becomes one space; (7) trim. Letters that do not decompose (for example `ø`, `ł`, `ı`) stay as they are. If the result after all steps is empty, `normalise_name` raises `ValueError`; the result is checked, not the input, so names like `""`, `"   "`, `"-"`, `"'"` or `"  -  "` are rejected. The date of birth is written in ISO form (`YYYY-MM-DD`). T-045 joins first name, last name and date of birth with `|` and builds the HMAC (SECURITY §5.4).
- Reason: People type the same name in different ways: other case, extra spaces, `ü` or `ue`, with or without accents, a hyphen or a space, with or without an apostrophe. All of these must give the same identity, so one person gets only one trial (PRD A-07). NFC first makes a decomposed `u` + U+0308 into `ü`, so the German rule catches it. The German rules run before accents are removed, so `Müller` becomes `mueller`, not `muller`. Two empty results would always match, so an empty identity must never reach the hash; the check after all steps also catches names that hold only hyphens, apostrophes or spaces. The three extra hyphen characters are often inserted by phone keyboards. The rule is permanent: once identity hashes are stored, changing any step makes old hashes stop matching, and all hashes must be computed again from the encrypted values (SECURITY §5.4).
- Alternatives: Only the rules named in ARCHITECTURE §7.8 (rejected: `José` and `Jose` would be two people); `lower()` instead of `casefold()` (rejected: it does not turn the capital `ẞ` into `ss`); removing accents before the German rules (rejected: `Müller` would become `muller` and not match `Mueller`); turning letters like `ø` or `ł` into ASCII with a hand-made table (rejected: a table is easy to get wrong and makes the rule bigger).
- Details: PRD A-07; ARCHITECTURE §7.8; SECURITY §5.4; MEMORY D-010, D-042

#### D-124 · 2026-11-29 · Identity hash key and output
- Decision: `IDENTITY_HASH_KEY` is one key of 32 random bytes in standard base64, required, without versions. The settings refuse it if it is equal to any key in `ENCRYPTION_KEYS`. The key is permanent: it is never rotated. The only exception is a leaked key: then a new key is set at once, the hashes of all accounts that still have identity data are computed again from the encrypted values, and we accept that purged people could get a second trial. Each environment has its own key, and the production key is backed up in a password manager. `build_identity_hash` in `core/encryption.py` takes the already normalised first name, last name and date of birth (MEMORY D-123) and the key as bytes passed in by the caller; it joins the parts in this order with `|` and returns HMAC-SHA256 as lowercase hex (64 characters). A part that is empty or contains `|` raises `ValueError`, and so does a date of birth that does not fully match `[0-9]{4}-[0-9]{2}-[0-9]{2}` (checked with `fullmatch`; `[0-9]`, not `\d`). The HMAC step is a private helper, checked with RFC 4231 test case 2.
- Reason: After the identity data is purged, only the hash is left (SECURITY §16.4). Those hashes can never be computed again, so a new or lost key would let these people get a second trial (PRD A-07, A-10). A key equal to an encryption key would mean one leak breaks both. A `|` inside a part could make two different people give the same text (`a|b` + `c` and `a` + `b|c`). A wrong date form would not fail: it would silently give another hash, and the duplicate check would miss the person; `\d` would also accept digits of other scripts (for example Bengali digits), and `$` would accept a line break at the end. Hex has no special characters and is easy to read in the `text` column. The key is passed in, so the function never reads the settings (RULES §4.1, MEMORY D-121). A leaked key is worse than a few second trials, because anyone with the key could test guesses of names and dates of birth against the hashes.
- Alternatives: Key versions like `ENCRYPTION_KEYS` (rejected: purged hashes cannot be recomputed with a new key, so a second version would never fully replace the first); base64 output (rejected: harder to read, and it holds `+`, `/` and `=`); removing `|` during normalisation (rejected: D-123 is already fixed, and a guard here also protects other callers); no date check, trusting `normalise_date_of_birth` (rejected: a mistake would not fail, it would silently weaken the duplicate check).
- Details: SECURITY §5.4, §16.4; ARCHITECTURE §11.1; MEMORY D-042, D-121, D-123

#### D-125 · 2026-11-29 · Time helpers: clock, Berlin calendar and month ranges
- Decision: `core/date_and_time.py` is the only module that converts to Europe/Berlin (RULES §4.5). Code that needs "now" takes a `Clock` parameter (a Protocol with `now()`); real code passes `SystemClock` (`datetime.now(UTC)`), tests pass `FixedClock` from `tests/support/fixed_clock.py`. `convert_to_utc` raises `ValueError` for a naive datetime; all helpers and `FixedClock` use it, so they always return UTC. `get_berlin_calendar_day` returns a `date`, `get_berlin_calendar_month` a `CalendarMonth(year, month)`. `get_utc_range_of_berlin_month` returns a `UtcTimeRange` that is half-open: `start <= moment < end`, where `end` is the start of the next Berlin month. So a moment exactly at `end` belongs to the next month, and a query uses `>= start AND < end`. `UtcTimeRange` raises `ValueError` if the start or the end is not UTC, or if the start is not before the end. `CalendarMonth` allows the years 1900–9999 and the months 1–12. The time zone data comes from the PyPI package `tzdata` (main dependency).
- Reason: An injected clock lets tests stand exactly at midnight or at a daylight-saving change, without the real date (RULES §10.2). A half-open range leaves no gap and no overlap between two months, also across daylight-saving changes, and needs no "last moment" value like 23:59:59.999999. Before April 1893 Berlin used local mean time (+0:53:28); for year 1 the UTC start falls before year 1 and Python raises `OverflowError`, not `ValueError`. From 1900 on, the offset is always +1:00 or +2:00, and the app never needs an older month. Windows and the slim Docker image have no system time zone data, so `ZoneInfo("Europe/Berlin")` would fail there without `tzdata`.
- Alternatives: Calling `datetime.now(UTC)` directly and patching it in tests (rejected: hidden and fragile; RULES §10.2 asks for an injected clock); a test library like freezegun or time-machine (rejected: one more dependency, and patching hides which code needs time); a closed range that ends at 23:59:59.999999 (rejected: easy to get wrong, and it leaves a gap); the Debian `tzdata` package in the Dockerfile (rejected: it does not help on Windows; the PyPI package works the same everywhere); a `get_clock` FastAPI dependency now (postponed: T-076, the first code that needs it, adds it).
- Details: RULES §4.5, §10.2; DATA_MODEL §1; ARCHITECTURE §3.1, §4

#### D-126 · 2026-12-02 · Frontend container for local development
- Decision: `client_side/Dockerfile` is for local development only; Netlify builds the frontend itself. Base image `node:26.14.0-trixie-slim`: Node 26.14.0 ("Lithium") was the newest LTS on 2026-12-02 (`nodejs.org/dist/index.json`), with npm 11.21.3, and Debian trixie is also the server's base. The image copies only `package.json` and `package-lock.json` and runs `npm ci`; the code comes from the Compose mount `./client_side:/app`. It runs as the image's non-root user `node` (uid 1000) and sets `NEXT_TELEMETRY_DISABLED=1`. The `client` service has `env_file: client_side/.env.local`, the port only on `127.0.0.1:3000`, anonymous volumes for `/app/node_modules` and `/app/.next`, `init: true`, `depends_on: server (healthy)` and a healthcheck that asks `/` with `node`. The `NEXT_PUBLIC_*` addresses stay `http://127.0.0.1:…`, because the browser runs that code, not the container. File polling: `lib/development-file-watch.ts` reads `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS` (only digits, 100–60000, else the start fails; not set means no polling), and `next.config.ts` passes it to `watchOptions.pollIntervalMs`. Only `docker-compose.yml` sets it (`1000`).
- Reason: Docker Desktop on Windows does not pass file change events from the Windows folder into the container. In the hand test on 2026-12-02, a saved change in `messages/en.json` did not appear without polling, not even after a reload. With polling every 1000 ms, the change appeared by itself within 1–2 seconds and went back after undo. The installed Next.js 16.4.6 passes `watchOptions.pollIntervalMs` to Turbopack in `next dev` (`server/dev/hot-reloader-turbopack.js`); its docs call polling a last resort because of CPU use. Measured idle CPU of the client: about 3 % of one core with polling, 0 % without. Polling also covers `node_modules` (about 37,000 files). At start, Turbopack logs a few harmless `watch error (…): … NotFound` lines for paths that do not exist (for example `/app/src`); the server still answers 200. The anonymous volumes keep the Linux `node_modules` and `.next` apart from the Windows folders. The build shows npm's `install-scripts` warning for `@parcel/watcher` and `@swc/core` (a warning, not a block; the project has no `allowScripts` policy); nothing is compiled, because the lock file has the Linux binaries.
- Alternatives: Polling always on in `next.config.ts` (rejected: native `npm run dev` would poll without need); Docker Desktop synchronized file shares (not chosen: a Docker Desktop setting on every computer); an Alpine image (rejected: musl instead of glibc, and the server uses Debian); a read-only code mount (rejected: `next dev` writes files such as `next-env.d.ts`); copying the code into the image (rejected: the mount brings it, and rebuilds stay fast); only native `npm run dev` (still allowed, ARCHITECTURE §12.4).
- Details: ARCHITECTURE §3.2, §11.2, §12.2–§12.4; T-060

#### D-127 · 2026-12-03 · CI workflow basics
- Decision: `.github/workflows/ci.yml` runs on `pull_request` to `main` and `push` to `main`, with no path filter and never `pull_request_target`. Top-level `permissions: contents: read`; checkout with `persist-credentials: false`. Concurrency per workflow and branch: a new run cancels the older one, except on `main`. Runner `ubuntu-26.04`, not `ubuntu-latest`. Actions are pinned to full commit SHAs with the version as a comment: `actions/checkout` v7.0.1 (`3d3c42e5aac5ba805825da76410c181273ba90b1`) and `astral-sh/setup-uv` v10.4.1 (`2a39bcff78b189a5800d31cfcf0205c7a3e8381e`), the latest releases on 2026-12-03 (GitHub API). uv 0.13.6 and Python 3.14.10, as in `server_side/Dockerfile`. `uv sync --locked`. setup-uv cache keyed on `server_side/uv.lock`.
- Reason: A tag can be moved to other code; a commit SHA cannot (public repository, D-051). The job only reads code, so it gets only read rights. A path filter could skip a check that T-069 makes required. `pull_request_target` runs code from forks with secrets. `--locked` also fails when `uv.lock` does not match `pyproject.toml`; `--frozen` does not notice this. The same versions as the Dockerfile and the developer's computer give the same results everywhere. A `push` trigger on every branch would run each pull request twice.
- Alternatives: Version tags such as `@v7` (rejected: can move); `ubuntu-latest` (rejected: changes the OS without notice); `uv sync --frozen` (rejected, see reason); no cache (rejected: slower; the lock check stays the same); `push` on every branch (rejected: double runs).
- Details: ARCHITECTURE §13.3; TASKS T-062

#### D-128 · 2026-12-03 · CI backend tests
- Decision: The `backend` job in `ci.yml` (timeout 15 minutes) installs Supabase CLI 3.4.0, the version in the README, with `supabase/setup-cli` v3.2.0 (`689adcfb80d947100a1eab127289b97d1fb07b13`). It starts only the database with `supabase db start` from the repository root and creates the TestDB with the README `docker exec … psql` command. All backend tests run in one pytest run with `--cov=app --cov-fail-under=80 --alluredir=allure-results`. `TEST_DATABASE_URL` is a plain `env` value on the test step only (`postgres:postgres@127.0.0.1:54322`, the public local default); all other settings are the dummy values from `tests/conftest.py`. `actions/upload-artifact` v7.0.2 (`cf430e030ddbb5b0abf93d22962f4752f3646cd9`) uploads `server_side/allure-results` with `if: always()`, `if-no-files-found: warn` and 14 days retention. The tests stay in the same job as lint and types.
- Reason: The same CLI version and database image as on the developer's computer give the same results. The tests need only Postgres, pgvector and the Supabase roles; the database start took 38–63 s in CI. The README command keeps one way to create the TestDB. One run lets coverage count all tests. The URL holds no secret, and setting it only on the test step keeps it away from other steps. Results help most after a failure, so they are always uploaded; `warn` keeps a missing folder after an earlier failure from hiding the real error. One job matches ARCHITECTURE §13.3 and does not repeat checkout and setup. Failure proof on the throwaway PR #73: a failing test and coverage below 80 % (39.68 %) each turned the test step red.
- Alternatives: Supabase CLI 3.5.0 (not now: CI and the README stay on the same version, K-42); `supabase start` (rejected: also starts Auth, Storage and other services that the tests do not use); `psql` on the runner (rejected: a second way next to the README); two pytest runs with `--cov-append` (rejected: the gate would have to run only on the last run, which is easy to get wrong); `TEST_DATABASE_URL` as a GitHub secret (rejected: it is not secret, D-116); a separate `backend-tests` job (rejected: repeats checkout and setup, and adds one more required check in T-069); upload only on success or `if-no-files-found: error` (rejected, see reason).
- Details: ARCHITECTURE §9.2, §13.3; RULES §10.1, §10.3; TASKS T-063

#### D-129 · 2026-12-03 · CI Python dependency audit
- Decision: The `backend` job in `ci.yml` runs pip-audit right after `uv sync --locked`, before lint. `pip-audit>=2.10.1` is a dev dependency (2.10.1 in `uv.lock`, the latest release on 2026-12-03, PyPI). The step exports all of `uv.lock` (main and dev) with `uv export --quiet --locked --format requirements.txt --no-emit-project` to `$RUNNER_TEMP` and runs `pip-audit --require-hashes --disable-pip --strict --vulnerability-service osv --aliases on --progress-spinner off`. Any known vulnerability fails the step. An exception needs `--ignore-vuln <ID>` in the step and a MEMORY entry with the reason. pip-audit's warning that with `osv` it checks only that hashes exist, not that they are correct, is accepted.
- Reason: pip-audit has no severity filter: exit code 1 means "one or more known vulnerabilities", and it cannot be suppressed (pip-audit README). A script that keeps only high or critical would be more code, and many Python advisories have no severity score. A dev dependency is locked with hashes, runs locally in the same version, and Dependabot updates it; its own packages are audited too. Dev tools also run in CI and on the developer's computer, so dev packages are audited as well. `--require-hashes --disable-pip` audits exactly the locked versions, with no new resolution; `--strict` fails if a package cannot be checked. OSV has PYSEC and GitHub (GHSA) advisories; `uv sync --locked` has already checked the hashes, so the warning does not matter. `--aliases on` shows the GHSA and CVE IDs next to the PYSEC ID; `--quiet` keeps about 800 lines of hashes out of the log. `main` can turn red without a code change when a new advisory appears; then the package is upgraded, or the ID is ignored as above. In the local failure test, a second `requests` line (already in `uv.lock`) failed with "duplicate requirements", not with advisories; so the failure proof uses `flask==2.2.4`, which is not in `uv.lock` (GHSA-m2qf-hxjv-5gpq, GHSA-68rp-wp8r-4726). Failure proof on the throwaway PR #76: that line turned the audit step red.
- Alternatives: Fail only on high or critical (rejected: pip-audit cannot, see reason); report only (rejected: SECURITY §12); `uvx pip-audit@2.10.1` only in CI (rejected: its own packages are not locked); `pypa/gh-action-pip-audit` v1.1.0 (rejected: last release 2024-08-08); `uv audit` (rejected for now: still a preview feature in uv); only main dependencies with `--no-dev` (rejected, see reason); `--vulnerability-service pypi` (not chosen: it also checks hash validity, which `uv sync --locked` already does); auditing the installed environment (rejected: the export audits exactly `uv.lock`).
- Details: SECURITY §12; ARCHITECTURE §3.1, §13.3; RULES §1.5; TASKS T-064

#### D-150 · 2026-12-03 · CI frontend checks
- Decision: `ci.yml` gets its own job `frontend` in `client_side/` (`ubuntu-26.04`, timeout 10 minutes), in parallel with `backend`, with the basics of D-127 (checkout with `persist-credentials: false`, actions pinned to full commit SHAs). `actions/setup-node` v7.2.0 (`8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce`), the latest release on 2026-12-03 (GitHub API; published 2026-12-02 as an immutable release), installs Node.js 26.14.0, the version in `client_side/Dockerfile`; the npm cache (`cache: npm`) is keyed on `client_side/package-lock.json`. Steps: `npm ci` → `npm run lint` → `npx next typegen` → `npx tsc --noEmit` → `npm run test -- --coverage`; the 70 % line threshold in `vitest.config.mts` fails the step. `npm ci` runs with install scripts. No coverage artifact.
- Reason: A separate job matches ARCHITECTURE §13.3 and runs in parallel with the backend job. The same Node version as the Dockerfile gives the same results in CI and in the container. `npm ci` installs exactly `package-lock.json` and fails when it does not match `package.json`; so the version ranges of K-41 do not change what CI runs. Next.js generates route types such as `LayoutProps` into `.next/`, which a clean checkout does not have: in a clean clone, `tsc` failed with TS2304 without `next typegen`. `next typegen` writes only types, with no build; it changes the import paths in `next-env.d.ts`, but only on the runner. `npm run test` is `vitest run`, so it never starts watch mode. Plain `npm ci` is the same as the Dockerfile and the developer's computer; the job has no secrets and only read rights. The coverage table is in the log, and the gate is enough. Two npm warnings are accepted for now and change nothing: npm 11.21.3 says that `@parcel/watcher` and `@swc/core` have install scripts "not yet covered by allowScripts" (only a warning; all checks pass), and npm marks `eslint@9.39.5` as deprecated (K-41). Failure proofs on the throwaway PR #78, one isolated change per run: a restricted Supabase import (lint), a wrong argument type (tsc), a wrong expected value (test) and one test file only (coverage 3.77 %, all tests passing) each turned exactly one step red.
- Alternatives: Steps inside the `backend` job (rejected: runs one after the other, and mixes two code bases in one job); `node-version: "26"` (rejected: changes without notice); no npm cache (rejected: slower); `npm ci --ignore-scripts` (not chosen: differs from the Dockerfile and the developer's computer, and may break native packages); `tsc` after `next build` (rejected: slower, and `next build` belongs to T-066); a coverage report artifact (not chosen, see reason); only two failure proofs (rejected: every check should be proven to fail).
- Details: ARCHITECTURE §13.3; RULES §1.5, §10.1; TASKS T-065

#### D-151 · 2026-12-03 · CI frontend audit, build and API types check
- Decision: The `frontend` job in `ci.yml` runs `npm audit --audit-level=high` right after `npm ci`, on all packages of `package-lock.json` (dev packages too). After the tests it runs `npm run build` with `NEXT_TELEMETRY_DISABLED=1` and no `NEXT_PUBLIC_*` values. Then it checks the API types: `astral-sh/setup-uv` v10.4.1 (`2a39bcff78b189a5800d31cfcf0205c7a3e8381e`, as in D-127) installs uv 0.13.6 and Python 3.14.10, `uv sync --locked` runs in `server_side/`, `npm run generate:api-types` runs with the invented public test values of `server_side/tests/conftest.py` as `env` on that step only, and `git diff --exit-code -- lib/api/openapi.json lib/api/schema.d.ts` fails the step with an `::error::` line if either file changed. The timeout stays 10 minutes.
- Reason: `--audit-level=high` matches SECURITY §12: npm fails only on findings at or above that level. The threshold was proven lock-only, with no install: the same high finding (lodash 4.17.20) exited 0 with `--audit-level=critical` and 1 with `--audit-level=high`. A moderate-only package could not be used, because the candidates nanoid@3.3.7 and postcss@8.4.30 are rated high today. Dev packages are audited for the same reason as in D-129. `next build` proves the production build; the code reads `NEXT_PUBLIC_*` values only when it runs, and a clean clone with no `.env` file built with exit 0. With telemetry off, CI sends no usage data to Next.js. The OpenAPI export builds the FastAPI app in memory, so it needs the required settings; the test values are public, are not secrets, connect to nothing, and do not change the OpenAPI document. Only the two generated files are compared, because `next typegen` and `next build` change `next-env.d.ts` on the runner; both are compared, because both are generated and committed. The check stays in the `frontend` job as in ARCHITECTURE §13.3, so T-069 gets no extra required check. The first green run took 63 s (the proof runs, which stopped at their red step, took 22–55 s). Two notes are accepted for now: npm 11.21.3 (CI, with Node.js 26.14.0) rewrites lock metadata that our npm 11.20.0 wrote (`peer` flags and bundled optional wasm entries); `npm ci` never writes the lock, so CI is not affected. `next build` warns "No build cache found"; the build takes under 1 minute without `.next/cache`. Failure proofs on the throwaway PR #79, one isolated change per run, each first checked locally in a clean clone in `node:26.14.0-trixie-slim`: (A) lodash 4.17.20 turned only the audit step red (run 23, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47065440560); (B) `new Date()` in a Server Component turned only the build step red (run 24, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47094617737); (C1) a backend docstring change without new API types turned only the API types check red (run 25, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47096374344); (C2) a hand edit of `schema.d.ts` turned only the API types check red (run 26, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47098075950).
- Alternatives: `npm audit` without a level (rejected: fails on low and moderate, against SECURITY §12); `--omit=dev` (rejected, see reason); a separate `api-types` job (rejected: one more required check in T-069); the backend job exports `openapi.json` as an artifact and the frontend job waits for it (rejected: the jobs would run one after the other); comparing only `schema.d.ts` (not chosen: `openapi.json` is also generated and committed); comparing the whole working tree (rejected: `next-env.d.ts` changes on the runner); the export settings as GitHub secrets (rejected: they are not secret, D-116); invented `NEXT_PUBLIC_*` values for the build (not needed); caching `.next/cache` (not chosen: a new action for a build under 1 minute); a 15-minute timeout (not needed); a moderate-only package for the threshold proof (not possible today, see reason).
- Details: SECURITY §12; ARCHITECTURE §10, §13.3; RULES §5; TASKS T-066

#### D-152 · 2026-12-03 · CI server image build and smoke test
- Decision: `ci.yml` gets its own job `docker` in `server_side/` (`ubuntu-26.04`, timeout 10 minutes), in parallel with `backend` and `frontend`, with the basics of D-127 (checkout v7.0.1 with the same SHA and `persist-credentials: false`). It runs plain `docker build --tag behoerdenbrief-server:ci .`, with no new action. Then a smoke test starts the container with `APP_ENV=production` and the invented public test values of `server_side/tests/conftest.py`, set as `env` on that step only and passed with `--env NAME`; the port is published only on `127.0.0.1:8000`. The step asks `GET /health` with `curl --fail` once per second, at most 30 times; if there is no answer, it prints `docker logs` and an `::error::` line and fails. Nothing is pushed: no registry, no `docker login`, no secret; `permissions: contents: read` stays. The client image is not built in CI.
- Reason: ARCHITECTURE §13.3 plans a separate docker job, and the server image is the one Render runs. The runner's Docker builds with BuildKit by default ("building with "default" instance using docker driver"), so the `--mount` lines of the Dockerfile work without `docker/setup-buildx-action`. The cold build took 13–21 s in CI, so a build cache is not needed. The image installs only main packages (`--no-dev`); if the app imports a dev-only package, all backend tests still pass, but the real image crashes on start, and only the smoke test finds this. `/health` needs no database, and creating the engine does not connect (`app/main.py`), so the container starts with test values. `production` is the image's real mode (`/docs` returns 404); in the local check it accepted the test values. The values are public, not secrets, and connect to nothing (as in D-151); GitHub hides the `user:password@` part of `DATABASE_URL` in the log by itself. The image never leaves the runner, so no registry secret is needed. The client image is for local development only (D-126); Netlify builds the frontend. Green run on PR #82 (run 32, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47118379932, 30 s for the job). Failure proofs on the throwaway PR #81, one isolated change per run, each first checked locally in a clean clone with Docker Desktop: (P1) `COPY --link application ./app` turned only the build step red, and the smoke test was skipped (run 30, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47106646658); (P2) `import pytest  # noqa: F401` in `app/main.py` passed the build, ruff and mypy, and turned only the smoke test red with `ModuleNotFoundError: No module named 'pytest'` (run 31, https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47107030674). In both runs `backend` and `frontend` stayed green.
- Alternatives: Build only (rejected: does not find a broken start, see reason); `docker/setup-buildx-action` and `docker/build-push-action` with the GitHub Actions cache (rejected: two more pinned actions for a build of 13–21 s); steps at the end of the `backend` job (rejected: runs after the tests and mixes jobs); `APP_ENV=test` (not chosen: `production` is the real mode); a check of the image user (not chosen: the Dockerfile sets `USER application_user`, and the local check showed uid 1001); building `client_side/Dockerfile` (rejected: development only, D-126); pinning the base images and `docker/dockerfile:1` by digest (not now: Dependabot for Docker comes in T-068); pushing to a registry (rejected: Render uses `server_side/Dockerfile` as its source, ARCHITECTURE §13.1, so no image from CI is needed).
- Details: ARCHITECTURE §12.2, §13.3; SECURITY §12; TASKS T-067

#### D-153 · 2026-12-03 · Dependabot version updates
- Decision: `.github/dependabot.yml` (version 2) has five entries: `uv` in `/server_side`, `npm` in `/client_side`, `github-actions` in `/`, `docker` in `/server_side` and `/client_side`, and `docker-compose` in `/`. All run weekly on Monday at 06:00 Europe/Berlin with `cooldown: default-days: 7`. For uv, npm and GitHub Actions, minor and patch updates come in one grouped pull request per ecosystem; each major update gets its own pull request. The Docker entry ignores Python minor and major updates and Node.js major updates. Commit and pull request title prefixes follow RULES §11.2: `build(server)`, `build(client)`, `ci(ci)` and `build(docker)`. The default limit of 5 open pull requests and the default labels are kept. Dependabot alerts and security updates are not part of the file: the developer turns them on in the repository settings (Settings → Advanced Security). Dependabot does not change the version inputs in `ci.yml` (Python, Node.js, uv, Supabase CLI): a Docker pull request that changes Python, Node.js or uv also changes the same version in `ci.yml` by hand, in the same pull request (D-127).
- Reason: The project uses uv (`uv.lock`), and GitHub supports the `uv` ecosystem for version and security updates (supported ecosystems page, 2026-12-03); so `uv`, not `pip` as TASKS first said. ARCHITECTURE §13.3 and D-152 also plan Docker; Compose adds only the Redis image. Dependabot updates actions pinned to a commit SHA and the version comment on the same line (GitHub docs), so D-127 stays. The cooldown gives the community time to find a broken or malicious release; it applies only to version updates, so security updates are never delayed. Grouping keeps the number of pull requests small, and a major update can break things, so it stands alone. A new Python minor version is a project decision, because Celery must support it first (K-03); the same holds for a Node.js major version (D-107). A prefix that ends in `)` gets `: ` added, and Dependabot uses it for the commit and the pull request title. Dependabot pull requests run `ci.yml` through `pull_request` with a read-only token and no repository secrets; the CI needs no secret. Before the commit, `check-jsonschema` 0.40.0 with `--builtin-schema vendor.dependabot` passed. Accepted: titles of grouped pull requests may be longer than the 72 characters of RULES §11.2.
- Alternatives: `pip` (rejected: not our package manager); the `pre-commit` ecosystem (not now: only one hook from `pre-commit-hooks`); one pull request per package (rejected: too many pull requests); one group for all updates (rejected: one breaking major update blocks all others); the default cooldown of 3 days, or none (rejected, see reason); a random time chosen by Dependabot (not chosen); Dependabot's default titles `Bump x from …` (rejected: RULES §11.2); no ignore rules (rejected: pull requests that we would always close); no schema check (rejected: a typo would show only after the merge); pinning Docker base images by digest (not now).
- Details: ARCHITECTURE §13.3; SECURITY §12; RULES §11.1; TASKS T-068; MEMORY D-156, D-180

#### D-154 · 2026-12-03 · Required CI checks on `main`
- Decision: The branch ruleset `main` (id 28689719, enforcement active, target: default branch) protects `main`. Rules: restrict deletions, block force pushes, require linear history, require a pull request before merging with 0 approvals and squash as the only merge method, and require the status checks `backend`, `frontend` and `docker`, each from GitHub Actions (app id 15368), with "Require branches to be up to date before merging". The bypass list is empty; in an emergency the developer sets the ruleset to "Disabled" and back. The repository allows only squash merging and deletes head branches after merge. "Require an additional approval for unattributed Copilot pull requests" stays on (the default); it has no effect with 0 approvals. The ruleset replaces `protect-main` (D-051), which the developer deleted. If a job in `ci.yml` is renamed, removed or added, the developer changes the required checks before that pull request is merged.
- Reason: Required checks turn RULES §11.1 ("changes only through pull requests with green CI") into a rule that GitHub enforces. The check names are the job ids, because the jobs have no `name:` (proven with the check runs of `main`). Fixing the source to GitHub Actions means no other app can report a green status with the same name. "Up to date" means CI has tested the pull request together with the newest `main`; Dependabot updates its own branches. With one developer, a required approval could never be given. A ruleset, not a classic branch protection rule, because it can be switched off without deleting it and everyone with read access can see it; one ruleset instead of two keeps all rules in one place. With an empty bypass list, the admin also cannot merge a red pull request; switching the ruleset off is logged. A renamed job would leave the old required name waiting forever and block every merge. Failure proof on the throwaway PR #84 (closed without merging, no merge tried): a wrong expected value in a frontend test turned only `frontend` red, and `mergeStateStatus` was `BLOCKED`, not `UNSTABLE` (run https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp/actions/runs/47192299757). When this task started, secret scanning and push protection were off, against D-051 and SECURITY §12; the developer turned them on again (Secret Protection), proven with the REST repository settings.
- Alternatives: Classic branch protection rule (rejected, see reason); keeping `protect-main` next to `main` (rejected: two places); repository admin in the bypass list (rejected: could merge a red pull request); "up to date" off (rejected: a pull request could be tested against an old `main`); "Evaluate" mode (not available: GitHub Enterprise only); a draft pull request for the proof (rejected: GitHub reports `DRAFT`, not `BLOCKED`); a merge try or a direct push to `main` as proof (rejected: the change would land on `main` if the ruleset were wrong); a required approval (rejected: one developer).
- Details: RULES §11.1; ARCHITECTURE §13.3; SECURITY §12; TASKS T-069

#### D-155 · 2026-12-04 · Exact client dev versions, ESLint 10, TypeScript stays on 5
- Decision: `client_side/package.json` pins the five former range entries exactly: `eslint` 10.15.0, `@types/node` 26.6.11, `@types/react` 19.3.3, `@types/react-dom` 19.3.0 and `typescript` 5.9.3; now every frontend package has an exact version. The install used `npm install --save-exact --before 2026-11-27`, so every package that npm newly picked for the lock was published at least 7 days earlier. The npm entry in `.github/dependabot.yml` ignores major updates of `typescript` and `@types/node`. Dependabot PR #90 (`typescript` 7.0.2) is closed by hand; PR #89 (`eslint` 10.15.0) is expected to close by itself after the merge; if it does not, it is closed by hand.
- Reason: npm marks `eslint` 9.39.5, the last 9.x version, as "no longer supported", so ESLint 9 is not an option. 10.16.0 was the latest version, but it was released on 2026-11-27 and was not yet 7 days old (the cooldown idea of D-153); 10.15.0 (2026-11-13) was. A first lock-only check without `--before` also picked `flatted` 3.5.1 and `get-tsconfig` 4.14.5, both younger than 7 days; with `--before` they stay on 3.4.4 and 4.14.3. In `eslint-config-next` 16.4.6, `eslint-plugin-react` 7.37.5, `eslint-plugin-import` 2.32.0 and `eslint-plugin-jsx-a11y` 6.10.2 list `eslint` only up to 9 as a peer; npm installs them with the warning "ERESOLVE overriding peer dependency", not an error. So it was proven that they work on ESLint 10: a lock-only check in an empty scratch folder (no ERESOLVE error, `npm audit` 0 vulnerabilities); `npm ci`, lint, `next typegen`, `tsc`, 262 tests (lines 98.86 %) and `next build` passed; for each plugin one rule reported a probe file through `eslint --stdin` (`react/jsx-key`, `react-hooks/rules-of-hooks`, `jsx-a11y/aria-props`, `import/no-anonymous-default-export`, `@next/next/no-img-element`), and a clean control file reported nothing. Limit: one firing rule per plugin does not prove that every rule works, but the full lint run on the whole code base passed without a crash. TypeScript stays on 5.9.3, the newest 5.x: `openapi-typescript` 7.13.0 needs `^5.x`, and `typescript-eslint` 8.73.0 needs `<6.1.0`. `@types/node` major versions follow the Node.js major version, which is a project decision (D-107). Minor and patch updates of both still come in the npm group.
- Alternatives: Pin `eslint` 9.39.5 (rejected: unsupported); `eslint` 10.16.0 (not chosen: younger than 7 days on the day of the change); `eslint-config-next` 16.5.0 (not checked; we stay on 16.4.6 with `next` 16.4.6); `overrides` in `package.json` or `--legacy-peer-deps` to hide the peer warnings (rejected: they hide the conflict instead of proving the plugins work); install without `--before` (rejected: two packages younger than 7 days); ignore rule with `versions: [">=6.0.0"]` (not chosen: same effect, and the `update-types` form matches the Docker entry); no ignore rule (rejected: Dependabot would open TypeScript major pull requests that always fail `npm ci`).
- Update 2026-12-06: Dependabot PR #101 moved `eslint` from 10.15.0 to 10.16.0 (exact pin kept) and `@eslint/config-array` from 0.23.6 to 0.23.7; both were released on 2026-11-27, more than 7 days before the merge (D-153), and `backend`, `frontend` and `docker` passed on the PR head.
- Details: ARCHITECTURE §3.2; TASKS T-395; K-41, K-46; PR #101

#### D-156 · 2026-12-05 · Dependabot security pull requests do not wait for the cooldown
- Decision: The 7-day cooldown of D-153 applies only to Dependabot version updates and to packages that we install or update by hand (D-155). A Dependabot security pull request is merged once CI passes and the diff is checked, without waiting for the cooldown.
- Reason: D-153 says: "it applies only to version updates, so security updates are never delayed"; it did not say whether the developer waits before merging such a pull request. Decision of the developer in the review of PR #99. PR #99: `minimatch` 11.0.9 → 11.0.10 in `client_side/package-lock.json` only (+3/−3), fixes Dependabot alert 1 (severity low, development scope, vulnerable >= 11.0.6 <= 11.0.9); 11.0.10 was released on 2026-11-30 19:39 UTC. The branch was `BEHIND` `main` (D-154); the comment `@dependabot rebase` and "Check for updates" did not update it (the version update job opened PR #101 instead); after the comment `@dependabot recreate`, the new head `0fc072c` passed `backend`, `frontend` and `docker`, and PR #99 was merged on 2026-12-05, 5 days after the release. Alert 1 is `fixed` (2026-12-05 22:31 UTC).
- Alternatives (all not chosen): Wait until the 7-day cooldown ends (2026-12-07 19:39 UTC); close the pull request and update `minimatch` by hand later; dismiss the alert until the merge; merge without checking the pull request again.
- Details: MEMORY D-153, D-154, D-155; PR #99; PR #101

### 2.7 User Interface (D-130 – D-149)

#### D-130 · 2026-12-01 · UI components and icons
- Decision: shadcn/ui components, copied into the repository (`client_side/components/ui/`), with Base UI primitives and lucide icons.
- Reason: Accessible, MIT licence, our own code, large community, works on desktop and phone.
- Alternatives: No component library (rejected: much more work and accessibility risk); HeroUI (rejected: installed package, harder to restyle; licence changed to Apache 2.0); AlignUI Base (rejected: small community, risk of PRO material in a public repository); Radix as primitive (rejected: Base UI is the shadcn/ui default and actively developed).
- Details: UI_DESIGN §8–§9; ARCHITECTURE §3.2; RULES §5

#### D-131 · 2026-12-01 · Colours
- Decision: The "Soft azure" palette with the 60-30-10 rule; all text colour pairs are checked for WCAG 2.2 AA.
- Reason: The developer chose light blue over the earlier teal; it feels calm and trustworthy.
- Alternatives: Four other light palettes (Sky calm, Ocean breeze, Powder indigo, Morning mist) and the teal draft (rejected by the developer).
- Details: UI_DESIGN §3

#### D-132 · 2026-12-01 · Desktop-first responsive design
- Decision: Wireframes and layouts are drawn desktop first and adapt to tablet and phone; the upload screen is built for the phone camera; Tailwind breakpoints stay at their defaults.
- Reason: Developer decision.
- Alternatives: Mobile first (the earlier draft, rejected by the developer).
- Details: UI_DESIGN §2, §7; PRD §2; ARCHITECTURE §3.2

#### D-133 · 2026-12-01 · File names of components from shadcn/ui
- Decision: Files that come from shadcn/ui keep the tool's kebab-case name (`button.tsx`); our own components stay PascalCase (`SiteHeader.tsx`).
- Reason: Windows file names ignore case, so a later `shadcn add` could write `button.tsx` over an edited `Button.tsx`. Other shadcn/ui components also import `@/components/ui/button`.
- Alternatives: Rename to PascalCase as in RULES §2 (rejected: overwrite risk on Windows and broken imports in later components).
- Details: RULES §2

#### D-134 · 2026-12-01 · The name `cn`
- Decision: `cn` (package and function) keeps its own name; it is not written out.
- Reason: It is the package's proper name and the name used in all shadcn/ui code.
- Alternatives: A wrapper `mergeClassNames` (rejected: one more layer, and copied code would need changes).
- Details: RULES §2

#### D-135 · 2026-12-01 · shadcn/ui setup without init
- Decision: No `shadcn init`; `components.json` is written by hand (style `base-nova`). `shadcn add` runs with `--dry-run` first and never with `--overwrite`. Packages: `@base-ui/react` (MIT), `class-variance-authority` (Apache-2.0), `cn` (MIT), `lucide-react` (ISC). `shadcn` and `tw-animate-css` are not added until a component needs them.
- Reason: `init` has no dry run and writes its own theme into `app/globals.css`, which could replace our tokens (UI_DESIGN §3.2). The `shadcn` package is the whole command-line tool with 32 packages; the four first components do not need its CSS file. Apache-2.0 is a permissive licence and fits an MIT project.
- Alternatives: `init` and then restore `globals.css` by hand (rejected: risk of lost tokens); copying the code without the tool (rejected: UI_DESIGN §9.1 asks for the tool).
- Details: UI_DESIGN §9.1; RULES §5

#### D-136 · 2026-12-01 · UI language in a cookie, read on the server
- Decision: The UI language is kept in the cookie `NEXT_LOCALE`, not in the URL. next-intl runs without i18n routing: `i18n/request.ts` reads the cookie on the server, accepts only `bn` or `en`, and loads the matching message file. A language that server code asks for on purpose (`getTranslations({ locale })`) wins over the cookie (needed for D-138). Because `cacheComponents` is on, the root layout sets `export const instant = false`, so the app may render per request; without it `next build` fails.
- Reason: UI_DESIGN §14 asks for a cookie without the language in the URL. Reading it on the server puts the right `<html lang>` and texts in the first HTML, so there is no flash of the wrong language. Our pages load user data in the browser anyway, so a static shell gains little.
- Alternatives: Static shell plus an inline script that switches the language (rejected: wrong language for a moment, inline script needs a CSP nonce); turning off `cacheComponents` (rejected: changes the T-047 setup); language in the URL (rejected: UI_DESIGN §14).
- Details: UI_DESIGN §14; RULES §5

#### D-137 · 2026-12-01 · Default UI language
- Decision: Without a language cookie the UI is in English. The browser language is not used. Users can switch the whole UI to Bengali with the language switch (T-050); the choice is kept in the cookie (D-136).
- Reason: Developer decision. A fixed default is simple and predictable: no `Accept-Language` logic to build and test.
- Alternatives: Bengali as default (the UI_DESIGN §19 UI-O4 proposal, rejected by the developer); the browser language (rejected).
- Details: UI_DESIGN §14, §19 UI-O4

#### D-138 · 2026-12-01 · AI content is always Bengali, whatever the UI language
- Decision: The letter explanation, the Bengali reply preview and the AI chat answers are always in Bengali, also when the UI is in English. Fixed sentences that are part of this content (the "not sure" text, RAG §8.2; the "nothing found" sentence, D-019) are always taken from `messages/bn.json`. Labels around the content (headings, buttons, the chat input hint, status marks) follow the UI language.
- Reason: The users need the explanation in their own language (PRD §2, D-004). The UI language is only a display choice; it must not change the AI content or mix English sentences into a Bengali explanation.
- Alternatives: AI content follows the UI language (rejected: the product is a Bengali explanation); fixed sentences from the current UI language (rejected: an English sentence inside a Bengali text).
- Details: PRD §4, §5; RAG §7.4, §8.2; MEMORY D-004, D-019; UI_DESIGN §14

#### D-139 · 2026-12-01 · Setting the language cookie
- Decision: The language switch saves the choice with a Server Action (`i18n/locale-cookie-action.ts`). The action accepts only `en` or `bn`, and ignores any other value. Cookie `NEXT_LOCALE`: `path=/`, `Max-Age` 1 year, `SameSite=Lax`, `HttpOnly`, `Secure` in production. Next.js renders the page again in the same round trip, so the new language shows at once.
- Reason: The server checks the value, and JavaScript cannot read the cookie. No extra page refresh is needed. `Lax` keeps the language when the app is opened from a link on another site.
- Alternatives: Cookie set by client code (rejected: no `HttpOnly`, check only in the browser, extra refresh needed); a Route Handler (rejected: more code, same result); a session cookie (rejected: the choice would be lost when the browser closes).
- Details: UI_DESIGN §14; SECURITY §12; MEMORY D-136

#### D-140 · 2026-12-01 · Language switch: dropdown with flags and language names
- Decision: The language switch is a dropdown menu (shadcn/ui Dropdown Menu with radio items), not a Toggle Group. The trigger is a pill-shaped button with a small round flag, a short code and a chevron: UK flag and "EN", Bangladesh flag and "বাং". The menu lists each language with its flag and its name in its own language ("English", "বাংলা"); each item has its own `lang` attribute, and the current language has a check mark (`aria-checked`). Names and short codes are the same in both message files. The trigger's accessible name comes from the message `languageSwitch.triggerLabel` (for example "Language: EN") and contains the visible short code (WCAG 2.5.3). The flags are our own inline SVG components (`components/ui/FlagIcons.tsx`), decorative only (`aria-hidden`); the text label always stays.
- Reason: Developer decision for the look: a compact switch that fits the header on phones. A user who cannot read the current UI language still finds their own language by its own name. Flags stand for countries, not languages (Bengali is also spoken in India, English in many countries), so a flag is never the only label. Windows does not show flag emoji, and own SVGs need no package.
- Alternatives: Toggle Group with two text buttons (UI_DESIGN §9.2 before this decision; rejected by the developer for the look); language names translated into the current UI language (rejected: "Bengali" is hard to find for a user who reads only Bengali); flag emoji (rejected: not shown on Windows); a flag icon package (rejected: a new dependency for two small pictures).
- Details: UI_DESIGN §8, §9.2, §12, §14; MEMORY D-139

#### D-141 · 2026-12-01 · TanStack Query client setup
- Decision: `lib/query-client.ts` creates the query client. A server render always gets a new client; the browser keeps one client for the whole visit. `lib/QueryProvider.tsx` (Client Component) wraps the header and main area in the root layout. TanStack Query defaults are kept until T-052 (no retry for 4xx) and T-057 (polling). No server prefetch or hydration (RULES §5), no devtools package.
- Reason: A shared server client could mix the cached data of two users. One browser client keeps the cache across page changes. Defaults that depend on the API error type wait for that type.
- Alternatives: One module-level client for server and browser (rejected: data could leak between requests); devtools package (rejected for now: no real queries yet).
- Details: ARCHITECTURE §6; RULES §5; Next.js guide "client-side data fetching with TanStack Query"

#### D-142 · 2026-12-01 · API client and error type
- Decision: `lib/api/client.ts` has `requestApi`. The base URL is read as `process.env.NEXT_PUBLIC_API_BASE_URL` written out in full; the path is the full API path and must start with a single `/`. The access token is an optional argument of each call, never module state. Requests use `credentials: "omit"` and `cache: "no-store"`. Every error is an `ApiError` with `status`, `code`, `title`, `detail`, `instance` and `fieldErrors`; a body that is not Problem Details gets `unexpected_response`, a network failure gets `network_error` (status 0); a cancelled request is passed on unchanged. Queries are not retried for 4xx errors; other errors keep the TanStack Query default of 3 tries.
- Reason: One error type lets T-053 translate by `code`. A token argument avoids hidden shared state, and the path check stops the token from going to another host. A 4xx error does not change on retry.
- Alternatives: A global token setter (rejected: hidden state, risk between users on the server); the client adds `/api/v1` itself (rejected: `/health` is outside it, and generated paths already contain it); retry for every error (rejected: wasted calls, worse on `429`).
- Details: API_DESIGN §2.1, §3; SECURITY §12, §15; RULES §5; ARCHITECTURE §6, §11.2

#### D-143 · 2026-12-01 · Error texts by code
- Decision: `messages/*.json` has `errors.<code>` for every error code a browser can show: API_DESIGN §3.3, the endpoint codes of §4, the background codes of §3.4 (letters, replies, knowledge sources), and the client codes `network_error` and `unexpected_response`. Field error codes inside `errors[]` are added by the form tasks. `errors.fallback` covers unknown codes and errors that are not an `ApiError`. Components use the hook `useApiErrorText` (`lib/api/useApiErrorText.ts`); it looks a code up only when the code is a key of the `errors` messages (`Object.hasOwn`).
- Reason: One place that maps a code to a text. A code from the network is never used as a message path without this check, so a value like `constructor` cannot reach a built-in property.
- Alternatives: `t.has(code)` (rejected: it needs a cast for a code that is not checked, and it can match built-in properties); a hand-written list of codes in TypeScript (rejected: a second copy of the keys that can drift from the message files); `invalid_stripe_signature` and the AI tool codes (left out: they never reach a browser).
- Details: API_DESIGN §3.5; UI_DESIGN §10, §14; RULES §5; MEMORY D-142

#### D-144 · 2026-12-01 · Generated API types
- Decision: `npm run generate:api-types` runs `uv run --directory ../server_side python -m app.command_line export_openapi_schema` and then `openapi-typescript lib/api/openapi.json --output lib/api/schema.d.ts` (openapi-typescript 7.13.0, exact version, no extra options). Both files are committed and never edited by hand; ESLint ignores `schema.d.ts`. `requestApi` is typed with `paths` from `schema.d.ts`: only a path and method that exist in the OpenAPI document compile, `method` is required, `body` has the request type (or is not allowed), and the answer has the success type (200, 201 or 202; `undefined` for 204). The untyped `sendApiRequest` keeps the D-142 behaviour; it is exported from `client.ts` only for the tests. Features import the client only from `@/lib/api` (`lib/api/index.ts`) and never call `sendApiRequest`. Operations with path or query parameters are not callable yet; the first task that needs them adds them. The block on path and query parameters has no project test yet; the first task that adds such an endpoint must add a type test for it with a real path. The answer type is not checked at run time (it comes from our own API); error bodies still are (D-142). The type tests in `tests/unit/lib/api/client-types.test.ts` are checked only by `npx tsc --noEmit`, not by `npm test`.
- Reason: Frontend and backend types cannot drift: a wrong path, method, body or answer type fails at compile time. `--directory` avoids `cd`, so the script works in `cmd.exe` (the shell npm uses on Windows) and in Git Bash. Both generated files are the same bytes on every run (LF, no timestamp), so running the script again gives no git diff. Parameter support waits until a real endpoint can test it.
- Alternatives: openapi-fetch (rejected: a second error model next to D-142, and a new package); an untyped path with a response type named by the caller (rejected: the type can drift from the API); exporting `sendApiRequest` from `index.ts` (rejected: features could skip the types); Problem Details types from the schema (not possible yet, K-38).
- Details: RULES §5; ARCHITECTURE §6, §10; MEMORY D-142, K-38

#### D-145 · 2026-12-02 · Supabase auth client
- Decision: `lib/supabase.ts` (@supabase/supabase-js 2.120.0, exact version) exports `getSupabaseAuthClient()` and the type `SupabaseAuthClient` (`SupabaseClient["auth"]`): only the auth part of the client. It reads `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` written out in full and refuses a key that starts with `sb_secret_`; the error text never contains the key. The client exists only in the browser: on the server (no `window`) the function throws; in the browser one client is created on first use and then kept. Call `getSupabaseAuthClient()` only in effects or event handlers, never during render, because a Client Component is also rendered on the server. Auth options: `persistSession: true` (the session stays in `localStorage`, the supabase-js default), `autoRefreshToken: true`, `detectSessionInUrl: false` (the reset-password task decides how the reset link is handled). ESLint `no-restricted-imports` blocks `@supabase/*` in every file except `lib/supabase.ts`; Supabase types that other files need are re-exported from there. The frontend CSP must allow the Supabase URL in `connect-src` (T-370).
- Reason: All other data goes through the backend API (API_DESIGN §2.1), so features get no `.from()`, `.rpc()` or `.storage`. One browser client means one session and one token refresh timer. A client on the server could hold one user's session during another user's render. `localStorage` keeps the 30-day login (SECURITY §4.2). Refusing `sb_secret_` stops a secret key from reaching the browser code by mistake.
- Alternatives: `sessionStorage` (rejected: the login is lost when the tab closes, against the 30 days); memory only (rejected: the login is lost on every reload); cookies with `@supabase/ssr` (rejected: a new package and server-side auth that is not planned, and scripts can still read these cookies); `detectSessionInUrl: true` (rejected: tokens in the URL would be read without a check, and the backend starts the reset, so the browser has no PKCE code verifier); returning the whole client (rejected: features could read the database directly).
- Details: API_DESIGN §2.1; ARCHITECTURE §6, §7.7, §11.2; SECURITY §4.2, §12; MEMORY D-052

#### D-146 · 2026-12-02 · Session hook
- Decision: `lib/AuthSessionProvider.tsx` (Client Component) keeps one `onAuthStateChange` listener for the whole app. `useAuthSession()` gives `status` (`loading`, `authenticated` or `unauthenticated`), `user` (the Supabase `User`, without tokens) and `getAccessToken()`. T-056 asks for "the current session", but on purpose the context gives only the user and `getAccessToken()`: the session with its access and refresh tokens is never kept in React state and never reaches components. `getAccessToken()` reads the session from Supabase at call time; features pass the result to `requestApi` as `accessToken` inside the query function and never put the token in a query key (D-142). The root layout mounts the provider inside `QueryProvider`, around the header and the main area. The status is `loading` on the server and on the first browser render; the listener starts in `useEffect`, so the auth client is never called during render (D-145). Every auth event sets the new state; the listener is removed on unmount. The query cache is emptied with `queryClient.clear()` on `SIGNED_OUT` and on every change of the user id after the first known state (A to nobody, A to B, nobody to A), before the new state is set. The first `INITIAL_SESSION` and a token refresh for the same user keep the cache. Logout itself (`signOut`) is not part of this decision (T-101). The provider runs on every page, so `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` must be set for every page, also in local development.
- Reason: One listener and one source of truth instead of one per component. A token read at call time is fresh also after a tab was asleep, and it stays out of shared state and out of the cache. Tokens that never reach components cannot be logged, shown or seen in React DevTools by mistake. The cache can hold personal data such as letter text, so the next user of the same browser must not see it (D-141); every login starts with an empty cache, also when the old session ended without a `SIGNED_OUT` event. The same `loading` state on server and browser avoids a hydration mismatch.
- Alternatives: A plain hook with its own listener in each component (rejected: many listeners and separate loading states); the session or the access token as a context value (rejected: tokens in React state, and a value can be stale for a moment); the token in the query key (rejected: the token lands in the cache, and every refresh reloads all data); clearing only on `SIGNED_OUT` (rejected: A to B without `SIGNED_OUT` would keep A's data); clearing on every auth event (rejected: every token refresh would reload all data).
- Details: API_DESIGN §2.1; ARCHITECTURE §6, §7.7; RULES §5; MEMORY D-141, D-142, D-145

#### D-147 · 2026-12-02 · Polling hook
- Decision: `lib/usePollingQuery.ts` has `usePollingQuery(options)`: the `useQuery` options plus `getBackgroundStatuses(data)`, which lists every status of the raw API data (before `select`). The hook sets `refetchInterval` to `NEXT_PUBLIC_POLL_INTERVAL_MS` while any status is `queued`, `pending` or `processing`. It sets `false` for every other value (also `null` and unknown values), before the first data, and after a failed fetch (the retries of D-142 come first). `refetchIntervalInBackground` is `false`: a hidden tab does not poll; when the tab is shown again, `refetchOnWindowFocus` fetches once and polling goes on. The caller cannot set `refetchInterval` or `refetchIntervalInBackground` (both are left out of the type). New data with an active status starts polling again, for example the `202` answer of a retry `POST` that the feature puts into the cache with `setQueryData`. `getPollingIntervalInMilliseconds()` reads `process.env.NEXT_PUBLIC_POLL_INTERVAL_MS` written out in full, on every render; a missing value, a value that is not only digits, or a value outside 1000–60000 throws an error. `client_side/.env.example` sets 3000. T-057 asks to stop "at `ready` or `failed`"; on purpose the hook stops when nothing is active, because knowledge sources end in `indexed`, data exports can be `expired`, and a reply state holds many statuses.
- Reason: One rule for all four polled resources (API_DESIGN §1.7), also for the reply state with preview, draft, chat answers and version emails. An unknown status stops polling, so a new status value can never make the app poll forever. A failed fetch would only fail again. A hidden tab needs no fresh data and should not use the API. The lower limit stops a wrong value from flooding the API; the upper limit stops screens from looking stuck. Failing at once, like the other `NEXT_PUBLIC_*` values (D-142, D-145), makes a missing value visible in development.
- Alternatives: `isPollingFinished(data)` per caller (rejected: each feature writes its own rule, and a mistake can poll forever); a list of final statuses (rejected: an unknown status would poll forever); a default interval when the value is missing (rejected: a mistake stays hidden); polling as a default in `query-client.ts` (rejected: most queries do not poll); polling on after an error (rejected: wasted calls, worse on `429`).
- Details: API_DESIGN §1.7; ARCHITECTURE §6, §7.9, §11.2; DATA_MODEL; MEMORY D-141, D-142, D-146

#### D-148 · 2026-12-02 · Web app manifest and app icons
- Decision: `app/manifest.ts` returns a fixed English manifest (D-137): `id`, `start_url` and `scope` `/`, `display` `standalone`, `lang` `en`, `dir` `ltr`, `name` from `messages/en.json` (`layout.appName`), `short_name` "Behördenbrief", `theme_color` and `background_color` from the `primary` and `background` tokens. All icons are drawn in code with `ImageResponse` from `next/og` (part of Next.js, no new package) from one mark in `lib/brand/app-mark.tsx`: the paths of the lucide icon "mail-check" (ISC licence), white on `primary`. Files: `app/icon.svg` and `app/icon.tsx` (favicon as SVG and 32 px PNG, mark at 75 %), `app/apple-icon.tsx` (180 px), and three fixed route handlers `app/icons/icon-192.png`, `icon-512.png` (mark at 60 %) and `icon-maskable-512.png` (mark at 50 %, inside the 80 % safe zone). All icons and the manifest are static and built once at build time. No service worker is added for install: in the hand test on 2026-12-02 (Google Chrome, `npm start` on localhost) Chrome offered install through the install icon in the address bar without a service worker, with no installability errors.
- Reason: One file holds the temporary mark, so a new name and logo (UI_DESIGN §19 UI-O2) change one place; no binary files in the repository and no image tool. A fixed manifest stays static; reading the language cookie would make it dynamic. Fixed routes are prerendered with Cache Components; a route with a parameter would need `generateStaticParams` and `use cache`. Chrome no longer needs a service worker with a `fetch` handler to install from the browser (since version 108 on Android and 112 on desktop); the Chrome blog still names a `fetch` handler for the automatic install prompt, but the hand test shows that the install icon is offered without one.
- Alternatives: PNG files made by a script with a package like `sharp` (rejected: new package, binary files are hard to review); PNG files drawn by hand (rejected: every logo change means new exports); one route `app/icons/[iconName]/route.tsx` (rejected: needs `generateStaticParams` with `use cache`); manifest texts in the UI language from the cookie (rejected: dynamic route, little gain); an empty `fetch` handler in the service worker to get the automatic prompt (rejected: it only tricks the old rule, and the service worker handles push only, ARCHITECTURE §6).
- Details: PRD P-01, P-02; UI_DESIGN §18.1, §19 UI-O2; ARCHITECTURE §6; TASKS T-058, T-059

#### D-149 · 2026-12-02 · Service worker shell
- Decision: `public/service-worker.js` is a plain script served at `/service-worker.js` with scope `/`. It listens only to `install` (`skipWaiting()`), `activate` (`clients.claim()`), `push` and `notificationclick`; it has no `fetch` handler and never reads `caches` or `fetch`, so it never sees or stores an API request. `push` reads JSON `{ title, body, url }`; title and body are used only as a pair (both strings, not empty after trimming), otherwise the fixed English fallback "Behördenbrief Assistant" / "A deadline for one of your letters is coming up." is shown. Every push shows a notification (`userVisibleOnly`), with the icon `/icons/icon-192.png`. `url` is kept only as a path (with query and hash) of the app's own origin; another origin, a protocol-relative URL, `javascript:` or a URL that cannot be read gives `/`, and the click checks the path again. `notificationclick` closes the notification and focuses an open app window without changing its page, or else opens a new window at the path. `lib/ServiceWorkerRegistration.tsx` (Client Component in the root layout, renders nothing) registers the worker on every page and in every environment after the page has loaded, only when `"serviceWorker" in navigator`, with `{ scope: "/", updateViaCache: "none" }`; a failed registration is ignored (push then stays unavailable, shown in T-323). The push texts in the user's language come from the backend (T-321). Hand test on 2026-12-02 in Google Chrome with `npm start`: registered and running with scope `/`; no request "(ServiceWorker)" and empty Cache storage; a JSON push showed its title and body, and the click focused the open tab without changing the page; the text `abc` showed the fallback; with no app tab, a click opened `/?from=click`; a notification with `https://example.com/` opened `http://localhost:3000/`; after a changed comment and a new build, the first page load took the new version (Install → Wait → Activate, no "waiting to activate").
- Reason: Push is the worker's only job (ARCHITECTURE §6). Without a `fetch` handler no API answer can be cached (API_DESIGN §1.3) and no old app files can be served; this makes `skipWaiting` safe and lets the worker run in development too. A fixed URL in `public/` keeps the scope `/` and the same registration across builds. `updateViaCache: "none"` finds a new version without waiting for the HTTP cache. Title and body as a pair never mix two languages. The same-origin check stops a push message from sending the user to another site (SECURITY §14a). Focusing without changing the page keeps unsaved work in the open tab.
- Alternatives: registration only in production (rejected: no risk in development without a `fetch` handler, and push could not be tried locally); registration only when push is turned on (rejected: T-059 needs a registered worker, and T-323 waits for `navigator.serviceWorker.ready`); the default update flow with a waiting worker (rejected: there is no cache to protect, old code would only stay longer); a bundled worker through `new URL(…, import.meta.url)` as in the Next.js PWA guide (rejected: a new hashed URL with each build and a scope below `/_next/`); a fallback per field (rejected: mixed languages); Bengali fallback texts (rejected: the worker does not know the UI language, and normal pushes carry the backend's texts); moving the focused window to the path (rejected: can lose unsaved work); an empty `fetch` handler (rejected in D-148).
- Details: PRD P-03, N-02, N-04; ARCHITECTURE §6, §7.5; API_DESIGN §1.3; SECURITY §12, §14a; TASKS T-059, T-319–T-324; MEMORY D-148

## 3. Open Checks and Known Issues

### 3.1 Open checks

Status: `open` until checked; then `done` with result and date.

| Id | Check | Where it matters | Status | Result |
|---|---|---|---|---|
| K-01 | Which Claude models Vertex AI offers in EU regions | RAG §2 | open | |
| K-02 | Which Gemini models are offered in `europe-west3`; current Vertex AI / Google Gen AI Python SDK package | RAG §2; ARCHITECTURE §3 | open | |
| K-03 | Celery support for Python 3.15 (else 3.14) | ARCHITECTURE §13.5 | done | Python 3.15 final since 2026-10-09, but Celery 5.7.0 (2026-11-05), billiard 4.3.2 and kombu 5.7.0 list Python 3.10–3.14 only; Celery tests 3.15 only on CI. Chosen: Python 3.14 (D-030 fallback). Check again when a Celery release lists 3.15. 2026-11-22 |
| K-04 | Supabase JWT: verification method, claim for MFA level (`aal2`), claim for authentication time (8-hour admin limit, 5-minute recent login) | SECURITY §4.2–§4.3; API_DESIGN §2.4 | done | Verification method: JWKS public keys, ES256 (D-053). Checked with real tokens from the local Supabase in T-071: every token has `alg` ES256 and the `kid` of the local JWKS key, and the signature is valid. MFA level: `aal` (`aal1` after the password login, `aal2` after TOTP). Authentication time: `amr`, a list of `{method, timestamp}` (`password`, `totp`, and `otp` for the sign-up email code); there is no `auth_time` claim. A token refresh keeps the `amr` timestamps, `session_id` and `aal`, also after TOTP; only `iat` and `exp` change. Which timestamp is used: D-172. 2026-12-04 |
| K-05 | Supabase signup code: `{{ .Token }}` in the "Confirm signup" template and server-side code check; fallback: own code via Mailjet | ARCHITECTURE §13.5; API_DESIGN §4.2 | done | The "Confirm signup" email sends the 6-digit `{{ .Token }}`; the backend checks it with `POST /auth/v1/verify` (`type` `signup`); wrong, used and expired codes get `403 otp_expired`. Checked in the local Supabase with Mailpit (T-072). Fallback not needed (D-173). 2026-12-04 |
| K-06 | Supabase Admin API provides verification codes for E2E test users | ARCHITECTURE §9.3 | open | |
| K-07 | Extra database `behoerdenbrief_testdb` with pgvector in the Supabase dev project (else separate test project) | ARCHITECTURE §13.5 | done | Not needed: the TestDB is a second database in the local Supabase (D-039); CI uses `supabase db start` (D-116). 2026-11-26 |
| K-08 | Supabase leaked-password check on the chosen plan | SECURITY §4.1 | done | Supabase offers the leaked-password check and the session time-box only on Pro and above (Supabase docs, checked 2026-12-03). Production stays on the Free plan; both protections are built in the backend (D-170, T-390, T-393). 2026-12-03 |
| K-09 | Provider disk encryption, Supabase backup encryption and backup retention | SECURITY §5.2, §6, §16.3 | open | |
| K-10 | EU availability: Render (web service, background worker and Key Value in one EU region), Sentry EU region; Supabase in an EU region | ARCHITECTURE §13.5 | open | Supabase done: any EU region (D-054); production is the existing project in `eu-west-1`. 2026-11-26 |
| K-11 | Prices and free-tier limits: Render, Supabase, Sentry, Stripe fees, Mailjet | ARCHITECTURE §13.5 | open | |
| K-12 | Render: RAM for ClamAV (daemon or per file), deploy hooks, auto-deploy off (also Netlify) | ARCHITECTURE §13.5 | open | |
| K-13 | Redis TLS on Render Key Value | SECURITY §12 | open | |
| K-14 | ClamAV signature update method in the worker image | SECURITY §8 | open | |
| K-15 | System packages for WeasyPrint on the slim base image | ARCHITECTURE §13.5 | open | |
| K-16 | Stripe: PayPal and SEPA direct debit for subscriptions in Germany | ARCHITECTURE §13.5 | open | |
| K-17 | Mailjet: EU data location, attachment size limit, SPF / DKIM / DMARC for the sending domain | ARCHITECTURE §13.5 | open | |
| K-18 | Web push on iPhone / iPad (installed PWA only) | ARCHITECTURE §13.5 | open | |
| K-19 | Browser support of `showSaveFilePicker` | ARCHITECTURE §6 | open | |
| K-20 | Browser PDF viewers work with a single-use token and no range requests | SECURITY §7 | open | |
| K-21 | GitHub secret scanning and push protection for the repository | SECURITY §12 | done | Private personal repositories on GitHub Free have no protected branches, secret scanning or push protection; GitHub Pro adds protected branches only; GitHub Secret Protection can be bought only by organizations (Team, Enterprise Cloud). Public repositories get secret scanning and push protection for free. Repository made public (D-051) and both enabled (GitHub docs, checked 2026-11-21). 2026-11-22 |
| K-22 | Provider requirements (DPA, no training, retention, region) for every processor — fill §5 | SECURITY §9.2 | open | |
| K-23 | Tool (function) calling of the chosen Gemini and Claude models on Vertex AI, and how tool definitions are passed in the current SDK | RAG §2; ARCHITECTURE §13.5 | open | |
| K-24 | Official MCP Python SDK: mounting the Streamable HTTP app in FastAPI at `/mcp`, reading the `Authorization` header, running over stdio; current MCP specification version | ARCHITECTURE §13.5; API_DESIGN §6 | open | |
| K-25 | Which MCP clients can send a bearer token to a remote server (some expect OAuth) | ARCHITECTURE §13.5 | open | |
| K-26 | `Origin` header validation as required by the MCP specification (DNS rebinding) | SECURITY §10a.2 | open | |
| K-27 | Current usage of the MCP Inspector | RULES §1.5 | open | |
| K-29 | Current formats of the AI coding assistant's permission settings and `.mcp.json` | RULES §1.6 | done | Permission settings: `permissions.allow/deny/ask` lists of `Tool(pattern)` rules, `Read()`/`Edit()` for files, deny wins (checked in the settings schema of version 2.1.330). `.mcp.json`: `{"mcpServers": {name: {type, url\|command, …}}}`. 2026-11-21 |
| K-28 | The seed pages give enough text after extraction (e.g. the federal administration portal page without JavaScript) | RAG §3.2 | open | |
| K-30 | Lawyer review of Impressum, Datenschutzerklärung, AGB and disclaimer wording | PRD L-02, §10 | open | |
| K-31 | Rechtsdienstleistungsgesetz (RDG) check | PRD §12 | open | |
| K-32 | Data protection impact assessment (Art. 35 DSGVO) | SECURITY §16.2 | open | |
| K-33 | Wording of the explicit consent (Art. 9) and the legal bases | SECURITY §16.2 | open | |
| K-34 | Invoice retention period (likely 10 years) and the legal basis for keeping identity data after deletion | SECURITY §16.4 | open | |
| K-35 | Minimum age 18 is sufficient for contract and consent | API_DESIGN §1.12 | open | |
| K-36 | TK terms of use allow crawling for a commercial product | RAG §3.2 | open | |
| K-37 | robots.txt and terms of use of arbeitsagentur.de, bmwsb.bund.de, gesetze-im-internet.de and verwaltung.bund.de allow crawling for a commercial product | RAG §3.2 | open | |
| K-38 | OpenAPI shows FastAPI's default `HTTPValidationError` for 422 and no Problem Details error answers (API_DESIGN §1.11); add a task before the frontend uses generated error types. Routes do not yet declare their Problem Details error responses, so `ProblemDetailsResponse` is missing from the OpenAPI document; when the backend declares them, switch `client.ts` to `components["schemas"]["ProblemDetailsResponse"]` | API_DESIGN §1.11, §3; RULES §5; MEMORY D-144 | open | |
| K-39 | Local Supabase: asymmetric signing key and `/auth/v1/.well-known/jwks.json` in local Auth (D-053); how Compose containers reach the local Supabase (`host.docker.internal` or `--network-id`) | ARCHITECTURE §12.3, §13.5; T-388 | done | Local Auth serves an ES256 (P-256) public key at `/auth/v1/.well-known/jwks.json` without an own signing key file; user tokens use it (confirmed with real tokens in T-071 on 2026-12-04, K-04). Our containers reach the local Supabase through `host.docker.internal` (tested from the server image: API 200, database port open), so no shared Docker network is needed; Linux needs `extra_hosts` `host.docker.internal:host-gateway` (in `docker-compose.yml`; the E2E job in CI confirms it). The CLI publishes its ports on `0.0.0.0` and has no bind setting, so a Windows Firewall rule blocks incoming TCP 54320–54329 (README); Supabase Analytics is off (it would need the Docker daemon on tcp 2375). Supabase CLI 3.4.0. 2026-11-26 |
| K-40 | Confirm with a lawyer that `NEXT_LOCALE` is strictly necessary (TDDDG §25(2)) and list it on the Datenschutz page | SECURITY §12; PRD L-02; K-30 | open | |
| K-41 | `client_side/package.json` has five dev packages with a range instead of an exact version: `"eslint": "^9"`, `"@types/node": "^26.6.11"`, `"@types/react": "^19"`, `"@types/react-dom": "^19"` and `"typescript": "^5"`; npm also marks `eslint@9.39.5` as deprecated. Pin exact versions, and move ESLint to a supported major version. Dependabot pull requests of 2026-12-03 wait for this check: PR #89 (`eslint` 10.15.0 as `"^10"`; `eslint-plugin-react` 7.37.5, `eslint-plugin-import` 2.32.0 and `eslint-plugin-jsx-a11y` 6.10.2 inside `eslint-config-next` 16.4.6 list eslint only up to 9 as a peer). If eslint is pinned to 10.15.0 or newer, Dependabot closes PR #89 by itself; if it is pinned to 9.x, close PR #89 by hand. PR #90 (`typescript` 7.0.2 as `"^7"`): `npm ci` fails with ERESOLVE, because `openapi-typescript` 7.13.0 needs `typescript` `^5.x` and `typescript-eslint` 8.73.0 needs `<6.1.0`. Pin `typescript` to 5.9.3, decide a documented ignore rule in `.github/dependabot.yml`, then close PR #90 by hand. Before any TypeScript 6 or 7 version is accepted, check the new npm releaser `microsoft1es` named in PR #90 | ARCHITECTURE §3.2; T-060; PR #89; PR #90 | done | Done in T-395 (D-155): exact versions for all five; `eslint` 10.15.0 (10.16.0 was younger than 7 days), proven with lint, `tsc`, tests, build and a rule-firing check for each plugin; `typescript` 5.9.3; Dependabot ignores `typescript` and `@types/node` major updates; PR #90 closed by hand; PR #89 is expected to close by itself after the merge; if it does not, it is closed by hand. The `microsoft1es` check moves to K-46. 2026-12-04 |
| K-42 | Supabase CLI 3.5.0 is available; the project stays on the pinned 3.4.0 (README, K-39). Read the release notes, then update the CLI, the README version and the CI version together | ARCHITECTURE §3.3, §12.1; README | open | |
| K-43 | Stripe webhook secret for E2E in CI: a fixed `STRIPE_TEST_WEBHOOK_SECRET` repository secret, or the secret from `stripe listen --print-secret` at run time. `STRIPE_TEST_SECRET_KEY` is set (2026-12-03) | ARCHITECTURE §11.3, §13.3; T-061, T-377 | open | |
| K-44 | Dependabot version updates: on 2026-12-03 the dependency graph had not processed the merge of PR #83 (it still showed commit 4d5ea6d), and the Dependabot tab said "Dependabot version updates aren't configured yet"; no update job and no pull request. Re-check after Monday 2026-12-07 06:00 Europe/Berlin: the Dependabot tab lists all ecosystems of D-153 with "Last checked", update jobs ran, and pull requests use the prefixes of D-153; if not, look for a config error under "Recent update jobs" | SECURITY §12; ARCHITECTURE §13.3; T-068 | done | Checked before the planned date. The developer saw all five manifests of D-153 in the Dependabot tab and about 55 green "Dependabot Updates" runs. Dependabot opened four pull requests with the prefixes of D-153: PR #87 `build(client)` (npm minor and patch group, 8 updates), PR #88 `build(server)` (uv group, `httpx` 0.29.0), PR #89 `build(client)` (`eslint` 10, major) and PR #90 `build(client)` (`typescript` 7, major). PR #87 and PR #88 are merged after a rebase; PR #89 and PR #90 wait for K-41. 2026-12-04 |
| K-45 | `server_side/pyproject.toml` lists all 17 backend packages with `>=` (for example `fastapi>=0.165.0`, `httpx>=0.28.1`), as `uv add` writes them; exact versions are only in `server_side/uv.lock`, which CI installs with `uv sync --locked`. Decide: pin exact versions with `==` in `pyproject.toml`, or record `>=` plus the locked `uv.lock` as the rule for the backend; then update RULES and the Dependabot notes to match. Found in the review of PR #88 | ARCHITECTURE §3.1; MEMORY D-127, D-153; PR #88 | open | |
| K-46 | Dependabot ignores major updates of `typescript` in `client_side/` (D-155), because `openapi-typescript` 7.13.0 needs `typescript` `^5.x` and `typescript-eslint` 8.73.0 needs `<6.1.0`. Remove the ignore rule when both support TypeScript 6 or newer; before any TypeScript 6 or 7 version is accepted, check the new npm releaser `microsoft1es` named in PR #90 | ARCHITECTURE §3.2; MEMORY D-155; T-395; PR #90 | open | |
| K-47 | Production email rate limit of Supabase Auth with custom SMTP (Mailjet), set in the Supabase dashboard. Locally, `email_sent = 2` in `supabase/config.toml` did not refuse 5 emails in about one minute (T-072) | ARCHITECTURE §13.5; MEMORY D-173 | open | |
| K-48 | Protection against guessing the signup code in our backend's authentication rate limit | API_DESIGN §4.2; MEMORY D-173 | done | T-398: a second limit per email, 5 code checks in 15 minutes counted over all IP addresses, on top of the limit per IP address; it fails closed when Redis is down, and every email is counted, so a `429` shows nothing about an account (D-191). 2026-12-11 |
| K-49 | Running Alembic from Windows: `server_side/.env` sets `DATABASE_URL` with the host `host.docker.internal`, which Windows cannot resolve; `alembic revision --autogenerate` stopped with `socket.gaierror: [Errno 11001] getaddrinfo failed` (T-073). `docker-compose.yml` loads `server_side/.env` into the service `server` (`env_file`); that service reaches Supabase through `host.docker.internal` (`extra_hosts host.docker.internal:host-gateway`, K-39) and mounts `./server_side/migrations` read-only, and its comment names `docker compose exec server alembic upgrade head`. Decide how to run Alembic autogenerate and upgrades against the development database | DATA_MODEL §9; ARCHITECTURE §12.4; MEMORY K-39; T-073 | open | |
| K-54 | Before the first production deploy, check the client IP address on Render: (1) the right `TRUSTED_PROXY_COUNT`: how many proxies add an entry to `X-Forwarded-For`, and whether Render adds its entry to a header sent by the client or replaces it; with 0, the address of the direct connection (Render's proxy) is used, so all clients would share one per-IP counter; (2) whether Render starts the API with its own start command instead of the Docker `CMD`, so that `--no-proxy-headers` could be lost; (3) entries with a port (`203.0.113.9:5678`) or in brackets with a port (`[2001:db8::1]:443`) are not IP addresses, so the identifier is `unknown`; check that Render's entries have neither form; (4) `--no-proxy-headers` also ignores `X-Forwarded-Proto`, so the request scheme stays `http` behind Render's TLS, and Starlette's trailing-slash redirect builds its URL from the request, so it could point to `http://`; check this on Render and decide a fix | SECURITY §11; ARCHITECTURE §11.1, §12.2; MEMORY D-181; T-080 | open | |
| K-55 | A second sign-up of an unconfirmed email after the 60-second email limit of Supabase Auth was not seen in T-082 (the probe got `429 over_email_send_rate_limit` within 60 seconds). Check which answer comes then, and how the adapter's answer (D-183) fits the registration rules | TASKS T-396; MEMORY D-183, D-186 | done | Probe on 2026-12-11 (invented email): a second sign-up of the same unconfirmed email after 65 seconds gave `200` with the same user id. So the adapter returns that id, and a registration whose insert failed earlier works on a new try (D-187). 2026-12-11 |
| K-56 | `revoke_sessions` with an expired access token was not tested in T-082. The expected answer is `403 bad_jwt`, which the adapter counts as done (D-183), but then the session is not ended. T-393 passes a token that the backend has just checked, so it is not expired; check this when T-393 is built | TASKS T-393; MEMORY D-183 | done | T-393 revokes only a token that `get_current_user` has just checked, so it is not expired when `revoke_sessions` runs. If the revoke still fails, the answer stays `401 session_expired` with one WARNING line, and the next request with the same token is refused and revoked again (D-184). 2026-12-10 |
| K-57 | After a right code, Supabase Auth has confirmed the email, but the commit of the status change fails: the user gets `500`, the Supabase user is confirmed and the row stays `registered`. Supabase Auth counts the code as used, so a new try probably gets `400` (verify). Decide how the user recovers (for example a resend for this case, or a repair step) | API_DESIGN §4.2; MEMORY D-190; TASKS T-086 | open | |
| K-58 | Supabase Auth limits code checks with `token_verifications` (local `supabase/config.toml`: 30 in 5 minutes **per IP address**). All backend calls come from one server IP address, so one attacker could use up this limit and block the signup code check for every user (each then gets `503`). Before the first production deploy: check the production value in the Supabase dashboard and whether it counts per IP address (verify), and set a value high enough for all users together. | SECURITY §11; MEMORY D-173, D-191; TASKS T-398 | open | |

### 3.2 Known issues

| Id | Issue | Handling |
|---|---|---|
| K-50 | Websites that need JavaScript cannot be crawled | Admin adds the content as PDF or text block (ARCHITECTURE §13.5) |
| K-51 | Knowledge-source PDFs without a text layer cannot be indexed | Source `failed` with `no_text_layer`; admin adds a text block (RAG §4) |
| K-52 | The save dialog works only in some browsers | Normal download elsewhere (ARCHITECTURE §6) |
| K-53 | Local offices (Jobcenter, Wohngeldstelle, Wohnungsamt) can have local rules that the nationwide sources do not cover | Explanations say that local rules can differ (RAG §3, §7.4) |

## 4. Models and Evaluation Results

Filled during setup and after every evaluation run (RAG §2, §9.2).

### 4.1 Models in use

| Step | Provider | Model and version | Region | Since |
|---|---|---|---|---|
| Letter reading (primary) | Vertex AI Gemini | | `europe-west3` | |
| Text steps (primary) | Vertex AI Gemini | | `europe-west3` | |
| Fallback (vision and text) | Vertex AI Claude | | | |
| Embeddings | Vertex AI | `text-multilingual-embedding-002` | `europe-west3` | |

### 4.2 Evaluation runs

| Date | Models | Prompt versions | Letter accuracy | Authority recognition | Unsupported | Honest "nothing found" | Chat tool use | Reply needed | Retrieval hit rate | Grounding | Bengali quality | Injection | Time | Tokens per letter | Accepted |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | | | | | | |

`RETRIEVAL_MIN_SIMILARITY` after calibration: _not yet calibrated_ (initial 0.50).

## 5. Processor Evidence

Evidence for SECURITY §9.2 and the Datenschutzerklärung (K-22).

| Provider | Purpose | DPA signed | No training on data | Retention | Region | Evidence (link, date) |
|---|---|---|---|---|---|---|
| Google Cloud (Vertex AI: Gemini, Claude, embeddings) | LLM and embeddings | | | | | |
| Supabase | Database, Auth, Storage | | n/a | | | |
| Render | API, worker, Redis | | n/a | | | |
| Netlify | Frontend hosting | | n/a | | | |
| Mailjet | Emails | | n/a | | | |
| Stripe | Payments | | n/a | | | |
| Sentry | Error monitoring | | n/a | | | |

## 6. Lessons Learned

Mistakes made while writing the documents, and the rule that now prevents them.

| Id | What happened | Rule now |
|---|---|---|
| L-01 | Decisions were taken without asking the developer | Ask every open decision with options and a recommendation; never decide alone (RULES §1.2) |
| L-02 | The developer was told to verify facts that could have been checked directly | Check current facts yourself first; mark only what cannot be checked as **(verify)** and add it to §3.1 |
| L-03 | A Celery design with `asyncio.run` per task was written; research showed it breaks with running loops and forked workers | Verify framework behaviour against current documentation before designing around it (D-024) |
| L-04 | An MVP / later split and a 7-day plan were added although the developer wanted the full scope | Follow the scope the developer states; do not add phases on your own |
| L-05 | Documents disagreed after changes (status names, seed data vs. NOT NULL columns, wrong section numbers, missing columns for API fields) | After every change, check all documents that mention the same thing; reference other documents instead of copying their content |
| L-06 | A chosen option could not be built as described (reusing a purged account row) | Explain why, propose the closest correct solution, and record it (D-010) |
| L-07 | A check script ran a generator with side effects and overwrote a file | Check scripts read only; generators run only on purpose |
| L-08 | Tool calling and MCP were added after all documents were finished, because the course's full requirements were not asked for at the start | Ask for the complete requirements (exam rubric, grading criteria) before writing the first document |
| L-09 | A question's option text mixed explanation and choices, so the answer did not settle the point and had to be asked again | Write each option so that it stands alone and names exactly what will happen |
| L-10 | The first migration round-trip test passed with a broken downgrade, because its clean `base` state was made by the same downgrade it checked (T-040) | Run each new test once against a deliberately broken version and see it fail; compare against a fixed, known state, never against a state made by the code under test |

## 7. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-20 | 0.1 | First version: decision log D-001–D-095 grouped by area, open checks K-01–K-36, known issues, model and evaluation tables, processor evidence table, lessons L-01–L-07 |
| 2026-11-20 | 0.2 | Final review: added D-015 (transaction), D-031 (seed and Stripe objects), D-032 (local development), D-047 (admin access), D-096 (accepted values); rule that entries without `Status` are active |
| 2026-11-20 | 0.3 | Added D-097 (small tasks and learning flow) |
| 2026-11-21 | 0.4 | LLM tool calling and MCP: D-016–D-019 (scope, six launch authorities, AI recognition, honest "nothing found"), D-033–D-034 (tool-calling design, MCP server), D-048–D-049 (authority columns and tool-call log, MCP tokens and protection), D-071–D-074 (recognition step, chat with tools, evaluation, seed sources), D-083 (API), D-098–D-099 (working rules, abbreviation and renamed names); D-002, D-067 and D-070 superseded; open checks K-23–K-28 and K-37, K-36 points to RAG §3.2; known issue K-53; evaluation table columns; lessons L-08–L-09 |
| 2026-11-21 | 0.5 | Final review: D-035 (AI coding assistant configuration), D-050 (cost of MCP searches), open check K-29 |
| 2026-11-21 | 0.6 | D-100 (task explanations in English); D-097 language part superseded; area 2.6 range widened to D-109 |
| 2026-11-21 | 0.7 | K-29 done (assistant settings and `.mcp.json` formats) |
| 2026-11-22 | 0.8 | K-21 done; D-051 (public GitHub repository) |
| 2026-11-22 | 0.9 | D-036 (AI assistant configuration stays local); D-035 superseded |
| 2026-11-22 | 0.10 | D-101 (neutral name for the coding assistant); D-020, D-035, D-090, D-091, D-096, D-097, D-098, D-100, K-29 and change log 0.5 and 0.7 reworded |
| 2026-11-22 | 0.11 | K-03 done: Python 3.14 (D-030 fallback applies) |
| 2026-11-22 | 0.12 | D-102 (Ruff rule set) |
| 2026-11-22 | 0.13 | D-103 (Pydantic plugin for mypy) |
| 2026-11-22 | 0.14 | D-104 (pytest-asyncio auto mode; Allure and mypy) |
| 2026-11-22 | 0.15 | D-105 (API design document renamed to `API_DESIGN.md`); references changed to `API_DESIGN §` |
| 2026-11-22 | 0.16 | D-106 (pre-commit hook details) |
| 2026-11-23 | 0.17 | D-107 (Node.js version for the frontend) |
| 2026-11-23 | 0.18 | D-108 (docstrings only where needed; a comment before each block); D-094 superseded |
| 2026-11-23 | 0.19 | D-109 (only Swagger UI as API documentation; ReDoc off everywhere) |
| 2026-11-23 | 0.20 | D-110 (pointers for request parts; codes for other HTTP statuses) |
| 2026-11-23 | 0.21 | D-111 (security header values of the API) |
| 2026-11-23 | 0.22 | D-112 (CORS rules of the API) |
| 2026-11-23 | 0.23 | D-113 (own request size limit middleware) |
| 2026-11-23 | 0.24 | D-114 (pagination helper) |
| 2026-11-23 | 0.25 | D-115 (the assistant also merges pull requests); D-091 merging superseded; area 2.6 range widened to D-129 |
| 2026-11-23 | 0.26 | Open check K-38 (OpenAPI error answers are not Problem Details yet) |
| 2026-11-25 | 0.27 | D-037 (Supabase in any EU region), D-038 (Session pooler for the development database), D-052 (Supabase secret and publishable API keys), D-053 (token verification with the JWKS public keys); D-025 region part superseded; K-04 and K-10 partly done |
| 2026-11-26 | 0.28 | D-039 (local Supabase for development and tests; one cloud project for production), D-116 (CI with the Supabase database container), D-117 (Supabase CLI with Scoop); D-029, D-032, D-038 and the development part of D-037 superseded; K-07 done; K-10 reworded; new open check K-39; area 2.2 is now full; D-054 (Supabase and Render in any EU region); D-025 and D-037 superseded; K-10 reworded |
| 2026-11-26 | 0.29 | K-39 done (local JWKS, host.docker.internal, firewall rule, Analytics off) |
| 2026-11-27 | 0.30 | D-118 (Smart App Control off during development) |
| 2026-11-27 | 0.31 | D-055 (naming convention for database constraints) |
| 2026-11-27 | 0.32 | D-056 (database session dependency commits before the response) |
| 2026-11-27 | 0.33 | D-057 (after-commit callbacks) |
| 2026-11-28 | 0.34 | D-058 (no automatic Data API rights on new tables) |
| 2026-11-28 | 0.35 | D-119 (Allure story when no PRD id applies); L-10 (a test must be seen to fail) |
| 2026-11-29 | 0.36 | D-120 (unexpected errors are not AppException) |
| 2026-11-29 | 0.37 | D-121 (format and use of the encryption keys) |
| 2026-11-29 | 0.38 | D-122 (associated data and empty values for column and file encryption) |
| 2026-11-29 | 0.39 | D-123 (normalisation of names for the identity hash) |
| 2026-11-29 | 0.40 | D-124 (identity hash key and output) |
| 2026-11-29 | 0.41 | D-125 (time helpers: clock, Berlin calendar and month ranges) |
| 2026-12-01 | 0.42 | New area 2.7 User Interface (D-130 – D-149): D-130 (UI components and icons), D-131 (colours), D-132 (desktop-first responsive design); D-059 (PDF preview in a frame); D-111 CSP part for inline downloads superseded; area 2.3 is now full; UI_DESIGN and SCREENS added to the document list |
| 2026-12-01 | 0.43 | D-133 (file names of components from shadcn/ui), D-134 (the name `cn`), D-135 (shadcn/ui setup without init) |
| 2026-12-01 | 0.44 | D-136 (UI language in a cookie, read on the server), D-137 (default UI language: English), D-138 (AI content is always Bengali, whatever the UI language) |
| 2026-12-01 | 0.45 | D-139 (setting the language cookie with a Server Action), D-140 (language switch: dropdown with flags and language names); open check K-40 (lawyer: `NEXT_LOCALE` strictly necessary, listed on the Datenschutz page) |
| 2026-12-01 | 0.46 | D-141 (TanStack Query client setup) |
| 2026-12-01 | 0.47 | D-142 (API client and error type) |
| 2026-12-01 | 0.48 | D-143 (error texts by code) |
| 2026-12-01 | 0.49 | D-144 (generated API types); K-38 extended (switch `client.ts` to the generated `ProblemDetailsResponse` once the routes declare it) |
| 2026-12-02 | 0.50 | D-145 (Supabase auth client) |
| 2026-12-02 | 0.51 | D-146 (session hook) |
| 2026-12-02 | 0.52 | D-147 (polling hook) |
| 2026-12-02 | 0.53 | D-148 (web app manifest and app icons drawn in code; Chrome offers install without a service worker) |
| 2026-12-02 | 0.54 | D-149 (service worker shell: push and notification click only, no `fetch` handler, no cache; registered on every page; update at once) |
| 2026-12-02 | 0.55 | D-126 (frontend container for local development; file polling with `DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS`); new open checks K-41 (version ranges in `client_side/package.json`, ESLint 9 deprecated) and K-42 (Supabase CLI 3.5.0 available) |
| 2026-12-03 | 0.56 | D-127 (CI workflow basics: triggers, read-only rights, concurrency, actions pinned to commit SHAs, uv 0.13.6, Python 3.14.10, `uv sync --locked`, uv cache); new open check K-43 (Stripe webhook secret for E2E in CI) |
| 2026-12-03 | 0.57 | D-128 (CI backend tests: Supabase CLI 3.4.0 with pinned `supabase/setup-cli`, `supabase db start`, TestDB, one pytest run with coverage ≥ 80 %, Allure results artifact with `if: always()` and 14 days) |
| 2026-12-03 | 0.58 | D-129 (CI Python dependency audit: pip-audit as dev dependency on all of `uv.lock`, main and dev, with OSV; fails on any known vulnerability; exceptions only with `--ignore-vuln` and a MEMORY entry) |
| 2026-12-03 | 0.59 | D-150 (CI frontend checks: own job `frontend`, `actions/setup-node` v7.2.0 pinned to a commit SHA, Node.js 26.14.0, npm cache; `npm ci`, ESLint, `next typegen`, `tsc --noEmit`, Vitest with coverage ≥ 70 %; npm allowScripts and ESLint 9 deprecated warnings accepted for now); area 2.6 gets a second range D-150 – D-169, because D-130 – D-149 belong to 2.7 |
| 2026-12-03 | 0.60 | D-151 (CI frontend audit, build and API types check: `npm audit --audit-level=high` on all packages, threshold proven lock-only; `next build` without `NEXT_PUBLIC_*` values and with telemetry off; OpenAPI export with uv 0.13.6 and public test values, fails if `openapi.json` or `schema.d.ts` changed; npm 11.21.3 lock metadata and "No build cache found" accepted for now; four failure proofs on PR #79) |
| 2026-12-03 | 0.61 | D-152 (CI server image: own job `docker`, plain `docker build` with no new action, no push and no registry secret; smoke test with `APP_ENV=production` and public test values waits for `GET /health`; two failure proofs on PR #81) |
| 2026-12-03 | 0.62 | D-153 (Dependabot: weekly version updates for uv, npm, GitHub Actions, Docker and Docker Compose, Monday 06:00 Europe/Berlin, 7-day cooldown, minor and patch grouped, Python minor and Node.js major ignored in Docker, prefixes as in RULES §11.2; security updates in the repository settings; `ci.yml` versions follow Docker updates by hand) |
| 2026-12-03 | 0.63 | D-154 (required CI checks on `main`: ruleset `main` replaces `protect-main`, checks `backend`, `frontend` and `docker` from GitHub Actions, branch up to date, squash only, linear history, no bypass; failure proof on PR #84; secret scanning and push protection on again); D-051 points to D-154; new open check K-44 (Dependabot not yet processed after the merge of PR #83) |
| 2026-12-03 | 0.64 | D-170 (Supabase Free plan: leaked-password check with Have I Been Pwned k-anonymity and 30-day session limit in the backend; fail open with a 3-second timeout; every new password through the backend; no local session time-box); K-08 done; area 2.3 gets a second range D-170 – D-189, because D-040 – D-059 is full |
| 2026-12-03 | 0.65 | D-171 (repository stays public until the project is finished, then the developer switches it to private); D-051 points to D-171 |
| 2026-12-04 | 0.66 | K-44 done (Dependabot works: five manifests, four pull requests PR #87 – PR #90 with the prefixes of D-153); K-41 extended (PR #89 `eslint` 10 and PR #90 `typescript` 7 wait for K-41; check the npm releaser `microsoft1es`); new open check K-45 (`>=` ranges in `server_side/pyproject.toml`) |
| 2026-12-04 | 0.67 | D-155 (exact client dev versions, `eslint` 10.15.0 installed with `--before` for the 7-day cooldown, `typescript` stays on 5.9.3, Dependabot ignores `typescript` and `@types/node` major updates); K-41 done; new open check K-46 (remove the TypeScript ignore rule when the tools support TypeScript 6 or newer) |
| 2026-12-04 | 0.68 | D-172 (authentication time from `amr`: smallest timestamp for the 30-day and 8-hour limits, `password` timestamp for the 5-minute recent login; MFA level `aal`); K-04 done (T-071: ES256 user tokens with the local JWKS key; a refresh keeps `amr`, `session_id` and `aal`); K-39 note updated |
| 2026-12-04 | 0.69 | D-173 (signup code from Supabase Auth: `{{ .Token }}` in "Confirm signup", check with `POST /auth/v1/verify` type `signup`, returned session ended with `POST /auth/v1/logout?scope=local`, resend with `POST /auth/v1/resend`); K-05 done (T-072); new open checks K-47 (production email rate limit) and K-48 (code guessing protection in the backend rate limit) |
| 2026-12-05 | 0.70 | D-174 (table `users`: no `id` default, customer number sequence with `MAXVALUE 999999` and format CHECK, no `account_status` default, extra CHECKs, partial index `WHERE account_status = 'deleted'`, revoke also from `service_role` and on the sequence, RLS not forced, trigger `set_updated_at_on_users`); new open check K-49 (running Alembic from Windows while `.env` uses `host.docker.internal`) |
| 2026-12-05 | 0.71 | D-175 (table `authorities`: no `is_active` default, unique index on `lower(display_name)`, CHECKs for the API limits, empty `description` as `NULL`, helper function `text_array_values_are_trimmed_with_length_between`, revoke also from `service_role` and `EXECUTE` also from `PUBLIC`, RLS not forced, trigger `set_updated_at_on_authorities`, `app/database_models.py`, `alembic check` test); D-174 points to the new test |
| 2026-12-05 | 0.72 | D-176 (access token check: ES256 only, exact `iss` from `SUPABASE_JWT_ISSUER`, required claims, 10-minute key cache, fetch for an unknown `kid` at most every 30 seconds, 30-second wait after a failed fetch, 3-second timeout, general client text with the reason only in the log) |
| 2026-12-05 | 0.73 | D-177 (current user: `HTTPBearer(auto_error=False)`, one verifier and one clock in `app.state`, no row or `registered` → `401 invalid_token`, `deleted`/`purged` → `403 account_deleted`, `AuthenticatedUser`, `WWW-Authenticate: Bearer` on both `401` answers through `AppException.headers`, INFO log without ids) |
| 2026-12-05 | 0.74 | D-156 (Dependabot security pull requests do not wait for the 7-day cooldown; merged once CI passes and the diff is checked; first case PR #99, `minimatch` 11.0.10, alert 1 fixed); D-153 points to D-156 |
| 2026-12-06 | 0.75 | D-155 update line (`eslint` 10.16.0 and `@eslint/config-array` 0.23.7 through Dependabot PR #101, after the 7-day cooldown); D-155 details name PR #101 |
| 2026-12-06 | 0.76 | D-178 (access levels: `get_active_user` lets only `active` pass, otherwise `403 profile_incomplete` with one INFO line; `get_plan_user` builds on it and is a placeholder until T-206; `ProfileIncompleteError` and `AccountReadOnlyError` in `core/security.py`; shared API test fixtures in `tests/api/conftest.py`) |
| 2026-12-06 | 0.77 | D-179 (last activity: `get_current_user` writes `last_login_at` with the injected clock when it is empty or older than 24 hours; check on the loaded row first, then one conditional `UPDATE` in the users repository; part of the request's transaction; constant `LAST_ACTIVITY_UPDATE_INTERVAL`; no log line) |
| 2026-12-09 | 0.78 | D-180 (rate limiter: fixed windows in Redis with the injected clock; `429 rate_limited` with `Retry-After`; a required switch per limit for Redis down, fail open or `503`; settings `REDIS_URL` and `TEST_REDIS_URL` (database 1 to 15); Redis tests on a real Redis, all other tests on an in-memory store; the Redis image version is equal in `docker-compose.yml` and `ci.yml`) |
| 2026-12-09 | 0.79 | D-181 (rate limit groups: six limits with their windows and Redis-down switches; client IP address from `TRUSTED_PROXY_COUNT`; HMAC identifier with the new `RATE_LIMIT_IP_HASH_KEY`, IPv6 per /64; `unknown` with one WARNING line; general per-IP limit as middleware inside CORS, except `/health`; general per-user limit in `get_current_user`; four route checks in `core/dependencies.py`; `--no-proxy-headers` in the Dockerfile and `docker-compose.yml`); K-54 (client IP address on Render before the first production deploy) |
| 2026-12-10 | 0.80 | D-182 (auth adapter: `AuthenticationAdapter` protocol with eight methods and `SessionRevocationScope`; the code check ends its session inside the adapter; `SecretStr` for passwords and tokens; plain errors with the base `AuthenticationAdapterError`; in-memory `FakeAuthenticationAdapter` with counting codes; no app wiring yet) |
| 2026-12-10 | 0.81 | D-183 (Supabase auth adapter: publishable key for the public Auth calls, secret key only in `apikey` for the admin calls, new client per call with 10 seconds and no retry, the answers of Supabase Auth mapped to the D-182 errors, `429` on resend and reset email and an ended session count as done, both keys required with a prefix check); new open checks K-55 (second sign-up after the email limit, T-084) and K-56 (expired token in `revoke_sessions`, T-393) |
| 2026-12-10 | 0.82 | D-184 (30-day user session limit: check in `get_current_user` after the token check and the limit per user, before the account read; `401 session_expired` with `WWW-Authenticate: Bearer`; the current Supabase session is ended, and a failed end keeps the answer with one WARNING line; the adapter in `app.state`); K-56 done |
| 2026-12-10 | 0.83 | D-185 (users repository: create, read and update of identity and address with encryption bound to table, column and row id; the row id from `NewUser.id`; keys passed in; results built from the plain values; `get_user_by_id` unchanged) |
| 2026-12-11 | 0.84 | D-186 (registration decision: identity first, then email; `409 possible_existing_account` and `409 reactivation_available`; a purged match gives `previous_user_id`; repository as a protocol, with the module passed in; short error titles); K-55 moved to T-396 (T-084 makes no Supabase call) |
| 2026-12-11 | 0.85 | D-187 (account creation at registration: Supabase Auth user first, then the `users` row with status `registered`; after a purge the old hash is cleared first, in the same transaction; adapter errors to `409`, `422` and `503`; a failed insert leaves the unconfirmed Supabase user, and a new try heals it); K-55 done |
| 2026-12-11 | 0.86 | D-188 (leaked-password check: Have I Been Pwned range adapter with k-anonymity and `Add-Padding`; constants for URL, User-Agent and the 3-second whole-call timeout; fail open inside the adapter with one WARNING; fake with leaked set and counter; no wiring, no new setting, no new package) |
| 2026-12-11 | 0.87 | D-189 (registration endpoint: name characters with the period, email check with `email-validator` without DNS and SMTPUTF8, password 12 characters to 72 bytes, age check in the router with today's date in Berlin and the 29 February rule, leaked-password check after the decision and before Supabase Auth, wiring in `app.state` and `core/dependencies.py`, no new setting, new package `email-validator` 2.4.0); D-123 step 5 updated (the period becomes a space) |
| 2026-12-11 | 0.88 | D-190 (registration verification: the status change first in the request's transaction, then the code check with Supabase Auth; no row or another status → `400` without Supabase Auth; the code is exactly 6 ASCII digits, else `422`; Supabase Auth down → `503`; one INFO line with `refusal_reason`; no new package); new open check K-57 (the commit fails after Supabase Auth confirmed); K-48: T-398 planned; §2.3 range widened to D-170 – D-209 |
| 2026-12-11 | 0.89 | D-191 (limit per email for the signup code check: in `verify_registration` after the email is lowercased and before the database read; HMAC-SHA256 of `email:` and the lowercase email with `RATE_LIMIT_IP_HASH_KEY`; 5 per 15 minutes with the new setting `RATE_LIMIT_VERIFICATION_CODE_PER_15_MINUTES_EMAIL`; every request for every email is counted; `429 rate_limited` with `Retry-After`; fail closed; the risk of a short block of one email recorded; no new package); K-48 done; new open check K-58 (Supabase Auth `token_verifications` per server IP address) |
| 2026-12-12 | 0.90 | D-192 (resend of the signup code: always an empty `202`; a code only for a `registered` account; limit per email 3 per 15 minutes with the new setting `RATE_LIMIT_VERIFICATION_CODE_RESEND_PER_15_MINUTES_EMAIL`, the same HMAC identifier as D-191 with its own counter, counted before the lookup, fail closed; Supabase Auth down → `202` with one WARNING line; the response-time risk accepted; no new package) |
| 2026-12-12 | 0.91 | D-193 (password reset request: always an empty `202`; an email only for a `verified` or `active` account (allow list); limit per email 3 per 15 minutes with the new setting `RATE_LIMIT_PASSWORD_RESET_PER_15_MINUTES_EMAIL`, the same HMAC identifier as D-191 with its own counter, counted before the lookup, fail closed; Supabase Auth down → `202` with one WARNING line; the response-time risk accepted; no new package) |
