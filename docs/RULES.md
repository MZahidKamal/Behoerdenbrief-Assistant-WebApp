# RULES

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.51
**Status:** Draft
**Last updated:** 2027-01-02

> This document answers **which project-specific rules must be followed when writing code**.
> General personal rules of the developer (full-word naming, uv, IDE setup, test database naming) are in the developer's user-level instructions and are not repeated here; this file adds only what is specific to this project.
> Structure and layers: ARCHITECTURE.md · API conventions and error format: API_DESIGN.md · Tables, migrations policy, RLS: DATA_MODEL.md · Security requirements: SECURITY.md · AI pipeline: RAG.md · UI design and screens: UI_DESIGN.md, SCREENS.md

---

## 1. Working Rules for the AI Coding Assistant

### 1.1 Before and during a task

1. Work on **one task or one package from TASKS.md at a time**, in its order, on its own branch (§11). A package is 2 to 4 small tasks that touch the same files or the same idea and share one pull request (TASKS §1, MEMORY D-320).
2. Read the documents the task touches before writing code:

   | Task touches | Read first |
   |---|---|
   | Any backend feature | ARCHITECTURE §4–§5, this file |
   | Frontend screens or components | UI_DESIGN.md, SCREENS.md, this file §5 |
   | Endpoints | API_DESIGN.md |
   | Tables or migrations | DATA_MODEL.md |
   | Auth, files, encryption, logging, personal data | SECURITY.md |
   | LLM, retrieval, prompts, ingestion, AI tools | RAG.md |
   | AI tools or the MCP server | ARCHITECTURE §7.11–§7.12, RAG §7.8–§7.10, SECURITY §10a, API_DESIGN §6 |
   | Product behaviour | PRD.md |

3. If the documents do not answer a question, or two documents disagree: **stop and ask the developer**. Never guess a product rule, limit or wording.
4. **A gap in a design** (a look that no approved design shows) is decided with the Design System and recorded (§1.2). The design team gets no question before the final design round (DESIGN_HANDOFF §1.2).
5. **A new finding** that blocks the work is fixed in the same pull request. Any other finding gets one line in the known issues (MEMORY §3.2) and no new task. The list is reviewed at the end of each milestone (MEMORY D-320).

### 1.1a Learning flow (every task)

The developer is learning FastAPI, Next.js, AI, RAG, system design, CI/CD and Docker with this project. Every task therefore has two explanations, written to the developer in **easy English** (short, simple sentences):

| When | What the assistant explains |
|---|---|
| **Before coding** | The idea of the task in simple words (what it is, why the project needs it, how it fits the architecture) and a short plan: which files will be created or changed and in which order. Then the assistant goes on with the code and does not wait for an OK: the prompt approves its own steps up to its stop point (§1.2) |
| **After coding** | What changed in each file, the best order to read the files, the important lines, and how the developer can test it by hand (commands, URLs, what result to expect) |

- Keep the explanations short and concrete; use the project's own code as examples.
- If a task turns out too big for one idea, propose to split it before starting (§1.2).
- Code, docstrings, comments, commit messages and pull request texts stay in English (§3, §11).

### 1.2 Always ask the developer first

A task prompt from the developer approves its own steps up to its stop point (MEMORY D-320); a step outside the prompt is asked first. Push, pull request, merge, a new dependency and a change of the project instructions (§1.6) always need a sentence in the prompt, or an answer, that says the developer approves them.

| Action | Rule |
|---|---|
| Changing any file in `docs/` | A docs change that the prompt asks for is approved with it. For every other one, however small, propose the exact change and wait for approval. After approval, update the document, its version and change log in the same PR as the code |
| New decision | Ask; after approval record it in MEMORY.md (with the reason) |
| New dependency | Any Python or npm package that is not named in ARCHITECTURE §3: name it, say why, wait for approval |
| Deleting or renaming public things | Endpoints, tables, columns, configuration names, error codes |
| Anything touching production | Deploy hooks, production secrets, production database |
| AI tools and MCP | A new tool, a change of a tool's input or scope, adding a tool to a step's tool list, and any new MCP tool, resource or prompt (SECURITY §10a) |
| Git and GitHub commands | Local steps that the prompt names or needs (branch, commit) are approved with the prompt. Push, opening a pull request and squash merge need the developer's named approval, each for one time. Updating `main` and deleting the merged branch belong to an approved merge. `gh pr merge` is never added to the allowed permissions, so it always asks (MEMORY D-115) |

### 1.3 Never

- Commit secrets, `.env` files, real letters or real personal data.
- Edit generated files by hand (`client_side/lib/api/schema.d.ts`, `uv.lock`, `package-lock.json` except through the tool; the block between the markers in `docs/TASK.md`, §11.4).
- Weaken, skip or delete a test to make the build pass; never lower a coverage threshold.
- Bypass hooks or checks (`--no-verify`, `# type: ignore` without a reason comment, `eslint-disable` without a reason comment).
- Push to `main` or force-push a shared branch; merge a pull request without the developer's permission for that exact command (§11.1).

### 1.4 Definition of done

A task is done when **all** of these are true:

1. The task's "Done when" criteria in TASKS.md are met.
2. Tests for the new behaviour exist in the depth of §10.5 and pass; coverage thresholds are met (§10). A basic page also follows SCREENS §2.4.
3. `ruff check`, `ruff format --check`, `mypy`, ESLint, `tsc --noEmit` pass.
4. Every new or changed function, class, module, hook and component has documentation as in §3.
5. API types are regenerated if the API changed (ARCHITECTURE §10).
6. Approved document updates are included (§1.2); TASKS.md status is updated, and the progress view is built again (§11.4).
7. A pull request for the task or its package is open with the description from §11.4.

### 1.5 Check commands

When each check runs (MEMORY D-161):

- **Before every commit**, also of a small correction: lint, format and types of the changed side; the tests of the changed feature and of the code that uses it; after a change of `docs/TASKS.md` also `update_task_progress.py --check`.
- **Once per package, before the first push:** pip-audit and the full backend suite as in CI, with 100 % coverage; for a package that changes the client or its API types, the full client checks.
- **After a small correction in the same pull request**, CI runs the rest. The full suite runs again only when the correction changes shared code (`core/`, the test setup, a shared trigger function, a dependency) or when the reviewer asks for it. CI is the proof before each merge.
- **The reviewer** runs the full suite at the end of each milestone, at critical points (a change of login, sessions or encryption; the start of payments; a change of tables with data; a big dependency update; before the launch) and in doubt.

The commands:

