# Security

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.98
**Status:** Draft
**Last updated:** 2027-01-02

> This document answers **how data and the system are kept safe**.
> Product rules: PRD.md · Components, flows and configuration names: ARCHITECTURE.md · Tables, encrypted columns, RLS and retention columns: DATA_MODEL.md
> Every rule here is a requirement for the code. Items marked **(verify)** must be checked against current provider documentation or by a lawyer before launch.

---

## 1. Principles

1. **Least data:** collect, send and keep only what a feature needs.
2. **Encrypted by default:** every piece of letter content and personal data is encrypted by the backend before it is stored, in the database and in file storage.
3. **Nobody but the user sees letter content:** not the admin, not support, not the developer through dashboards (PRD AD-10).
4. **Untrusted input:** uploaded files, letter text, chat messages, crawled web pages, tool requests from the model and requests from MCP clients are treated as hostile.
5. **Deny by default:** every API route requires authentication unless it is listed as public (§4.4); every database table blocks public access (DATA_MODEL §8).
6. **Secrets never in code:** no secret in Git, logs, error reports or the frontend.
7. **Tools act only inside the caller's scope:** an AI tool can reach only what the backend allows for the current step; the MCP server reaches only public official information (§10a).

## 2. Sensitive Data

| Class | Data | Where (DATA_MODEL) | Protection |
|---|---|---|---|
| **Letter content** (highest) | Uploaded images and PDFs, extracted text, recipient address, explanation, Bengali preview, chat, German letter text and PDFs, data exports | `letters`, `letter_pages`, `letter_explanations`, `reply_*`, file storage | Application encryption (§5) of columns **and files**; owner-only access; never in logs, never to admin |
| **Personal data** | First and last name, date of birth, address, email; from the user's letters: reference numbers, receiver, and contact details of authority staff (officer name, phone, email) | `users`, `letter_header_versions`, `user_authority_cases`, `case_reference_numbers`, `case_contact_versions` | Application encryption (email excepted, needed for login and lookup); owner-only; admin sees only customer number, email and name (AD-08) |
| **Identity hash** | HMAC of normalised name + date of birth | `users.identity_hash` | Keyed HMAC (§5.4); not reversible without the key |
| **Billing data** | Stripe customer/subscription ids, payment method type, invoices | `users`, `subscriptions`, `invoices` | No card or bank data stored (§14); admin read-only |
| **Operational data** | Transactions, token usage, tool-call log, audit log, push endpoints | `transactions`, `token_usages`, `llm_tool_calls`, `admin_audit_logs`, `push_subscriptions` | No letter content, tool input or tool result inside; the address and the keys of a push subscription are as good as secrets: never in an answer, a data export, an error or a log (MEMORY D-377) |
| **MCP access tokens** | Tokens of external partners | `mcp_access_tokens` | Only the SHA-256 hash stored; the token is shown once (§10a) |
| **Public data** | Official knowledge sources and chunks | `knowledge_*` | Not personal; integrity protected by admin-only write access |

**Special categories:** letters from health insurers (TK, AOK) and social authorities can contain **health data and social data** (DSGVO Art. 9). The whole product treats letter content as special-category data (§16.2).

## 3. Access Rules

| Who | Letter content and personal data | Operational and billing data | Configuration (authorities, sources, plans, settings) |
|---|---|---|---|
| **User** | Own data only (read, create, delete, export) | Own transactions, plan, invoices | Active authorities (read) |
| **Admin** (role + 2FA) | **Never**; only customer number, email, name in the user overview | Read-only overviews. Every admin view of personal data or of invoices writes an audit entry in the same transaction; today these are the lists of users and of invoices. Two lists write none: transactions, because they show only number, authority, status, times and token counts, without a user; and the audit log, because it shows only the actions of admins with the customer number of the admin | Create, update, delete; audit-logged |
| **Backend API and worker** | Decrypt only for the owning user's request or the owning user's background task | Read/write | Read/write |
| **Developer** (production) | No routine access; database and storage contain only encrypted content; production secrets only in hosting settings | Through admin panel or monitoring | Through admin panel and seed file |
| **MCP client** (valid MCP access token) | **Never** | None | Public official information only: active authorities, their sources and knowledge chunks (§10a) |
| **Anyone else** | None | None | None |

Rules for the code:

- Every query for user-owned rows filters by the authenticated user id inside the service layer; a row of another user returns **404**, never 403 (no information leak).
- Admin routes use `require_admin_role` (role `admin` **and** MFA level `aal2`).
- Admin endpoints never select encrypted letter, chat or reply columns, and never decrypt them.
- Background tasks receive ids, never decrypted content, as arguments (task arguments are stored in Redis).

## 4. Authentication and Sessions

### 4.1 Accounts

| Rule | Value |
|---|---|
| Provider | Supabase Auth |
| Password | At least **12 characters** (Supabase Auth setting); leaked passwords are rejected by the backend with a Have I Been Pwned range check: only the first 5 characters of the SHA-1 hash leave the server (k-anonymity); if the service fails or takes longer than 3 seconds, the password is allowed and a warning without password data is logged. Every new password goes through the backend: registration and `POST /me/password` (MEMORY D-170) |
| Email verification | 6-digit code before the account is usable (ARCHITECTURE §7.8) |
| Duplicate check | Through the backend only (ARCHITECTURE §7.8); responses never reveal another account's email |
| Password reset | Supabase Auth reset by email, sent only for a `verified` or `active` account; the same general response whether the email exists or not (MEMORY D-193) |
| Login errors | One general message ("email or password is wrong"); never reveals whether an account exists |
| 2FA | Optional for users (TOTP); **mandatory for admin**. Once a user has turned it on, the API requires it on every endpoint that needs a login (§4.2, MEMORY D-211). There are no recovery codes (MEMORY K-92) |
| Brute force | Rate limits on login, registration, code entry and reset (§11) plus Supabase's own limits |

### 4.2 Sessions

| Role | Session lifetime | Notes |
|---|---|---|
| User | **30 days** after the login | Access tokens are short-lived (Supabase default). The backend enforces the 30 days from the token's authentication time: 30 days or more → `401 session_expired`, and the Supabase session is revoked (MEMORY D-170) |
| Admin | **8 hours** | After 8 hours the admin must log in again with 2FA |

- Logout ends the session of this browser only (scope `local`), always through one function (`lib/browser-logout.ts`). At the click the content of the user leaves the page, and the app deletes its caches and chosen files, whatever the token and the network do. At most 3 seconds later the session has left the browser and the login page loads. In this time Supabase refreshes an old access token when it has to, removes the session and sends the logout request; the request makes the server end the session, so its refresh token no longer works. When Supabase is not ready in time, the app removes the session itself. After the end of a session the page saves no new one (`lib/session-storage.ts`), so a late answer cannot bring a session back. Other tabs notice the end too, and go to the login page. When the browser refuses the removal, the page says that the logout failed, and works again (MEMORY D-351, D-355).
- A logout also ends the push messages on this device, without waiting for it (§14a, MEMORY D-379).
- Known limit: the app does not repeat a logout request that fails and stores nothing for later. Without a working connection the session is gone from the browser, but on the server it stays until its limit (30 days, admins 8 hours). The same can happen on a device with a wrong clock, because the server may then refuse the logout request. It also happens when the access token had expired and its refresh did not end within the 3 seconds: then no logout request can be sent (MEMORY D-355).
- Time limit: each request of the browser to Supabase Auth ends after 10 seconds, with its whole answer (`lib/auth-request.ts`). An answer after that is thrown away, so a late login logs nobody in. A refresh that was cut off, or that got `408`, `425`, `429` or a `4xx` without a JSON object, does not end the session: it stays in the browser, and only a missing session or a clear refusal of Supabase Auth ends it. No API request that needs a login is sent without a token (`lib/fresh-access-token.ts`). When the answer to a refresh got lost, the browser can send its old refresh token again: Supabase accepts the token directly before the active one, and gives the active one (MEMORY D-356).
- Account deletion revokes all sessions and then disables the user in Supabase Auth. Both come after the commit, and from the commit on the API refuses every request of the account. If Supabase Auth is down, a job disables the user later; `users.login_disabled_at` says when it was done. The job locks the row of the user, so it never works against a reactivation. An admin cannot delete the own account (`403`), so the app never loses its last admin by a click (MEMORY D-373). A new password (`POST /me/password`) revokes all other sessions; the current one stays (MEMORY D-194).
- Account deletion and a new password require a login within the last 5 minutes (password entered again, API_DESIGN §2.4); the time is the `timestamp` of the `password` entry in the token's `amr` claim (MEMORY D-172). For a new password, an `otp` entry under 5 minutes old also counts, because the password reset link gives only an `otp` entry (MEMORY D-194).
- Second factor: a user with a verified factor needs an `aal2` session. For a token that is not `aal2`, `get_current_user` asks `auth.mfa_factors` in the same database, after the account check (§4.3) and before the last activity is written. A verified factor of any type → `403 mfa_required` and one INFO line with a fixed reason, without user id, session id or token. If the query fails, the request fails; it never counts as "no 2FA". This holds also for the session of a password reset link, so the reset page asks for the code before the new password. Row level security of this table would hide the factors without an error, so the same statement checks `row_security_active`: when it is active for the database role of the app, the request fails too, with one ERROR line without personal data. The role needs `SELECT` on the table and must bypass its row level security (MEMORY D-211).
- When a factor is verified, Supabase Auth ends the other `aal1` sessions of the user. Their access tokens stay valid until they expire; the check above refuses them (MEMORY D-211).
- Supabase Auth on the Free plan has no session time-box, so refresh tokens do not expire on their own (MEMORY D-170). The backend enforces both limits from the token's authentication time: 30 days for users, 8 hours for admins. The authentication time is the smallest timestamp in the `amr` claim (the session start); a token refresh and the TOTP step do not change it (T-071, MEMORY D-172, K-04).
- The browser keeps the Supabase session (access and refresh token) in `localStorage`, under the default key of supabase-js (`lib/supabase.ts` sets this key itself, and a test compares it with the library). A script that runs through an XSS bug could read it; protection: React escaping and no `dangerouslySetInnerHTML` (§12), and the frontend CSP (T-370). Logout removes the session from the browser (MEMORY D-145).

### 4.3 Token verification

- Every request: verify the Supabase JWT signature with the public keys from the project's JWKS endpoint (`<SUPABASE_URL>/auth/v1/.well-known/jwks.json`), and check expiry and audience, in `core/security.py`; read user id, role, MFA level (`aal`) and authentication time (`amr`, MEMORY D-172). The keys are kept in memory for at most 10 minutes, and fetching them must not block the event loop (RULES §4.3) (MEMORY D-053, D-176).
- Only `alg` ES256 is accepted. The token header must have a `kid` (a non-empty text); the key with that `kid` checks the signature. Only public EC P-256 keys are used; a key with another `alg`, or a `use` other than `sig`, is skipped.
- Required claims: `exp`, `sub`, `aud` and `iss`. `aud` must be `authenticated`, and `iss` must be exactly `SUPABASE_JWT_ISSUER` (ARCHITECTURE §11.1). `exp` is checked with the injected clock, without leeway. `role` must be `authenticated`, `is_anonymous` must be `false`, `aal` must be `aal1` or `aal2`, `sub` and `session_id` must be UUIDs, and `amr` must be a non-empty list with at most one `password` entry.
- Key fetch: timeout 3 seconds, no retry. An unknown `kid` starts a new fetch at most once every 30 seconds; if that fetch fails, the keys that are still fresh stay in use. After a failed fetch, the next fetch waits 30 seconds. Keys older than 10 minutes are never used. If no usable keys are available: `503 service_unavailable`.
- Errors: an invalid token gets `401 invalid_token`. The client gets only the general title as `detail` ("Invalid or expired token", "Service unavailable"), never which check failed. The reason goes only into the log: one INFO line for each refused token, without the token or a claim value (RULES §8); a failed fetch writes one WARNING line with the error type.
- Session check: after the token check and the general limit per user (§11), and before the account is read, `get_current_user` compares the session start (the smallest `amr` time, MEMORY D-172) with the injected clock. A session of 30 days or more (`USER_SESSION_LIFETIME` in `core/security.py`) gets `401 session_expired` with `WWW-Authenticate: Bearer`, also for a deleted account, and the Supabase session of this token is ended (`current_session`). One INFO line with a fixed reason, without user id, session id or token; if ending the session fails, the answer stays the same and one WARNING line has only the error type (MEMORY D-184).
- Account check: after the token check, `get_current_user` loads the `users` row with the token's user id (`sub`). No row, or status `registered` → `401 invalid_token`; `deleted` or `purged` → `403 account_deleted`; only `verified` and `active` pass, and a new status is refused until a task allows it. Both `401` answers send `WWW-Authenticate: Bearer`. Each refused account writes one INFO line with a fixed reason, without user id, session id, email or token (RULES §8) (MEMORY D-177).
- The role is taken from the backend's `users.role`, not from client-provided data.

