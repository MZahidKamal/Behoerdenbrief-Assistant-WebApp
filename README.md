# Behördenbrief Assistant (Web App)

A web app that helps Bengali-speaking people in Germany understand official
letters from German authorities and write a correct German reply.

## Repository layout

- `client_side/` — Next.js frontend (PWA)
- `server_side/` — FastAPI backend and Celery worker
- `docs/` — all project documents
- `supabase/` — settings of the local Supabase (`config.toml`)

## Local development

Development and tests use a local Supabase in Docker: Postgres with pgvector,
Auth, Storage and Mailpit (MEMORY D-039). The full start steps are in
ARCHITECTURE §12.4.

### Once per computer

1. Install Docker Desktop, uv and Node.js. Smart App Control blocks some
   Python packages; it is off during development (MEMORY D-118).
2. Install the Supabase CLI with Scoop (tested with version **3.4.0**; CI uses
   the same version):

   ```powershell
   scoop install supabase
   supabase --version
   ```

3. Block network access to the local Supabase ports. The Supabase CLI
   publishes its ports on all network interfaces, and the local passwords and
   keys are public default values. Run this once in an **administrator**
   PowerShell:

   ```powershell
   New-NetFirewallRule -DisplayName "Block local Supabase ports from network" -Direction Inbound -Protocol TCP -LocalPort 54320-54329 -Action Block
   ```

   Do not open the Docker daemon on `tcp://localhost:2375`; Supabase Analytics
   is switched off, so it is not needed.

4. Create the test database (TestDB) for the automated tests. The local
   Supabase must be running (`supabase start`):

   ```powershell
   docker exec supabase_db_bbaw_supabase_container psql -U postgres -c "CREATE DATABASE behoerdenbrief_assistant_webapp_testdb;"
   ```

   - `supabase stop` keeps the TestDB.
   - `supabase db reset` **deletes** the TestDB (tested with Supabase CLI
     3.4.0): it builds the database server again with only `postgres`.
   - `supabase stop --no-backup` **deletes** all local data volumes, so the
     TestDB is gone too.
   - After either of these two commands, run the command above again.

   The four storage buckets are defined in `supabase/config.toml` (MEMORY
   D-212). A new local Supabase gets them by itself at the first
   `supabase start`. A local Supabase from before needs this command once,
   from the repository root and while it is running. It deletes nothing:

   ```powershell
   supabase seed buckets
   ```

5. Add a local encryption key and four local hash keys to `server_side/.env`.
   The app does not start without them (MEMORY D-121, D-124, D-181, D-196,
   D-382). In `server_side/`, make a new random key:

   ```powershell
   uv run python -c "import base64, secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
   ```

   Then set `ENCRYPTION_KEYS=1:<the printed key>` and
   `ENCRYPTION_KEY_CURRENT_VERSION=1`. Run the command a second time and set
   `IDENTITY_HASH_KEY=<the second printed key>`. Run it a third time and set
   `RATE_LIMIT_IP_HASH_KEY=<the third printed key>`. Run it a fourth time and
   set `REACTIVATION_CODE_HASH_KEY=<the fourth printed key>`. Run it a fifth
   time and set `CASE_REFERENCE_HASH_KEY=<the fifth printed key>`. The five
   keys must be different, or the app does not start. These keys are only for
   your computer; production gets its own new keys (T-375).

6. Add the four Supabase settings to `server_side/.env`. The app does not
   start without them (MEMORY D-176, D-183):

   - `SUPABASE_URL=http://127.0.0.1:54321` when the API runs directly on
     Windows, or `SUPABASE_URL=http://host.docker.internal:54321` when it
     runs in Docker (MEMORY K-39).
   - `SUPABASE_JWT_ISSUER=http://127.0.0.1:54321/auth/v1`, always this value
     locally, also in Docker (MEMORY D-176).
   - `SUPABASE_SECRET_KEY=<the "Secret key" from supabase status>`. It must
     start with `sb_secret_`. Only the backend uses it, for the admin Auth calls
     and the file storage.
   - `SUPABASE_PUBLISHABLE_KEY=<the "Publishable key" from supabase status>`.
     It must start with `sb_publishable_`. The API uses it for the public Auth
     calls (sign-up, code check, new code, reset email, logout).

   Run `supabase status` to see both keys. Never put the secret key in
   `client_side/` or in Git.