| Where | Command | Checks |
|---|---|---|
| `server_side/` | `uv run ruff check .` | Lint and docstring rules |
| `server_side/` | `uv run ruff format --check .` | Python formatting |
| `server_side/` | `uv run mypy app tests scripts` | Types (strict) |
| `server_side/` | `uv run python scripts/update_task_progress.py --check` | The progress view `docs/TASK.md` fits `docs/TASKS.md` (§11.4) |
| `server_side/` | `uv run pytest --cov=app --cov-fail-under=80 --alluredir=allure-results` | All backend tests (including `tests/mcp/`), coverage, Allure results |
| `server_side/` | `uv export --quiet --locked --format requirements.txt --no-emit-project --output-file $env:TEMP\locked-requirements.txt`, then `uv run pip-audit --requirement $env:TEMP\locked-requirements.txt --require-hashes --disable-pip --strict --vulnerability-service osv --aliases on` (PowerShell) | Known vulnerabilities in all locked packages; same flags as CI (MEMORY D-129) |
| `client_side/` | `npm run lint` | ESLint |
| `client_side/` | `npx tsc --noEmit` | TypeScript types (strict) |
| `client_side/` | `npm run test -- --coverage` | Vitest with coverage (70 %) |
| `client_side/` | `npm run generate:api-types` | Regenerates the API types (§5); `git diff` must show no change unless the API changed on purpose |
| `client_side/` | `npm run test:e2e` | Playwright E2E: builds and starts on port 3100 with mocked services (MEMORY D-158). A full run uses the default number of workers, with no other test suite beside it |
| `client_side/` | `npm run test:full-stack` | Playwright without mocks against the real stack (MEMORY D-166). Needs the local Supabase and the stack of `docker-compose.full-stack-tests.yml` (README); builds on port 3100 like the E2E tests |
| `client_side/` | `npm run test:visual` | Visual regression: screenshots compared with the baselines, browser in the pinned Playwright image on port 3200 (§10.4, MEMORY D-309) |

Manual MCP check (local only, not in CI, not a project dependency): with the backend running, `npx @modelcontextprotocol/inspector` opens the MCP Inspector, which connects to `http://localhost:8000/mcp` with a development MCP access token, or starts `uv run python -m app.command_line run_mcp_server_local`; use it to list and call the tools, read the resource and get the prompt **(verify the current Inspector usage)**.

Allure results can be viewed locally with the Allure command-line tool (`allure serve allure-results`) if it is installed; CI keeps the report as an artifact.

### 1.6 AI coding assistant: local configuration

The AI coding assistant keeps its configuration only on the developer's computer; none of these files is committed (MEMORY D-036):

| File | Content |
|---|---|
| Project instructions | Short project summary and pointers to the documents (TASKS M00) |
| Permission settings | Project permissions, proposed by the assistant and approved by the developer (e.g. never read `.env` files, allow the check commands of §1.5) |
| `.mcp.json` | Our own MCP server as a local process (`run_mcp_server_local`), so that the assistant can use its public tools while working; contains no secrets |

The assistant's own files are excluded in `.git/info/exclude` (local, so the rule itself is not in the repository); `.mcp.json` is excluded in `.gitignore`.

Changes to these files follow §1.2 (ask first) (formats confirmed in MEMORY K-29).

## 2. Naming: Project Exceptions

The full-word naming rule applies. Only these well-known technical abbreviations are allowed, in any case style (`letter_id`, `source_url`, `PdfRenderer`, `JWT_SECRET`):

`id`, `ids`, `url`, `urls`, `uuid`, `api`, `pdf`, `llm`, `mcp`, `jwt`, `http`, `https`, `json`, `html`, `css`, `sql`, `smtp`, `vapid`, `rrf`, `hnsw`, `zip`, `mfa`, `totp`, `ip`, `utc`

`cn` is the proper name of the class-name package and its function; it stays as it is (MEMORY D-134).

Names of protocols and transports used only in prose (for example "stdio", the MCP transport over standard input and output) are not abbreviations in code; code names write them out or use another word (`run_mcp_server_local`, caller `mcp_local`).

Everything else is written out (`database`, `request`, `message`, `configuration`, `response`, `error`, `temporary`, `number`). Proper names stay as they are (`Supabase`, `Stripe`, `Celery`, `ClamAV`).

Project naming patterns:

| Item | Pattern | Example |
|---|---|---|
| Python modules, functions, variables | snake_case | `letters/service.py`, `upload_letter` |
| Python classes, Pydantic schemas | PascalCase; schemas as in API_DESIGN §1.11 | `LetterResponse`, `LetterNotFoundError` |
| Exceptions | `<Thing><Problem>Error`. Expected business problems subclass `AppException` and become Problem Details (§7). Unexpected problems that must reach the `500 internal_error` handler and Sentry subclass `Exception` (MEMORY D-120) | `TransactionLimitReachedError`, `DecryptionFailedError` |
| Celery tasks | verb phrase, same as in ARCHITECTURE §4 | `process_letter` |
| AI tools | snake_case verb phrase; the handler function in the feature's `tools.py` has the same name as the tool; input schema `<ToolName>ToolInput` | `search_official_sources`, `SearchOfficialSourcesToolInput` |
| Constants and enums | UPPER_SNAKE_CASE members, values as in DATA_MODEL | `ProcessingStatus.QUEUED = "queued"` |
| React components | PascalCase file and name | `ReplyChatBox.tsx` |
| Components copied from shadcn/ui | kebab-case file name as the shadcn/ui tool writes it; our own components stay PascalCase (MEMORY D-133) | `components/ui/button.tsx`, `components/ui/SiteHeader.tsx` |
| Hooks | `use` + PascalCase | `useLetterQuery` |
| Other TypeScript files | kebab-case | `query-client.ts` |
| Test files | `test_<module>.py`, `<Component>.test.tsx`, `<flow>.spec.ts` | `test_service.py` |

## 3. Docstrings and Comments

### 3.1 Language

All docstrings, comments and log messages are written in **easy English at CEFR level A2–B1**: short sentences, everyday words, one idea per sentence. If a technical word is needed, explain it in a few words the first time.

### 3.2 Python