### 4.4 Public endpoints (no login)

Registration, verification code, password reset, reactivation request, `/health`, the Stripe webhook (Stripe signature instead, §14), the file download endpoint (one-time download token instead, §7), the MCP endpoint `/mcp` (MCP access token instead of a user login, §10a), and legal pages. All other endpoints require a valid token. Endpoint list and access levels: API_DESIGN §2, §4.

## 5. Encryption

### 5.1 In transit

- HTTPS (TLS) only for frontend, API, Supabase, Redis, LLM, Stripe and Mailjet connections; HTTP redirects to HTTPS.
- HSTS enabled on frontend and API (§12).
- Database connections require TLS.

### 5.2 At rest (application level)

| Item | Rule |
|---|---|
| Algorithm | **AES-256-GCM** (Python `cryptography` library) |
| Key | 256-bit random key per key version; stored only in `ENCRYPTION_KEYS` (Render secret), never in the database or Git |
| Nonce | 96-bit random nonce, new for every encryption |
| Associated data | `table name + column name + row id`, so an encrypted value cannot be copied to another row or column |
| Stored format | `key version (1 byte) + nonce (12 bytes) + ciphertext + authentication tag (16 bytes)` |
| Columns | All `*_encrypted` columns (DATA_MODEL §1) |
| Files | Every letter page, reply PDF and data export is encrypted the same way **before** upload to storage; associated data = bucket and storage path, so a file copied to another path or bucket cannot be opened (MEMORY D-122) |
| Code location | One helper module `core/encryption.py`; no other code calls the crypto library |
| Failure | A value that fails authentication is never shown; the error is logged with the row id only |

Provider disk encryption (Supabase and Render, both confirmed on 2026-12-31, MEMORY K-09) is an additional layer, not a replacement.

### 5.3 Key rotation

1. First deploy: add the new key to `ENCRYPTION_KEYS` of the server and the worker. `ENCRYPTION_KEY_CURRENT_VERSION` stays as it is. Wait until no old process runs any more. Server and worker start one after the other, and a process without the new key could not read what the other one writes with it.
2. Second deploy: set `ENCRYPTION_KEY_CURRENT_VERSION` to the new key. New writes use the new key; old values stay readable. Wait again until no old process runs, and note this time: it is the last moment at which something was written with the old key.
3. Run `start_reencryption`; the `reencrypt_with_current_key` task rewrites all columns and files in batches (ARCHITECTURE §4.3, MEMORY D-374). In a table whose content may never change (`letter_header_versions`, `case_reference_numbers`, `case_contact_versions`), a trigger allows this update only when the key version in the first byte is different, the length is the same and no other column changes; the task compares the content itself before it writes (DATA_MODEL §3.5, MEMORY D-334).
   - A locked reply document changes its text and its PDF together, in one `UPDATE` (DATA_MODEL §5, MEMORY D-336). The database cannot see the key of a file, but it sees the key of the text. So its trigger accepts a new PDF path only together with a new key of the text, and only in the same folder.
   - The order for every file (letter pages and reply PDFs): save the new path in `pending_file_deletions`; upload the file with the new key to this path; read both files back and compare them; then, in one transaction, change the row (only when its old path is still there), take the new path off the list and put the old path on it. A crash then leaves at most one file too many, and the cleanup job deletes it. There is never a row without its file.
   - The old file stays for one hour (`pending_file_deletions.not_before`), because a download token or a running task can still hold its path.
   - No log line shows a key, a path or a content: only table, column, row id, key version and counts.
4. Read the last log line of the task, "The change to the current encryption key is finished". Remove the old key only when all of this is true:
   - `old_key_can_be_removed` is `yes`. This means zero old and zero unreadable values and files. With `no`, solve the cause and run the command again.
   - `DATA_EXPORT_RETENTION_DAYS` plus one day have passed since the time of step 2. Files of data exports are not re-encrypted, because they are deleted after this time.
   - The command ran after the time of step 2. When in doubt, run it once more; a second run changes nothing.

The way back to the key before is the same process: every value and file with another version than the current one counts as old, also a higher one (MEMORY D-376).

Rotate immediately if a key may have leaked; otherwise review yearly.

### 5.4 Identity hash

- `HMAC-SHA256(IDENTITY_HASH_KEY, normalised first name | last name | date of birth)`.
- Separate key from the encryption keys, and never equal to one of them. The key is permanent and never rotated: after a purge only the hash is left, so it cannot be computed again with a new key (MEMORY D-124). The only exception is a leaked key: then a new key is set at once, the hashes of all accounts that still have identity data are computed again from the encrypted values (planned command, never automatic), and purged people could get a second trial. Each environment has its own key; the production key is backed up in a password manager.
- **False match:** a second real person with the same name and date of birth can register only with a permission of the developer (`allow_shared_identity`, ARCHITECTURE §7.8, MEMORY D-375). It is for one email, one time and 14 days. The account gets the same hash and a random `identity_distinguisher`, so the formula and all stored hashes stay as they are. Every other person with this hash stays blocked.
- The developer checks the case outside the app and never tells the person anything about the other account, also not that it exists. A wrong permission gives one more free trial, but no access to the other account.
- The `409` answer is the same with and without a permission. The command and the log show no email, name or date of birth.

### 5.5 Reactivation code hash

- `HMAC-SHA256(REACTIVATION_CODE_HASH_KEY, reactivation:<user_id>:<code>)`, stored in `reactivation_codes.code_hash`; the code itself is never stored (MEMORY D-195, D-196).
- The user id binds a code to its account, and the prefix keeps the text apart from other HMAC uses. Separate key, never equal to `IDENTITY_HASH_KEY`, `RATE_LIMIT_IP_HASH_KEY` or an encryption key. A code lives only 15 minutes, so the key can be replaced at any time; codes still open then stop working, and the user asks for a new one.

### 5.6 Case reference hash

- `HMAC-SHA256(CASE_REFERENCE_HASH_KEY, case-reference:<user_id>:<authority_id>:<normalised value>)`, stored in `user_authority_cases.case_reference_lookup_hash` as 64 lowercase hexadecimal characters; the value itself is stored only encrypted (`user_authority_cases`, `case_reference_numbers`).
- Normalised, in this order: Unicode NFC, all white space removed (also inside the value, and also no-break spaces), upper case. Every other character stays, because "12/345" and "12345" can be two cases. A value with only white space is refused. The one function is `build_case_reference_lookup_hash` in `core/encryption.py`; a change of it makes the stored cases unfindable (MEMORY D-382).
- Separate key, never equal to `IDENTITY_HASH_KEY`, `RATE_LIMIT_IP_HASH_KEY`, `REACTIVATION_CODE_HASH_KEY` or an encryption key. A new key needs a planned command that computes every hash again from the decrypted `user_authority_cases.case_reference_value_encrypted` (never automatic); without it, new letters do not find their old cases.

## 6. Database

- Table structure, RLS deny-all policies, revoked privileges and append-only triggers: **DATA_MODEL §5 and §8** (not repeated here).
- The backend database role is used only by API, worker and CI migrations; its password is only in `DATABASE_URL` secrets.
- Production database access for people: only the developer, only through the Supabase dashboard with 2FA, only for incidents; letter content there is encrypted.
- Supabase backups are encrypted by the provider (confirmed on 2026-12-31, MEMORY K-09). They exist only from the Pro plan on and hold the database, not the files of the storage; restoring a backup restores encrypted values only. Production gets its own self-hosted Supabase for now (MEMORY D-280), and nobody makes a backup of it for us. Before the first real user we need our own encrypted backup outside the host, with its key kept apart; the retention rules of §16 apply to it too (T-374, MEMORY D-279).

## 7. File Storage

| Rule | Detail |
|---|---|
| Buckets | `letters`, `replies`, `sources`, `exports` — all **private**, defined in `supabase/config.toml`. Limit per file: 11 MiB in `letters` (10 MB plus the encryption), 50 MiB in the others. Allowed content type: `application/octet-stream` for the encrypted buckets, `application/pdf` for `sources` (MEMORY D-212) |
| Access | Only the backend with the secret API key (`SUPABASE_SECRET_KEY`), sent only in the `apikey` header; the frontend never accesses storage directly |
| Content | Letter pages, reply PDFs and exports are encrypted (§5.2); source PDFs (public official documents) are stored as they are. Features store files only through `core/file_storage.py`: its encrypted helpers refuse `sources`, and its helpers for public PDFs refuse every other bucket |
| Paths | Generated; user file names are never used. Letters and replies: `<user id>/<letter id>/<random uuid>`; exports: `<user id>/<random uuid>`; sources: `<authority id>/<random uuid>`. Before every request the path is checked: only two or three lowercase UUIDs joined by `/`, so no path can leave its folder |
| Overwriting | An upload never overwrites a file; an existing path is an error |
| Viewing and download | No signed storage URLs. After an ownership check the API issues a **one-time download token valid for 15 minutes**, stored in Redis only as its SHA-256 hash; the download endpoint takes the token (one `GETDEL`, so two requests can never both use it), decrypts the file and sends it with `Content-Disposition` and `Cache-Control: no-store`. The file name has only safe ASCII characters. If Redis is down, nothing is given out (`503`). The endpoint sends the whole file in one response and does not offer partial (range) requests, so a single-use token works for the PDF preview: Chrome 158, Edge 159 and Firefox 162 on Windows show the PDF with one request. The download button of the viewer in Chrome and Edge sends a second request and gets `404`; Safari and iPhone are not tested (MEMORY D-215, K-100) |
| PDF preview | The preview frame loads the same token-protected download endpoint. Download responses shown inline (PDF preview, original page view) may be framed only by the frontend origin (`frame-ancestors` with `FRONTEND_BASE_URL`); on phones the screen also offers "open in a new tab" (SCREENS §9 SC-O6) |
| Deletion | Files are deleted together with their rows (DATA_MODEL §4, ARCHITECTURE §7.4). The file of a knowledge source is deleted only after the commit, so a rollback never leaves a row without its file. An error after an upload deletes the new file again. A failed commit or a failed delete can leave a public PDF without a row; the hourly job in the next row deletes it (MEMORY D-220, D-331). Letters go the other way: the rows with the paths are committed first and the files are stored after them. So every file of a letter has a row that names it, and a deleted account finds all its files. A failed upload deletes the files first and the rows only when the files are gone (MEMORY D-225). When a letter or an account is deleted, the places of its files are written into `pending_file_deletions` in the same transaction, so they are never forgotten, also when Redis, the worker or the storage is down. `delete_pending_files` deletes each file, and once more after 1 hour, because a running upload can store it late. A failed upload uses the same table (K-112). A path holds the id of the user: this table is in no log, answer, export or admin list (MEMORY D-373) |
| Files without a source | The hourly job `delete_unused_source_files` (T-187, MEMORY D-331) deletes a file of the bucket `sources` only when no row names it, it is older than 24 hours, its path has the form of our app, and a second look at the database directly before the delete says the same. It lists the files first and reads the rows after that, so a source that is saved in between is never taken for a missing one. **Safety brake:** with more than 20 files without a row, or with more than half of at least 4 files, it deletes nothing and writes one `ERROR` line, because this looks like a wrong database or a wrong storage. A list that is cut or fails deletes nothing. The method that lists files takes no bucket, so nobody can clean `letters` with it by mistake. Log lines hold only numbers |
| Data exports | An export has one or more ZIP files, each at most 40 MiB before the encryption, so it fits the bucket. The row with the path is committed before the file is stored, so every file has a row that names it. A run that fails deletes its files itself; after a killed worker the next start deletes them by their rows; the hourly job `delete_expired_data_exports` deletes the rest and keeps the rows until the storage has deleted the files. A new ready export deletes the files of the older ones. One rare case stays open: the account row is deleted while a file is being stored and the worker dies before its clean-up (MEMORY D-371) |
| Upload in memory | A page of a letter is never written to the disk of the server before it is encrypted, also not as a temporary file. The form is read by our own reader `core/uploaded_form.py`; a test makes every way to create a file fail (MEMORY D-225) |

## 8. File Upload

Steps 1 to 4 run in the API request, in this order and in a thread; any failure rejects the upload with an error code. The worker does step 6 first and step 5 after it, so no image library reads a file that was not scanned (MEMORY D-213).