7. Add the Redis settings to `server_side/.env`. The app does not start
   without `REDIS_URL` (MEMORY D-180):

   - `REDIS_URL=redis://127.0.0.1:6379/0` when the API runs directly on
     Windows, or `REDIS_URL=redis://redis:6379/0` when it runs in Docker (the
     Compose service is called `redis`).
   - `TASK_QUEUE_REDIS_URL=redis://127.0.0.1:6379/1` and
     `TASK_RESULT_REDIS_URL=redis://127.0.0.1:6379/2` when the API runs
     directly on Windows, or the same with the host `redis` in Docker (the
     worker always runs in Docker). Celery's task queue and results use
     databases 1 and 2, apart from the rate limits on database 0. Never set
     `CELERY_BROKER_URL`, `CELERY_BROKER_READ_URL`, `CELERY_BROKER_WRITE_URL`
     or `CELERY_RESULT_BACKEND`: the app refuses to start with them
     (MEMORY D-270).
   - `TEST_REDIS_URL=redis://127.0.0.1:6379/15`, always this form locally. Only
     the tests use it, and they run on Windows. The database number in the
     path must be 1 to 15 and must not be the one of `REDIS_URL`: the tests
     empty this database before each test, so never use database 0, which the
     app uses.

   Start Redis with `docker compose up -d redis` before you run the tests,
   and stop it with `docker compose stop redis`.

8. Set the polling interval in `client_side/.env.local` (copy
   `client_side/.env.example` when the file does not exist yet):
   `NEXT_PUBLIC_POLL_INTERVAL_MS=3000`. It must be a whole number from 1000 to
   60000. The pages that show background work need it: `/letters`, `/profile`
   and `/admin/sources` (MEMORY D-147). `npm run dev` checks this value and the
   other required `NEXT_PUBLIC_*` values when it starts. It stops with the names
   of all missing or wrong ones (MEMORY D-372). After a change, start
   `npm run dev` again, or run `docker compose up -d client`.

9. Optional, only for push messages. Create a key pair once:

   ```powershell
   uv run --directory server_side python -m app.command_line create_vapid_keys
   ```

   The command prints the pair and saves nothing. The private key is a secret:
   run it only in your own terminal and never share the output. Then:

   - `server_side/.env`: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and
     `VAPID_SUBJECT`, your contact in the form `mailto:name@example.com`. Set all
     three or none. With only one or two of them, or with a pair that does not
     fit, the app does not start.
   - `client_side/.env.local`: `NEXT_PUBLIC_VAPID_PUBLIC_KEY`, the same public
     key.

   Without these keys everything else works, and push is off (MEMORY D-377).

### Every day

```powershell
supabase start   # from the repository root; prints the local URLs and keys
supabase stop    # stops the containers; the data stays
```

| Service | Address on this computer | Address inside our containers |
|---|---|---|
| API (Auth, Storage) | `http://127.0.0.1:54321` | `http://host.docker.internal:54321` |
| Database | `127.0.0.1:54322` | `host.docker.internal:54322` |
| Studio (database web page) | `http://127.0.0.1:54323` | — |
| Mailpit (all local emails) | `http://127.0.0.1:54324` | — |

Then start our own services with `docker compose up --build`:

| Service | Address |
|---|---|
| Web app | `http://localhost:3000` |
| API docs | `http://127.0.0.1:8000/docs` |

The web app container checks the files every second, so a saved change
appears after 1–2 seconds (MEMORY D-126). After a change in
`client_side/package.json`, start with `docker compose up --build -V`.

The background worker (Celery) and the scheduler (Celery Beat) start with the
other services and have no address. `docker compose logs worker beat` shows what
they do. They do not reload changed code. After a change of backend code, run
`docker compose restart worker beat` (MEMORY D-272). When the scheduler ends or
hangs, Docker starts it again by itself (MEMORY D-284).

After a pull that brings a new migration, run
`docker compose exec server alembic upgrade head`. No service does this by
itself, so without it the code can expect a table that does not exist yet.