- **Docstrings only where they are needed.** Every **public** module, package, class, function and method has a docstring in **Google style** (checked by Ruff's pydocstyle rules with `convention = "google"`). Private helpers (the name starts with `_`) and magic methods (`__repr__`, `__init__`, …) do not need one; the arguments of `__init__` are described in the class docstring. For very obvious public code, a one-line summary is enough.
- **Exception — tests:** test functions have no docstring, because the test name already says action, result and condition (§10.2). Test modules, fixtures and factory functions do have docstrings. Inside a test, short comments mark the arrange, act and assert parts. (Ruff: ignore the missing-function-docstring rule only for `tests/`.)
- Sections: one-line summary; a short paragraph if needed; `Args:`, `Returns:`, `Raises:` when they apply.
- **Comments:** inside a function, a short comment comes **before each logical block** of code (a few lines that do one step together). It says what the block does and **why**, especially business rules, security reasons and anything that is not obvious. One line is enough for an obvious block; use 2–3 lines when the reason needs it. A function with several blocks has one comment per block. No comment on every single line. Every business rule in code names its source (`# PRD R-08`, `# DATA_MODEL §5`).
- **Blank lines:** as `ruff format` sets them (two between top-level definitions). Inside a function, one blank line separates the logical blocks. The formatter is never turned off.

Example:

```python
async def lock_reply_draft(
    letter_id: UUID,
    delivery_method: DeliveryMethod,
    reply_repository: ReplyRepository,
) -> ReplyDocument:
    """Lock the current draft and make it the next version.

    A locked version never changes again. The user gets this exact file.

    Args:
        letter_id: The letter that the reply belongs to.
        delivery_method: How the user gets the file: download or email.
        reply_repository: Reads and writes reply rows.

    Returns:
        The new locked version.

    Raises:
        InvalidStateError: There is no draft, or the draft is not ready.
    """
    draft = await reply_repository.get_draft_by_letter_id(letter_id)

    # We can only lock a finished draft. A second click finds
    # no draft, so it does nothing (PRD R-06).
    if draft is None or draft.generation_status != GenerationStatus.READY:
        raise InvalidStateError("The draft is not ready.")

    # The next number is the highest number plus one.
    # Numbers never repeat (DATA_MODEL §5).
    next_version_number = await reply_repository.get_highest_version_number(letter_id) + 1
    ...
```

### 3.3 TypeScript

- **JSDoc only where it is needed.** Every **exported** function, hook, component and type has a JSDoc comment (`/** … */`) with a one-line summary and `@param` / `@returns` where they apply. Functions and types that are not exported do not need one. For very obvious exported code, a one-line summary is enough.
- **Comments** inside functions and components follow the same rule as Python (§3.2): a short comment of 1–3 lines before each logical block, no comment on every single line.
- **Blank lines:** there is no formatter for TypeScript (§5). One blank line separates the logical blocks; otherwise keep the style of the surrounding code.

### 3.4 What not to write

- No commented-out code; delete it (Git keeps history).
- No comments that are out of date: change the comment when the code changes.
- No personal data or real letter text in examples, docstrings or comments.

## 4. Backend Code Rules

Layer responsibilities and the cross-feature rule: **ARCHITECTURE §5**. In addition:

### 4.1 Structure

| Rule | Detail |
|---|---|
| Thin routers | A route function: dependencies → one service call → response schema. No `if` about business rules |
| Dependency injection | Service functions receive their repositories and integrations as parameters; FastAPI dependencies in the feature's `dependencies.py` provide the real ones, tests pass fakes; app-wide dependencies come from `core/dependencies.py` (MEMORY D-189); a repository module is passed directly (MEMORY D-186) |
| Schemas | Pydantic schemas only in `schemas.py`; routers never return ORM models |
| Repositories | Only SQLAlchemy 2 style (`select()`, `insert()`); raw SQL only inside a repository and only with bound parameters |
| Encryption | Repositories encrypt on write and decrypt on read with `core/encryption.py`; services work with plain values; admin queries never select encrypted columns (DATA_MODEL §5). The only exception is the first and last name in the users list, and that view is logged (SECURITY §3). Letter text, analysis, replies and chat are never read there. A further exception needs a decision in MEMORY |
| Configuration | Read only through `core/config.py` settings; never `os.environ` elsewhere; no hard-coded limits (all values in ARCHITECTURE §11 come from settings or the database) |
| Constants | Status values, error codes and enums only in the feature's `constants.py`, matching DATA_MODEL and API_DESIGN §3.4 |

### 4.2 Database transactions

- One database transaction per request (`get_database_session`) and per `run_async` call in the worker. Both commit on success and roll back on any exception.
- Only exception for a request: `POST /letters` commits after the access checks, so a slow client holds no connection and no lock, and again after the rows, before the files are stored. A failed upload then removes its rows in a transaction of its own (ARCHITECTURE §7.1, MEMORY D-225). Another route needs a new decision for this.
- A background task has several steps, each with its own transaction, because the status `processing` must be visible while the work runs (MEMORY D-273): (a) claim the work and commit; (b) do the work and set the final status; (c) only after a final failure: set `failed` with the error code. `create_background_task` does this for every task.
- Repositories may `flush` but never `commit`.
- **Enqueue Celery tasks only after the commit**, so a worker never reads a row that does not exist yet (use the session's after-commit hook in the service).

### 4.3 Async

- All I/O is `async` (ARCHITECTURE §1, principle 8). No blocking call inside `async def`.
- CPU-heavy or blocking libraries (WeasyPrint, pypdf, pypdfium2, Pillow) run through `asyncio.to_thread`. The malware scan is an async network call to its own service, so it needs no thread (MEMORY D-214).
- Never create event loops in feature code; tasks use `run_async` (ARCHITECTURE §5).

### 4.4 Background tasks

- Every task is **safe to run twice** (retry, worker restart): at the start it loads the current status and does nothing if the work is already done or failed, the item no longer exists, or another run is working on it. So no double email, no double AI cost, no double version.
- A task for the work of one row is made only with `create_background_task` (`app/worker/background_tasks.py`). The feature names its `BackgroundWorkKind`, its time limit (at most 30 minutes) and one service function, nothing else. The lock, the start count, the retries, the failure and the log lines come from there (MEMORY D-273). Only exception, until T-219: `process_letter` is a plain task that changes nothing, so the job for stuck work does not touch the waiting letters (MEMORY D-225).
- A table with background work has a start count column (`create_work_start_count_column`, DATA_MODEL §11). A service that sends the same work again for the user sets it to 0 together with the waiting status.
- Work that is stuck is sent again by the job `restart_stuck_background_work` (every 5 minutes, MEMORY D-274). A feature takes part without an extra step, because the job finds every task made with `create_background_task`. It only needs:
  1. its `tasks.py` in `TASK_MODULES` (`app/worker/celery_app.py`), or the worker does not know the task; a test checks this;
  2. the column `updated_at` with its trigger in the table, named in the `BackgroundWorkKind`;
  3. **one task per status column**: two tasks on the same column would both find the same stuck row, and the wrong one could be sent.
- What a service function does outside our database cannot be rolled back. When the worker dies after an email or a paid call but before the commit, the next start does it again. Such a call gets a fixed key per piece of work, if the provider offers one, so the provider can refuse the second one.
- A planned job runs every hour or more often and takes everything that is due, because the host can be off and Beat never makes up a missed run. When it may act only at some hours, it checks the hour itself. It gets a minute that no other job has, an `expires` shorter than the time to its next run, a row in the table of ARCHITECTURE §7.10, and tests for a pause of one hour, of three days and for a run that ended in the middle (MEMORY D-284).
- A task receives only ids, never whole objects or personal data, as arguments (arguments are stored in Redis).
- A task returns nothing or only ids, never personal data: Celery writes the return value to its log line (MEMORY D-272). Results and errors are not stored in Redis (D-273); the frontend reads the status from the database.

### 4.5 Dates and times

- Every `datetime` is **timezone-aware UTC** (`datetime.now(UTC)`); naive datetimes are not allowed (Ruff's datetime rules are on).
- Europe/Berlin is used only to find a calendar day or month: monthly limits, deadlines and reminder days (DATA_MODEL §1). The conversion happens in one helper module, not spread over the code. The Beat schedule also uses Europe/Berlin, so a job for some hours of the day keeps its local time in summer and winter; no job is planned for one fixed time (§4.4), and never for one between 02:00 and 03:00, because this hour is missing or comes twice when the clock changes (MEMORY D-272, D-284).
- Dates without time (deadlines, letter date, `sent_on`) use `date`.

### 4.6 Type checking

- **mypy in strict mode** for `server_side/app`, `server_side/tests` and `server_side/scripts`.
- No `Any` in function signatures. `# type: ignore[<code>]` only with a comment that says why.

## 5. Frontend Code Rules

Structure and the general frontend rules: **ARCHITECTURE §6**. In addition:

| Rule | Detail |
|---|---|
| Server and Client Components | Everything that loads API data or reacts to the user is a **Client Component** using TanStack Query. Layouts, legal pages and static parts are Server Components. Server code never loads user data (the login token exists only in the browser, ARCHITECTURE §7.7) |
| Data fetching | Only through hooks in `features/*/hooks` that use `lib/api/client.ts` and generated types; no `fetch` in components |
| API types | Generated with **openapi-typescript**: `npm run generate:api-types` runs `uv run python -m app.command_line export_openapi_schema` (writes `client_side/lib/api/openapi.json` without starting the server) and then `openapi-typescript` to write `lib/api/schema.d.ts`. Both files are generated and committed, never edited by hand |
| Errors | `client.ts` turns Problem Details (API_DESIGN §3) into one error type; components show the text for `error.code` from `messages/*.json` |
| Text | No UI text in components; every text comes from `messages/en.json` and `messages/bn.json` (next-intl); both files always have the same keys |
| Forms | Zod schemas use the field limits of API_DESIGN §1.12 |
| Styling | Tailwind classes only; shared pieces in `components/ui/`; components from shadcn/ui as described in UI_DESIGN §9 |
| Types | TypeScript strict; no `any`; API types only from `schema.d.ts` |
| Formatting | No separate formatter: ESLint (Next.js configuration) is the only check; keep the style of the surrounding code (2-space indent, semicolons, double quotes) |
| Oldest browsers | App code uses only functions that Safari 16.4, Chrome 111 and Firefox 111 have, or that Next.js fills in for them (MEMORY D-355) |
| Security | AI output and user text rendered as text only; no `dangerouslySetInnerHTML` (SECURITY §12) |
| Documentation | JSDoc only on exported functions, hooks, components and types; a short comment of 1–3 lines before each logical block; details in §3.3 |
| shadcn/ui tool | Never `shadcn init`; `npx shadcn@<version> add <components> --dry-run` first, the real `add` only after the developer's OK; never `--overwrite` (MEMORY D-135) |

## 6. LLM Rules

| Rule | Detail |
|---|---|
| One entry point | Only `integrations/llm/client.py` talks to models; only services call it (`letters`, `replies`, `knowledge`). Routers, repositories and tasks never call it |
| Prompts | Only from versioned files in `integrations/llm/prompts/` (RAG §7.1); no prompt text in Python code |
| Data in prompts | Built only by the prompt-building code (RAG §7.2); only the data allowed by SECURITY §9.1 |
| Output | Always parsed into the step's Pydantic schema and checked by the guardrails (RAG §8.1) before it is saved |
| Tokens | Every call records a `token_usages` row (DATA_MODEL §3.4) in the same database transaction as the result. Two exceptions save their rows in a short transaction of their own, so the cost stays recorded when the caller rolls back: the tool `search_official_sources` (MEMORY D-333) and the recorder of the tool-calling loop (MEMORY D-343). Every writer says with `token_counts_complete` whether the counts are complete; a call without counts is never saved as free |
| Settings | Model names and prompt versions come from the configuration (RAG §11), never hard-coded. The temperature of each step is a named constant with the value of RAG §7.3, because another temperature needs a new evaluation, like a new prompt |
| Tests | Automated tests use the fake provider only (it can script tool calls, ARCHITECTURE §8); real models only in the evaluation (RAG §9) |
| Tool-calling loop | Only `integrations/llm/tool_calling.py` runs the loop, and it calls models only through `client.py`; services start it with the step's tools (`StepTools`) and the scope. A service never imports `tool_registry.py`, because the imports would run in a circle: the Celery task takes the `StepTools` from the registry and passes it to the service (ARCHITECTURE §7.11, MEMORY D-076) |

## 6a. AI Tool and MCP Rules

| Rule | Detail |
|---|---|
| One tool, two exposures | A tool is defined once (`integrations/llm/tools.py`) and has one handler (the feature's `tools.py`); the tool-calling loop and the MCP server both use that same handler through `tool_registry.py`. No second implementation for MCP |
| Handlers are thin | A handler gets three things from `run_tool`: the checked input, the `ToolScope` (for whom) and the `ToolResources` (with what, for example the session of the caller and the session factory, MEMORY D-333). It calls **its own feature's service** with the scope, and returns a small `ToolOutput` or `not_found`. Nothing else calls a handler: the loop and the MCP server use `run_tool`. It never calls a repository, another feature's internals or the LLM |
| Scope from the caller | User, letter and authority come from the scope passed by the service or the MCP server, never from the model's input (SECURITY §10a.1). A handler that needs a user or letter cannot run without that scope |
| Errors as results | Invalid input, unknown tools and missing rows return a result with `error_code` (`invalid_tool_input`, `unknown_tool`, `not_found`, RAG §7.8), never an exception that stops the loop. A mistake in our code (a missing scope, an unexpected error of a handler) is not turned into a result: it is raised (§7) |
| Adding a tool | After the developer's approval (§1.2): the `ToolDefinition` and its handler in the feature's `tools.py`, the module in `TOOL_MODULES` and the name in `TOOL_NAMES_BY_STEP` (`app/tool_registry.py`). A test fails when a `features/*/tools.py` is missing in `TOOL_MODULES`; a wrong name stops the start of the app |
| Public tools only on MCP | The definition of a tool marks it as `public` or `user_scoped`; `tool_registry.py` gives `mcp_server/server.py` only the `public` tools, chosen by this mark and never by a second list of names. A test fails if a `user_scoped` tool is listed by the MCP server (SECURITY §10a.2) |
| No personal data out | Tool results never contain profile data, encryption keys or other users' rows; MCP results only public official information |
| Logging | Every call writes one `llm_tool_calls` row through the transactions service; never tool input, tool results or MCP queries (DATA_MODEL §3.4, SECURITY §15) |
| MCP access | Token checks only in `mcp_server/access.py` via `mcp_access.service`; the token is never logged or returned after creation |
| Tests | Every tool: unit tests for valid input, invalid input and scope; every MCP tool, resource and prompt: an MCP test that it returns no personal data (ARCHITECTURE §9) |

## 7. Error Handling

| Situation | Rule |
|---|---|
| Expected business problem | Raise the feature's `AppException` subclass with its `code`; the global handler returns Problem Details (API_DESIGN §3.2) |
| Validation | Done by Pydantic schemas; services check only business rules |
| Unexpected error | Do not catch it in feature code; it reaches the global handler (`500 internal_error`) and Sentry |
| `except` blocks | Only for specific exception types; never `except Exception: pass`; when re-raising, use `raise … from error` |
| External services | Integrations turn provider errors into the project's own exceptions (`LlmUnavailableError`, `StorageUnavailableError`, …); no provider exception type leaks into services |
| Background tasks | A failed task sets `failed` and an `error_code` from API_DESIGN §3.4. Only temporary errors are retried: 3 times, after about 10, 20 and 40 seconds. Temporary is an error class of an integration that extends `TemporaryError` (`app/core/exceptions.py`; timeouts, network, storage, email, push) and a lost database connection. Not retried: validation and business errors, unexpected errors, and our own time limit, because a second long AI run would cost again. A retry is one `WARNING`, a final failure one `ERROR` with the traceback, or one `WARNING` with the traceback when the task names it as expected (`is_expected_failure`, MEMORY D-273, K-135) |
| Messages | Exception messages and `detail` are English and never contain personal data or letter content |

## 8. Logging

What may and may not be logged: **SECURITY §15**. In addition:

| Rule | Detail |
|---|---|
| Logger | `logging.getLogger(__name__)` with the setup from `core/logging.py`; never `print` |
| Format | JSON lines in production, readable text locally; every line has time, level, logger, message, and the request id or task id |
| Values | Pass ids, statuses and counts as structured fields (`extra={"letter_id": …}`), never formatted into messages |
| Levels | `DEBUG` local details · `INFO` important state changes (letter ready, version locked, source indexed) · `WARNING` handled problems (retry, fallback model used, weak retrieval) and the expected failures of MEMORY K-135 · `ERROR` every other failed task or request · `CRITICAL` the app cannot work (database or encryption keys missing) |
| httpx and httpcore | `configure_logging` sets the loggers of httpx and httpcore to `WARNING`, whatever `LOG_LEVEL` says. At `INFO` httpx writes the full address of every request, and an address can hold a user id (storage paths, admin calls to Supabase Auth). At `DEBUG` httpcore writes IP addresses and headers. An integration writes its own line: operation, status and error code, never the address (MEMORY D-212, D-221) |
| pypdf | `configure_logging` sets the logger of pypdf to `CRITICAL`, whatever `LOG_LEVEL` says. Its warnings can repeat values of the file, so text of a letter. Our code says in its own words that a PDF is not allowed (MEMORY D-213) |
| python-multipart | `configure_logging` sets the logger `python_multipart` to `CRITICAL`, whatever `LOG_LEVEL` says. The library reads the forms, and its lines can hold parts of the body, so content of a letter (SECURITY §8) |
| Forbidden | Request bodies, model inputs and outputs, decrypted values, tokens and download tokens, email addresses |

## 9. Database and Migrations

Migration policy and RLS: **DATA_MODEL §8–§9**. In addition:

- Every schema change is an **Alembic migration**; never change the database by hand or from application code.
- Autogenerated migrations are always reviewed and corrected by hand (Alembic misses some changes, e.g. triggers, partial indexes, generated columns, RLS).
- One migration per logical change; file message in snake_case English, e.g. `add_letter_retry_status`.
- Every migration has a working `downgrade`; tests run upgrade → downgrade → upgrade (ARCHITECTURE §9.2).
- A migration never deletes data without an approved task that says so.
- After a model change, DATA_MODEL.md and the ERD are updated (with approval, §1.2) in the same PR.

## 10. Testing

Test levels, tools, scenarios and the test database: **ARCHITECTURE §9**. In addition:

### 10.1 Coverage

| Area | Minimum line coverage | Tool | Effect |
|---|---|---|---|
| Backend (`server_side/app`) | **80 %** | pytest-cov | CI fails below; it counts all test shards together, in the job `backend` (MEMORY D-163) |
| Frontend (`client_side`, without generated files) | **70 %** | Vitest coverage (V8) | CI fails below |

### 10.2 Rules

- New behaviour gets tests in the same PR; a bug fix starts with a test that fails without the fix.
- Test names: **`test_<action>_<result>_when_<condition>`**, e.g. `test_upload_letter_returns_403_when_monthly_limit_reached`, `test_lock_reply_draft_creates_version_two_when_version_one_exists`.
- Frontend test names (Vitest `it(...)` and Playwright `test(...)`) follow the same form and have at most 73 characters; in an `it.each` name or a name built in a loop, the variable part counts as written.
- One behaviour per test; arrange – act – assert, separated by blank lines.
- Shared test data through fixtures and factory functions in `tests/conftest.py` and `tests/factories/`; invented names and addresses only.
- No network access in automated tests except E2E (real Supabase Auth and Storage, Stripe test mode, ARCHITECTURE §9.3).
- Tests do not depend on order or on each other; time-dependent code uses an injected clock, never the real date.
- Every endpoint gets the API test cases listed in ARCHITECTURE §9.2.

### 10.3 Allure

| Rule | Detail |
|---|---|
| Sources | pytest (all backend levels) via `allure-pytest`; the mocked E2E tests and the full-stack tests via `allure-playwright` with the own reporter `client_side/tests/support/allure-reporter.ts` (MEMORY D-167); Vitest and the visual tests use their own report |
| Labels | Every test file sets `feature` = feature name (`letters`, `replies`, `mcp_access`, …; `mcp_server` for `tests/mcp/`; `server` for shared code in `core/`, the app setup and migrations). Every test sets `story` with `allure.dynamic.story(...)` inside the test (MEMORY D-104): the PRD id when one applies (`R-06`), otherwise the document rule that the test checks (`RULES §9`, `SECURITY §15`). Example: `tests/integration/test_migration_round_trip.py` |
| Labels of Playwright | A spec file sets no label itself. `client_side/tests/support/allure-labels.ts` gives each spec file its `feature` (the same names; `web_app` for the shared look and frame of all pages) and its stories: the PRD ids when they apply, otherwise the document rule. A new spec file gets a line there; a unit test fails when a line or a file is missing, or when a story is in no document |
| Parameters | A value that cannot be written as UTF-8 (half of a surrogate pair) stands inside the test, never in `parametrize`, because the report cannot store it; `tests/conftest.py` stops the run before the first test |
| Steps | Longer tests (tasks, E2E) mark their main steps as Allure steps. In Playwright this is `test.step`; no Allure function is used. A step name never holds a typed value |
| Attachments | Only test data that contains no personal data; Playwright adds a screenshot on failure |
| Public results | Everybody can read the artifacts of this repository. The results of Playwright hold only names, labels, `test.step` steps, the first line of an error and screenshots: never a trace, a page snapshot, console output or a step of the browser API. `client_side/tests/support/check-allure-results.mts` searches them in CI before the upload, with counts only; a find fails the job and stops the upload |
| CI | Allure results of each run are uploaded as workflow artifacts, one per test shard; how to make one report of all: ARCHITECTURE §13.3 |

### 10.4 Visual regression

| Rule | Detail |
|---|---|
| What | `client_side/tests/visual/pages.spec.ts` compares the built pages (four widths), the Design System states that built pages show (1440 and 375 px) and the focus states (small clips at 1440 px) with the PNG baselines in `tests/visual/__screenshots__/`, in light and dark, in English and Bengali, with motion off (MEMORY D-309) |
| Browser | Only the browser runs in the official Playwright image `mcr.microsoft.com/playwright:v1.66.1`, pinned by digest (the start command is in `playwright.visual.config.ts`), with host networking on 127.0.0.1:3200; the app and the tests run on the host. Start it before the run and stop it after. Locally and in CI the script `tests/visual/support/start-browser-server.sh` starts it, mounted read only, with the browser switch `--disable-partial-raster`: without it the browser redraws only the changed part of a page, and the edges of that part can differ from load to load (MEMORY D-318). The script stops with an error when it does not find the browser file; never start the browser without the script, and never with `run-server --unsafe`. The image version must equal `@playwright/test` in `package.json`: an update changes both, the version in the script, the CI job `visual` and the config comment, and updates all baselines |
| Run | `npm run test:visual` builds and starts the app on port 3100 like the E2E tests, so the client container is stopped first. CI runs the same in the job `visual` (ARCHITECTURE §13.3) |
| Compare | Threshold 0 (exact colours) and at most 25 changed pixels per screenshot. Since T-439 the header flags are cut by an SVG clip path and the hairline glow has no `opacity` group, which had both changed from load to load (MEMORY D-311): 13 full runs on that code had no failure. Since T-452 the noise from a partial redraw is removed in the test browser (row Browser, MEMORY D-318). A shape that the app itself draws differently from load to load is still made stable in the app. The cap is never raised. Open: `login-light-en-1024` and `language-menu-light-en-1440`, cause not proven (MEMORY K-81) |
| Update a baseline | Only after an approved design change (DESIGN_HANDOFF §9 step 6), or when a basic part is added to a page that already has baselines (row "New screen"). A package updates them once, for all its tasks. Run `npm run test:visual`, check that only the screenshots of the change fail, run `npm run test:visual:update`, compare every changed screenshot with `design.html`, and commit the PNGs in the code commit. A failed screenshot outside the change is a defect, not a new baseline |
| New screen | A new page or state with an approved design adds its case to `pages.spec.ts` and its baselines in the same task. A basic page (SCREENS §2.4) gets no case and no baselines. Baselines that exist today stay, also for S-17: when a basic part changes a page that has them, only the shots of that page are renewed (MEMORY D-320) |

### 10.5 Test depth by risk

The depth of the tests follows the risk of the task (MEMORY D-320):

| Risk | Tasks | Tests |
|---|---|---|
| **High** | Login, sessions, 2FA, payment, uploads, encryption, personal data, admin rights, AI tools; checks of who owns a row or a file; monthly limits and usage counting; deletion and retention; status changes that start or stop costs; the guardrails of AI answers | Tests for each function, and mutation checks: a small wrong change in the app code must make the target test fail on its own assert |
| **Normal: pages** | Every other page | Unit and E2E tests for each function; new tests run first on the old code; no mutation checks; one hand QA per package |
| **Normal: backend** | Every other backend work | Tests for every function and every error path; new tests run first on the old code; no mutation checks |

- Mutation checks only for rules about money, security, personal data, ownership, limits and deletion: one per rule, where a mistake costs the most, usually 20 to 30 for a whole package. More than 30 need a reason in the plan. None for simple limits (the length of a name), plain indexes or output texts. Every rule still gets its normal test with a wrong value (MEMORY D-161).
- Mutations run in separate copies outside the project. The tests that must fail are written down before the run.
- A task that gives a high-risk page only a new look is high risk only for the parts that touch login, 2FA, passwords, personal data or admin logic.
- The tests of a basic page check functions, roles, texts and focus, not the look (SCREENS §2.4).
- No existing test, coverage limit or security check gets weaker (§1.3).

## 11. Git

### 11.1 Branches

- `main` is always deployable and protected: changes only through pull requests with green CI. GitHub enforces this with the branch ruleset `main`: required checks `backend`, `frontend` and `docker` (GitHub Actions), branch up to date with `main`, squash merge only, no force push, no deletion, no bypass (MEMORY D-154).
- If a job in `ci.yml` is renamed, removed or added, the developer changes the required checks of the ruleset before that pull request is merged; otherwise the old name waits forever and blocks every merge (MEMORY D-154). Exception: a job that `backend` or `frontend` needs (`needs` and its result check in `ci.yml`) is covered by this required check and needs no change of the ruleset; a new backend or frontend job is added in both places (MEMORY D-163, D-325). `visual` is not a required check.
- One short-lived branch per task or package: **`<type>/<task id>-<short-description>`**, e.g. `feat/T-012-letter-upload` (task ids from TASKS.md). A package names all its task ids, e.g. `feat/T-454-T-451-footer-and-aurora`.
- The assistant does all Git and GitHub work: creates the branch, commits, pushes, opens the pull request, squash-merges it after the developer's review, checks the merge on GitHub, updates `main` and deletes the branch. **Which of these steps the developer approves by name: §1.2** (MEMORY D-115, D-320).
- Exception: Dependabot opens its own branches (`dependabot/…`) and pull requests; their titles follow §11.2 through the prefixes in `.github/dependabot.yml`. They are reviewed and squash-merged like any other pull request, only with green CI. If a Docker update changes Python, Node.js or uv, the same version in `ci.yml` is changed in the same pull request (MEMORY D-153).

### 11.2 Commits

- **Conventional Commits:** `<type>(<scope>): <summary>`, e.g. `feat(letters): add retry for failed letters`.
- Types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `build`, `perf`.
- Scope: the feature name (`users`, `letters`, `replies`, `knowledge`, `billing`, `notifications`, `admin`, `transactions`, `authorities`), or `server`, `client`, `docs`, `ci`, `docker`.
- Summary: imperative, lowercase start, no period, at most 72 characters, easy English.
- Small commits: one logical change each; every commit builds and passes the pre-commit hooks.

### 11.3 Pre-commit hooks

Managed with the `pre-commit` framework: `ruff check`, `ruff format`, `mypy` (ARCHITECTURE §10), plus a check that blocks `.env` files and large files.

### 11.4 Pull requests

- One task or one package per pull request (§1.1); title in Conventional Commits form.
- Description: what changed, why (the task id, for a package every task id), how it was tested, which documents were updated (with the approval noted), open questions. Numbers that prove something (test counts, measurements) go here, not into MEMORY.md (MEMORY D-320).
- CI must be green before review.
- **Progress view:** a pull request that finishes, adds or cancels a task also builds the view in `docs/TASK.md` again: `uv run python scripts/update_task_progress.py --pull-request <number>` in `server_side/`. A new task always has its Part line (TASKS §1). The CI job `backend` fails when the view does not fit `docs/TASKS.md` (MEMORY D-160).
- The number of a pull request is not known before it exists. Before the push, take the next free number of the repository (issues and pull requests share the numbers). After the creation, check it; only when it differs, correct it with the same command in one small commit.

## 12. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-20 | 0.1 | First draft from developer decisions: AI coding assistant working rules (ask before every docs change, new decision and new dependency; the assistant commits and opens PRs, developer merges), allowed abbreviations, docstrings and comments everywhere in very easy English (Google style, JSDoc), mypy strict, ESLint only for TypeScript, coverage 80 % backend / 70 % frontend, test names `test_<action>_<result>_when_<condition>`, Allure for pytest and Playwright, feature branches with squash merge, Conventional Commits |
| 2026-11-20 | 0.2 | Final review: check commands, CEFR A2–B1 English, no docstrings on test functions, tasks safe to run twice and with ids only, UTC datetimes, Server/Client Component rule, API type generation with openapi-typescript and `export_openapi_schema`; developer confirmed encryption in repositories, one transaction per request, JSON logs, branch names `feat/T-012-…`, TypeScript style |
| 2026-11-20 | 0.3 | Learning flow (§1.1a): explanation before (with plan, wait for OK) and after every task, in Bengali |
| 2026-11-21 | 0.4 | LLM tool calling and MCP (PRD, ARCHITECTURE, DATA_MODEL, SECURITY, RAG, DESIGN): reading list for tools and MCP; ask the developer before any new or changed tool and any MCP addition; `mcp` added to the allowed abbreviations, "stdio" written out in code names (`run_mcp_server_local`, `mcp_local`), `ai_deadline` renamed to `extracted_deadline` in DATA_MODEL and DESIGN; naming pattern for tools; MCP tests in the check command and manual MCP Inspector check; tool-calling loop rule; new §6a AI Tool and MCP Rules; Allure feature labels |
| 2026-11-21 | 0.5 | Final review: new §1.6 configuration of the AI coding assistant (project instructions, permission settings, `.mcp.json`) |
| 2026-11-21 | 0.6 | Learning flow (§1.1a): explanations in easy English instead of Bengali (MEMORY D-100) |
| 2026-11-22 | 0.7 | §1.6: the AI coding assistant's configuration stays local and is not committed (MEMORY D-036) |
| 2026-11-22 | 0.8 | §1, §1.1a, §1.6, §11.1: the coding assistant is called "the AI coding assistant", not by its product name; change log 0.1 and 0.5 reworded (MEMORY D-101) |
| 2026-11-22 | 0.9 | References to the API design document changed to `API_DESIGN.md` and `API_DESIGN §` (MEMORY D-105) |
| 2026-11-23 | 0.10 | §3.2, §3.3, §5: docstrings and JSDoc only where needed (public or exported code), a 1–3 line comment before each logical block, blank lines from `ruff format` (MEMORY D-108) |
| 2026-11-23 | 0.11 | §1.2, §1.3, §11.1: the assistant also merges pull requests and cleans up branches, with the developer's permission before each command (MEMORY D-115) |
| 2026-11-28 | 0.12 | §10.3: feature `server` for shared code and migrations; `story` is the PRD id, otherwise the document rule the test checks; example test file (T-040, MEMORY D-119) |
| 2026-11-29 | 0.13 | §2: exceptions for unexpected problems subclass `Exception`, not `AppException` (T-041, MEMORY D-120) |
| 2026-12-01 | 0.14 | Header: pointer to UI_DESIGN.md and SCREENS.md; §1.1: frontend screens or components read UI_DESIGN.md, SCREENS.md and §5; §5: components from shadcn/ui as described in UI_DESIGN §9 (MEMORY D-130) |
| 2026-12-01 | 0.15 | §2: components copied from shadcn/ui keep the tool's kebab-case file names; `cn` stays as it is (MEMORY D-133, D-134); §5: rule for the shadcn/ui tool: no `init`, `add` with `--dry-run` first, never `--overwrite` (T-048, MEMORY D-135) |
| 2026-12-03 | 0.16 | §1.5: local pip-audit command with the same flags as CI (T-064, MEMORY D-129) |
| 2026-12-03 | 0.17 | §11.1: Dependabot branches and pull requests are the only exception to the branch name rule; a Docker update also changes the version in `ci.yml` (T-068, MEMORY D-153) |
| 2026-12-03 | 0.18 | §11.1: the ruleset `main` enforces green CI (`backend`, `frontend`, `docker`), squash only and no bypass; renaming a CI job needs a ruleset change (T-069, MEMORY D-154) |
| 2026-12-11 | 0.19 | §4.1: the "Dependency injection" row names `core/dependencies.py` for app-wide dependencies and passing a repository module directly (T-085, MEMORY D-186, D-189) |
| 2026-12-15 | 0.20 | §10.2: frontend test names at most 73 characters (T-097, confirmed by the developer on 2026-12-15) |
| 2026-12-19 | 0.21 | §1.5: `npm run test:e2e`; §10.2: Playwright test names (T-427, MEMORY D-158) |
| 2026-12-21 | 0.22 | §1.5: `npm run test:visual`; new §10.4 Visual regression: browser image, run, compare limits, how a task updates a baseline (T-450, MEMORY D-309) |
| 2026-12-21 | 0.23 | §10.4 Compare: the flag and hairline noise fixed in the app (T-439, MEMORY D-311); what remains; a shape that changes from load to load is made stable in the app, not hidden by a higher cap |
| 2026-12-22 | 0.24 | §10.4 Browser: the start script with `--disable-partial-raster`, the same locally and in CI, and why; Compare: the noise from a partial redraw is removed in the test browser, noise of the app itself in the app, the cap is never raised (T-452, MEMORY D-318) |
| 2026-12-22 | 0.25 | Leaner workflow (MEMORY D-320): §1.1 packages, design gaps and new findings; §1.4 test depth, basic pages and packages; §10.4 no baselines for basic pages, when a baseline is renewed; new §10.5 Test depth by risk; §11.1 branch of a package; §11.4 one task or one package per pull request, proof numbers in its text |
| 2026-12-22 | 0.26 | Open points of MEMORY D-320 settled: §1.2, §11.1 a prompt approves its own steps up to its stop point, and what still needs a named approval; §10.5 longer high-risk list, normal backend work without mutation checks, new look on a high-risk page |
| 2026-12-22 | 0.27 | §1.1a: no waiting for an OK before the code, as in §1.2; both explanations stay. §1.5: a full E2E run uses the default number of workers, with no other test suite beside it |
| 2026-12-23 | 0.28 | §11.1: a job that `frontend` needs is covered by this required check and needs no change of the ruleset (MEMORY D-325) |
| 2026-12-23 | 0.29 | §4.4: a task returns nothing or only ids; §4.5: the Beat schedule uses Berlin time, no daily job between 02:00 and 03:00 (T-124, T-125, MEMORY D-272) |
| 2026-12-23 | 0.30 | §11.4: every pull request that finishes, adds or cancels a task builds the progress view `docs/TASK.md` again, and how its number is set; §1.3, §1.4, §1.5: the view is a generated file with its own check command; §1.5, §4.6: mypy also covers `server_side/scripts` (MEMORY D-160) |
| 2026-12-23 | 0.31 | §4.2: a background task has several transactions; §4.4: `create_background_task`, the start count, calls outside our database, no results in Redis; §7: which errors of a task are retried (T-126, T-127, MEMORY D-273) |
| 2026-12-23 | 0.32 | §4.4: stuck background work is sent again, and what a feature needs to take part (T-389, MEMORY D-274) |
| 2026-12-23 | 0.33 | §8: the logger of httpx stays at `WARNING`, because it writes full addresses (T-130, MEMORY D-212) |
| 2026-12-23 | 0.34 | §8: the logger of pypdf is off, because its warnings can repeat content of a file (T-133, MEMORY D-213) |
| 2026-12-23 | 0.35 | §4.3: the malware scan is an async network call and needs no thread (T-138, MEMORY D-214) |
| 2026-12-24 | 0.36 | §6: the Celery task takes the tools of a step from the registry, no service imports it; §6a: what a handler gets from `run_tool`, mistakes in our code are raised, the mark stands in the definition, how a tool is added (T-163, T-164, MEMORY D-076) |
| 2026-12-24 | 0.37 | §8: the logger of httpcore stays at `WARNING` too, because at `DEBUG` it writes IP addresses and headers (T-175, MEMORY D-221) |
| 2026-12-24 | 0.38 | §10.3: a value that cannot be written as UTF-8 is never a test parameter; `tests/conftest.py` stops the run (T-179) |
| 2026-12-25 | 0.39 | §1.5: which checks run before every commit, once per package and at the reviewer; §10.5: which rules get a mutation check, and how many (MEMORY D-161) |
| 2026-12-25 | 0.40 | §4.2: the letter upload has more than one transaction; §4.4: `process_letter` is a plain task until T-219; §8: the logger of python-multipart is off (T-215, T-216, MEMORY D-225) |
| 2026-12-26 | 0.41 | §6: the search tool saves its tokens in a transaction of its own, the one exception; §6a: a handler gets the `ToolResources` in place of the database session (T-198, T-223, MEMORY D-333) |
| 2026-12-26 | 0.42 | §6: the temperature of a step is a named constant and no setting (T-221, MEMORY D-334) |
| 2026-12-27 | 0.43 | §6: the recorder of the tool-calling loop is the second exception, and every token row says whether its counts are complete (T-165, T-166, MEMORY D-343) |
| 2026-12-28 | 0.44 | §10.4: Playwright image v1.66.1 (MEMORY D-162) |
| 2026-12-28 | 0.45 | §10.1, §10.3: coverage and Allure results of the backend test shards; §11.1: `backend` covers the jobs that it needs, like `frontend` (MEMORY D-163) |
| 2026-12-28 | 0.46 | §4.1: the names in the users list are the only encrypted columns in an admin query (T-327, MEMORY D-370) |
| 2026-12-30 | 0.47 | §5: the oldest browsers for the app code (T-464, MEMORY D-355) |
| 2026-12-30 | 0.48 | §1.5: `npm run test:full-stack` (T-358, MEMORY D-166) |
| 2026-12-31 | 0.49 | §10.3: Allure for the Playwright tests: labels from one table, `test.step` as step, what the public results may hold (T-359, MEMORY D-167) |
| 2027-01-01 | 0.50 | §7, §8: an expected failure is a `WARNING`, every other final failure stays an `ERROR` (MEMORY K-135) |
| 2027-01-02 | 0.51 | §4.4, §4.5: a planned job runs every hour or more often and takes everything that is due (T-469, MEMORY D-284) |