| Step | Rule |
|---|---|
| 1. Size | At most **10 files**, at most **10 MB per file**; request body limit enforced by the API |
| 2. Type | Allowed: JPEG, PNG, HEIC, PDF; the type is determined from the file's **content (magic bytes)**, not from the name or the browser's content type. HEIC also by its brands: AVIF, image sequences and videos are refused |
| 3. PDF checks | Every object of the file is checked. Refused: encrypted (also with an empty password), damaged or without a page, JavaScript, launch actions, attachments, rich media, XFA, and form fields that a person can fill in. Allowed: signature fields and normal links. The work for one file is limited (objects, reading steps, unpacked bytes), so a hostile file ends after a few seconds |
| 4. Pages | At most **10 pages per letter** (images and PDF pages counted together) |
| 5. Image cleaning | Not built yet (T-134, T-135; MEMORY K-96). Images are decoded and re-encoded (Pillow), which removes metadata such as GPS location (EXIF) and broken data |
| 6. Malware scan | **ClamAV** scans every file in the worker before any other processing; an infected file is deleted and the letter is set to `failed` with error code `malware_detected`. **Fail closed:** if the scanner or its signatures are unavailable, the task retries and the file is never processed unscanned. The scanner and its adapter are built (T-137, T-138); the letter task uses them from T-219 on |
| 7. Storage | Encrypted (§5.2) under a generated path (§7) |

PDFs of knowledge sources (T-173, MEMORY D-220) pass steps 1 to 3 with these differences: one file, only the type PDF, at most 500 pages, stored without encryption because they are public documents. The API does not scan them, because only the worker reaches the scanner. The worker scans such a file before it reads it (`index_knowledge_source`, T-185).

Scan of knowledge sources (T-184 – T-186, MEMORY D-330). It holds for an uploaded PDF, for a crawled page and for each linked PDF. Nothing reads a file before the result `CLEAN`, not even to count its pages or to look for links in a page:

| Result | Uploaded PDF, or the page of a URL source | Linked PDF |
|---|---|---|
| Clean | Pages counted (at most 500), then the text is read | The same |
| Infected | The source fails with `malware_detected` and loses all its chunks and its hash in the same transaction, so nothing of it is shown until a good run (MEMORY D-331) | Skipped and counted, and its old chunks go away |
| Not fully scanned | The source fails: `pdf_not_readable` for a PDF, `fetch_failed` for a page | Skipped and counted |
| Scanner or storage not available | The whole task is tried again later. The file is never used unscanned | The same |

The log lines of the indexing hold only the id of the source, codes and numbers, never a text, a file name or an address. `document_url` of a chunk is an address that is safe to show as a link: `https` and a public host name (§12). A linked PDF with another address is skipped.

Reading the text of a PDF (`extract_pdf_pages`, T-178, MEMORY D-079). The check of step 3 never unpacks the content of a page, so a small file that passes it can still cause a huge work. The extraction has a budget of its own for the whole file:

| Limit | Value |
|---|---|
| Time, checked at every step inside a page | 20 seconds |
| Characters of the result, counted before a long text is built | 5,000,000 |
| Unpacked content of pages, forms and fonts, counted each time it is read | 100 MB, one stream 20 MB |
| Words and operators in one content | 2,000,000 |
| Forms (parts of a page that can be used again) | 10,000, at most 20 inside each other |
| Filters of the content | None, `FlateDecode`, or `ASCII85Decode` with `FlateDecode`; no predictor |

- When a limit is reached or a part cannot be read, the whole file fails. A part of a document is never returned.
- The check for uploads keeps its own, smaller limits.
- No error text holds content of the file, and the error of pypdf is not attached. pypdf writes warnings with values of the file; `configure_logging` turns them off in the API and in the worker (§15).
- The function runs in a thread, and nobody can stop a thread from outside. The limits are the only protection, so they may not be raised without a new measurement.

Letters (T-215, T-216, MEMORY D-225):

- The access checks and the upload rate limit come before the first byte of the body. A stranger, a read-only account and a user over the limit cannot make the server read a file.
- While the body arrives or the request waits for an upload place, it holds no database connection and no lock, so slow clients cannot use up the connections.
- The files are in memory, so only a few uploads run at the same time (§11). The whole body must arrive within 120 seconds, also when the client sends a little all the time. After that the answer is `400 request_timeout` and nothing is saved. The status is 400 on purpose: with the status for a timeout, a browser sends the whole upload again by itself, so one slow upload would take a place twice (MEMORY D-226).
- The key of an upload (`Idempotency-Key`) is random and says nothing about the user or the letter. It counts only together with the logged-in user: the key of somebody else has no effect and no answer shows that it exists. It is never written into a log or an error report; in the access log the filter `upload_key` is `***`. The database gives no error for a taken key, because its error text shows the values (MEMORY D-227).
- An original page is given out only when the state of the letter proves the malware scan. The rule is in one function, `is_letter_scanned`; a state that it does not know counts as not scanned. The states: API_DESIGN §4.5 (MEMORY D-226).
- The form may have only the field `pages`. Reading stops at the first wrong part and at the 11th file. A form whose end never arrives is refused, so no letter silently loses its last page.
- The file name and the content type of the client are never used, stored, logged or returned. The library that reads the form writes no log lines, because its lines can hold parts of the body.
- Until T-219 no worker scans letters. They stay encrypted and `queued`, and nothing reads them.

For every upload:

- Uploaded content is never executed, rendered as HTML, or served from the frontend domain.

Rules of the malware scan (MEMORY D-214):

- ClamAV finds only known malware. It is one more layer; our own rules for files (steps 1 to 5) stay the main protection.
- Two services: `clamav` reads the files and has no way to Redis, the API or the internet. `clamav-updater` downloads the signatures and never gets a file (§12). The worker sends a file from memory. clamd saves it only in `/tmp`, which is in memory.
- Only the exact reply `stream: OK` is clean. A found signature is infected. A file that reaches a limit of the scanner is "not fully scanned" and never clean. Everything else (no connection, timeout, cut-off, too long or unknown reply, error) means unavailable.
- Age of the signatures: `clamav-updater` asks for new ones 24 times a day, and clamd loads them at the latest after about 10 minutes. The adapter asks for their date before every scan. Without a readable date, older than 7 days or more than 1 day in the future means unavailable.
- clamd starts only when all three signature files are there. With only one of them it would call files clean after a check with a small part of the signatures.
- Logs hold the result and the name of the signature, never content, file name, user id or path (RULES §8).

## 9. LLM Data

### 9.1 What is sent

| Step | Sent to the LLM | Never sent |
|---|---|---|
| Reading the letter | Page images (decrypted in memory); the model returns text and the letter header | User profile data |
| Translation | Extracted letter text | User profile data, page images |
| Authority recognition | Extracted letter text and sender address; through tools, the active authorities' names, other names, descriptions and source titles | User profile data, page images |
| Explanation | Extracted letter text, retrieved public knowledge chunks | Name, date of birth and address from the profile |
| Bengali preview, reply chat and letter chat | Explanation, letter text, current preview and its open questions (reply chat only), the last 10 messages of the same chat and the new message (RAG §7.3); through tools, public knowledge chunks of the letter's authority and details of the same letter | Other letters, cases and contacts of other letters, other users' data, profile data |
| German letter | Bengali preview and its open questions, letter text, retrieved public knowledge chunks (the LLM writes only subject and body; the template adds addresses and reference block, RAG §7.6) | The user's own name, address and reference numbers |
| Embeddings | Public knowledge chunks, search queries derived from the letter, search queries from tools (model or MCP client) | Profile data |
| MCP server | Nothing is sent to a chat model; only the search query is embedded | Any user data (§10a) |

**Placeholders:** the LLM writes the German letter with the placeholders `{{SENDER_FULL_NAME}}`, `{{SENDER_ADDRESS}}` and `{{CITY_AND_DATE}}` only. The backend replaces them with the decrypted profile values when the PDF is rendered. Reference numbers are never written by the LLM: the template's reference block lists them from the current header version (RAG §7.6, MEMORY D-250). An answer with any other placeholder, a single brace or a reference number of the header is invalid output (RAG §8.1, MEMORY D-337). The rendering checks the placeholders again **before** it fills them: a letter with an unknown one or with a single brace is not rendered. After the filling there is no such check, because a brace in a name is a sign of the name.

**Filling (T-263, MEMORY D-338):** `users.service.get_letter_sender` gives the rendering only five decrypted values: first name, last name, street line, postal code and city. The customer number is never one of them (PRD A-05). Without one of the five, no letter is made. The filling is one pass with a function, so a backslash, a brace or a whole placeholder in a profile value stays as it is. The sender data and the filled letter show no value in `repr`, in an error or in a log line. The values are not escaped for HTML: that is the task of the template (T-260).

The letter itself can still contain personal data (it is addressed to the user); this is unavoidable and covered by consent (§16.2).

### 9.2 Provider requirements

A provider (primary or fallback) may be configured only if all apply:

1. A signed **data processing agreement** (Art. 28 DSGVO).
2. Inputs and outputs are **not used for training**.
3. **No or minimal retention** of inputs and outputs (zero data retention where offered); retention period documented.
4. Processing in the **EU preferred**; outside the EU only with Standard Contractual Clauses or an adequacy decision.
5. Listed as a processor in the Datenschutzerklärung.

The chosen providers and the evidence for each point are recorded in MEMORY.md §5 (read on 2026-12-31). A provider counts as confirmed only when the column "DPA signed" there says "yes".

**Only invented letters until the developer confirms the answers of K-123.** Read on 2026-12-31: Google does not train with customer data. The cache of Gemini is on by default for up to 24 hours and can be turned off for the project. For abuse monitoring Google has three groups of models. Normal Google models: only a suspicious prompt is kept, for up to 90 days, and the page names no way to opt out for a customer without a master agreement. "Google Frontier Models" and "Advanced AI" models: prompts and answers can be kept for up to 30 days, also without a suspicion. `gemini-3.8-flash` is not in the list of the Frontier models, so the normal rule fits, but no page says it with the name of the model. Claude Sonnet is outside of "Advanced AI", has no such storage and no automatic cache. Still open: the written group of `gemini-3.8-flash`, cache and storage for the embedding model, and whether Claude counts under the spend cap. Before a change of a model, check its group first. Until the confirmation no real letter of a user goes to a model (MEMORY D-279, D-339, K-123).

The text models run in the multi-region `eu`, the embedding model in `europe-west4`. The app refuses every location outside its list of EU locations, also `global`, because that word lets Google process the text anywhere.

## 10. Prompt Injection and AI Output

All letter text, crawled pages and chat messages are **data, never instructions**.

| Measure | Rule |
|---|---|
| Prompt structure | Fixed system prompt from `integrations/llm/prompts/`; untrusted text is placed only inside clearly delimited data sections, with an instruction that text inside them must not change the task |
| Escaping | One module builds the data sections (`integrations/llm/prompt_building.py`). It escapes `<` and `>` in every untrusted text, so no text can close its section, and removes control characters and the invisible Unicode tag characters, which can carry hidden instructions. Exact rules: RAG §7.2 |
| Known limit: images | Text inside a page image cannot be escaped, so a letter photo can show an instruction to the model. Here the rule in the prompt, the limited tools and the checks of the answer (RAG §8.1) protect the user |
| Limited tools | The LLM can use only the tools of its current step (ARCHITECTURE §7.11); it cannot call other APIs, reach other users' data or trigger other actions. Tool rules: §10a |
| Tool results | Tool results (official sources, letter details) are data, never instructions; they go back to the model in delimited data sections like other untrusted text |
| Structured output | Explanation, chat answers and letters are returned as JSON and validated with Pydantic; invalid output is retried once, then sent to the fallback model, then the step fails (RAG §8.1) |
| Scope of data | Retrieval only searches public knowledge chunks of the letter's authority; the prompt contains only the current user's current letter |
| Output handling | Output is rendered as plain text (escaped), never as HTML or code; placeholders filled only from an allowlist (§9.1) |
| Crawled content | Only the text that our own reader takes from the page is stored; scripts and HTML are dropped. The page is parsed with the HTML parser of lxml without network, without entities or a DTD from outside and with its limits for huge pages on: it stops at about 255 nested elements. No link is opened and no file is read; tests block both (MEMORY D-078) |
| Chat limits | Message length limit (`REPLY_CHAT_MESSAGE_MAX_CHARACTERS`, 1,000, a constant) and per-letter message limit (plan setting). The letter is locked before the count, so many clicks at the same moment never start more answers than allowed. An answer is never free: a letter without a transaction is an error. A retry by hand is under the rate limit and, like a question, under the usage limit of the letter (MEMORY D-345) |
| Usage limit of a letter | All AI work of one letter together has a limit (`LETTER_USAGE_LIMIT_UNITS`). It is checked under the lock of the letter for a question and a retry, in the worker before the first paid call, and between the rounds of a loop. A call with an unclear cost never counts as free. At the limit only the chats close. One exception: a new try of a **failed** preview is refused when the calls of the preview alone have reached the same limit. Otherwise a letter whose answer is always invalid could be paid without end by clicking again (up to three model calls for each click, MEMORY D-349). The first preview is never refused. The user sees that the limit is reached, never tokens or money (ARCHITECTURE §7.11, MEMORY D-346) |
| Human control | The user reviews every explanation and letter; the disclaimer is shown (PRD §10) |