New features can also need the start data:
`docker compose exec server python -m app.command_line seed_initial_data` adds
only what is missing, for example the free trial plan. An account that completed
its profile without a trial plan has no trial and is read-only. This command
gives all such accounts a trial that starts now:
`docker compose exec server python -m app.command_line start_missing_trials`.
It prints only how many trials it started, and a second run changes nothing
(MEMORY D-224).

After a change of the chunk sizes or of the embedding model, all knowledge
sources must be indexed again:
`docker compose exec server python -m app.command_line reindex_all_sources`.
**This embeds every source again and costs money** with a real provider. It
asks no question and prints only numbers; the worker starts about 15 to 20
minutes later (RAG §10, MEMORY D-331). **Do not use it on a live system before
letters have their own worker or queue:** up to 100 sources stand in the queue
before the next letter (TASKS T-219, MEMORY K-98).

The malware scanner starts with the other services too (MEMORY D-214).
`clamav-updater` downloads the virus signatures (about 110 MB) at the first
start and keeps them in a volume; `clamav` waits for them and then scans files
for the worker. With a slow connection the first start can take some minutes.
Until then scans are "unavailable", and everything else works. `clamav` needs
about 1 GB of memory all the time, and `clamav-updater` up to 850 MB while it
tests new signatures. Give Docker enough memory, or start without the scanner:
`docker compose up redis server worker beat client`.

### Full-stack tests

These tests use the real API, worker, database, login and emails, without mocks
(ARCHITECTURE §9.3). They have their own containers beside the development
stack. They use the same local Supabase, but they delete only their own test
users. From the repository root:

1. Start Supabase first: `supabase start`. The database must have the newest
   tables (`docker compose exec server alembic upgrade head`) and the start data
   (`docker compose exec server python -m app.command_line seed_initial_data`).
   Without an active trial plan the run stops; it adds no plan itself.
2. Start the test stack. Compose reads only the two Supabase keys from
   `server_side/.env`:

   ```powershell
   docker compose --env-file server_side/.env -f docker-compose.full-stack-tests.yml up --build --detach --wait
   ```

3. Run the tests. They build the web app on port 3100, and the build reads the
   publishable key from `client_side/.env.local`. They do not build the backend:
   after a change of backend code or packages, run step 2 again. The run stops
   when the containers have other code than your computer, but it cannot see
   changed packages (`uv.lock`):

   ```powershell
   npm --prefix client_side run test:full-stack
   ```

4. Stop the test stack:

   ```powershell
   docker compose --env-file server_side/.env -f docker-compose.full-stack-tests.yml down
   ```

Never run `docker compose config` with this file: it prints both keys. A trace
of a failed test in `client_side/test-results/` holds a session token of a test
user, so never share it.

### Test reports

The mocked E2E tests and the full-stack tests write Allure results to
`client_side/allure-results/e2e` and `client_side/allure-results/full-stack`.
With the Allure command-line tool:

```powershell
allure serve client_side/allure-results/e2e
```

CI keeps the results of each shard for 14 days. This makes one report of all
E2E shards of a run (more in ARCHITECTURE §13.3):

```powershell
gh run download <run id> --pattern "e2e-allure-results-*" --dir e2e-allure-shards
allure serve (Get-ChildItem e2e-allure-shards -Directory).FullName
```

## Documents

- [PRD](docs/PRD.md) — what we build and why
- [ARCHITECTURE](docs/ARCHITECTURE.md) — system structure and tech stack
- [API_DESIGN](docs/API_DESIGN.md) — API design
- [DATA_MODEL](docs/DATA_MODEL.md) — tables and business rules
- [SECURITY](docs/SECURITY.md) — data protection and security rules
- [RAG](docs/RAG.md) — knowledge ingestion, retrieval and prompts
- [UI_DESIGN](docs/UI_DESIGN.md) — look and feel, colours, components, accessibility
- [SCREENS](docs/SCREENS.md) — every screen: route, content, states and wireframe
- [DESIGN_HANDOFF](docs/DESIGN_HANDOFF.md) — handoff to the design team: rules, page status, output format
- [RULES](docs/RULES.md) — development rules
- [TASKS](docs/TASKS.md) — build plan
- [TASK](docs/TASK.md) — progress view of all tasks, built from TASKS
- [MEMORY](docs/MEMORY.md) — decisions and open checks