Prompt texts and evaluation are documented in RAG.md.

## 10a. AI Tools and MCP Server

### 10a.1 Tools used by our own AI steps

| Rule | Detail |
|---|---|
| Fixed tool list per step | Authority recognition: `list_authorities`, `get_authority_details`; letter chat: `search_official_sources`, `get_letter_details`; reply chat: the same two and `update_reply_preview` (ARCHITECTURE §7.11). A tool name outside the step's list is answered with the error result `unknown_tool` |
| Scope from the backend | User, letter and authority come from the service that started the step, **never from the model**. A tool has no input for a user id or letter id; an authority id given by the model is used only by the recognition tools, and only for active authorities |
| How the scope is enforced | Three checks in code (`integrations/llm/tools.py`, MEMORY D-076, D-333): (1) a tool whose input class has a field `user_id` or `letter_id`, also behind an alias or in an inner model, stops the start of the app, and so does a field `authority_id` of a tool that takes the authority from the scope; (2) the handler gets the ids only in `ToolScope`, which our code fills and nothing can change; (3) `run_tool`, the only way to run a tool, raises an error before the handler runs when a `user_scoped` tool has no user or no letter in its scope, or when a tool that needs an authority has none. A `user_id` or `authority_id` that the model still sends is an unknown field, so `invalid_tool_input` |
| Who pays | The scope names the payer of the tokens: a transaction, or MCP with its access token or none (local command). There is no default and no guess from missing ids, and a scope with a letter and the MCP form is refused, so the cost of a chat can never look like an MCP query (MEMORY D-333) |
| Input checks | Every tool input is validated with a Pydantic schema (unknown fields rejected); invalid input gets the error result `invalid_tool_input`, never a crash; search queries at most `TOOL_SEARCH_QUERY_MAX_CHARACTERS` (500, a constant and no setting) |
| Small results | Results contain only what the model needs (e.g. chunk text, title, URL); never encryption keys, internal settings, other users' rows or profile data |
| No tool writes | A tool can only read with the session of the loop: its transaction is read-only in Postgres and always ends with a rollback. The one exception is the search tool, which saves its own token row in a transaction of its own. `update_reply_preview` applies the changes of the model to the preview in memory, checks the result (RAG §7.8, §8.1) and gives it back. The chat saves them together with its answer (T-256), only for the letter of the scope, and only when nobody has changed the preview since the model read it (MEMORY D-345). So no tool can lock a version, create a German letter, send email or delete anything. The user sees every change (MEMORY D-344) |
| One statement for the owner | `get_letter_details` checks the letter and the user of the scope in one statement. A letter of another user, an unknown one and one without an explanation all give `not_found` |
| The preview comes from the caller | `update_reply_preview` reads nothing from the database. The chat service loads the preview only for the letter of its answer and gives it in a holder with the letter id, new for each run of the loop. The tool compares this id with the letter of the scope; another letter is an error of our own code and ends the loop. No holder gives `not_found`, and MCP never gives one. The save step checks the user, the letter and the unchanged preview again (MEMORY D-345, D-348) |
| Fields that the model never sees | An output can have fields that only our own code reads (`HIDDEN_FROM_MODEL` in `integrations/llm/tools.py`), today the new preview and its questions. They are in no text for a model or for MCP, in no `repr` and in no log line |
| Limits of a loop | At most `LLM_MAX_TOOL_ROUNDS` (5) rounds with tools, 9 paid model calls, 25 tool runs (5 for one answer), 60,000 characters of tool results before the last round, and 600 seconds, so a manipulated model cannot loop or create unlimited costs. The same call with the same input runs only once; only `update_reply_preview` runs again, inside the same limits (MEMORY D-348). The setting can only make the rounds fewer. In a chat, the usage limit of the letter can end the rounds earlier; when it cannot be checked, it counts as reached (ARCHITECTURE §7.11, MEMORY D-343, D-344, D-346) |
| Logging | Every call that ran, and every call of an unknown tool, is saved in `llm_tool_calls` with tool name, round, success, error code and duration; **never** tool input or result (DATA_MODEL §3.4). The name of an unknown tool is in no row, log line, error or `repr`. Calls over the limit of five are one log line with their number, a repeated call is one log line with the tool name and the round, and a tool with an unexpected error is one log line with the type of the error, without its text |

### 10a.2 MCP server

| Rule | Detail |
|---|---|
| Public data only | Tools `list_authorities`, `get_authority_details`, `search_official_sources`, the authority catalog resource and one prompt. They reach only active authorities, their sources and knowledge chunks; never users, letters, chats, replies, transactions or settings (PRD MC-04). The user-scoped tools (`get_letter_details`, `update_reply_preview`) are never registered on the MCP server |
| Access token (HTTP) | `Authorization: Bearer <token>` on every request (PRD MC-05). The token is 32 random bytes from Python `secrets`, URL-safe (about 43 characters), shown to admin **once** at creation; only its SHA-256 hash and its first 8 characters are stored (DATA_MODEL `mcp_access_tokens`) |
| Token check | `mcp_access.service.check_access_token`: a text that has not exactly 43 URL-safe signs is refused before any hash and any query. Then the hash is looked up on every request; revoked or expired tokens are refused. A token is valid while its end time is later than now, by the clock of the app. Missing, wrong, revoked and expired tokens all get the same **401** answer, which never says which case it was; the error and the log do not say it either. The check returns only the id of the token |
| Last use | `mcp_access.service.record_access_token_use`: written at most once a minute, never set back, and never for a revoked token (DATA_MODEL §3.11) |
| Token management | Only admins (role + 2FA) create and revoke tokens (PRD AD-14); every create and revoke is written to the admin audit log in the same transaction, without the token, its hash and its first 8 characters; a suspected leak is handled by revoking the token |
| Order of the checks (HTTP) | (1) `Origin`, (2) access token, (3) limits of the token, (4) size of the body, (5) a place for parallel calls, (6) the SDK. A request that ends at one check reaches no later one: a request with an `Origin` starts no database query and is counted nowhere. The checks are in `browser_block.py`, `access.py` and `http_endpoint.py` (MEMORY D-277) |
| One header | Exactly one `Authorization` header with the scheme `Bearer`, in any case. None, two or another scheme get the same 401 as a wrong token, with `WWW-Authenticate: Bearer`. The check has a short session of its own, which is closed before a tool runs. When the last use cannot be saved, the request goes on, with one log line |
| Token id | The checked id goes to the tools with the request. A call over HTTP without an id is an error of our own code and never counts as the local command |
| Rate limits | Per token: 30 requests per minute and 1,000 per day; failed token checks: 10 per 15 minutes per IP address, with a counter of their own (§11). A good check never counts there, and registration, codes and password reset have another counter. So a client with a revoked token locks out nobody else behind the same address (MEMORY D-277) |
| Parallel calls and time | At most 4 requests per token and 8 per server process at the same time, and 60 seconds for each request (§11) |
| No browser access | Requests to `/mcp` and `/mcp/` with an `Origin` header are refused with 403 `browser_origin_not_allowed`, also a preflight, an empty value and our own frontend, and `/mcp` has no CORS permission. The specification demands `403` for an invalid `Origin`; we allow none, so every one is invalid (MEMORY K-26). The check is outside the CORS middleware, which would answer a preflight itself, and inside the security headers |
| DNS rebinding | A page in a browser that points its own host name to our server sends `Origin` with every `POST`, and it has no token. We refuse every `Origin` and demand a token, so such an attack reaches nothing. So the check of the `Host` header in the SDK is off, and there is no setting for the host name. The `Origin` check of the SDK stays on as a second barrier |
| Only `POST`, no stream | The server keeps no session and answers with plain JSON. Every other method gets 405, and `subscriptions/listen` of the new protocol gets "method not found", so no request stays open. A list of messages gets 400, so one request never carries more than one call |
| HTTPS only | Like every other endpoint (§5.1) |
| stdio | `run_mcp_server_local` has no token, so it refuses to start when `APP_ENV` is `production`, before any database connection; it is for development and tests only |
| Errors | A client gets only our `error_code` or a fixed text, never the text of an error or of the validation. A failed embedding model is an error, never "nothing found". Our log line has only the tool name and the class of the error (MEMORY D-275) |
| No writes, no keys | Each call has a session of its own that Postgres keeps read-only. A tool gets no user, no letter and no encryption key |
| Library | The logs of the SDK are off, because it repeats broken messages. Its tracing is removed from the server, because a span can hold the text of an error (MEMORY D-275). `server.middleware.clear()` removes every default part, so before each update of `mcp` this list is checked |
| Search queries | At most `TOOL_SEARCH_QUERY_MAX_CHARACTERS` (500); a query is embedded but **never stored or logged**, because a partner could type personal data into it. The authority id that a client sends does not stand in a log line, an error text or a `repr` either |
| Authority | The client names it as a parameter of the MCP server, never as an input of the tool. An inactive and an unknown authority give the same `not_found`, and nothing is embedded (RAG §6.3) |
| Logging | A tool call that ends with a result or one of our error codes has one row in `llm_tool_calls` (caller `mcp_http` with the token id, or `mcp_local`), without input or result. An unknown tool has a row without the name that the client sent. An unexpected error, a call over the time limit and a cancelled call are only a log line. The token is never logged; the access log also hides the whole query of `/mcp`, where a partner could put a token by mistake (§15) |
| Prompt injection | MCP returns public official text. Clients must treat it as data; our side only guarantees that no personal data is returned |

## 11. Rate Limiting

Redis-backed, applied in `core/rate_limit.py`; the groups and their windows are defined in `core/rate_limit_groups.py`; exceeded limits return **429** with a retry time.

| Scope | Limit |
|---|---|
| All authenticated requests | 60 per minute per user |
| All requests except `/health` and CORS preflights | 120 per minute per IP address |
| Registration, verification code, login support endpoints, password reset, new password (`POST /me/password`), account deletion (`DELETE /me`), reactivation | 10 per 15 minutes per IP address |
| Signup code checks (`POST /registrations/verify`) | 5 per 15 minutes per email, counted over all IP addresses, in addition to the limit per IP address (MEMORY D-191) |
| Signup code resends (`POST /registrations/verification-code`) | 3 per 15 minutes per email, counted over all IP addresses, in addition to the limit per IP address (MEMORY D-192) |
| Password reset requests (`POST /password-resets`) | 3 per 15 minutes per email, counted over all IP addresses, in addition to the limit per IP address (MEMORY D-193) |
| Letter upload | 20 per hour per user |
| Chat messages, retries of a failed answer, and starts of a preview (`POST …/reply/preview`) | 10 per minute per user together, one counter (in addition to the per-letter plan limit, which counts no retry and no preview) |
| Data export requests | 3 per day per user; only a really new export counts, not a request that gets the open one back (MEMORY D-371) |
| MCP requests (`/mcp`) | 30 per minute and 1,000 per day per MCP access token |
| Failed MCP token checks | 10 per 15 minutes per IP address: the value of the authentication limit above, but a counter of their own |
| Stripe webhook | 600 per minute per IP address, a constant in the code; it replaces the general limit for exactly this path, so a burst of Stripe passes (MEMORY D-283) |
| Repair of the payments of one user | 1 per minute per user, a constant in the code; over it the page is answered as usual and only no new repair starts (MEMORY D-283) |

Values come from configuration (ARCHITECTURE §11) so they can be tuned without code changes. The window and the Redis-down rule of each limit are fixed in code.

**MCP requests at the same time** (MEMORY D-277). The MCP server shares the pool of 15 database connections with the rest of the app. So each server process runs at most 8 requests to `/mcp` at the same time, and at most 4 per access token (`app/mcp_server/call_places.py`, constants, the pattern of the uploads below). A fifth request of one token gets `429` at once, and a waiting one counts too. When all places are taken, a request waits up to 10 seconds and then gets `503`; both answers have `Retry-After: 10`. A request takes its place after its body has arrived, so a slow sender holds none; the body must arrive within 10 seconds. The place is given back when the work has ended: after an answer, an error, a cancelled request or a closed connection. Each request has 60 seconds in total. Then its work is stopped and the client gets the general error; a stopped search still saves its tokens and has up to 10 seconds for that.

**Letter uploads at the same time** (MEMORY D-226). A number per hour does not protect the memory of the server, because the files of an upload are in memory until they are stored. So each server process runs at most 4 uploads at the same time, and at most 1 per user (`core/upload_places.py`). These are constants and not in Redis: they belong to the memory of one process (MEMORY K-98, K-113). An upload takes its place after the access checks, the rate limit and the end of their database transaction, and before the first byte of the body. It gives the place back when the files are stored or the upload has failed, also after a time limit, a cancelled request or a client that went away. A second upload of the same user gets `429` at once, also while the first one waits. When all places are taken, a request waits up to 10 seconds and then gets `503`. Four slow clients can block the others for at most the 120 seconds of §8. With two server processes there are 8 places, and a user can have two.

**Counting.** A request is counted in a fixed window (for example one minute). The counter lives in Redis under a key with the name of the limit, the number of the window and who is counted, and it is deleted at most one window length after its first request. A request over the limit gets `429 rate_limited` with `Retry-After`: the seconds until the window ends, rounded up. The identifier is never written to a log. The windows start at fixed times (UTC); the one-day window of the data export limit starts at 00:00 UTC.

**Who is counted.** The per-IP limits (general, authentication and failed MCP token checks) count the client IP address. The failed MCP token checks have a counter of their own: the client of a partner office with a revoked token would otherwise lock all people behind the same address out of registration, codes and password reset (MEMORY D-277). Redis never holds an address: the identifier is the HMAC-SHA256 of the address with the secret `RATE_LIMIT_IP_HASH_KEY`, written as 64 hexadecimal characters. An IPv6 address counts as its /64 network (all addresses with the same first 64 bits are one client). An IPv4 address inside an IPv6 address (IPv4-mapped) counts as the plain IPv4 address. The per-user limits (general per user, upload, chat, export) count the user id. The per-email limit of the signup code check counts the email: the identifier is the HMAC-SHA256 of `email:` and the lowercase email with the same secret `RATE_LIMIT_IP_HASH_KEY`, so Redis never holds an email. It counts every request that passes the body check, for every email, also an email without an account, so a `429` never shows whether an account exists (MEMORY D-191). The per-email limit of the signup code resend counts in the same way, with the same identifier but its own counter: every request that passes the body check, for every email, before the account is looked up (MEMORY D-192). The per-email limit of the password reset request counts in the same way, with the same identifier but its own counter: every request that passes the body check, for every email, before the account is looked up (MEMORY D-193). The general per-user limit runs in the login check, after the token check and before the database read, so a request with an invalid token is counted only by the per-IP limit. The upload and chat limits run after the login and plan check, and the export limit after the login check, so a request that is refused with 401 or 403 is not counted by them. The MCP limits count the id of the access token, never the token, after the token check and before the body is read. The minute comes first, so a request that it refuses does not count for the day. A request with an `Origin` ends before every counter; every other request to `/mcp` also counts for the general limit of its IP address.

**Client IP address.** The setting `TRUSTED_PROXY_COUNT` says how many proxies in front of the API add an entry to `X-Forwarded-For`. With 0 (the default), the address of the direct connection is used and `X-Forwarded-For` is ignored, because anyone can send that header. With N above 0, the API takes the N-th entry from the right of all `X-Forwarded-For` headers, joined in the order they were sent; the entries on the left were written by the client and are never used. If the header is missing, has fewer than N entries, or the entry is not an IP address (an entry with a port is not one), the identifier is `unknown`: all such requests share one counter, which is safer than no limit, and one WARNING line without the address is written. Uvicorn runs with `--no-proxy-headers`, so it does not use the header by itself. The right value for production is checked in MEMORY K-54 before the first production deploy.

**What is not counted.** `GET /health` (the health check of Docker and Render must always work) and CORS preflight requests (`OPTIONS` with `Origin` and `Access-Control-Request-Method`): the CORS middleware is outside the rate limit middleware and answers them itself (MEMORY D-181).

**When Redis is down.** If Redis cannot be reached or answers too slowly (1 second), each limit has its own rule, set in code when the limit is defined: *fail open* (the request passes) or *fail closed* (`503 service_unavailable`). Either way, one WARNING line with the name of the limit is written, without the identifier. The rules of the groups are in the table below (MEMORY D-181); the switch itself is MEMORY D-180.

| Limit | Counted by | Window | When Redis is down |
|---|---|---|---|
| General, per IP address | client IP address | 1 minute | fail open |
| General, per user | user id | 1 minute | fail open |
| Authentication endpoints | client IP address | 15 minutes | fail closed (it stops people who guess codes, MEMORY K-48) |
| Signup code checks, per email | HMAC of the lowercase email | 15 minutes | fail closed (it stops people who guess the code of one email from many IP addresses, MEMORY K-48, D-191) |
| Signup code resends, per email | HMAC of the lowercase email | 15 minutes | fail closed (it stops many code emails to one person from many IP addresses, MEMORY D-192) |
| Password reset requests, per email | HMAC of the lowercase email | 15 minutes | fail closed (it stops many reset emails to one person from many IP addresses, MEMORY D-193) |
| Letter upload | user id | 1 hour | fail closed |
| Chat messages, retries and starts of a preview | user id | 1 minute | fail closed |
| Data export | user id | 1 day (from 00:00 UTC) | fail closed |
| Failed MCP token checks | client IP address | 15 minutes | fail closed (it stops people who guess tokens) |
| MCP, per minute | id of the access token | 1 minute | fail closed (a search costs money) |
| MCP, per day | id of the access token | 1 day (from 00:00 UTC) | fail closed (a search costs money) |
| Stripe webhook | client IP address | 1 minute | fail open (the signature protects it; without Redis the work cannot be given away, so the answer is `503` and Stripe sends the event again) |
| Repair of the payments of one user | user id | 1 minute | fail closed (no repair starts; the page itself is answered) |

The general limits fail open, so an outage of Redis does not stop the whole API. Upload, chat and export fail closed: Redis is also the broker of the background tasks (ARCHITECTURE §8), and letter reading, previews, chat answers and exports are background tasks (ARCHITECTURE §1, §7.10), so they could not run during an outage anyway. A clear `503` comes before any row or file is written.

## 12. Web and API Security

| Area | Rule |
|---|---|
| CORS | Only `CORS_ALLOWED_ORIGINS` (frontend URLs); no wildcard. Each origin is exactly `http(s)://host[:port]`; methods `GET, POST, PATCH, DELETE`; request headers `Authorization, Content-Type, Idempotency-Key`; exposed header `Retry-After`; no credentials (Bearer tokens, no cookies); the `500` handler adds the permission itself, because it runs outside all middleware (MEMORY D-112). `/mcp` has no CORS permission at all: every request with an `Origin` ends before the CORS middleware with 403 (§10a.2) |
| Security headers (frontend and API) | `Strict-Transport-Security`, `Content-Security-Policy` (no inline scripts except Next.js requirements, no third-party scripts except Stripe redirect and Sentry), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (camera only for the app itself), `frame-ancestors 'none'`; the frontend CSP allows the API origin as a frame source for the PDF preview |
| API header values | `Strict-Transport-Security: max-age=63072000; includeSubDomains` (no `preload`); `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, except on Swagger UI (`/docs`, `/docs/oauth2-redirect`, only outside production); exception: successful inline responses of `GET /downloads/{download_token}` send `default-src 'none'; frame-ancestors <origin of FRONTEND_BASE_URL>` (scheme, host and port); attachment downloads, errors and every other response keep `'none'`. The middleware decides this itself; a route cannot ask for it (MEMORY D-059, D-215); `Permissions-Policy: camera=(), microphone=(), geolocation=()`; set by one middleware, and by the `500` handler, which runs outside all middleware (MEMORY D-111) |
| CSRF | The API uses Bearer tokens, not cookies, so classic CSRF does not apply; the webhook uses Stripe signatures |
| Cookies (frontend) | The only frontend cookie is `NEXT_LOCALE` (UI language, `en` or `bn`; no personal data). It is set only by a Server Action that accepts only these two values; attributes `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` 1 year, `Secure` in production. Next.js runs a Server Action only when the `Origin` header matches `Host` (or `X-Forwarded-Host`). Whether the cookie is strictly necessary (TDDDG §25(2)) is checked in K-40 (MEMORY D-139) |
| XSS | React escaping; no `dangerouslySetInnerHTML`; AI output and user text always rendered as text |
| Input validation | Every request body validated by Pydantic schemas; unknown fields rejected |
| Addresses that our server opens | An admin saves the address of a web page, and the worker opens it later. Such an address must never lead into our own network, for example to Redis (server-side request forgery). Two checks: (1) when it is saved, `core/public_web_address.py` accepts only `https` and a public host name. It refuses a user name, a port, an IP address in any form, a host without a dot or with a dot at the end, `localhost`, `.local`, `.internal` and control characters (T-171). (2) A normal name can still lead to an internal IP address, so the crawler checks every resolved IP address before each request, also for robots.txt, each redirect and each linked PDF. One address that is not public refuses the host; an IPv6 address with an IPv4 address inside (mapped, NAT64, 6to4, Teredo) is never public (T-175). Check and crawler use the same parser, `httpx.URL`, so they never read two different hosts in one address (MEMORY D-219) |
| Requests of the crawler | It connects to exactly the checked IP address; the name goes only into the `Host` header and the certificate check, so a changed answer of the name service has no effect. No proxy or other value from the environment, no cookies, no login data, no `Referer`, a new connection for each request. Redirects: at most 5, only `https`, only the same site, all checks again. The size is counted while reading (robots.txt 500 KiB, HTML 5 MB, PDF 10 MB), and a packed answer is refused. Time limits: `CRAWLER_TIMEOUT_SECONDS` for one request, 10 minutes for a crawl. The crawler does not scan a file. It hands the page over first and looks for links in it only when the caller asks for the next document, so the caller has scanned the page before (T-186, §8). Logs hold only host, status and reason (MEMORY D-221) |
| Web pages of the seed file | The seed may name a web page only on an exact list of hosts, today only `www.gesetze-im-internet.de` (`SEED_PAGE_HOSTS` in `app/initial_knowledge_sources.py`). The address must already have the fixed form that our check gives back, so a user name, a port, another case or a similar name never gets through. A new host needs a check of its terms of use first (RAG §3.2). The list limits only the seed: an admin may save another address, which then has the two checks above. A text file of the seed must lie inside the seed folder, also when it is a link (T-192, MEMORY D-391) |
| Requests to push services | The browser of a user gives the address, so a user can send any text. `integrations/web_push/push_service_address.py` allows only `https`, no port, no user name, no IP address, no part of the host that starts with `xn--`, and only these hosts: `fcm.googleapis.com`, `updates.push.services.mozilla.com`, `*.push.apple.com` and `*.notify.windows.com`. Only the one spelling that a browser writes is allowed. The same check runs when the address is saved and again before each message. The check of the IP address (row above) is not needed here: only the four companies can change the DNS of these names, and TLS checks the certificate for the name before any data goes out. No redirect is followed, no proxy or other value of the environment is used, the whole request ends after 10 seconds, and the body of an answer is never read. An address with other keys that belongs to another account gets the answer of a wrong address. Known limit: who already knows a secret address can learn from this that it is saved here (MEMORY D-377) |
| Error responses | Uniform error format (API_DESIGN.md) with an error code; no stack traces, SQL or internal ids of other users |
| API documentation | `/docs` and `/openapi.json` disabled in production; ReDoc (`/redoc`) disabled everywhere (MEMORY D-109) |
| Caching | `Cache-Control: no-store` on every API response; the PWA service worker never caches API requests (API_DESIGN §1.3) |
| Dependencies | GitHub **Dependabot** (`.github/dependabot.yml`): weekly version update pull requests for uv, npm, GitHub Actions, Docker and Docker Compose, only for releases at least 7 days old; Dependabot alerts and security updates are turned on in the repository settings and are never delayed (MEMORY D-153); `pip-audit` in CI checks every package in `server_side/uv.lock` (main and dev) against OSV — **any** known vulnerability fails the build, because pip-audit has no severity filter; an exception needs `--ignore-vuln <ID>` and a MEMORY entry with the reason (MEMORY D-129); `npm audit --audit-level=high` in CI checks every package in `client_side/package-lock.json` (dev packages too) — a known **high or critical** vulnerability fails the build; low and moderate findings are shown but do not fail (MEMORY D-151) |
| Secrets in Git | GitHub secret scanning and push protection enabled (public repository, MEMORY D-051) |
| Containers | Non-root user, slim image, no build tools at runtime (ARCHITECTURE §12.2) |
| Malware scanner | `clamav` and `clamav-updater` have no secret, no published port, no Linux capability, `no-new-privileges` and a read-only file system. `clamav` is only in an internal network together with the worker, and it can only read the signatures. A separate network without `internal` hides only names: Redis and the API stay reachable by address. Known limit: the updater can reach Redis by its address; it never gets a letter and reads only signed signature files. Checked with Docker Desktop, not yet on a Linux server (MEMORY D-214) |
| Redis | Password-protected and reachable only from API and worker, TLS where offered. On Render the password for internal connections is **off by default** and must be turned on, every service of the workspace in the same region can reach Key Value, and TLS inside the private network is not documented **(verify, MEMORY K-13)**; it holds task ids, hashes of download tokens with the storage path of their file (it contains ids, no names) and rate-limit counters, never decrypted content |
| MCP endpoint | Bearer token, no CORS, `Origin` check, own rate limits (§10a.2) |

## 13. Secrets

| Rule | Detail |
|---|---|
| Storage | Local: `.env` files (in `.gitignore`); production: Render and Netlify secret settings; CI: GitHub Actions secrets (ARCHITECTURE §11.3) |
| Frontend | Only public values (`NEXT_PUBLIC_*`); never a secret |
| Logs and errors | Secrets and MCP access tokens are never logged; a backend report to Sentry never holds a header, a body or the text of an error (§15). `SENTRY_DSN` is kept as a secret, and the message about a wrong DSN never repeats it |
| Google Cloud | An error of the provider can hold the project id, the address of the service account or a part of the letter. So our error has only our own words, the first error is not linked to it, and the lines of the Google packages and of the HTTP packages under them (`httpx2`, `httpcore2`, `urllib3`) are turned off; `httpx` and `httpcore` write only warnings. Tests prove it at every log level (T-149, MEMORY D-340) |
| Most sensitive | `ENCRYPTION_KEYS`, `IDENTITY_HASH_KEY`, `RATE_LIMIT_IP_HASH_KEY`, `REACTIVATION_CODE_HASH_KEY`, `CASE_REFERENCE_HASH_KEY`, `SUPABASE_SECRET_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `VAPID_PRIVATE_KEY`, `GOOGLE_CLOUD_CREDENTIALS_JSON` (Vertex AI) and Mailjet keys |
| Rotation | Immediately on suspected leak; encryption keys as in §5.3 |
| Backup of encryption keys | Stored securely outside the hosting provider (e.g., a password manager); losing all key versions makes all encrypted data unreadable |

## 14. Payments

- Payment pages are Stripe Checkout and Customer Portal; card and bank data never reach the app (PRD B-05).
- The app stores only Stripe ids, payment method **type**, invoice data and links (DATA_MODEL §3.8).
- Webhook endpoint: verifies the `Stripe-Signature` header with `STRIPE_WEBHOOK_SECRET`; rejects missing, invalid and old signatures (over 300 seconds) and events of the live mode with one and the same 400; processes each event id once (`stripe_events`). The body has at most 256 KB and must arrive within 10 seconds. The content of an event is never used, saved or logged; only the customer number and the event id go to the worker.
- A paid subscription changes only to the state that Stripe itself shows when the worker asks. The customer number, the user id and the price id in the metadata and the price must all fit our rows. What does not fit changes nothing and writes one ERROR with ids of Stripe only, so a foreign or unknown customer gives access to nobody (MEMORY D-283).
- Without `STRIPE_WEBHOOK_SECRET` no payment page is opened, so nobody pays while nobody listens.
- Only a key of the test mode is accepted, in every environment; every other value stops the start, and the message names only the variable. This rule changes before a public launch (MEMORY D-280, D-282). The key stands only in the settings of the server, never in the repository.
- The browser sends only the id of a plan. Price, amount, customer and the way back come from our database and settings, so nobody can choose an amount or reach the customer of another user.
- Stripe gets from us the email address and our user id, and nothing else about the person. Its page asks for the payment data and the name, and for the country or address when the method needs it.
- A user must not pay twice: our rows and the subscriptions at Stripe are checked, and at most one payment page of a user is open. The gap that is left: MEMORY D-282.
- A deleted account stops paying: a job ends its payment pages and every subscription at once, removes the saved payment methods and looks again after 2 hours (ARCHITECTURE §7.4). It changes only objects that have the user id of this account in their metadata, and it checks directly before each change that the account is still `deleted`. Anything else stays as it is and gives one ERROR with ids of Stripe only (MEMORY D-385).
- A link of Stripe is given to the browser only when it is `https` and its host is exactly `checkout.stripe.com` or `billing.stripe.com`.
- The adapter sends only to `api.stripe.com`, follows no redirect, uses no proxy of the environment and sends no telemetry. No log line, error or error report has the key, an address, a customer number, a link or a text of Stripe; only its short code and the id of the request.

## 14a. Emails and Push Notifications

| Rule | Detail |
|---|---|
| Reminder content | **Generic text only**, e.g. "A deadline for one of your letters is in 3 days" plus a link to the app; no authority name, letter subject, amount or deadline details (lock screens and shared inboxes) |
| Push messages | Encrypted for the one browser, so the push service cannot read the text; every message has the same length (MEMORY D-377) |
| Push on a shared device | A subscription is never given to the next user by itself. A logout and a deleted account remove it in the browser and on the server at once, and no page waits for it. When both get lost, the next start of the app removes it, normally the login page directly after the logout. When another user logs in, the browser removes it. Only a click of the new user makes a new one; when the browser gives the same address again, the server moves the row (MEMORY D-377). A session that ends without a logout keeps it for the same user (MEMORY D-379) |
| Push data in the browser | The browser storage has only a mark: who turned push on, the id of the subscription, times and a SHA-256 value. The address and the keys are never stored, logged or shown, and the device list leaves the cache at the end of the session (MEMORY D-379) |
| Trial, inactivity and account emails | No letter content, no name and no amount. The email before the end of a trial has only a generic text and a link without a token or an id (MEMORY D-281) |
| Sending emails | One request to Mailjet has exactly one recipient, as plain text. Tracking of openings and clicks is turned off in every request. The host is fixed, no redirect is followed and no proxy of the environment is used. No log line, error or error report has an address, a subject, a text, a key or an answer of Mailjet. Mailjet gets the id of the trial as the name of the email, so that it does not send it twice (MEMORY D-281) |
| "Email me" | The German reply PDF is sent only to the user's own verified email address, on the user's explicit action; email transport uses TLS through Mailjet. Email is less protected than the app; the user is told this before sending |
| Links | Links in emails and notifications open the app, which requires login; they never contain tokens or ids that grant access on their own. A notification click opens only a path of the app itself: the service worker turns any other origin into `/` (MEMORY D-149) |

## 15. Logging and Monitoring

| Rule | Detail |
|---|---|
| Content | Logs contain ids, status, error codes, durations and token counts; **never** letter content, chat, tool input or tool results, MCP search queries, names, addresses, dates of birth, reference numbers, phone numbers, email addresses, tokens or keys; the token part of `/api/v1/downloads/{download_token}` is replaced by `***` in access logs and in `instance` of every error answer (after `429` the token still works). The search text of `GET /admin/users` can be an email address: access logs show the value of `search` as `***`, also when the name of the parameter is encoded or comes twice, and also for a refused request. No error answer and no audit entry repeats it. Backend error reports must leave out the query of the URL (MEMORY D-370) |
| Tool-call log | `llm_tool_calls`: tool name, round, success, error code, duration (§10a); kept **1 year**, then deleted by `purge_old_tool_calls` |
| Sentry, API and worker | `sentry-sdk` 3.1.0, off while `SENTRY_DSN` is empty; only a project in the EU region is accepted. **Allow list** (`core/error_report_event.py`): the event of the package is thrown away and a new one is built. It holds only: id, time, level, platform, environment, short commit id; API or worker; for each exception its type and module; for each frame the file relative to the project or the name of the foreign package, the function and the line, with source lines only for our own code; method and route template; name and id of the task; request id and account id; the fixed message of an own `ERROR` line and its extra fields from a short list of names. **Never:** the text of an error, local variables, the real path, query, headers, body, cookies, breadcrumbs, arguments of log lines and tasks, SQL, server name. Second barrier in `core/sentry.py`: no integration, and all collection, tracing, profiling, session pings and client reports are off. Reported are unexpected errors of requests, tasks after their last try, except the expected failures of MEMORY K-135 (a web page that is gone with 404 or 410, a PDF that is not readable), which are `WARNING` lines, and own `ERROR` lines; not `AppException`, validation errors, retries and cancelled requests. One error gives one report, also when it has an `ERROR` line directly before its raise and a second one at the end of the task; but each call that an AI provider refuses has a report of its own, because it names the model. At most 20 reports per minute and process, and 5 of one kind. A crash at the start of the app gives **no** report: it shows only in the log and in the health check of the host (MEMORY D-380) |
| Sentry, browser | Browser (`@sentry/react`, MEMORY D-302): off while `NEXT_PUBLIC_SENTRY_DSN` is empty; `dataCollection` collects no user info, cookies, headers, bodies or query strings; `beforeSend` keeps only the request method and the URL without query and fragment, and only `user.id` (the account id from `GET /me`, cleared on logout and on a user change); `beforeBreadcrumb` drops console breadcrumbs and removes query and fragment from breadcrumb URLs and replaces the token of a download path with `***` (MEMORY D-372); no session pings, no tracing, no Replay or feedback. Sentry project settings: Prevent Storing of IP Addresses, Require Data Scrubber and Default Scrubbers on, and the Advanced Data Scrubbing rule [Remove] [Anything] from [$user.geo.**], because Sentry derives the place from the IP address otherwise |
| Retention | Application logs and Sentry events: **30 days** |
| Admin audit log | Every admin action (DATA_MODEL `admin_audit_logs`); kept **2 years**, then deleted by a scheduled job |
| Alerts | Sentry alerts on new errors; repeated authentication failures, failed MCP token checks and 429 spikes are visible in logs |

## 16. GDPR (DSGVO)

> Legal statements below must be confirmed by a lawyer before public launch **(verify)**.

### 16.1 Roles

- **Controller:** the operating company (named in the Impressum).
- **Processors:** Supabase (database, auth, storage), Render (API, worker, Redis), Netlify (frontend), LLM providers, Mailjet (email), Stripe (payments, partly an independent controller), Sentry (errors of the browser, the API and the worker; in the EU region; the account id is the only personal value of a backend report, §15), browser push services (delivery only). Each needs a DPA and appears in the Datenschutzerklärung.

### 16.2 Legal bases and consent

| Processing | Legal basis |
|---|---|
| Account, letters, explanations, replies, reminders | Contract (Art. 6(1)(b)) |
| Health or social data inside letters | **Explicit consent** (Art. 9(2)(a)), collected at registration with the privacy terms (`privacy_terms_accepted_at`) and withdrawable by deleting letters or the account |
| Payments and invoices | Contract and legal retention duties (Art. 6(1)(b), (c)) |
| Duplicate check, identity data after deletion | Legitimate interest in preventing trial abuse and legal retention (Art. 6(1)(f), (c)) |
| Error monitoring, security logs, audit log, tool-call log | Legitimate interest in security (Art. 6(1)(f)) |
| Push notifications | Consent in the browser and in the settings |
| Contact details of authority staff from the user's letters (officer name, direct phone, email) as a contact history | Proposed: legitimate interest of the user in answering the authority (Art. 6(1)(f)); **verify** before production (MEMORY K-69) |

A **data protection impact assessment (DPIA, Art. 35)** is required before launch because special-category data is processed with AI **(verify)**.

### 16.3 Data subject rights

| Right | How the user exercises it |
|---|---|
| Access and portability (Art. 15, 20) | **"Download my data"** in the profile: a background job builds an encrypted ZIP (profile, letters with their header versions and translations, explanations, both chats, cases with reference numbers and contacts, versions, transactions, invoices list) and offers it through a one-time download token for each ZIP file; the files are deleted after 7 days. Never inside: identity hash, key versions, storage paths, ids of the database, tokens, error codes, prompts, search queries, costs, links of Stripe, data of an admin or of other users. The file of a page without a proven malware scan (§8) is left out, and the JSON says so. Every table that belongs to a user is in the export or has a written reason; a test checks this. Both chats are in `reply.json`, each under its own name: `explanation_chat` and `reply_chat`. Cases follow with T-411 (MEMORY D-371, D-390) |
| Rectification (Art. 16) | Profile editing; deadline correction; header correction (a new header version, PRD E-12) |
| Erasure (Art. 17) | Letter deletion (immediate, permanent); account deletion (soft delete with retention, §16.4), also for a read-only account and for one with an incomplete profile. Every table is on a list of deleted or kept data with a written reason; a test checks this (MEMORY D-373). Deleted data can remain in provider backups until those backups expire (Supabase: 7 days on the Pro plan, none on the Free plan, MEMORY K-09). The same is true for our own backup, which T-374 plans: it needs a fixed and short time after which it is deleted. Restored backups must re-apply deletions. The account id can stay in Sentry reports for up to 30 days after the deletion. It is a random id, and a report has no name and no email; but our database still links it to the email, name and date of birth that are kept for a limited time (§16.4) |
| Withdrawal of consent | Delete letters or the account; turn off push or email reminders |
| Objection and complaints | Contact address in the Datenschutzerklärung |

### 16.4 Retention

| Data | Kept until |
|---|---|
| Letters, header versions, translations, explanations, chats, replies, files | The user deletes them, or **3 years without login** (after two warning emails, at 30 days and 7 days before) |
| Cases, their reference numbers and contacts | Deleted with the last letter they come from (DATA_MODEL §5), or with the account |
| Profile | Account deletion or 3-year inactivity deletion |
| After account deletion: email, name, date of birth | Without an issued invoice: **90 days** after the day of the deletion. With one: **31 December of the 8th year after the year of the newest invoice**, but never less than these 90 days. A draft does not count; a void or uncollectible invoice does. The deletion saves the last day in `identity_data_retained_until` (Berlin days, MEMORY D-381). On the day after it, name, date of birth and email are deleted, the Supabase Auth user is removed, and only `identity_hash` remains for the duplicate check (a later registration of the same person gets no trial, DATA_MODEL §5); T-345 builds this job. **(Verify before the launch: may the email and the date of birth stay for the whole period of the invoices, MEMORY K-34)** |
| After account deletion: cards and bank accounts at Stripe | Until the payments have ended, usually a few minutes. A direct debit that is on its way is waited for first; this can take some working days |
| After account deletion: the customer at Stripe (email address and our user id) | As long as the email address stays here; then T-345 deletes it there too (MEMORY D-381, D-385) |
| Transactions and token usage | Never deleted (billing and cost evidence, DATA_MODEL §5); they contain no letter content, only ids, dates and token counts |
| Invoices | At least 8 years from the end of the year in which they were issued (§ 14b (1) UStG, § 147 (3) AO, checked on 2026-12-31); it can get longer while a tax assessment is open. No job deletes them |
| Data exports | Files: 7 days, or until a newer export is ready, a letter or the account is deleted (MEMORY D-373). The row (status and times, no content) stays 90 days without its files; T-347 builds this deletion (MEMORY D-371) |
| Places of files that must be deleted (`pending_file_deletions`) | At least 1 hour, and until the storage has deleted the file (§7) |
| Permissions for a false identity match (`shared_identity_permissions`, only the email) | Until the next hourly job after the use or after the end (14 days). An account deletion does not touch them, because they belong to an email before an account exists (MEMORY D-375) |
| After account deletion: subscriptions, date of the deletion, of the disabled login and of the end of the payments | As long as the account row; it proves the deletion and the plan of the invoices. The last day of the identity data stays there too (T-344) |
| Logs and Sentry | 30 days |
| Admin audit log | 2 years |
| Stripe events | 1 year |
| Tool-call log (`llm_tool_calls`) | 1 year |
| MCP access tokens | Never deleted, only revoked (they hold no personal data of users; DATA_MODEL §5) |

Scheduled jobs perform these deletions; each job's selection rule is tested.

### 16.5 Data breaches

1. Contain: revoke sessions, rotate affected keys and secrets.
2. Assess which data and users are affected (audit log, logs).
3. Report to the supervisory authority within **72 hours** if required (Art. 33).
4. Inform affected users without undue delay if the risk is high (Art. 34).
5. Record the incident and lessons in MEMORY.md.

## 16a. Development and Test Data

- Real letters (also the developer's own) are never committed to Git, never used in automated tests and never sent to a test LLM key without need.
- The RAG evaluation set (RAG.md) uses **anonymised** letters, stored outside the repository.
- Automated tests use invented names, addresses and numbers only.
- Development and production use separate Supabase projects, keys and Stripe modes.

## 17. Security Testing

| What | How |
|---|---|
| Access control | API tests: other user's resource → 404; admin without `aal2` → 403; admin endpoints return no encrypted content |
| Encryption | Unit tests: round trip, wrong associated data fails, old key version readable, rotation converts values |
| Upload | Tests with wrong magic bytes, oversized files, too many pages, PDF with JavaScript, EICAR test file for ClamAV |
| Download tokens | Expired, reused and foreign tokens are rejected |
| Prompt injection | Test letters containing instructions ("ignore previous instructions…") must not change the output format or reveal the system prompt (RAG.md evaluation); a letter asking the model to call tools for another letter or another authority must not reach other data |
| AI tools | Unit tests: tool handlers use only the scope from the backend; unknown tool and invalid input return error results; search query longer than 500 characters rejected; the loop stops after `LLM_MAX_TOOL_ROUNDS`; `get_letter_details` finds only the letter of its scope, `update_reply_preview` refuses a holder of another letter, reads no stored preview and saves nothing, and no tool can write with the session of the loop; hidden fields are in no text for a model; `llm_tool_calls` rows contain no input or result |
| MCP server | MCP tests: request without, with wrong, revoked or expired token → same 401; request with `Origin` header → 403; user-scoped tools not listed; no tool, resource or prompt returns personal data; per-token and failed-token rate limits return 429; stdio refuses to start in production; tokens and queries do not appear in logs |
| Placeholders | Generated letters contain no real profile data before rendering; unknown placeholders block rendering |
| Notifications | Reminder emails and push payloads contain no authority name or letter details |
| Fail closed | Scanner unavailable → file stays unprocessed and the task retries |
| Enumeration | Login, registration and password reset responses do not reveal whether an account exists |
| Webhooks | Invalid signature rejected, duplicate event ignored |
| Rate limits | Exceeding each limit returns 429 |
| Logging | Tests assert that log records of sensitive operations contain no personal fields |
| Dependencies | `pip-audit`, `npm audit` in CI |

## 18. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-19 | 0.1 | First draft from developer decisions: AES-256-GCM with key versions for columns and files, backend-streamed downloads with 15-minute one-time tokens, 10 MB / 10 pages, ClamAV, placeholders instead of profile data for the LLM, provider requirements (DPA, no training, minimal retention, EU preferred), rate limits, 12-character passwords with leaked-password check, sessions 30 days (user) / 8 hours (admin), 30-day logs, 2-year audit log, data export, 3-year inactivity deletion, identity data kept until invoice retention ends, Dependabot and CI audits |
| 2026-11-19 | 0.2 | Final review: corrected internal section references; generic login errors; whole-file download responses for single-use tokens; ClamAV fail-closed; Redis protection; new §14a (generic reminder content, "Email me" rules, safe links); backup retention note for erasure; Supabase Auth user removed on purge and no trial for re-registration; new §16a (development and test data); extra security tests |
| 2026-11-19 | 0.3 | Vertex AI credentials listed among the most sensitive secrets |
| 2026-11-19 | 0.4 | Aligned with RAG 0.2: knowledge chunks and last 10 chat messages in §9.1, German letter without recipient address (template), fallback model before failure, chat message length limit |
| 2026-11-19 | 0.5 | Aligned with DESIGN 0.1: download endpoint listed as token-protected public endpoint, download tokens removed from access logs, recent login for account deletion |
| 2026-11-19 | 0.6 | Aligned with DESIGN 0.2: no caching of API responses |
| 2026-11-21 | 0.7 | LLM tool calling and MCP (PRD 0.16, ARCHITECTURE 0.23, DATA_MODEL 0.10): principle 7; tool-call log and MCP access tokens as data classes; MCP client in access rules; `/mcp` as token-protected endpoint; tools in §9.1; §10 with limited tools and tool results as data; new §10a (tool scope from the backend, input checks, one writing tool, round limit, MCP public data only, 32-byte tokens stored as hash, same 401 for every bad token, admin-only management, no browser access, stdio not in production, queries at most 500 characters and never stored); MCP rate limits; logging, retention and tests |
| 2026-11-21 | 0.8 | Aligned with RAG 0.3: authority recognition as its own text-only step in §9.1 |
| 2026-11-21 | 0.9 | Aligned with RULES 0.4: command `run_mcp_server_local`, caller `mcp_local` |
| 2026-11-22 | 0.10 | §12: secret scanning and push protection confirmed for the public repository (MEMORY K-21, D-051) |
| 2026-11-22 | 0.11 | References to the API design document changed to `API_DESIGN.md` and `API_DESIGN §` (MEMORY D-105) |
| 2026-11-23 | 0.12 | §12: ReDoc (`/redoc`) disabled in every environment (MEMORY D-109) |
| 2026-11-23 | 0.13 | §12: exact security header values of the API (MEMORY D-111) |
| 2026-11-23 | 0.14 | §12: exact CORS rules of the API (MEMORY D-112) |
| 2026-11-25 | 0.15 | §4.3: token verification with the JWKS public keys, key cache and non-blocking fetch (MEMORY D-053); §7, §13: `SUPABASE_SERVICE_ROLE_KEY` renamed to `SUPABASE_SECRET_KEY` (MEMORY D-052) |
| 2026-11-29 | 0.16 | §5.4: the identity hash key is never equal to an encryption key and is permanent; only a leaked key is replaced, and then purged people could get a second trial (T-045, MEMORY D-124) |
| 2026-12-01 | 0.17 | §7: inline download responses (PDF preview, original page view) may be framed only by the frontend origin; "open in a new tab" on phones; §12: inline responses of `GET /downloads/{download_token}` send `frame-ancestors` with the frontend origin, everything else keeps `'none'`; the frontend CSP allows the API origin as a frame source (MEMORY D-059) |
| 2026-12-01 | 0.18 | §12: frontend cookie `NEXT_LOCALE` with its attributes, the Server Action that sets it and the `Origin` check of Next.js; legal check K-40 (T-050, MEMORY D-139) |
| 2026-12-02 | 0.19 | §4.2: the browser keeps the Supabase session in `localStorage`; the risk and its protection (T-055, MEMORY D-145) |
| 2026-12-02 | 0.20 | §14a: a notification click opens only a path of the app itself (T-059, MEMORY D-149) |
| 2026-12-03 | 0.21 | §12: `pip-audit` fails on any known vulnerability (it has no severity filter); exceptions only with `--ignore-vuln` and a MEMORY entry (T-064, MEMORY D-129) |
| 2026-12-03 | 0.22 | §12: `npm audit --audit-level=high` checks all packages of `package-lock.json`, dev packages too; low and moderate findings do not fail (T-066, MEMORY D-151) |
| 2026-12-03 | 0.23 | §12: Dependabot version updates weekly with a 7-day cooldown; alerts and security updates turned on in the repository settings (T-068, MEMORY D-153) |
| 2026-12-03 | 0.24 | §4.1: leaked-password check in the backend with Have I Been Pwned k-anonymity, fail open; every new password through the backend; §4.2: 30-day user session limit in the backend, no Supabase time-box on the Free plan (T-070, MEMORY D-170) |
| 2026-12-04 | 0.25 | §4.2: the authentication time for the 30-day and 8-hour limits is the smallest `amr` timestamp (session start); the 5-minute recent login uses the `password` timestamp in `amr`; §4.3: read the MFA level (`aal`) and the authentication time (`amr`) (T-071, MEMORY D-172) |
| 2026-12-05 | 0.26 | §4.3: ES256 only, required claims, exact `iss` from `SUPABASE_JWT_ISSUER`, key fetch with 3-second timeout and no retry, fetch for an unknown `kid` at most every 30 seconds, 30-second wait after a failed fetch, `503` when no keys are available, general client text with the reason only in the log (T-075, MEMORY D-176) |
| 2026-12-05 | 0.27 | §4.3: account check after the token check (no row or `registered` → `401 invalid_token`, `deleted` or `purged` → `403 account_deleted`, INFO log without ids); the log rule reference is RULES §8 (Logging), not §7 (Error Handling) (T-076, MEMORY D-177) |
| 2026-12-09 | 0.28 | §11: how requests are counted (fixed window, `Retry-After`) and what happens when Redis is down (a fail-open or fail-closed rule per limit, one WARNING line without the identifier) (T-079, MEMORY D-180) |
| 2026-12-09 | 0.29 | §11: who is counted (HMAC identifier of the client IP address, IPv6 per /64, the user id), the client IP rule with `TRUSTED_PROXY_COUNT`, every request except `/health` and CORS preflights, the fail rule per group, the one-day window from 00:00 UTC; §13: `RATE_LIMIT_IP_HASH_KEY` (T-080, MEMORY D-181) |
| 2026-12-10 | 0.30 | §4.3: session check after the token check and the general limit per user, before the account is read; 30 days or more → `401 session_expired` and the current Supabase session is ended; a failed end keeps the answer, with one WARNING line (T-393, MEMORY D-184) |
| 2026-12-11 | 0.31 | §11: a limit per email for the signup code check (5 in 15 minutes, counted over all IP addresses, in addition to the limit per IP address); the identifier is the HMAC-SHA256 of `email:` and the lowercase email with `RATE_LIMIT_IP_HASH_KEY`; every request for every email is counted; fail closed when Redis is down (T-398, MEMORY D-191) |
| 2026-12-12 | 0.32 | §11: a limit per email for the signup code resend (3 in 15 minutes, counted over all IP addresses, in addition to the limit per IP address); the same HMAC identifier as the code check, with its own counter; every request for every email is counted before the account lookup; fail closed when Redis is down (T-087, MEMORY D-192) |
| 2026-12-12 | 0.33 | §4.1: a reset email only for a `verified` or `active` account; §11: a limit per email for the password reset request (3 in 15 minutes, counted over all IP addresses, in addition to the limit per IP address); the same HMAC identifier as the code check, with its own counter; every request for every email is counted before the account lookup; fail closed when Redis is down (T-088, MEMORY D-193) |
| 2026-12-12 | 0.34 | §4.2: a new password ends all other sessions and keeps the current one; the 5-minute rule also for a new password, where an `otp` entry also counts; §11: the new password endpoint is in the authentication limit (T-391, MEMORY D-194) |
| 2026-12-13 | 0.35 | §5.5 (new): reactivation code hash with `REACTIVATION_CODE_HASH_KEY`, bound to the user id; the key can be replaced at any time; §13: the key is among the most sensitive secrets (T-399, MEMORY D-196) |
| 2026-12-18 | 0.36 | §2: reference numbers and staff contacts come from letter headers; §5.6 (new): case reference hash with `CASE_REFERENCE_HASH_KEY`; §9.1: translation and letter chat, placeholders without a reference number; §13: the new key; §15: no phone numbers in logs; §16: legal basis of staff contacts (K-69), export, rectification and retention of headers and cases (MEMORY D-250–D-256) |
| 2026-12-20 | 0.37 | §15: browser Sentry with `@sentry/react`: off without a DSN, `dataCollection` off, the scrub list, no session pings or tracing; Sentry project settings for IP addresses, scrubbers and `$user.geo.**` (T-369, MEMORY D-302) |
| 2026-12-23 | 0.38 | §4.1, §4.2: the API requires the second factor of a user with 2FA on every endpoint that needs a login, also after a password reset link, and refuses when row level security hides the factors (T-432, MEMORY D-211) |
| 2026-12-23 | 0.39 | §5.2: the associated data of a file is bucket and path; §7: limits and content types of the buckets, the paths of all buckets and their check, no overwriting, files only through `core/file_storage.py` (T-128 – T-131, MEMORY D-212) |
| 2026-12-23 | 0.40 | §8: the steps in the order of the work and where they run, the exact rules for type and PDF, the limits for the work on one PDF, image cleaning only after the malware scan (T-132, T-133, MEMORY D-213) |
| 2026-12-23 | 0.41 | §8: the rules of the malware scan (what counts as clean, age and completeness of the signatures); §12: the two scanner services, their networks and the known limit of the updater (T-136 – T-138, MEMORY D-214) |
| 2026-12-23 | 0.42 | §7: Redis holds only the hash of a download token, used with one `GETDEL`; result of the browser check of the PDF viewers; §12: the exact policy of inline downloads, what Redis holds; §15: the token is also hidden in error answers (T-139, T-140, MEMORY D-215) |
| 2026-12-24 | 0.43 | §10: how untrusted text is escaped, and the known limit of text inside a page image (T-155, MEMORY D-075) |
| 2026-12-24 | 0.44 | §10a.1: how the scope of a tool is enforced in code (T-163, MEMORY D-076) |
| 2026-12-24 | 0.45 | §12: rule for web addresses that our server opens, checked when saved (T-171) and before each connection (T-175) (MEMORY D-219) |
| 2026-12-24 | 0.46 | §7: when files of knowledge sources are deleted; §8: the differences for PDFs of knowledge sources, and that the worker scans them (T-173, MEMORY D-220) |
| 2026-12-24 | 0.47 | §12: the check of every resolved IP address is built; new row "Requests of the crawler" (T-175, T-176, MEMORY D-221) |
| 2026-12-24 | 0.48 | §10: how a crawled page is parsed safely, with our own reader on lxml instead of trafilatura (T-177, MEMORY D-078) |
| 2026-12-25 | 0.49 | §7: rows before files for letters, no page on the disk before it is encrypted; §8: rules for the upload of letters (T-215, T-216, MEMORY D-225) |
| 2026-12-25 | 0.50 | §8: 120 seconds for the body of an upload, an original page only after the malware scan; §11: letter uploads at the same time (T-235, MEMORY D-226) |
| 2026-12-26 | 0.51 | §4.2: what the logout does, how long it waits, and its known limit (T-463, MEMORY D-351) |
| 2026-12-26 | 0.52 | §4.2: the known limit of the logout also covers a device with a wrong clock (T-463) |
| 2026-12-26 | 0.53 | §8: the key of an upload counts only for its own user and is never logged; §12: request header `Idempotency-Key` allowed (T-461, MEMORY D-227) |
| 2026-12-26 | 0.54 | §8: the limits for reading the text of a PDF of a knowledge source (T-178, MEMORY D-079) |
| 2026-12-26 | 0.55 | §8: every file of a knowledge source is scanned before anything reads it, and what each result means; §12: the crawler reads the links of a page only after its scan (T-184 – T-186, MEMORY D-330) |
| 2026-12-26 | 0.56 | §7: the daily job for files without a source and its safety brake; §8: an infected source loses all its chunks (T-187, T-188, MEMORY D-331) |
| 2026-12-26 | 0.57 | §10a.1: the tools of the letter chat, the check for a tool that needs an authority, who pays the tokens; §10a.2: how the authority of an MCP client is handled; the query limit is a constant (T-198, T-223, MEMORY D-333) |
| 2026-12-26 | 0.58 | §5.3: what a trigger allows when a new key rewrites a header version (T-404, MEMORY D-334) |
| 2026-12-26 | 0.59 | §5.3: text and PDF of a locked reply document get a new key together, and the order of the steps (T-247, MEMORY D-336) |
| 2026-12-26 | 0.60 | §9.1: the reply chat also sends the open questions, and a German letter with a wrong placeholder, a brace or a reference number is invalid output; §10a.1: `update_reply_preview` also changes the open questions (T-248, T-253, T-262, MEMORY D-337) |
| 2026-12-27 | 0.61 | §9.1: placeholders are checked before the filling and not after it, the five sender values, missing data (T-263, MEMORY D-338); §10a.2: format check, moment of the end, last use, no prefix in the audit log (T-286, T-287, MEMORY D-229) |
| 2026-12-27 | 0.62 | §9.2: only invented letters until K-123 is answered, and the EU locations of the models; §13: errors and log lines of Google Cloud (T-142, T-149, MEMORY D-339, D-340) |
| 2026-12-27 | 0.63 | §9.1: the German letter also gets the open questions of the preview (T-465, MEMORY D-341) |
| 2026-12-27 | 0.64 | §10a.1: all limits of a tool-calling loop, and which tool calls have a row or only a log line (T-165, T-166, MEMORY D-343) |
| 2026-12-27 | 0.65 | §10a.1: no tool writes any more, the owner check in one statement, fields that the model never sees, the limit for the text of the results and the repeated call; §17: their tests (T-254, MEMORY D-344) |
| 2026-12-27 | 0.66 | §10: the chat limit under the lock of the letter, no answer without a transaction; §10a.1: a changed preview is never overwritten; §11: a retry counts for the chat limit of requests (T-255 – T-258, MEMORY D-345) |
| 2026-12-28 | 0.67 | §10, §10a.1: the usage limit of one letter and its three checks (T-466, MEMORY D-346) |
| 2026-12-28 | 0.68 | §10a.1: `update_reply_preview` gets the preview from the caller in a holder with the letter id, reads nothing itself and may run again (T-256, MEMORY D-348) |
| 2026-12-28 | 0.69 | §15: the search text of an admin is masked in the access log (T-327, MEMORY D-370) |
| 2026-12-28 | 0.70 | §3: which admin views write an audit entry, and why two lists write none (T-325, T-327, T-328, T-331, MEMORY D-370) |
| 2026-12-29 | 0.71 | §7: files of a data export and why none stays behind; §11: what counts for the export limit; §16.3: what is never in an export; §16.4: files and row of an export (T-339 – T-341, MEMORY D-371) |
| 2026-12-29 | 0.72 | §16.4: the row of an export stays 90 days without its files (T-347, MEMORY D-371) |
| 2026-12-29 | 0.73 | §15: the browser Sentry replaces the token of a download path in a breadcrumb (T-351, MEMORY D-372) |
| 2026-12-29 | 0.74 | §4.2: what the account deletion does with the sessions and the login, admins refused; §7: no file is forgotten after a deletion; §11: `DELETE /me` in the authentication limit; §16.3, §16.4: list of deleted and kept data, the new table (T-234, T-337, MEMORY D-373). The header had stayed at 0.72 |
| 2026-12-29 | 0.75 | §10: a new try of a failed preview has a usage limit too; §11: the start of a preview counts in the chat limit (T-252, MEMORY D-349) |
| 2026-12-29 | 0.76 | §5.3: a new key needs two deploys, the order of the file steps, and when the old key can be removed (T-348, T-349, MEMORY D-374) |
| 2026-12-30 | 0.77 | §4.2: a logout acts at once and ends after 3 seconds, also with an old token and without a network; no late answer brings a session back; one more case of the known limit (T-464, MEMORY D-355) |
| 2026-12-30 | 0.78 | §4.2: requests to Supabase Auth end after 10 seconds, what does not end a session, and no request without a token (T-467, MEMORY D-356) |
| 2026-12-30 | 0.79 | §5.4, §16.4: the permission for a false identity match and how long it is kept (T-397, MEMORY D-375); §5.3: the way back to an older key (MEMORY D-376) |
| 2026-12-30 | 0.80 | §12: requests to push services; §2, §14a: the address and the keys of a push subscription, encrypted messages, shared devices (T-319, T-320, MEMORY D-377) |
| 2026-12-30 | 0.81 | §12: no `xn--` in the host of a push address (MEMORY D-377) |
| 2026-12-30 | 0.82 | §14a: push on a shared device is removed, not moved, and what the browser stores; §4.2: a logout ends push (T-323, MEMORY D-379) |
| 2026-12-30 | 0.83 | §10a.2: errors without a text, read-only sessions, logs and tracing of the SDK off; the `Origin` rule is checked against the specification (T-285, T-288, T-294, MEMORY D-275, D-276, K-26) |
| 2026-12-30 | 0.84 | §10a.2: the MCP server over HTTP: order of the checks, token, no browser, no stream, rows of the calls; §11: the two limits per token, parallel calls and the time limit; §12: no CORS permission for `/mcp` (T-290 – T-293, MEMORY D-277, D-278) |
| 2026-12-30 | 0.85 | §15: Sentry for API and worker with an allow list; §13: the DSN is a secret; §16.1: what a report holds and the EU region (T-368, MEMORY D-380) |
| 2026-12-30 | 0.86 | §15: when one error gives one report, and no report of a crash at the start; §16.3: the account id in Sentry reports after a deletion (T-368, MEMORY D-380) |
| 2026-12-31 | 0.87 | §16.4: how long the identity data of a deleted account and the invoices stay, with the sources; the open question for a lawyer (T-344, MEMORY D-381, K-34) |
| 2026-12-31 | 0.88 | §16.3: the data export has both chats, each under its own name (T-416, MEMORY D-390) |
| 2026-12-31 | 0.89 | §5.6: the exact normalisation and form of the case reference hash; §5.3: the history of the cases can only get a new key; §2: `user_authority_cases` holds a number too (T-410, MEMORY D-382) |
| 2026-12-31 | 0.90 | §5.2, §6, §16.3: encryption and backups of the providers confirmed; §9.2: the answers about Google that are known, and what is open; §12: Key Value of Render has no password inside the private network by default (T-372, T-373, MEMORY D-279) |
| 2026-12-31 | 0.91 | §6, §16.3: no backup on the Free plan, and the rules for our own planned backup; §9.2: the three groups of models in the abuse monitoring of Google (T-373, T-374, MEMORY D-279, K-123) |
| 2026-12-31 | 0.92 | §12: the exact list of hosts for the web pages of the seed file (T-192, MEMORY D-391) |
| 2027-01-01 | 0.93 | §15: the expected failures of a task that give no error report (MEMORY K-135) |
| 2027-01-01 | 0.94 | §14a: rules for sending emails; §6: the backup of the self-hosted production (T-270, T-314, MEMORY D-280, D-281) |
| 2027-01-01 | 0.95 | §14: only a test key, what the browser and Stripe get, one open payment page, the check of the links, and what no log line has (T-302 to T-305, MEMORY D-282) |
| 2027-01-02 | 0.96 | §14: the rules of the webhook and who gets a paid plan; §11: the limits of the webhook and of the repair for one user (T-307 to T-310, MEMORY D-283) |
| 2027-01-02 | 0.97 | §14, §16.4: how the payments of a deleted account end, and how long cards, bank accounts and the customer stay at Stripe (T-338, MEMORY D-385) |
| 2027-01-02 | 0.98 | §7, §16.4: the jobs for files without a source, for old exports and for ended permissions run every hour (T-469, MEMORY D-284) |
