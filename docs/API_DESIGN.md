# API_DESIGN

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.78
**Status:** Draft
**Last updated:** 2027-01-02

> This document answers **what the API looks like from the outside**: conventions, access rules, every endpoint with request, response and errors, the error format, and the MCP endpoint for external AI clients.
> Product rules: PRD.md · Flows, layers, configuration: ARCHITECTURE.md · Tables and statuses: DATA_MODEL.md · Auth, encryption, rate-limit values, file checks: SECURITY.md · AI steps and their error codes: RAG.md
> Items marked **(verify)** must be confirmed in the provider documentation during implementation.

---

## 1. Conventions

### 1.1 Base path and versioning

| Rule | Detail |
|---|---|
| Base path | All endpoints start with **`/api/v1`**. Exceptions: `GET /health` (ARCHITECTURE §13), which returns `200` `{ "status": "ok" }` and no other data, and the MCP endpoint **`/mcp`** (§6), which speaks the MCP protocol instead of REST |
| Versioning | Only a breaking change creates `/api/v2`; adding fields or endpoints is not breaking. Clients must ignore unknown response fields |
| Transport | HTTPS only; JSON bodies in UTF-8 (`Content-Type: application/json`), except file uploads (`multipart/form-data`) and file downloads |

### 1.2 URL naming

- Resources are **plural nouns in kebab-case**: `/letters`, `/knowledge-sources`, `/chat-messages`.
- Path ids are **UUIDs**. Human-readable numbers (`customer_number`, `transaction_number`) are only fields, never path parameters.
- Child resources are nested at most one level below their owner: `/letters/{letter_id}/reply`, `/letters/{letter_id}/reply/chat-messages`.
- A **singleton** child has a singular name: `/letters/{letter_id}/reply`, `/letters/{letter_id}/reply/draft`, `/me`.
- An action that is not create, read, update or delete is a `POST` to a verb sub-path: `/letters/{letter_id}/retry`, `/letters/{letter_id}/reply/draft/lock`, `/admin/knowledge-sources/{knowledge_source_id}/reindex`.
- Path parameter names are full words: `{letter_id}`, `{chat_message_id}`, `{reply_version_id}` (full-word naming rule in the developer's user-level instructions; allowed abbreviations: RULES §2).

### 1.3 JSON

| Rule | Detail |
|---|---|
| Field names | **snake_case**, identical to the Pydantic schema and, where possible, the database column without `_encrypted` |
| Unknown request fields | Rejected with `422 validation_failed` (SECURITY §12) |
| Missing values | Returned as `null`; fields are never omitted from a response |
| Enum values | Lowercase snake_case strings exactly as in DATA_MODEL (`processing`, `per_authority`, `sepa_debit`) |
| Booleans | `is_` / `has_` prefix for flags that are not DATA_MODEL columns (`is_read_only`, `is_retryable`) |
| Money | Integer **cents** + ISO currency: `"price_amount_cents": 499, "currency": "EUR"` |
| Text from users or AI | Returned as plain text; the frontend renders it as text, never as HTML (SECURITY §12) |
| Caching | Every API response has `Cache-Control: no-store`; the PWA service worker never caches API requests (SECURITY §12) |

### 1.4 Dates and times

| Kind | Format | Example |
|---|---|---|
| Timestamp | ISO 8601 in **UTC** with `Z`, seconds precision | `"created_at": "2026-11-19T21:43:00Z"` |
| Date only | ISO 8601 date | `"effective_deadline": "2026-12-03"` |
| Date range query | `from` and `to` as dates, both inclusive, interpreted in Europe/Berlin | `?from=2026-11-01&to=2026-11-30` |

Rules of a date range (`core/list_period.py`): both days are optional; without one of them the list is open on that side. Each day counts from midnight to midnight in Berlin, so it has 23 or 25 hours when the clock changes. A row without the counted time is only in a list without a range. `to` before `from` is `422 validation_failed` with `out_of_range` at `/query/to`; a day before 2000-01-01 or after 2100-12-31 is `out_of_range`, and any other form than `YYYY-MM-DD` is `invalid_format`, both at the wrong parameter.

The frontend shows dates as `DD.MM.YYYY` and times in Europe/Berlin. Calendar months for limits are Europe/Berlin months (DATA_MODEL §1).

### 1.5 Methods and success codes

| Method | Use | Success |
|---|---|---|
| `GET` | Read; never changes data (two exceptions: `last_login_at`, §2.5, and the audit entry of the admin views, §5.7) | `200` |
| `POST` (create) | Create a resource | `201` with the created resource |
| `POST` (async work) | Start background work (upload, generation, chat answer, export, re-index) | `202` with the resource in status `queued` |
| `POST` (action) | Synchronous action | `200` with the changed resource |
| `PATCH` | Partial update; only sent fields change | `200` with the full resource |
| `DELETE` | Delete | `204` without body |

`PUT` is not used.

### 1.6 Pagination

List endpoints that can grow use page numbers:

```
GET /api/v1/letters?page=2&page_size=20
```

| Parameter | Default | Limits |
|---|---|---|
| `page` | 1 | ≥ 1 |
| `page_size` | 20 | 1–100 |

Response envelope:

```json
{
  "items": [ ... ],
  "page": 2,
  "page_size": 20,
  "total_items": 47,
  "total_pages": 3
}
```

A `page` beyond the last page returns an empty `items` list (not an error). With no items, `total_items` and `total_pages` are 0. Default order: newest first (`created_at` descending), unless the endpoint says otherwise. Short lists that are naturally small (authorities for users, cases of one user, header versions of one letter, push subscriptions, chat messages of one letter, reply versions) are returned as a plain `items` array without page fields.

### 1.7 Background work and polling

- Background work uses the common status model (ARCHITECTURE §7.9): `queued → processing → ready | failed`. Knowledge sources start with `pending` and end in `indexed` instead of `ready`; data exports can also become `expired`.
- The starting `POST` returns `202` with the resource; the frontend then **polls the normal `GET` of that resource** (no separate status endpoints) every `NEXT_PUBLIC_POLL_INTERVAL_MS` while any status in the response is `queued`, `pending` or `processing`, and stops when none is (ARCHITECTURE §6, MEMORY D-147).
- A failed item has an `error_code` (lowercase snake_case). Error codes of AI steps: RAG §8.1; of ingestion: RAG §4; of malware scanning: SECURITY §8. `is_retryable` tells the frontend whether a retry button is shown.

| Resource | Status field | Poll with |
|---|---|---|
| Letter | `processing_status` (+ `processing_step`) | `GET /letters/{letter_id}` |
| Bengali reply preview, chat answers, draft, version emails | `generation_status` / `processing_status` / `email_delivery_status` | `GET /letters/{letter_id}/reply` |
| Data export | `export_status` | `GET /me/data-exports` |
| Knowledge source | `indexing_status` | `GET /admin/knowledge-sources/{knowledge_source_id}` |

### 1.8 Files

**Upload:** `multipart/form-data`. File checks and limits: SECURITY §8. A whole upload request may be at most **30 MB** (`MAX_UPLOAD_REQUEST_MB`); the frontend compresses images before upload (ARCHITECTURE §6).

**Download (letter pages, reply PDFs, data exports):** no signed storage URLs (SECURITY §7). Two steps:

1. An authenticated `POST …/download-token` (or the lock action) checks ownership and returns a one-time path:

   ```json
   { "download_url": "/api/v1/downloads/3f1c…e9", "expires_at": "2026-11-19T21:58:00Z" }
   ```

2. The browser loads `GET /api/v1/downloads/{download_token}` (no Bearer token needed; the frontend prefixes `NEXT_PUBLIC_API_BASE_URL`). The token is valid once, for 15 minutes. It is used up also when the file cannot be read after that, so the frontend asks for a new token for every view and every download. If Redis is down, creating and using a token answer `503 service_unavailable` (MEMORY D-215).

The token remembers whether the file is shown in the browser (`inline`, PDF preview and page view) or saved (`attachment`). File names never contain personal data:

| File | Download file name |
|---|---|
| Letter page | `letter_page_<page number>.<jpg|png|pdf>` (a HEIC page gives no token, §4.5; after the re-encoding of T-135 there is none any more) |
| Reply PDF (draft preview) | `reply_draft_<transaction number>.pdf` |
| Reply PDF (version) | `reply_<transaction number>_v<version number>.pdf` |
| Data export (one part) | `behoerdenbrief-data-<YYYY-MM-DD>-part-<part number>-of-<number of parts>.zip`; the day of the request in Berlin (MEMORY D-371) |

### 1.9 Rate limits

Limits and values: SECURITY §11. Every endpoint below names its group: **general** (every request except `GET /health` and CORS preflights: counted per IP address, and also per user on every endpoint that needs a login), **authentication** (registration, codes, reset, reactivation), **upload**, **chat**, **export**, **mcp** (per MCP access token). An exceeded limit returns `429 rate_limited` with a `Retry-After` header (the seconds until the window ends, rounded up; a browser can read it, SECURITY §12). If Redis is down, the general limits let the request pass; the authentication, upload, chat, export and mcp limits answer `503 service_unavailable` (SECURITY §11, MEMORY D-181). The group mcp has two limits, per minute and per day; a request that the minute refuses does not count for the day. Failed MCP token checks count per IP address with the value of authentication, but with a counter of their own, so a client with a revoked token locks nobody out of the registration; they also answer `503` when Redis is down. A request to `/mcp` with an `Origin` header is counted nowhere.

**MCP requests at the same time** have their own limit too (§6, SECURITY §11, MEMORY D-277): the fifth one of one access token gets `429 rate_limited` at once, and the ninth one in a server process waits up to 10 seconds and then gets `503 service_unavailable`. Both answers have a `Retry-After` header with 10 seconds.

**Letter uploads at the same time** have their own limit, because their files are in the memory of the server (SECURITY §11, MEMORY D-226). One user has one upload at a time: a second one gets `429 rate_limited` at once. This counts in one server process; for the same `Idempotency-Key` it counts in all of them (§4.5). One server process runs 4 uploads: the next one waits up to 10 seconds and then gets `503 service_unavailable`. Both answers have a `Retry-After` header with 10 seconds, and no byte of the body was read.

### 1.10 Language of responses

The API returns **no UI text**. Labels, messages and translations (English, Bengali) live in the frontend (`messages/en.json`, `messages/bn.json`); the frontend chooses the text by the error `code` (§3). Content written by the AI (explanation, preview, chat answers) is Bengali; the German letter is German.

### 1.11 OpenAPI

- FastAPI generates the OpenAPI document from the routers; the frontend types in `lib/api/schema.d.ts` are generated from it (ARCHITECTURE §6, §10). `/docs` and `/openapi.json` are disabled in production (SECURITY §12).
- Every route sets `operation_id` to its handler function name, which is a full-word verb phrase (`upload_letter`, `get_letter_by_id`, `lock_reply_draft`).
- Every route sets `tags` to its feature name (`users`, `letters`, `replies`, …) and declares its error responses with the problem schema (§3).
- Pydantic schema names (in each feature's `schemas.py`): **`<Resource><Action>Request`** for request bodies and **`<Resource>Response`** for responses, in full words, e.g. `RegistrationCreateRequest`, `LetterUpdateRequest`, `LetterResponse`, `LetterListItemResponse`, `ReplyStateResponse`, `ReplyDraftLockRequest`, `ReplyDraftLockResponse`, `PaginatedResponse[LetterListItemResponse]`, `ProblemDetailsResponse`. The objects shown in this document (Letter, HeaderVersion, DataExport, KnowledgeSource, Plan, …) are the `<Resource>Response` schemas.

### 1.12 Field limits

Validated by the request schemas; a violation returns `422 validation_failed` with field error `too_short`, `too_long` or `invalid_format`. Text is trimmed before checking.

| Field | Limit |
|---|---|
| `first_name`, `last_name` | 1–50 characters; only Latin letters, the space, the hyphens `-` `‐` `‑` `–`, the apostrophes `'` `’` `ʼ` and the period `.`, with at least one Latin letter (`invalid_format`; MEMORY D-189) |
| `date_of_birth` | ISO text `YYYY-MM-DD` only (`invalid_format`); in the past; the person is at least **18 years** old on today's date in Berlin (field error `minimum_age_not_met`; MEMORY D-189) |
| `address_line` | 1–100 characters; no control character, no line break and no invisible sign, also not the two joiners of Bengali words (`invalid_format`; MEMORY D-338): the German letter prints the address |
| `postal_code` | Exactly 5 digits `0`–`9` (German postal code) |
| `city` | 1–50 characters; the same signs as in `address_line` |
| Header: `department`, `officer_name` | 1–100 characters |
| Header: `phone` | 1–30 characters |
| Header: `email` | 3–254 characters, an email address |
| Header: `name` (receiver) | 1–100 characters |
| Header: `address` (sender, receiver) | 1–200 characters, at most 6 lines (`too_long`). Each line is trimmed and empty lines are removed. A longer one from the AI is dropped, never cut (RAG §8.1) |
| Header: `letter_date` | ISO text `YYYY-MM-DD` only (`invalid_format`); from `2000-01-01` to `2100-12-31` (`out_of_range`) |
| Header: `reference_numbers[]` | at most 10 items; `label` 1–50 characters, `value` 1–50 characters with at least one letter or digit (`invalid_format`), `kind` one of `aktenzeichen`, `kundennummer`, `bg_nummer`, `versichertennummer`, `other` |
| Header: every text | No control character, no line break (only between the lines of an address), no half of a character and not only invisible signs (`invalid_format`, MEMORY D-383). `null` means "not known" and is allowed for every value of the sender and the receiver and for `letter_date` |
| Header: `deadlines[]` | read-only: a request with `deadlines` gets `422` (`invalid_format`); copied unchanged from the version before (PRD E-07, E-11); `quote` 1–300 characters |
| `message_text` (chat) | 1–1,000 characters (`REPLY_CHAT_MESSAGE_MAX_CHARACTERS`) |
| `device_description` | 0–200 characters; no control characters |
| `email` | Checked with `email-validator` (`validate_email`, `check_deliverability=False`, `allow_smtputf8=False`), at most 254 characters, stored in lowercase by the service (MEMORY D-189) |
| `password` | At least 12 characters (field error `password_too_short`; SECURITY §4.1); at most 72 bytes in UTF-8 (`too_long`; MEMORY D-189) |
| Authority `display_name` (admin) | 1–100 characters; saved trimmed (MEMORY D-175); the same signs as in `partner_name` (MEMORY D-229) |
| Authority `description` (admin) | 0–1,000 characters; saved trimmed; an empty text is saved as `null` (MEMORY D-175). Line breaks and tabs are allowed, no other control character (`invalid_format`, MEMORY D-229) |
| Authority `alternative_names` (admin) | At most 20 names, each 1–100 characters, no duplicates (case ignored); each name saved trimmed (MEMORY D-175); the same signs as in `partner_name` (MEMORY D-229) |
| MCP access token `partner_name` (admin) | 1–100 characters after trimming; no control character, no line break and no invisible format sign (`invalid_format`). Only the two joiners of Bengali words are allowed, but not alone |
| MCP access token `expires_at` (admin) | Optional; a text in ISO 8601 with a time and a time zone (anything else `invalid_format`), later than now and at most `2100-12-31T23:59:59Z` (`out_of_range`) |
| Knowledge source `title` (admin) | 1–300 characters; the same signs as in `partner_name` (MEMORY D-229) |
| Knowledge source `text_content` (admin) | 1–200,000 characters; no NUL character (`invalid_format`) |
| Knowledge source `source_url` (admin) | `https://` only, at most 2,000 characters in the saved form (§5.3) |
| Setting `recrawl_interval_days` (admin) | Whole number, 1–365 |
| Plan `display_name` (admin) | 1–100 characters |

## 2. Authentication and Access

### 2.1 Who handles what

| Concern | Handled by |
|---|---|
| Login, logout, token refresh, TOTP enrolment and challenge | **Browser with Supabase Auth** (`lib/supabase.ts`); no backend endpoint |
| Registration, verification code, resend code, password reset request, setting a new password (from the reset link or the settings page; `POST /me/password`, §4.3), reactivation | **Backend** (§4.2, §4.3), because duplicate check, leaked-password check, status changes and rate limits live there (ARCHITECTURE §7.8, MEMORY D-170) |
| Everything else | Backend, with `Authorization: Bearer <Supabase access token>` |

Token verification: SECURITY §4.3.

### 2.2 Access levels

| Level | Who may call | Failure |
|---|---|---|
| **Public** | Anyone | — |
| **Download token** | Holder of a valid one-time token (§1.8) | `404 download_token_invalid` |
| **Stripe signature** | Stripe, verified by `Stripe-Signature` (SECURITY §14) | `400 invalid_stripe_signature` |
| **MCP token** | External AI client with a valid MCP access token (§6, SECURITY §10a.2) | `401 invalid_mcp_access_token` |
| **User** | Valid token; `account_status` `verified` or `active`; MFA level `aal2` when the user has a verified 2FA factor (SECURITY §4.2, MEMORY D-211) | `401 authentication_required` / `401 invalid_token` (also when no account has the token's user id, or the account is still `registered`) / `401 session_expired` (the session started 30 days ago or earlier, SECURITY §4.2); deleted or purged account → `403 account_deleted`; the user has 2FA, but the session has no 2FA step → `403 mfa_required` |
| **Active user** | User whose profile is complete (`account_status = active`) | `403 profile_incomplete` |
| **Plan user** | Active user with a paid `active` subscription, with a `past_due` one in the 7 days after the failed payment, or with a `trialing` trial that has not reached its end (not read-only, PRD B-09, DATA_MODEL §5) | `403 account_read_only` |
| **Admin** | User with `role = admin`, MFA level `aal2`, and login not older than 8 hours (SECURITY §4.2) | Not admin → `403 forbidden`; no 2FA → `403 mfa_required`; too old → `403 admin_session_expired` |

**Plan user** is required for everything that uses the AI: new letters, letter retry, authority change, Bengali preview creation, chat messages, German letter generation. A read-only account can still view everything, download existing PDFs, lock an existing draft (download or "Email me"), mark versions as sent, correct deadlines and addresses, change settings and delete data.

### 2.3 Ownership

A user can only reach their own resources. A resource of another user, or one that does not exist, returns **`404 not_found`** (never `403`, so ids of other users cannot be discovered).

### 2.4 Recent login

Account deletion and a new password (`POST /me/password`) require a login within the last **5 minutes**. The frontend asks for the password again, logs in with Supabase Auth, and sends the new access token. The backend reads the `timestamp` of the `password` entry in the token's `amr` claim (MEMORY D-172); the 8-hour admin limit uses the session start instead (SECURITY §4.2). For a new password, an `otp` entry also counts: the password reset link gives a session with only an `otp` entry (T-391 hand test, MEMORY D-194). The entry must be under 5 minutes old; exactly 5 minutes is too old. Too old, or no accepted entry → `403 recent_login_required`.

### 2.5 Last activity

On any authenticated request, the backend sets `users.last_login_at` to now if it is older than one day (at most one write per user per day). This is the basis for the 3-year inactivity deletion (PRD H-07).

- "Older than one day" means more than 24 hours before now. A value exactly 24 hours old is kept; an empty value is always set.
- Only an account that passes the **User** level (§2.2) is written. A refused request writes nothing.
- The write is part of the request's database transaction. If the request fails later (for example `403 profile_incomplete`), the write is rolled back.
- A fresh value costs no database query. An outdated value is written with one conditional `UPDATE`, so two requests at the same moment write only once (MEMORY D-179).

## 3. Error Format

### 3.1 Problem Details (RFC 9457)

Every error response uses **Problem Details for HTTP APIs (RFC 9457)** with media type `application/problem+json`.

| Member | Content |
|---|---|
| `type` | `<FRONTEND_BASE_URL>/problems/<code>`, e.g. `https://example.app/problems/transaction_limit_reached`. Stable identifier of the problem type |
| `title` | Short English summary, the same for every occurrence of this type |
| `status` | HTTP status code (same as the response status) |
| `detail` | English explanation of this occurrence for developers and logs; **never personal data or letter content** |
| `instance` | Request path, e.g. `/api/v1/letters` |
| `code` | Extension: the error code as snake_case string; the frontend translates by this value (§1.10) |
| `errors` | Extension, only for `422 validation_failed`: list of `{ "pointer": "<JSON pointer>", "code": "<field error code>", "detail": "<English text>" }`. Body fields have a pointer into the JSON body (`/password`, `/items/0`); other request parts start with their name (`/query/page`, `/path/letter_id`, `/header/<name>`) |
| `file_position` | Extension, only for an error about one uploaded file (`file_too_large`, `unsupported_file_type`, `too_many_pages`, `invalid_pdf`): the place of this file in the form, counted from 0. For `too_many_pages` it is the first file that goes over the limit. The file name is never in an answer (SECURITY §7) |

Example (limit reached):

```http
HTTP/1.1 403 Forbidden
Content-Type: application/problem+json

{
  "type": "https://example.app/problems/transaction_limit_reached",
  "title": "Monthly transaction limit reached",
  "status": 403,
  "detail": "The monthly transaction limit of the current plan is used up.",
  "instance": "/api/v1/letters",
  "code": "transaction_limit_reached"
}
```

Example (validation):

```http
HTTP/1.1 422 Unprocessable Content
Content-Type: application/problem+json

{
  "type": "https://example.app/problems/validation_failed",
  "title": "Request validation failed",
  "status": 422,
  "detail": "One or more fields are invalid.",
  "instance": "/api/v1/registrations",
  "code": "validation_failed",
  "errors": [
    { "pointer": "/password", "code": "password_too_short", "detail": "At least 12 characters are required." },
    { "pointer": "/privacy_terms_accepted", "code": "consent_required", "detail": "Must be true." }
  ]
}
```

### 3.2 Implementation rules

- Services raise subclasses of `AppException` (`core/exceptions.py`) that carry `code`, `status` and `title`; each feature defines its own in `exceptions.py` (ARCHITECTURE §4).
- Global handlers in `core/exceptions.py` turn `AppException`, FastAPI `RequestValidationError`, `HTTPException` and unexpected exceptions into Problem Details.
- An unexpected exception returns `500 internal_error` with a generic `detail`; the real error goes to Sentry with personal data scrubbed (SECURITY §15).
- Responses never contain stack traces, SQL, file paths or ids of other users (SECURITY §12).

### 3.3 Common error codes

These can occur on many endpoints and are not repeated in the endpoint tables.

| Status | `code` | When |
|---|---|---|
| 400 | `malformed_request` | Body is not valid JSON or multipart, for example a form without a boundary or a letter upload whose end never arrived |
| 400 | `request_timeout` | The body of an upload did not arrive in time (§4.5); nothing is saved. Not the status "Request Timeout", because a browser sends the whole upload again by itself after it (MEMORY D-226) |
| 401 | `authentication_required` | No Bearer token |
| 401 | `invalid_token` | Token invalid or expired |
| 401 | `session_expired` | Session started 30 days ago or earlier (SECURITY §4.2) |
| 403 | `account_deleted` | Account is deleted or purged |
| 403 | `profile_incomplete` | Endpoint needs an active user (§2.2) |
| 403 | `account_read_only` | Endpoint needs a plan user (§2.2) |
| 403 | `forbidden` | Endpoint needs admin |
| 403 | `mfa_required` | A user with 2FA whose session has no 2FA step, on every endpoint that needs a login; or an admin without completed 2FA on an admin endpoint. `instance` shows the client which kind of endpoint answered |
| 403 | `admin_session_expired` | Admin login older than 8 hours |
| 403 | `recent_login_required` | Endpoint needs a login within the last 5 minutes (§2.4) |
| 404 | `not_found` | Resource missing or owned by another user |
| 409 | `invalid_state` | Action not allowed in the resource's current status (the `detail` names the status) |
| 413 | `request_too_large` | Body larger than the server limit |
| 422 | `validation_failed` | Field validation failed (`errors` lists the fields). In a form also an unknown field, a text instead of a file and a field sent more than once (`invalid_format`) |
| 429 | `rate_limited` | Rate limit exceeded (§1.9) |
| 500 | `internal_error` | Unexpected error |
| 503 | `service_unavailable` | A required external service (database, storage, Stripe, Supabase Auth) is unreachable; also Redis, for a limit that fails closed (§1.9); also a function that is off on this server, such as push without its keys (§4.3) |

All `401` answers (`authentication_required`, `invalid_token`, `session_expired`) send the header `WWW-Authenticate: Bearer` (RFC 6750), without extra parameters (MEMORY D-177, D-184).

Field error codes inside `errors` include `required`, `too_long`, `too_short`, `invalid_format`, `out_of_range`, `password_too_short`, `consent_required`, `minimum_age_not_met`.

An `HTTPException` with a status that is not listed here gets the HTTP status name in snake_case as `code`, e.g. `405 method_not_allowed`.

### 3.4 Error codes of background work

Background work does not return an HTTP error; the resource gets `failed` and an `error_code` (§1.7). Complete list:

| Resource | `error_code` | Defined in | Retry by the user |
|---|---|---|---|
| Letter | `malware_detected` | SECURITY §8 | No (new upload) |
| Letter | `letter_unreadable` | RAG §8.1 | No (new upload with better pages) |
| Letter | `authority_not_supported` | RAG §7.9 | No retry; the user can pick the authority if the AI was wrong (§4.5 authority change), otherwise nothing is counted |
| Letter | `transaction_limit_reached` | DATA_MODEL §5 (per-authority limit after recognition) | No; not counted; a new upload after the limit resets or after an upgrade |
| Letter, preview, chat answer, draft | `invalid_llm_output`, `llm_unavailable` | RAG §8.1 | Yes; a preview until its own calls have reached the usage limit (`403`, §4.6) |
| Letter, preview, chat answer, draft, data export, knowledge source | `internal_error` (an unexpected error, our time limit, or 6 starts without an end) | this document | Yes; a knowledge source: Admin edits or re-indexes |
| Chat answer | `preview_changed` | §4.6 | Yes |
| Chat answer | `letter_usage_limit_reached` | §4.6 | No; the chats of this letter are closed, a retry gets `403` with the same code |
| Draft | `pdf_rendering_failed` | §4.6 | Yes |
| Knowledge source | `robots_disallowed`, `fetch_failed`, `no_text_layer`, `pdf_not_readable`, `malware_detected`, `empty_content`, `embedding_failed` | RAG §4 | Admin edits or re-indexes |
| Reply version email | `email_delivery_status = failed` (no code) | §4.6 | Yes ("send again") |

### 3.5 Where codes live

- Each feature defines its error codes as a string enum in its `constants.py` (ARCHITECTURE §4); the HTTP `code` and the background `error_code` use the same values.
- The frontend has a translation for every code a browser can show in `messages/en.json` and `messages/bn.json` under `errors.<code>`, and a generic fallback text (`errors.fallback`) for unknown codes. Not translated: `invalid_stripe_signature` and the AI tool codes, because they never reach a browser. The field error codes inside `errors[]` are added by the form tasks (MEMORY D-143).

## 4. User Endpoints

### 4.1 Overview

| Method and path | Purpose | Access | PRD |
|---|---|---|---|
| `GET /health` | Liveness | Public | — |
| `POST /api/v1/registrations` | Register | Public | A-01, A-06, A-07 |
| `POST /api/v1/registrations/verify` | Enter verification code | Public | A-08 |
| `POST /api/v1/registrations/verification-code` | Send the code again | Public | A-08 |
| `POST /api/v1/password-resets` | Request a reset email | Public | A-02 |
| `POST /api/v1/reactivations` | Request reactivation code | Public | A-10 |
| `POST /api/v1/reactivations/verify` | Reactivate with code | Public | A-10 |
| `GET /api/v1/me` | Own account and profile | User | A-04 |
| `PATCH /api/v1/me` | Change profile (completing the address starts the trial) | User | A-04, A-09 |
| `DELETE /api/v1/me` | Delete account | User + recent login | H-05 |
| `POST /api/v1/me/password` | Set a new password (settings page or reset link) | User + recent login | A-02 |
| `PATCH /api/v1/me/notification-settings` | Reminder settings | User | N-03 |
| `GET /api/v1/me/push-subscriptions` | List devices with push | User | N-02 |
| `POST /api/v1/me/push-subscriptions` | Register a device for push | User | N-02, P-03 |
| `DELETE /api/v1/me/push-subscriptions/{push_subscription_id}` | Remove a device | User | N-02 |
| `POST /api/v1/me/data-exports` | Request "Download my data" | User | H-06 |
| `GET /api/v1/me/data-exports` | List exports and their status | User | H-06 |
| `POST /api/v1/me/data-exports/{data_export_id}/download-token` | Download an export | User | H-06 |
| `GET /api/v1/authorities` | Active authorities (for changing a letter's authority) | User | E-09 |
| `GET /api/v1/cases` | Own cases, optionally of one authority | User | C-03 |
| `GET /api/v1/cases/{case_id}` | Case with newest contact and history | User | C-02, C-03 |
| `POST /api/v1/letters` | Upload a letter | Plan user | U-01–U-09 |
| `GET /api/v1/letters` | Letter history | User | H-01 |
| `GET /api/v1/letters/{letter_id}` | Letter with explanation (poll) | User | E-01–E-07 |
| `POST /api/v1/letters/composed` | Start a new letter without upload from a case | Plan user | C-04 |
| `PATCH /api/v1/letters/{letter_id}` | Correct the deadline | User | E-07 |
| `GET /api/v1/letters/{letter_id}/header` | Current header and its versions | User | E-11, E-12 |
| `POST /api/v1/letters/{letter_id}/header/confirmation` | Confirm the extracted header as it is | User | E-11 |
| `POST /api/v1/letters/{letter_id}/header/versions` | Save an edited header (new version) | User | E-11, E-12 |
| `POST /api/v1/letters/{letter_id}/explanation/chat-messages` | Send a letter chat message | Plan user | E-14 |
| `POST /api/v1/letters/{letter_id}/explanation/chat-messages/{chat_message_id}/retry` | Retry a failed letter chat answer | Plan user | E-14 |
| `DELETE /api/v1/letters/{letter_id}` | Delete letter content permanently | User | H-04 |
| `POST /api/v1/letters/{letter_id}/retry` | Retry a failed letter | Plan user | — (§4.5) |
| `POST /api/v1/letters/{letter_id}/authority-change` | Change a wrongly recognised authority | Plan user | E-09, E-10 |
| `POST /api/v1/letters/{letter_id}/pages/{letter_page_id}/download-token` | View an original page | User | H-02 |
| `GET /api/v1/letters/{letter_id}/reply` | Preview, chat, draft and versions (poll) | User | R-01–R-11 |
| `POST /api/v1/letters/{letter_id}/reply/preview` | Create the Bengali preview (again) | Plan user | R-01 |
| `POST /api/v1/letters/{letter_id}/reply/chat-messages` | Send a chat message | Plan user | R-02, R-12 |
| `POST /api/v1/letters/{letter_id}/reply/chat-messages/{chat_message_id}/retry` | Retry a failed chat answer | Plan user | R-02 |
| `POST /api/v1/letters/{letter_id}/reply/draft` | Generate the German letter | Plan user | R-04, R-05 |
| `POST /api/v1/letters/{letter_id}/reply/draft/preview-token` | PDF preview of the draft | User | R-04 |
| `POST /api/v1/letters/{letter_id}/reply/draft/lock` | Download or "Email me" (creates a version) | User | R-06–R-08 |
| `POST /api/v1/letters/{letter_id}/reply/versions/{reply_version_id}/download-token` | Download a locked version again | User | R-09 |
| `POST /api/v1/letters/{letter_id}/reply/versions/{reply_version_id}/email` | Send a version by email again | User | R-07 |
| `PATCH /api/v1/letters/{letter_id}/reply/versions/{reply_version_id}` | Mark as sent | User | R-10 |
| `GET /api/v1/downloads/{download_token}` | File download | Download token | — |
| `GET /api/v1/billing/plans` | Plans that can be subscribed | User | B-03 |
| `GET /api/v1/billing/subscription` | Current plan, usage, renewal | User | B-02 |
| `POST /api/v1/billing/checkout-sessions` | Start Stripe Checkout | Active user | B-03, B-04 |
| `POST /api/v1/billing/portal-sessions` | Open Stripe Customer Portal | Active user | B-05 |
| `GET /api/v1/billing/invoices` | Own invoices | User | B-06 |
| `POST /api/v1/billing/webhook` | Stripe events | Stripe signature | — |
| `/mcp` | MCP endpoint for external AI clients (§6) | MCP token | MC-01–MC-05 |

### 4.2 Registration and account recovery

All endpoints in this section: **Public**, rate limit **authentication**. Responses never reveal whether an email or person has an account, except the two registration conflicts required by PRD A-07 and A-10, which never contain an email address.

#### `POST /api/v1/registrations` — Register

Runs the duplicate check and creates the account (ARCHITECTURE §7.8).

Request:

```json
{
  "email": "rahim@example.com",
  "password": "a-long-passphrase-2026",
  "first_name": "Rahim",
  "last_name": "Uddin",
  "date_of_birth": "1990-05-14",
  "disclaimer_accepted": true,
  "privacy_terms_accepted": true
}
```

- `password`: at least 12 characters; leaked passwords rejected (SECURITY §4.1).
- `privacy_terms_accepted` includes the explicit consent for health and social data (SECURITY §16.2). Both consents must be `true`.
- `date_of_birth`: the person must be at least 18 (PRD A-01, §1.12).

Response `201` (also for a person whose old account was purged; the new account gets no trial):

```json
{ "next_step": "enter_verification_code" }
```

Errors:

| Status | `code` | When |
|---|---|---|
| 409 | `possible_existing_account` | Normalised name + date of birth match an account that is not deleted, or the email is already used. General message only (PRD A-07). With an open permission of the developer for this email, a match gives `201` instead; a used email stays refused, and no answer shows that permissions exist (ARCHITECTURE §7.8, MEMORY D-375) |
| 409 | `reactivation_available` | Match with a **deleted** account; the frontend offers reactivation (`POST /api/v1/reactivations`). When several accounts match, the one with this email decides; without such an account, only when all of them are deleted |
| 422 | `validation_failed` | Field errors, including `password_too_short`, `consent_required`, `minimum_age_not_met` |
| 422 | `password_rejected` | Password found in leaked-password lists or rejected by Supabase Auth |
| 503 | `service_unavailable` | Supabase Auth cannot be reached, is too slow or fails; nothing is stored, and the user can try again later (MEMORY D-187) |

#### `POST /api/v1/registrations/verify` — Enter verification code

The backend checks the code with Supabase Auth (`POST /auth/v1/verify`, type `signup`, publishable key) and sets `account_status = verified`. Supabase returns a session; the backend never returns or logs its tokens and ends it at once with `POST /auth/v1/logout?scope=local` (MEMORY D-173). The user then logs in with Supabase Auth.

Request: `{ "email": "rahim@example.com", "code": "482913" }`

Response `200`: `{ "account_status": "verified" }`

| Status | `code` | When |
|---|---|---|
| 400 | `invalid_verification_code` | Code wrong, expired or already used (one message for all cases) |
| 422 | `validation_failed` | Field errors, including a `code` that is not exactly 6 ASCII digits (`invalid_format`); nothing is sent to Supabase Auth |
| 429 | `rate_limited` | More than 5 code checks for this email in 15 minutes, from any IP address, or the limit per IP address of the authentication endpoints; with `Retry-After`. Every email is counted, also one without an account, before anything is read or sent to Supabase Auth (SECURITY §11, MEMORY D-191) |
| 503 | `service_unavailable` | Supabase Auth cannot be reached, is too slow or fails, or Redis is down (the limit per email fails closed); the status stays `registered`, and the user can try again later (MEMORY D-190, D-191) |

#### `POST /api/v1/registrations/verification-code` — Send the code again

Request: `{ "email": "rahim@example.com" }` · Response `202` always (no body), also when no code was sent. A code is sent only if the account with this email waits for its code (`account_status = registered`). The backend asks Supabase Auth for a new code (`POST /auth/v1/resend`, type `signup`); after that only the new code works (MEMORY D-173). When Supabase Auth cannot be reached, is too slow or fails, the answer is still `202`: nothing is sent, one WARNING line without the email is written, and the user can ask again later (MEMORY D-192).

| Status | `code` | When |
|---|---|---|
| 422 | `validation_failed` | Field errors: `required` for a missing email, `invalid_format` for an invalid email or an unknown field; nothing is sent to Supabase Auth |
| 429 | `rate_limited` | More than 3 requests for this email in 15 minutes, from any IP address, or the limit per IP address of the authentication endpoints; with `Retry-After`. Every email is counted, also one without an account, before anything is read or sent to Supabase Auth (SECURITY §11, MEMORY D-192) |
| 503 | `service_unavailable` | Redis is down (the limits per IP address and per email fail closed); nothing is sent (MEMORY D-192) |

#### `POST /api/v1/password-resets` — Request a password reset email

Request: `{ "email": "rahim@example.com" }` · Response `202` (no body) for every email that passes the checks, also when no email was sent. A reset email is sent only if the account with this email can log in with a password (`account_status = verified` or `active`); every other status, also one added later, gets none (MEMORY D-193). The backend asks Supabase Auth to send the reset email; the new password is then sent to the backend (§2.1, MEMORY D-170). When Supabase Auth cannot be reached, is too slow or fails, the answer is still `202`: nothing is sent, one WARNING line without the email is written, and the user can ask again later (MEMORY D-193).

| Status | `code` | When |
|---|---|---|
| 422 | `validation_failed` | Field errors: `required` for a missing email, `invalid_format` for an invalid email or an unknown field (also a new password: it is sent to `POST /me/password`, MEMORY D-170); nothing is sent to Supabase Auth |
| 429 | `rate_limited` | More than 3 requests for this email in 15 minutes, from any IP address, or the limit per IP address of the authentication endpoints; with `Retry-After`. Every email is counted, also one without an account, before anything is read or sent to Supabase Auth (SECURITY §11, MEMORY D-193) |
| 503 | `service_unavailable` | Redis is down (the limits per IP address and per email fail closed); nothing is sent (MEMORY D-193) |

#### `POST /api/v1/reactivations` — Request a reactivation code

Request: `{ "email": "rahim@example.com" }` · Response `202` always (no body). A code is sent only if a **deleted** (not purged) account has this email.

#### `POST /api/v1/reactivations/verify` — Reactivate

Request: `{ "email": "rahim@example.com", "code": "771204" }`

Response `200`: `{ "account_status": "verified" }`. The Supabase Auth user is enabled again; the address was deleted with the account, so the user completes the profile again. **No new trial** (PRD A-10).

| Status | `code` | When |
|---|---|---|
| 400 | `invalid_verification_code` | Code wrong, expired or already used |

### 4.3 Me: account, profile, settings, data

Rate limit **general** unless stated.

#### `GET /api/v1/me` — Own account

Access: User. Response `200`:

```json
{
  "id": "6b0d2f9e-1c55-4a8e-9a43-0e2b7a1d5c10",
  "customer_number": "C-000123",
  "email": "rahim@example.com",
  "first_name": "Rahim",
  "last_name": "Uddin",
  "date_of_birth": "1990-05-14",
  "address": { "address_line": "Musterstraße 1", "postal_code": "60311", "city": "Frankfurt am Main" },
  "account_status": "active",
  "role": "user",
  "is_profile_complete": true,
  "is_read_only": false,
  "notification_settings": {
    "reminder_email_enabled": true,
    "reminder_push_enabled": false,
    "reminder_days_before_deadline": [7, 3, 1]
  },
  "created_at": "2026-11-19T21:43:00Z"
}
```

`address` is `null` until the profile is complete. `is_read_only` is `true` whenever there is no usable subscription (also before the profile is complete). Usable is a paid `active` one, or a trial that is `trialing` and has not reached its end (DATA_MODEL §5). `GET /me` and `PATCH /me` both return it; right after the first completion of the profile it is already `false`, when the trial has started (T-206). The customer number is shown in the app only (PRD A-05).

#### `PATCH /api/v1/me` — Change profile

Access: User. Request (any subset):

```json
{
  "first_name": "Rahim",
  "last_name": "Uddin",
  "date_of_birth": "1990-05-14",
  "address_line": "Musterstraße 1",
  "postal_code": "60311",
  "city": "Frankfurt am Main"
}
```

- `address_line`, `postal_code` and `city` are sent **together** (all three or none); when only part is sent, each missing one gets the field error `required`. The age check runs first (MEMORY D-199).
- When a `verified` account saves the address: `account_status` becomes `active`, `profile_completed_at` is set (an existing value is kept), and only when `profile_completed_at` was empty the free trial starts, in the same transaction (T-205; PRD A-09). An account with `previous_user_id` gets no trial, and without an active trial plan nobody does; the profile is saved in both cases (DATA_MODEL §5). An `active` account only gets the new address. A changed identity is checked and written before the address, so a `409` writes no address (MEMORY D-199).
- Changing name or date of birth repeats the duplicate check (DATA_MODEL §5). The new identity is the sent values plus the stored ones. A match with the own account is allowed, so a new spelling of the same name is still saved, also when a second person shares the identity with a permission (MEMORY D-375); a match with only other accounts, whatever their status, gives `409 possible_existing_account` (MEMORY D-198).
- A field that is not sent keeps its value; a sent `null` gives field error `invalid_format`. An empty body `{}` changes nothing and returns `200`.
- A new `date_of_birth` must be at least 18 years ago on today's date in Berlin (§1.12; field error `minimum_age_not_met`).
- The email address cannot be changed (not in PRD).

Response `200`: same body as `GET /me`.

| Status | `code` | When |
|---|---|---|
| 409 | `possible_existing_account` | Changed identity matches another account |
| 422 | `validation_failed` | Field errors: `invalid_format` for a sent `null`, a name that breaks §1.12 or a postal code that is not 5 digits; `too_long` or `too_short` for an address field outside §1.12; `required` for each missing address field when only part of the address is sent; `minimum_age_not_met` for a date of birth less than 18 years ago |

#### `DELETE /api/v1/me` — Delete account

Access: User, also read-only and with an incomplete profile, **recent login** (§2.4): only a `password` entry counts, not the `otp` entry of a reset link. Rate limit **authentication** (SECURITY §11). Request body exactly `{ "confirmation": "delete_my_account" }`; an unknown field is refused.

Deletes the address, all letters and their files and all push subscriptions, ends all data exports, sets the account to `deleted`, ends all sessions and disables the login (ARCHITECTURE §7.4, PRD H-05). A paid subscription ends at once, a few moments after the answer, and the rest of the paid month is not given back; the page must say this before the deletion (MEMORY D-385). Response `204`, also when the storage, Supabase Auth or Stripe is down: background jobs do the rest (MEMORY D-373).

| Status | `code` | When |
|---|---|---|
| 403 | `account_deleted` | The account is deleted already, also by a second request at the same moment |
| 403 | `forbidden` | The account is an admin. An admin is made and removed only by the command |
| 403 | `mfa_required` | The user has 2FA, but the session has no 2FA step (§2.2) |
| 403 | `recent_login_required` | No `password` entry under 5 minutes old |
| 422 | `validation_failed` | Field errors: `required` (no `confirmation`), `invalid_format` (another text, an unknown field) |
| 429 | `rate_limited` | The limit per IP address of the authentication endpoints; with `Retry-After` |
| 503 | `service_unavailable` | Redis is down (the limit fails closed); nothing is changed |

A trial that is running stays as it is. After a reactivation it can be used until its old end, and there is no new trial (PRD A-10).

#### `POST /api/v1/me/password` — Set a new password

Access: User, **recent login** (§2.4): a `password` or `otp` entry under 5 minutes old. Rate limit **authentication** (SECURITY §11), counted before the body is checked. Request: `{ "password": "…" }` (12 characters to 72 bytes, §1.12; an unknown field is refused). Response `204` (no body).

The backend checks the password against leaked passwords (SECURITY §4.1), sets it with Supabase Auth, then ends all other sessions of the user; the current session stays (SECURITY §4.2, MEMORY D-194). The password is never logged.

| Status | `code` | When |
|---|---|---|
| 401 | `invalid_token` | Also when Supabase Auth has no user with the token's user id (one INFO line) |
| 403 | `mfa_required` | The user has 2FA, but the session has no 2FA step, also with the session of a reset link (§2.2); nothing is set. After the code the session keeps its `password` or `otp` entry with the same time |
| 403 | `recent_login_required` | No `password` or `otp` entry under 5 minutes old; nothing is set |
| 422 | `password_rejected` | The password is leaked, or Supabase Auth refuses it; nothing is set |
| 422 | `validation_failed` | Field errors: `required`, `password_too_short`, `too_long`, `invalid_format` (an unknown field) |
| 429 | `rate_limited` | The limit per IP address of the authentication endpoints; with `Retry-After` |
| 503 | `service_unavailable` | Redis is down (the limit fails closed); Supabase Auth cannot be reached when the password is set (nothing set); or the other sessions could not be ended (the password is already set; one WARNING line with only the error type; a retry is safe) |

#### `PATCH /api/v1/me/notification-settings` — Reminder settings

Access: User. Request (any subset):

```json
{ "reminder_email_enabled": true, "reminder_push_enabled": true, "reminder_days_before_deadline": [7, 3, 1] }
```

`reminder_days_before_deadline`: 1 to 60 distinct whole numbers, each 1–60 (DATA_MODEL `users`). They are saved and returned from the largest to the smallest. New days reschedule the reminders of all letters with a deadline after today, in the same transaction (DATA_MODEL §5); the two switches change no reminder. An empty body changes nothing; `null` for a field is refused. A read-only account can change the settings too (PRD B-09). Response `200`: the `notification_settings` object, as in `GET /api/v1/me`.

| Status | Code | When |
|---|---|---|
| 422 | `validation_failed` | Field errors: `out_of_range` (a day below 1 or over 60), `too_short` (no day), `too_long` (more than 60 values), `invalid_format` (`null`, a wrong type such as `"7"`, `7.0` or `true` as a day, the same day twice, an unknown field) |

#### Push subscriptions — `/api/v1/me/push-subscriptions`

Access: User. The browser creates the subscription with `NEXT_PUBLIC_VAPID_PUBLIC_KEY` (ARCHITECTURE §7.5).

`POST` request (fields of the browser's `PushSubscription`, plus a description):

```json
{
  "endpoint_url": "https://fcm.googleapis.com/fcm/send/…",
  "public_key": "BNc…",
  "authentication_secret": "tBH…",
  "device_description": "Chrome on Android"
}
```

Response `201`: `{ "id": "…", "device_description": "Chrome on Android", "created_at": "…" }`. Posting an `endpoint_url` that already exists for this user updates it (`200`, the same `id`). `GET` returns `{ "items": [ … ] }`, the newest first, never with the address or a key. `DELETE …/{push_subscription_id}` returns `204`.

- **Address:** only `https`, without a port or a user name, and only the known push services (SECURITY §12). It must have exactly the spelling that a browser gives.
- **Keys:** base64url without `=`: 65 bytes and a real point on P-256 for `public_key`, 16 bytes for `authentication_secret`.
- **Description:** optional, trimmed, no control characters or invisible signs; an empty text is saved as `null`.
- **Shared device:** the same browser gives the same address to the next user. With the same two keys it moves to this user with a new `id` (`201`), and the user before gets nothing on this device any more.
- **Limit:** 10 browsers for each user. One more replaces the one that was saved or used longest ago.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | `DELETE`: the user has no such subscription, also when it belongs to another user |
| 422 | `validation_failed` | Field errors: `invalid_format` (address, key, description, an unknown field), `too_long` (description), `required`. An address of another account with other keys gives exactly the answer of a wrong address |
| 503 | `service_unavailable` | `POST`: this server has no VAPID keys, so push is off. `GET` and `DELETE` still work |

#### Data export — `/api/v1/me/data-exports`

Access: User, also with a read-only account. Rate limit **export**: only a really new export counts (MEMORY D-371).

- `POST /me/data-exports` → `202` DataExport (`export_status: queued`). Contents: PRD H-06; the cases with their numbers and contacts are in `cases.json`, without an internal id. While an export is `queued` or `processing`, the answer is this one, and no second one starts; the database guarantees it.
- `GET /me/data-exports` → `200` `{ "items": [DataExport] }` (newest first, at most 30; poll here).
- `POST /me/data-exports/{data_export_id}/download-token` with `{ "part_number": 1 }` → `200` `{ "download_url": "…", "expires_at": "…" }` (§1.8). One token opens one part, always as `attachment`.

DataExport:

```json
{
  "id": "…", "export_status": "ready", "created_at": "…", "expires_at": "2026-11-26T21:43:00Z",
  "parts": [ { "part_number": 1, "size_bytes": 41900000 }, { "part_number": 2, "size_bytes": 1200000 } ]
}
```

An export has one or more ZIP files (`parts`), each at most 40 MiB; the frontend offers all of them. `parts` is empty unless the status is `ready`. `expires_at` is `null` until the export was ready or was ended. An export whose time is over has the status `expired`, also when the hourly job has not run yet. A newer ready export ends the older ones.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown export, export of another user, or no part with this number (the same answer) |
| 409 | `invalid_state` | Download requested for an export that is `queued`, `processing` or `failed` |
| 410 | `data_export_expired` | The export is over: 7 days old, replaced by a newer one, or ended by a deletion (PRD H-04) |

### 4.4 Authorities and cases

#### `GET /api/v1/authorities` — Active authorities

Access: User. Used by the frontend for the authority change (§4.5); an upload needs no authority (PRD U-08). Response `200`:

```json
{ "items": [ { "id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)", "description": "Gesetzliche Krankenkasse" } ] }
```

Only active authorities are listed, ordered by `display_name` without case, then by `id`; `description` is `null` when the authority has none (§1.3, MEMORY D-207).

#### `GET /api/v1/cases` — Own cases

Access: User (also read-only). Query: `authority_id` (optional; an unknown one gives an empty list). Response `200` `{ "items": [CaseSummary] }`, ordered by the authority `display_name` without case, then by the newest `source_letter_date` (newest first; cases without any letter date come last), then by the newest confirmation, then by `id`. `newest_letter_date` is `null` when no letter of the case has a date:

```json
{
  "id": "4b7d…",
  "authority": { "id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)" },
  "case_reference": { "kind": "versichertennummer", "label": "Versichertennummer", "value": "A123456789" },
  "newest_letter_date": "2026-11-12"
}
```

#### `GET /api/v1/cases/{case_id}` — Case with contact history

Access: User (also read-only). Another user's case and an unknown one → the same `404 not_found`. Response `200`:

```json
{
  "id": "4b7d…",
  "authority": { "id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)" },
  "case_reference": { "kind": "versichertennummer", "label": "Versichertennummer", "value": "A123456789" },
  "reference_numbers": [
    { "kind": "versichertennummer", "label": "Versichertennummer", "value": "A123456789", "source_letter_id": "5d2e…", "source_letter_date": "2026-11-12", "is_current": true }
  ],
  "contacts": [
    { "department": "Familienversicherung", "officer_name": "Frau Müller", "phone": "040 4606 0", "email": null, "address": "Techniker Krankenkasse\n20905 Hamburg", "source_letter_id": "5d2e…", "source_letter_date": "2026-11-12", "is_current": true }
  ]
}
```

- Rows are ordered by `source_letter_date` (newest first), then by the confirmation time of their header version (newest first). `source_letter_date` is `null` when the header of the letter has no date. These rows come after all rows with a date, so one of them is current only when no row with a date exists.
- `is_current` of a contact is `true` only for the newest contact. A newer letter without a contact changes nothing.
- `is_current` of a number is `true` for **every** number of the newest letter that has this kind, because a letter can print two numbers of one kind. Older rows are history (PRD C-02, MEMORY D-383).
- Inside one letter the number that identifies the case comes first, then the order of the kinds (`aktenzeichen`, `kundennummer`, `bg_nummer`, `versichertennummer`), then the number and its label. So the order is the same after every correction.
- A case exists only while at least one uploaded letter supports it; a composed letter never supports a case (PRD H-04).

### 4.5 Letters

#### `POST /api/v1/letters` — Upload a letter

Access: Plan user. Rate limit **upload**. `multipart/form-data`:

| Part | Content |
|---|---|
| `pages` | 1–10 files in page order (JPEG, PNG, HEIC, PDF; pages of PDFs count towards the 10) |

| Header | Content |
|---|---|
| `Idempotency-Key` | Required: a random UUID for this list of files. One key of a user makes only one letter, also when the same request comes twice (MEMORY D-227). A missing or wrong value gives `422 validation_failed` with the pointer `/header/Idempotency-Key` |

No authority is sent; the AI recognises it (PRD U-08, RAG §7.9). The order (ARCHITECTURE §7.1, MEMORY D-225, D-227):

1. Access and rate limit, then the key (see below), then a free upload place (§1.9). No byte of the body is read before. The upload keeps its place until the files are stored or it has failed.
2. The form, complete within 2 minutes from the first read: only the field `pages`, and only this one may repeat. No file, a text instead of a file or an unknown field gives `422 validation_failed` with the pointer. File names and content types of the client are ignored.
3. Size, type and page count (SECURITY §8 steps 1–4).
4. The **total** monthly limit (plans with `limit_scope = total`). The letter, its transaction (authority not yet known) and its pages are saved.
5. The encrypted files are stored, and `process_letter` starts.

The per-authority limit is checked in the background after recognition; a letter stopped there fails with `transaction_limit_reached` (§3.4). When the files cannot be stored within 2 minutes, the letter is removed again, nothing counts, and the answer is `503 service_unavailable`.

Response `202`: Letter (the response of `GET /letters/{letter_id}`) with `processing_status: queued`. The frontend disables the submit button while the request runs. A new key creates a new letter and transaction. For a key that this user already has:

| The letter with this key | Answer |
|---|---|
| Has all its files | `202` with this letter as it is now. Nothing new is saved and nothing counts, also when the monthly limit is used up. The body is not read |
| Has not all its files, and is at most 4 minutes old | `429 rate_limited`: this upload still runs, for example in another server process |
| Has not all its files, and is older | The server died during that upload. The old letter loses the key, and this request makes a new letter |
| Was deleted, or its files could not be stored | The key is free again; this request makes a new letter |
| Is a letter from a case (`POST /letters/composed`) | `409 invalid_state`: one key never works for both kinds, and the composed letter keeps its key (MEMORY D-384) |

Of two requests at the same moment only one saves its letter; the other one gets the first or the second answer. The key of another user has no effect. An upload that needed more than 4 minutes and lost its key to a new one gets `404 not_found`, and its letter is removed.

| Status | `code` | When |
|---|---|---|
| 400 | `malformed_request` | The form is broken, or its end never arrived; nothing is saved |
| 400 | `request_timeout` | The body did not arrive within 2 minutes; nothing is saved |
| 403 | `transaction_limit_reached` | Total monthly limit of the plan used up (PRD B-07); the frontend shows the upgrade message |
| 404 | `not_found` | The letter was deleted during this upload, or a new upload took over its key |
| 409 | `invalid_state` | The key belongs to a letter from a case |
| 413 | `file_too_large` | A file is larger than 10 MB |
| 413 | `request_too_large` | The whole request is larger than 30 MB |
| 415 | `unsupported_file_type` | Content is not JPEG, PNG, HEIC or PDF |
| 422 | `too_many_pages` | More than 10 pages |
| 422 | `invalid_pdf` | PDF is encrypted, damaged or without a page, or has JavaScript, a launch action, attachments, rich media or a form to fill in; signature fields are allowed (SECURITY §8) |
| 422 | `validation_failed` | `Idempotency-Key` is missing or no UUID, or the form is wrong (step 2) |
| 429 | `rate_limited` | Also: another upload of this user, or the one with this key, is still running (§1.9) |
| 503 | `service_unavailable` | The files could not be stored; no letter is left and nothing counts. Also: no upload place became free (§1.9) |

`file_too_large`, `unsupported_file_type`, `too_many_pages` and `invalid_pdf` have the member `file_position` (§3.1), so the frontend can mark the wrong file.

#### `POST /api/v1/letters/composed` — New letter without upload

Access: Plan user. Only the general rate limit. Request: `{ "case_id": "4b7d…" }`, and the header `Idempotency-Key` (required, a random UUID, the same rules as for an upload). It creates in one transaction (MEMORY D-384):

- a letter with `letter_kind: composed` (no pages, no explanation, `processing_status: ready`) at the authority of the case;
- a transaction with `transaction_kind: composed_letter`. It counts towards the monthly limit like an uploaded letter, in total or per authority, also after the letter is deleted;
- header version 1 (`version_source: case`), confirmed at once: the current contact of the case as the sender (all `null` without a contact), and the current numbers. The letter date, the deadlines and the receiver are empty. A header has at most 10 numbers, so it takes the first 10 in the order of §4.4; the number of the case is always there;
- a link to the case. The letter never changes a case, and the link never keeps the case alive: when the last uploaded letter of the case is deleted, the case and this link are deleted, and the composed letter keeps its header versions (PRD H-04).

Response `201`: Letter. A second request with the same key gets `201` with this letter as it is now, also when the limit is used up, the case is gone or the body names another case. Nothing new is saved, and nothing counts. A refused request saves nothing and counts nothing.

| Status | `code` | When |
|---|---|---|
| 403 | `transaction_limit_reached` | The monthly limit is used up, in total or for this authority (PRD B-07) |
| 404 | `not_found` | Unknown case, another user's case, or a case that was deleted meanwhile |
| 409 | `invalid_state` | The authority of the case is not active any more, or the key belongs to an upload |
| 422 | `validation_failed` | `Idempotency-Key` is missing or no UUID, or the body is wrong |

#### `GET /api/v1/letters` — Letter history

Access: User. Paginated (§1.6). The optional filter `upload_key` (a UUID) shows only the own letter that came with this `Idempotency-Key` and has all its files; without one the list is empty. So the frontend can look whether an upload arrived after it has lost the connection. Item:

```json
{
  "id": "5d2e…",
  "authority": { "id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)" },
  "transaction_number": "TX-2026-000123",
  "processing_status": "ready",
  "effective_deadline": "2026-12-03",
  "reply_needed": true,
  "latest_version_number": 2,
  "is_sent": false,
  "created_at": "2026-11-19T21:43:00Z"
}
```

Newest first, then by id. `effective_deadline` is the date of the user, else the one of the AI. `latest_version_number` is the highest version number of the letter, and `null` without a version; a draft is not a version. `is_sent` belongs to exactly this newest version: with v1 sent and v2 only locked, the values are `2` and `false`.

#### `GET /api/v1/letters/{letter_id}` — Letter with explanation

Access: User. Poll while `processing_status` is `queued` or `processing`, also while the last answer in `explanation_chat` is. Response `200`:

```json
{
  "id": "5d2e…",
  "authority": { "id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)" },
  "transaction_number": "TX-2026-000123",
  "processing_status": "ready",
  "processing_step": null,
  "error_code": null,
  "is_retryable": false,
  "authority_recognition_confidence": "high",
  "authority_changed_by_user_at": null,
  "can_change_authority": true,
  "letter_kind": "uploaded",
  "letter_date": "2026-11-12",
  "deadline": { "extracted_deadline": "2026-12-03", "user_deadline": null, "effective_deadline": "2026-12-03" },
  "is_header_confirmed": false,
  "translation": {
    "paragraphs": [
      { "segments": [ { "text": "আপনার বিমা নম্বর ", "reference_value": null }, { "text": "A123456789", "reference_value": "A123456789" } ] }
    ]
  },
  "explanation_chat": { "user_messages_used": 0, "user_message_limit": 20, "is_usage_limit_reached": false, "messages": [] },
  "explanation": {
    "summary": "TK আপনার পরিবারের বিমার তথ্য জানতে চাইছে …",
    "required_actions": [
      { "action": "প্রশ্নপত্রটি পূরণ করুন", "needed_documents": ["আয়ের প্রমাণ"], "due_date": "2026-12-03" }
    ],
    "reply_needed": true,
    "reply_needed_reason": "চিঠিতে প্রশ্নপত্র ফেরত পাঠাতে বলা হয়েছে।",
    "confidence_level": "high",
    "is_uncertain": false,
    "uncertainty_note": null,
    "official_sources_found": true,
    "sources": [
      { "title": "Familienversicherung", "url": "https://www.tk.de/…-2000760", "is_still_available": true }
    ]
  },
  "pages": [ { "id": "a1f0…", "page_number": 1, "content_type": "image/jpeg" } ],
  "created_at": "2026-11-19T21:43:00Z"
}
```

- Not in the answer yet, because nothing writes their data: `translation` (T-408), `explanation` (T-230) and `can_change_authority` (T-280). The field is missing, not `null`; the named task adds it (MEMORY D-225).
- `explanation_chat` is the letter chat. It has the form of `chat` in §4.6, with the messages of this chat only. It is `null` for exactly the letters whose chat refuses every question with `409`: a letter that is not `ready` and a composed letter. A read-only account still gets the messages; `user_message_limit` is then `null`. Every answer that is a letter has this field, also after `PATCH` and `POST` (MEMORY D-390).
- `processing_step` is `null` unless `processing_status = processing`. `is_retryable` follows the last column of §3.4.
- `pages` has one entry per uploaded file, in the order of the upload; a PDF with more pages is one entry. The answer never has a storage path.
- Another user's letter, a deleted letter and an unknown id give the same `404 not_found` (§2.3).
- `explanation` is `null` until `processing_status = ready`.
- `authority` is `null` until the AI has recognised it, and stays `null` when the letter failed with `authority_not_supported` (also in the history list).
- `authority_recognition_confidence = low` → the frontend shows a note at the top asking the user to check the authority (PRD E-09, RAG §7.9).
- `can_change_authority` is `true` when the letter is `ready` or failed with `authority_not_supported`, and no reply version is locked (§4.5 authority change).
- `official_sources_found = false` → the frontend shows its fixed Bengali sentence that the official sources contain nothing on this topic (PRD E-05, RAG §8.2).
- `is_uncertain = true` → the frontend shows the uncertainty message built from its fixed text, `uncertainty_note` and the contact of the current header (RAG §8.2).
- `translation` is `null` until the translation step is done, and always `null` for a composed letter. Segments with `reference_value` are shown in bold (PRD E-13).
- The header is read with `GET …/header`; `is_header_confirmed` is `true` once a confirmed version exists.
- `sources[].is_still_available = false` → shown as "source updated" (RAG §10).
- The disclaimer is added by the frontend (PRD §10).

#### `PATCH /api/v1/letters/{letter_id}` — Correct the deadline

Access: User (also read-only). Request:

```json
{ "user_deadline": "2026-12-05" }
```

`user_deadline: null` removes the correction (the AI value applies again). An empty body changes nothing. The date of the AI is never changed. A date in the past is allowed, because the user can correct an old letter. Changing the deadline reschedules the reminders of the letter in the same transaction; the same date again changes nothing (PRD E-07, DATA_MODEL §5). Response `200`: Letter.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown letter or another user's letter |
| 409 | `invalid_state` | Letter not `ready`; checked in the same UPDATE that writes the date |
| 422 | `validation_failed` | Date before 2000-01-01 or after 2100-12-31 (`out_of_range`); not `YYYY-MM-DD` or an unknown field (`invalid_format`) |

#### Letter header — `/api/v1/letters/{letter_id}/header`

Access: User (also read-only). Another user's letter → `404 not_found`. A letter that is not `ready` → `409 invalid_state`.

| Endpoint | Request | Response |
|---|---|---|
| `GET …/header` | — | `200` `{ "current": HeaderVersion, "items": [HeaderVersion] }` (`current` is the newest confirmed version, or version 1 while nothing is confirmed; `items` newest first) |
| `POST …/header/confirmation` | — | `200` HeaderVersion: version 1 gets `confirmed_at`; `409 header_already_confirmed` when a confirmed version exists |
| `POST …/header/versions` | `{ "header": Header }` (all fields except `deadlines`; the new version copies the deadlines of the version before unchanged, and a sent `deadlines` gives `422 validation_failed`; a deadline is corrected only with `PATCH /letters/{letter_id}`, PRD E-07) | `201` HeaderVersion: the next version, `version_source: user`, confirmed at once; `422 validation_failed` (§1.12) |

HeaderVersion:

```json
{
  "id": "e81c…",
  "version_number": 2,
  "version_source": "user",
  "confirmed_at": "2026-11-19T22:01:00Z",
  "header": {
    "sender": { "department": "Familienversicherung", "officer_name": "Frau Müller", "phone": "040 4606 0", "email": null, "address": "Techniker Krankenkasse\n20905 Hamburg" },
    "receiver": { "name": "Rahim Uddin", "address": "Musterstraße 1\n60311 Frankfurt am Main" },
    "letter_date": "2026-11-12",
    "deadlines": [ { "date": "2026-12-03", "quote": "bis zum 03.12.2026" } ],
    "reference_numbers": [ { "kind": "versichertennummer", "label": "Versichertennummer", "value": "A123456789" } ]
  }
}
```

The authority is not part of `header`; it changes only through the authority change (§4.5). Every confirmed version updates the cases (PRD C-01, C-02) in the same transaction; a sent reply version keeps its PDF (PRD R-09). `letters.letter_date` follows the current version of an uploaded letter and becomes `null` when the header has no date. A composed letter has no letter date and changes no case.

A correction is allowed before the first confirmation. It makes version 2, which is confirmed at once; version 1 then stays unconfirmed for ever (MEMORY D-383). Every field of `header` is required, and `null` means "not known", so a forgotten field never deletes a value.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown letter or a letter of another user |
| 409 | `invalid_state` | Letter not `ready` (`detail` names the status), or a ready letter without any header version |
| 409 | `header_already_confirmed` | Confirmation, when a confirmed version exists; also the second of two at the same moment |
| 409 | `header_version_limit_reached` | Correction, when the letter has 100 versions. `GET …/header` returns all of them, so their number needs a limit |
| 422 | `validation_failed` | A value breaks §1.12, or a field is unknown or missing |

#### Letter chat — `/api/v1/letters/{letter_id}/explanation/chat-messages`

Access: Plan user. Rate limit **chat**, the same group as the reply chat. The request, the cleaning of the text, the order of the checks and the retry are the ones of the reply chat (§4.6 `POST …/reply/chat-messages` and its retry). Response `202` of both routes: Letter; the messages are in `explanation_chat`. What differs (MEMORY D-390):

- The answer never changes the preview: `preview_was_updated` is always `false`.
- The state of the reply stops nothing: no preview, a failed preview, a running German letter and an open answer of the reply chat are all allowed. An open answer here does not stop the reply chat either.
- The user messages of both chats count together against the plan's chat message limit per letter (PRD R-12, E-14; MEMORY D-254); `user_messages_used` is the same number in both chats. Both chats take the same lock on the letter, so with one free question exactly one of them wins.

| Status | `code` | When |
|---|---|---|
| 403 | `chat_message_limit_reached` | Both chats together have all user messages of the plan; not for a retry |
| 403 | `letter_usage_limit_reached` | The AI work of the letter has reached its limit; the last check (MEMORY D-346) |
| 404 | `not_found` | Unknown letter or message, a message of another letter or of the reply chat, or anything of another user |
| 409 | `invalid_state` | Letter not `ready`, composed letter, an answer of this chat still running, or (retry) not a failed answer at the end of this chat |
| 422 | `validation_failed` | The text has no visible character or more than 1,000 characters |

#### `DELETE /api/v1/letters/{letter_id}` — Delete letter content

Access: User, also read-only. A letter of another user, an unknown one and a deleted one give the same `404 not_found`. All data exports of the user end, because they hold a copy (§4.3). The stored files follow within seconds, or within the next hour when the queue is down; until then a page token made before still works, at most until its end after 15 minutes (§1.8). Permanent and immediate, in any status, also while `queued` or `processing`: a running task that no longer finds the letter stops without error and stores nothing. The letter's header versions, translation, chats, case links and case rows are deleted with it; a case that no uploaded letter supports any more is deleted too, and a composed letter of that case keeps its own header versions and loses only its case link (PRD H-04, C-02). The transaction record stays (PRD H-04, ARCHITECTURE §7.4). Response `204`.

#### `POST /api/v1/letters/{letter_id}/retry` — Retry a failed letter

Access: Plan user. Allowed only when `processing_status = failed` and `is_retryable = true`: error codes `invalid_llm_output`, `llm_unavailable`, `internal_error`. Not retryable: `malware_detected`, `letter_unreadable` (the user uploads better pages as a new letter), `authority_not_supported` (the user can pick the authority instead, see below), `transaction_limit_reached`.

The retry uses the **same transaction** and is not counted again. Response `202`: Letter with `processing_status: queued`.

| Status | `code` | When |
|---|---|---|
| 409 | `letter_not_retryable` | Status not `failed`, or error code not retryable |

**Limit counting of failed letters:** when a letter fails with a retryable error code, `authority_not_supported` or `transaction_limit_reached`, its transaction gets `transaction_status = failed` and does not count towards the monthly limit; a retry or an authority change sets it back to `started` (DATA_MODEL §5). Letters failed with `malware_detected` or `letter_unreadable` keep counting.

#### `POST /api/v1/letters/{letter_id}/authority-change` — Change the authority

Access: Plan user. Rate limit **general**. Request:

```json
{ "authority_id": "7c3d…" }
```

Allowed when the letter is `ready` (the AI recognised a wrong authority, PRD E-09) or `failed` with `authority_not_supported` (the AI wrongly found no supported authority, PRD E-10), and no reply version of the letter is locked. The API checks the per-authority limit for the new authority, deletes the preview, chat messages, draft and scheduled reminders, sets `authority_id` and `authority_changed_by_user_at`, moves the transaction to the new authority, and starts the explanation again with the new authority (letter `processing`, step `analysing`; ARCHITECTURE §7.1 step 10). The same transaction is used; it is not counted again (a failed transaction becomes `started` again). Response `202`: Letter.

| Status | `code` | When |
|---|---|---|
| 403 | `transaction_limit_reached` | Per-authority limit of the new authority used up (PRD B-07) |
| 409 | `authority_change_not_allowed` | Letter is `queued` or `processing`, failed with another error code, or a reply version is locked |
| 422 | `authority_not_found` | Unknown or inactive authority |
| 422 | `authority_unchanged` | Same authority as now |

#### `POST /api/v1/letters/{letter_id}/pages/{letter_page_id}/download-token` — View an original page

Access: User (also read-only). No body. Response `200`: `{ "download_url": "…", "expires_at": "…" }` (inline, §1.8).

A page is given out only when the state of the letter proves the malware scan (SECURITY §8): `ready`; `processing` in the step `reading`, `translating` or `analysing`; `failed` with `authority_not_supported`, `transaction_limit_reached`, `invalid_llm_output` or `llm_unavailable`. The errors `internal_error` and `letter_unreadable` can come before or during the scan, so they do not prove it. A HEIC page is refused too, because most browsers cannot show it; after T-135 there is none any more.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown letter or page, a page of another letter, or anything of another user |
| 409 | `invalid_state` | The scan is not proven, or the page is a HEIC image (then the `detail` names the file type, not the status) |

### 4.6 Reply

#### `GET /api/v1/letters/{letter_id}/reply` — Reply state

Access: User. One response for preview, chat, draft and versions; poll while anything is `queued` or `processing`. Response `200`:

```json
{
  "preview": {
    "generation_status": "ready",
    "error_code": null,
    "preview_text": "উদ্দেশ্য: …\nবিষয়বস্তু: …\nসংযুক্তি: …",
    "open_questions": ["আপনার স্ত্রীর মাসিক আয় কত?"],
    "updated_at": "2026-11-19T21:45:00Z"
  },
  "chat": {
    "user_messages_used": 3,
    "user_message_limit": 20,
    "is_usage_limit_reached": false,
    "messages": [
      { "id": "c1…", "sender_role": "user", "message_text": "amar wife er income 450 euro", "processing_status": "ready", "error_code": null, "preview_was_updated": false, "answer_basis": null, "sources": [], "created_at": "…" },
      { "id": "c2…", "sender_role": "assistant", "message_text": "ধন্যবাদ, তথ্যটি যোগ করেছি।", "processing_status": "ready", "error_code": null, "preview_was_updated": true, "answer_basis": "letter", "sources": [], "created_at": "…" }
    ]
  },
  "draft": {
    "id": "d1…",
    "generation_status": "ready",
    "error_code": null,
    "is_outdated": false,
    "generation_requested_at": "2026-11-19T21:50:00Z"
  },
  "versions": [
    {
      "id": "v1…",
      "version_number": 1,
      "document_status": "sent",
      "delivery_method": "download",
      "locked_at": "2026-11-19T21:52:00Z",
      "email_delivery_status": null,
      "sent_on": "2026-11-20"
    }
  ]
}
```

- For a letter that is not `ready` yet, the response is `200` with `preview: null`, empty `messages`, `draft: null`, empty `versions`.
- `preview` is `null` if no preview was ever requested (e.g., `reply_needed = false`).
- `preview.updated_at` is the time when its text changed (`reply_previews.text_changed_at`), and `null` while there is no text.
- `chat.user_messages_used` counts the questions of both chats of the letter, also while the letter is not `ready`. `chat.user_message_limit` is `null` for a read-only account, because it has no plan.
- `chat.is_usage_limit_reached` is `true` when the letter has used all the AI work that it may use (ARCHITECTURE §7.11). Then a question and a retry are refused, but the preview and the German letter still work. The one exception: a new try of a `failed` preview has its own check, which counts only the calls of the preview, so this field does not show it (MEMORY D-349). A letter without a transaction gives `false`. No answer of the API holds a number of tokens or money of it (MEMORY D-346).
- `chat.messages` are oldest first, all messages of the reply chat (small, limited by plan). The order comes from the column `message_sequence`, because a question and its answer have the same `created_at`. The number itself is never in an answer.
- Assistant messages have `answer_basis` (`official_sources`, `letter`, `both`, `not_found`) and `sources` (`title`, `url`, `is_still_available`) of the official sources used (RAG §7.5); user messages have `null` and an empty list. `answer_basis = not_found` → the frontend shows a small "not found in official sources" mark under the answer (PRD R-02).
- A failed answer has an `error_code`: `invalid_llm_output`, `llm_unavailable` (RAG §8.1), `preview_changed`, `letter_usage_limit_reached` or `internal_error`. `preview_changed`: the model wrote a new preview, but the stored one was changed in the meantime, so neither the answer nor its preview was saved. Nothing starts again by itself; the user can retry (MEMORY D-345). `letter_usage_limit_reached`: the letter reached its limit after the question was accepted, so no model was asked (MEMORY D-346). For every other message it is `null`.
- `draft` is `null` when there is no current draft. The German text is never returned as editable text; it is shown only as PDF (PRD R-04, R-05).
- `draft.is_outdated` is `true` when the text of the Bengali preview changed after the draft generation was requested (`reply_previews.text_changed_at > generation_requested_at`); the frontend warns "generate again", but locking is still allowed (PRD R-05). The column `updated_at` of the table never decides this: a new encryption key and a restart of stuck work change it too (MEMORY D-336).
- `versions` are sorted by `version_number`.

#### `POST /api/v1/letters/{letter_id}/reply/preview` — Create the Bengali preview

Access: Plan user. Rate limit **chat**, with the same counter as the chat messages. No body. Creates the preview when none exists (e.g., the user wants to reply although `reply_needed = false`) or when the last attempt `failed`; then the same row is `queued` again, without its error code. Starts `create_reply_preview`. Response `202`: reply state.

The checks run in this order: login and plan, rate limit, letter of this user, the states below, the usage limit of the preview. Two requests for one letter run one after the other, so two clicks at the same moment start one work: the second one gets `409` (MEMORY D-349).

| Status | `code` | When |
|---|---|---|
| 403 | `letter_usage_limit_reached` | Only for a new try of a `failed` preview: the calls for the preview of this letter alone have reached the usage limit of a letter. The first preview is never refused, and the chats and the work on the letter do not count here (MEMORY D-349) |
| 409 | `invalid_state` | Letter not `ready`, a letter without a letter text (a composed letter has no preview), or a preview is already `queued`, `processing` or `ready`. `detail` names the reason |

An open chat answer or a German letter that is being written is no reason of its own: both need a `ready` preview, and a `ready` preview never becomes `failed`.

#### `POST /api/v1/letters/{letter_id}/reply/chat-messages` — Send a chat message

Access: Plan user. Rate limit **chat**. Request:

```json
{ "message_text": "amar wife er income 450 euro, eta letter e add koro" }
```

`message_text`: 1–1,000 characters (`REPLY_CHAT_MESSAGE_MAX_CHARACTERS`, RAG §8.3), counted after dangerous characters and the spaces at both ends are removed. A text without a visible character is `422` with `too_short`. Saves the user message, creates an assistant message in `queued` and starts `answer_chat_message` (ARCHITECTURE §7.2). Response `202`: reply state.

The checks run in this order: login and plan, rate limit, form of the text, letter of this user, the states below, the limit of the plan, the usage limit of the letter. A refused message is neither saved nor counted. Two requests for one letter run one after the other, so both chats together never go over the limit of the plan (MEMORY D-345).

| Status | `code` | When |
|---|---|---|
| 403 | `chat_message_limit_reached` | Plan limit of user messages per letter reached (PRD R-12) |
| 403 | `letter_usage_limit_reached` | The AI work of the letter has reached its limit (MEMORY D-346) |
| 409 | `invalid_state` | Letter or preview not `ready`, the previous answer is still `queued` or `processing`, or a draft is being generated. `detail` names the reason |

#### `POST /api/v1/letters/{letter_id}/reply/chat-messages/{chat_message_id}/retry` — Retry a failed answer

Access: Plan user. Rate limit **chat**. No body. Only for the newest message of the reply chat, and only when it is an assistant message with `processing_status = failed`. It does not count as a user message, so it is also possible when the limit of the plan is reached. The error code is removed, and the answer is `queued` again. Response `202`: reply state.

| Status | `code` | When |
|---|---|---|
| 403 | `letter_usage_limit_reached` | The AI work of the letter has reached its limit; the last check, and the answer stays as it is (MEMORY D-346) |
| 404 | `not_found` | Unknown letter or message, a message of another letter or of the letter chat, or anything of another user |
| 409 | `invalid_state` | Letter or preview not `ready`, a draft is being generated, or the message is not a failed answer at the end of the chat. `detail` names the reason |

#### `POST /api/v1/letters/{letter_id}/reply/draft` — Generate the German letter

Access: Plan user. No body. Starts `generate_german_letter` on the single draft row (DATA_MODEL §5): `generation_status` becomes `queued`, `generation_requested_at` is set, and the new PDF replaces the previous one when it is ready (PRD R-05). While the generation runs, the previous PDF cannot be previewed or locked; if it fails, the user generates again. Response `202`: reply state with `draft.generation_status: queued`.

| Status | `code` | When |
|---|---|---|
| 409 | `invalid_state` | Preview not `ready`, a chat answer is still running, or a draft is already `queued` or `processing` |
| 422 | `header_not_confirmed` | Uploaded letter without a confirmed header (PRD R-03) |
| 422 | `recipient_address_missing` | No sender address in the current header |

Both `422` errors come before any model call, so a refusal costs nothing. The header is read once, and the check of the German letter and the template use this one version (MEMORY D-384).

Async failure codes on the draft: `invalid_llm_output`, `llm_unavailable` (RAG §8.1), `pdf_rendering_failed`. Reference numbers appear only in the reference block, from the current header; there is no reference-number placeholder (MEMORY D-250).

#### `POST /api/v1/letters/{letter_id}/reply/draft/preview-token` — PDF preview of the draft

Access: User. Response `200`: `{ "download_url": "…", "expires_at": "…" }` (inline, §1.8). Does not lock anything.

Request: `{ "generation_requested_at": "2026-11-19T21:50:00.123456Z" }`, the value of `draft.generation_requested_at` that the page shows. So the page always knows which generation its PDF is. The client sends the text back unchanged: a JavaScript date would lose the microseconds.

| Status | `code` | When |
|---|---|---|
| 409 | `invalid_state` | No draft, draft not `ready`, or the draft has another generation than the request |

#### `POST /api/v1/letters/{letter_id}/reply/draft/lock` — Download or "Email me"

Access: User (also read-only). Locks the current draft as the next version (v1, v2, …), sets `transaction_status = completed` on the first lock (ARCHITECTURE §7.2, DATA_MODEL §5).

Request:

```json
{ "delivery_method": "download", "generation_requested_at": "2026-11-19T21:50:00.123456Z" }
```

- `delivery_method`: `download` or `email`.
- `generation_requested_at`: the generation that the page has shown, sent back unchanged as for the preview token. The user can look at a PDF in one tab and generate a new one in another. Without this value, a click in the first tab would lock a letter that the user has never seen. The comparison and the lock happen in one `UPDATE` or under a row lock, so nothing can change between them (MEMORY D-336).

Response `201`:

```json
{
  "version": { "id": "v2…", "version_number": 2, "document_status": "locked", "delivery_method": "download", "locked_at": "…", "email_delivery_status": null, "sent_on": null },
  "download": { "download_url": "/api/v1/downloads/9c4…", "expires_at": "…" }
}
```

- `download`: attachment token, only for `delivery_method = download`; otherwise `null`.
- `email`: `email_delivery_status` starts as `queued`; `send_reply_letter_email` sends the PDF to the user's verified email (SECURITY §14a). The frontend tells the user before sending that email is less protected.

| Status | `code` | When |
|---|---|---|
| 409 | `invalid_state` | No draft, draft not `ready`, or the draft has another generation than the request |

Locking turns the draft row into the version, so a second click finds no draft and gets `409`; no duplicate version is created.

#### `POST /api/v1/letters/{letter_id}/reply/versions/{reply_version_id}/email` — Send a version by email again

Access: User. No body. Sends the stored PDF of a locked or sent version to the user's verified email again (after a failed delivery, or because the user wants it again); no new version is created. Sets `email_delivery_status = queued` and starts `send_reply_letter_email`. Response `202`: version.

| Status | `code` | When |
|---|---|---|
| 409 | `invalid_state` | An email for this version is already `queued` |

#### `POST /api/v1/letters/{letter_id}/reply/versions/{reply_version_id}/download-token` — Download a version again

Access: User. Returns the stored PDF (never regenerated, PRD R-09) and sets `downloaded_at`. Response `200`: `{ "download_url": "…", "expires_at": "…" }` (attachment).

#### `PATCH /api/v1/letters/{letter_id}/reply/versions/{reply_version_id}` — Mark as sent

Access: User. Request: `{ "sent_on": "2026-11-20" }`. Sets `document_status = sent` (or corrects the date of a sent version). Response `200`: version.

| Status | `code` | When |
|---|---|---|
| 422 | `validation_failed` | `sent_on` in the future or before `locked_at` |

### 4.7 Downloads

#### `GET /api/v1/downloads/{download_token}` — File download

Access: Download token (§1.8). Rate limit **general** (per IP).

Response `200`: the whole file in one response (no range requests, SECURITY §7) with:

| Header | Value |
|---|---|
| `Content-Type` | `image/jpeg`, `image/png`, `application/pdf` or `application/zip` |
| `Content-Disposition` | `inline` or `attachment`, with the file name from §1.8; a ZIP file is always `attachment` |
| `Content-Length` | The size of the whole file |
| `Accept-Ranges` | `none`; a request with a `Range` header also gets `200` and the whole file |
| `Cache-Control` | `no-store` |
| `Content-Security-Policy` | Only for `inline`: the frontend may frame the file (SECURITY §12) |

| Status | `code` | When |
|---|---|---|
| 404 | `download_token_invalid` | Token unknown, malformed, expired or already used, or its file no longer exists; the answer is the same for all |
| 500 | `internal_error` | The file cannot be decrypted, or the storage refuses the request |
| 503 | `service_unavailable` | Redis or the file storage cannot be reached |

`HEAD` answers `405` and does not use up the token. The token is never written to access logs, and `instance` of an error answer shows `***` in its place (SECURITY §15).

### 4.8 Billing

#### `GET /api/v1/billing/plans` — Plans that can be subscribed

Access: User (also with an incomplete profile or read-only). Active paid plans whose current price is `synced` with Stripe (DATA_MODEL §5), sorted by price, then name, then id. No id of Stripe is in the answer. Response `200`:

```json
{
  "items": [
    {
      "id": "p1…",
      "display_name": "Monthly",
      "price_amount_cents": 499,
      "currency": "EUR",
      "transaction_limit": 15,
      "limit_scope": "total",
      "chat_message_limit_per_letter": 20
    }
  ]
}
```

#### `GET /api/v1/billing/subscription` — Current plan and usage

Access: User. Response `200`:

```json
{
  "is_read_only": false,
  "subscription": {
    "plan_name": "Free trial",
    "is_trial": true,
    "subscription_status": "trialing",
    "current_period_end": "2026-12-19T21:43:00Z",
    "canceled_at": null,
    "access_ends_at": null,
    "payment_method_type": null,
    "price_amount_cents": null,
    "currency": null
  },
  "usage": {
    "limit_scope": "total",
    "transaction_limit": 5,
    "used_this_month": 2,
    "remaining_this_month": 3,
    "per_authority": null,
    "resets_on": "2026-12-01"
  },
  "chat_message_limit_per_letter": 20
}
```

- Also open with an incomplete profile and for a read-only account.
- `subscription` is the usable one (DATA_MODEL §5). When none is usable, but a paid one is `past_due`, it is the newest of these with `is_read_only: true`, so the user sees what to repair. In every other case it is `null`: before the profile is complete (no trial yet), after the trial has ended, and for a `canceled` subscription.
- `access_ends_at` is set only for a `past_due` subscription that had a paid invoice: 7 days after the failed payment. Before this moment the user has the full access (`is_read_only: false`) and should repair the payment; from it on the account is read-only. For a `past_due` subscription without a paid invoice it is `null`, and the account is read-only at once (MEMORY D-283).
- An `active` subscription with `canceled_at` is canceled and runs until `current_period_end`.
- When payments are on and the user has a customer at Stripe but no active paid subscription, the request starts a comparison with Stripe in the background, at most once a minute. The answer does not wait for it.
- `usage` and `chat_message_limit_per_letter` are `null` for a read-only account.
- `price_amount_cents` and `currency` are the price of this subscription, not the current price of the plan (DATA_MODEL §5). For the trial both are `null`.
- With `limit_scope = per_authority`, `remaining_this_month` is `null` and `per_authority` has one entry per authority with a letter this month, sorted by name, also of an authority that is not active any more: `[{ "authority_id", "display_name", "used_this_month", "remaining_this_month" }]`. Otherwise `per_authority` is `null`.
- `used_this_month` counts transactions not in `failed` status (§4.5).

#### `POST /api/v1/billing/checkout-sessions` — Start Stripe Checkout

Access: Active user, also with a read-only account. Request: `{ "plan_id": "p1…" }`. Every other field gives `422`.

The backend creates a Stripe Checkout session with the plan's current price; success and cancel URLs point to `<FRONTEND_BASE_URL>/subscription`, without any result. The subscription becomes active only through the webhook (ARCHITECTURE §7.6). An open session of this user for the same price is given again when it has at least 30 minutes left; otherwise it is ended first (MEMORY D-282). When the account is deleted while this request runs, the new session is ended and the answer is `403 account_deleted` (MEMORY D-385).

Response `201`: `{ "checkout_url": "https://checkout.stripe.com/c/pay/…" }`

| Status | `code` | When |
|---|---|---|
| 409 | `subscription_already_active` | A paid subscription is `active` or `past_due`, or only Stripe knows a running one yet |
| 409 | `plan_not_available` | Plan unknown, inactive, not paid, or price not `synced` |
| 503 | `service_unavailable` | Payments are off, `STRIPE_WEBHOOK_SECRET` is not set, or Stripe cannot answer now |

#### `POST /api/v1/billing/portal-sessions` — Open Stripe Customer Portal

Access: Active user, also with a read-only account. No body. The link lives only for a short time, so each click asks for a new one. The way back is `<FRONTEND_BASE_URL>/subscription`. Response `201`: `{ "portal_url": "https://billing.stripe.com/p/session/…" }`

| Status | `code` | When |
|---|---|---|
| 409 | `no_billing_account` | The user never opened a payment page (no Stripe customer) |
| 503 | `service_unavailable` | Payments are off, or Stripe cannot answer now |

#### `GET /api/v1/billing/invoices` — Own invoices

Access: User. Paginated. Item:

```json
{
  "id": "i1…",
  "invoice_number": "A1B2C3D4-0001",
  "amount_cents": 499,
  "currency": "EUR",
  "invoice_status": "paid",
  "invoice_pdf_url": "https://pay.stripe.com/invoice/…/pdf",
  "hosted_invoice_url": "https://invoice.stripe.com/i/…",
  "issued_at": "2026-12-19T21:43:00Z",
  "paid_at": "2026-12-19T21:44:00Z"
}
```

`invoice_number` and `issued_at` can be `null`, but only for a `draft`; `paid_at` is set exactly for a `paid` invoice; both links can be `null` (DATA_MODEL §3.8). The invoice PDF is opened from Stripe's link (PRD B-06). The list has every status, also for a read-only account: drafts first, then the newest invoice.

#### `POST /api/v1/billing/webhook` — Stripe events

Access: Stripe signature, no login. Body: raw Stripe event, read as bytes for the signature, at most 256 KB. The route gives only the customer number and the event id to the worker and waits for nothing. What the worker does: ARCHITECTURE §7.6. Each event id is processed once (`stripe_events`). Own rate limit per IP address (SECURITY §11).

Used event types: `customer.subscription.created`, `.updated`, `.deleted`, `.paused`, `.resumed`; `invoice.finalized`, `.updated`, `.paid`, `.payment_failed`, `.voided`, `.marked_uncollectible`.

Response `200` without a body: also for an event that was already processed and for every other event type, which starts no work.

| Status | `code` | When |
|---|---|---|
| 400 | `invalid_stripe_signature` | Signature missing, invalid or older than 300 seconds; an event of the live mode; body broken, too large or too slow |
| 503 | `service_unavailable` | Payments are off, `STRIPE_WEBHOOK_SECRET` is not set, or the work cannot be given to the worker. Stripe sends the event again |

## 5. Admin Endpoints

All admin endpoints start with `/api/v1/admin`, require **Admin** (§2.2), use rate limit **general**, and write an audit log entry for every change and for every view of the users and invoices overviews (PRD AD-13, DATA_MODEL §5). No admin endpoint returns letter content, headers, translations, explanations, previews, chats, replies, cases, contact details, addresses, dates of birth or reference numbers (PRD AD-10).

### 5.1 Overview

| Method and path | Purpose | PRD |
|---|---|---|
| `GET /admin/authorities` | All authorities | AD-01 |
| `POST /admin/authorities` | Add authority | AD-01 |
| `PATCH /admin/authorities/{authority_id}` | Edit, activate, deactivate | AD-01 |
| `GET /admin/knowledge-sources` | List sources with status | AD-02, AD-04 |
| `GET /admin/knowledge-sources/{knowledge_source_id}` | One source (poll) | AD-04 |
| `POST /admin/knowledge-sources` | Add text or URL source | AD-02 |
| `POST /admin/knowledge-sources/pdf-uploads` | Add PDF source | AD-02 |
| `PATCH /admin/knowledge-sources/{knowledge_source_id}` | Edit title, text or URL | AD-05 |
| `POST /admin/knowledge-sources/{knowledge_source_id}/pdf-file` | Replace the PDF | AD-05 |
| `POST /admin/knowledge-sources/{knowledge_source_id}/reindex` | Re-crawl / re-index now | AD-03 |
| `DELETE /admin/knowledge-sources/{knowledge_source_id}` | Delete source and knowledge | AD-05 |
| `GET /admin/settings` | Global settings | AD-03 |
| `PATCH /admin/settings` | Change re-crawl interval | AD-03 |
| `GET /admin/plans` | Plans with prices | AD-11 |
| `POST /admin/plans` | Add plan | AD-11 |
| `PATCH /admin/plans/{plan_id}` | Edit plan values | AD-11 |
| `POST /admin/plans/{plan_id}/prices` | New price (new subscribers only) | AD-11 |
| `GET /admin/transactions` | Transactions overview | AD-06 |
| `GET /admin/statistics` | Aggregated statistics | AD-07 |
| `GET /admin/users` | Users overview | AD-08 |
| `GET /admin/invoices` | Billing overview | AD-09 |
| `GET /admin/audit-logs` | Audit log (read only) | AD-13 |
| `GET /admin/mcp-access-tokens` | MCP access tokens | AD-14 |
| `POST /admin/mcp-access-tokens` | Create a token (shown once) | AD-14 |
| `POST /admin/mcp-access-tokens/{mcp_access_token_id}/revoke` | Revoke a token | AD-14 |

(Paths in this section are shown without the `/api/v1` prefix.)

### 5.2 Authorities

Authority (admin view):

```json
{
  "id": "9a1b…",
  "display_name": "Techniker Krankenkasse (TK)",
  "description": "Gesetzliche Krankenkasse",
  "alternative_names": ["Techniker Krankenkasse", "TK", "Die Techniker"],
  "is_active": true,
  "knowledge_source_count": 8,
  "indexed_knowledge_source_count": 8,
  "created_at": "…",
  "updated_at": "…"
}
```

- `GET /admin/authorities` → `200` `{ "items": [Authority] }` (all, including inactive).
- `POST /admin/authorities` with `{ "display_name": "…", "description": "…", "alternative_names": ["…"], "is_active": false }` → `201` Authority. `alternative_names` are given to the AI for recognition (RAG §3.1, §7.8); limits §1.12.
- `PATCH /admin/authorities/{authority_id}` with any subset → `200` Authority.
- Authorities are never deleted (letters and transactions refer to them); they are deactivated.
- `GET /admin/authorities` sorts by `display_name` without case (`casefold()`), then by `id`. `knowledge_source_count` counts all sources of the authority, `indexed_knowledge_source_count` only those with the status `indexed`. One query counts them for all authorities (T-167). `POST` and `PATCH` return the real numbers too.
- `POST /admin/authorities`: `display_name` and `is_active` are required; `description` (default `null`) and `alternative_names` (default `[]`) are optional. A `description` that is empty after trimming is saved as `null`. Two `alternative_names` that are equal without case (`casefold()`) give the field error `invalid_format` on `alternative_names`.
- `PATCH /admin/authorities/{authority_id}`: any subset of `display_name`, `description`, `alternative_names` and `is_active`, with the limits of `POST`; a missing field keeps its value. A `description` that is `null` or empty after trimming removes the description (`null`). `null` for one of the other three fields gives the field error `invalid_format`; an unknown field gives `422 validation_failed` with `invalid_format` on that field. An empty body, or values that equal the stored values, return `200` with the stored authority and write nothing. An unknown `authority_id` gives `404 not_found`. A `display_name` that another authority has, case ignored, gives `409 authority_name_exists`; the own name in another case is allowed.
- `POST` and `PATCH` write an audit entry; `PATCH` logs only the fields that changed (`update`, with the old and the new value of each); `POST` logs `create` with old `null` and the new value of each field; `GET` writes none (§5).

| Status | `code` | When |
|---|---|---|
| 409 | `authority_name_exists` | `display_name` already used |

### 5.3 Knowledge sources

KnowledgeSource:

```json
{
  "id": "k1…",
  "authority_id": "9a1b…",
  "source_type": "url",
  "title": "Familienversicherung",
  "source_url": "https://www.tk.de/…-2000760",
  "text_content": null,
  "indexing_status": "indexed",
  "error_code": null,
  "chunk_count": 14,
  "page_count": 12,
  "empty_page_count": 3,
  "skipped_document_count": 2,
  "last_indexed_at": "2026-11-19T21:43:00Z",
  "next_crawl_at": "2026-12-19T21:43:00Z",
  "searchable_until": "2027-01-18T21:43:00Z",
  "created_at": "…",
  "updated_at": "…"
}
```

The three counts come from the last good indexing (T-184, MEMORY D-330); before it, and after a change of the source, they are `null`. `page_count` and `empty_page_count` (pages without any text) count the pages of all PDFs that were read; without a PDF they are `null`. `skipped_document_count` counts the linked PDFs of a web page that were left out, for example because they are infected or not readable; it is `null` for the other types.

`searchable_until` (T-201, MEMORY D-352) is the last moment at which the search still uses the chunks of a URL source: `last_indexed_at` plus the age limit of RAG §6.1, calculated with the current re-crawl interval. It is `null` for the other types, for a source without chunks, and when the saved interval is broken; then the list still answers and one error line is logged. It does not say whether the vectors belong to the current model.

`text_content` is returned only by the single-source `GET`; lists and the answers of `POST` and `PATCH` return `null`. The internal path of a stored PDF is never returned.

| Endpoint | Request | Response |
|---|---|---|
| `GET /admin/knowledge-sources?authority_id=&indexing_status=&page=&page_size=` | — | `200` paginated KnowledgeSource, the newest first |
| `GET /admin/knowledge-sources/{knowledge_source_id}` | — | `200` KnowledgeSource |
| `POST /admin/knowledge-sources` | `{ "authority_id": "…", "source_type": "url", "title": "…", "source_url": "https://…" }` or `{ …, "source_type": "text", "title": "…", "text_content": "…" }` | `202` KnowledgeSource (`pending`), starts `index_knowledge_source` |
| `POST /admin/knowledge-sources/pdf-uploads` | multipart: `authority_id`, `title`, `file` (one PDF) | `202` KnowledgeSource (`pending`), starts `index_knowledge_source` |
| `PATCH /admin/knowledge-sources/{knowledge_source_id}` | Any subset of `title`, `text_content` (text sources), `source_url` (URL sources) | `202` KnowledgeSource: old chunks deleted, re-index started (ARCHITECTURE §7.3) |
| `POST /admin/knowledge-sources/{knowledge_source_id}/pdf-file` | multipart: `file` | `202` KnowledgeSource, re-index started |
| `POST /admin/knowledge-sources/{knowledge_source_id}/reindex` | — | `202` KnowledgeSource (`pending`), starts `index_knowledge_source`; for every type |
| `DELETE /admin/knowledge-sources/{knowledge_source_id}` | — | `204`: source and chunks deleted, the stored file after the commit |

PDF files pass the size and PDF checks of letter uploads (SECURITY §8), but only the type PDF is allowed, and the limit is 500 pages. The malware scan is not part of the request: the worker scans the file before it reads it (T-185). An infected file ends as `malware_detected`, a file that cannot be scanned fully or read ends as `pdf_not_readable`. Ingestion error codes: RAG §4.

The task is sent after the commit. A `PATCH` that changes nothing sends none. When the queue is down, the answer stays `202`, and the source is indexed later (ARCHITECTURE §7.9).

**Form of `source_url`** (T-171, T-172, MEMORY D-218): the database accepts only `https://` and printable ASCII characters without a space, at most 2,000 characters. So the address is changed into this form before it is saved (`core/public_web_address.py`): Unicode in NFC, the host in IDNA form and in lowercase, path and query percent-encoded with capital letters, no fragment, no port 443, `/` for an empty path. The 2,000 characters are counted after this change (`too_long`). Without this form, one page could be saved twice, once with an umlaut and once encoded. The unique index of the database decides whether the authority already has the address, also when two requests run at the same time. Two authorities can have the same address.

Refused with `invalid_format`: anything but `https`, a user name or password, another port, an IP address in any form, a host without a dot or with a dot at the end, `localhost`, `.local`, `.internal`, and control characters. The reason is in SECURITY §12.

**Rules** (T-170 – T-172, MEMORY D-219):

- `POST`: the authority must exist, active or not. A missing `source_url` or `text_content` of the type gives the field error `required`. `source_type: "pdf"` gives `invalid_format`, because a PDF has its own route.
- `PATCH`: a sent `null` and unknown fields, also `authority_id` and `source_type`, give `invalid_format`. A real change, also of the title alone, deletes all chunks and gives the source the status `pending`; `error_code` and `next_crawl_at` become `null`, and `last_indexed_at` stays. The same values or an empty body write nothing and keep the status; the answer is also `202`.
- `DELETE` works in every status. A second `DELETE` gives `404 not_found`. The token usages of the source stay.
- `POST …/reindex` (T-189, MEMORY D-331): the source becomes `pending`, `error_code` becomes `null`, and the task is sent after the commit. The chunks and the hash stay, so unchanged content costs nothing, and the search still has the old chunks. A source that is already `pending` stays as it is, and only its task is sent again. While `processing`: `409 invalid_state`.
- A NUL character in `title` or `text_content` gives `invalid_format`.
- Each of the four writes one audit entry in the same transaction (DATA_MODEL §3.10).
- Sources saved before T-185 are still `pending`; the job for stuck work starts them (ARCHITECTURE §7.9). The file of a deleted source is deleted after the commit. When this fails, the hourly job `delete_unused_source_files` deletes it later (SECURITY §7).

**Rules for PDF files** (T-173, MEMORY D-220):

- The form has exactly the fields of the table and one file. The name and content type that the client sends are never used. An empty `title` gives `required`, because a form cannot tell it from a missing one.
- A new source: the authority is checked before the file is stored. The source is `pending`.
- A new file is always a real change, also with the same bytes: the rules of `PATCH` above apply. The old file is deleted after the commit.
- `409 invalid_state` can come before or after the upload, because the source is checked again when its row is locked. The new file is then deleted.
- When the storage is down or too slow, nothing is saved.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | Unknown `knowledge_source_id` |
| 409 | `invalid_state` | Re-index or edit while `processing`; `detail` names the status (§3.3) |
| 409 | `knowledge_source_url_exists` | `POST` or `PATCH`: this authority already has a source with this `source_url` |
| 422 | `field_not_allowed_for_source_type` | E.g., `text_content` on a URL source, or a file for a text or URL source |
| 422 | `authority_not_found` | Unknown authority |
| 413 | `file_too_large` | The PDF is larger than 10 MB |
| 415 | `unsupported_file_type` | The file is not a PDF; also for JPEG, PNG and HEIC |
| 422 | `invalid_pdf` | Same rule as in §4.5 |
| 422 | `knowledge_source_pdf_too_long` | The PDF has more than 500 pages |
| 503 | `service_unavailable` | The file storage cannot be reached or is too slow; nothing is saved |

### 5.4 Settings

- `GET /admin/settings` → `200` `{ "recrawl_interval_days": 30 }`. Without a saved value, the answer is 30.
- `PATCH /admin/settings` with `{ "recrawl_interval_days": 14 }` (1–365) → `200` with the settings after the change. New value applies to the next `next_crawl_at` calculation of each URL source.
- Only a whole number is accepted: a text, `14.0`, `null` and unknown fields give `invalid_format`, a number outside 1–365 gives `out_of_range`. The same value or an empty body writes nothing. A real change writes one audit entry (T-174, MEMORY D-219).
- A broken value in the database, which only a change by hand can cause, gives `500 internal_error` in both endpoints and is never replaced by 30 silently.

### 5.5 Plans

Plan:

```json
{
  "id": "p1…",
  "display_name": "Monthly",
  "plan_type": "paid",
  "trial_duration_days": null,
  "transaction_limit": 15,
  "limit_scope": "total",
  "chat_message_limit_per_letter": 20,
  "is_active": true,
  "current_price": { "id": "pp2…", "price_amount_cents": 499, "currency": "EUR", "stripe_sync_status": "synced" },
  "price_history": [ { "id": "pp1…", "price_amount_cents": 399, "currency": "EUR", "stripe_sync_status": "synced", "created_at": "…" } ],
  "created_at": "…",
  "updated_at": "…"
}
```

| Endpoint | Request | Response |
|---|---|---|
| `GET /admin/plans` | — | `200` `{ "items": [Plan] }` |
| `POST /admin/plans` | `display_name`, `plan_type` (`trial` / `paid`), `trial_duration_days` (trial only), `transaction_limit`, `limit_scope`, `chat_message_limit_per_letter`, `is_active`, `price_amount_cents` (paid only) | `201` Plan; for paid plans the price starts as `pending` and `create_missing_stripe_prices` is started |
| `PATCH /admin/plans/{plan_id}` | Any subset of `display_name`, `trial_duration_days`, `transaction_limit`, `limit_scope`, `chat_message_limit_per_letter`, `is_active` (`plan_type` cannot change) | `200` Plan |
| `POST /admin/plans/{plan_id}/prices` | `{ "price_amount_cents": 599 }` | `201` Plan: new current price (`pending`), old price kept for existing subscribers (PRD AD-11) |

Changed limits apply from the next limit check; they do not change past transactions. Plans are never deleted, only deactivated.

| Status | `code` | When |
|---|---|---|
| 409 | `active_trial_plan_exists` | Activating a second trial plan |
| 422 | `price_not_allowed_for_trial_plan` | Price sent for a trial plan |

### 5.6 Transactions and statistics

`GET /admin/transactions?authority_id=&from=&to=&page=&page_size=` → paginated (`authority` is `null` for transactions whose letter had no supported authority):

```json
{
  "transaction_number": "TX-2026-000123",
  "authority": { "id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)" },
  "transaction_status": "completed",
  "input_tokens": 18450,
  "output_tokens": 3120,
  "token_counts_complete": true,
  "started_at": "…",
  "completed_at": "…"
}
```

The period counts `started_at` (§1.4); the newest transaction is first. The tokens are the sum of all model calls of the transaction. `token_counts_complete` is `false` as soon as the count of one call is missing; then the real numbers are higher (MEMORY D-343). A transaction without a model call has `0`, `0` and `true`. The answer never names the user or the letter, so this view is not logged. An unknown `authority_id` gives an empty list.

`GET /admin/statistics?from=&to=` (default: first day of the current month to today) → `200`:

```json
{
  "from": "2026-11-01",
  "to": "2026-11-30",
  "transactions_by_authority": [ { "authority_id": "9a1b…", "display_name": "Techniker Krankenkasse (TK)", "transaction_count": 128 } ],
  "user_transaction_tokens": { "input_tokens": 2361600, "output_tokens": 399360 },
  "knowledge_ingestion_tokens": { "input_tokens": 152000, "output_tokens": 0 },
  "fallback_call_count": 3,
  "unsupported_authority_letter_count": 4,
  "authority_changed_by_user_letter_count": 2,
  "tool_calls_by_tool_name": [ { "tool_name": "search_official_sources", "call_count": 310, "failed_call_count": 2 } ],
  "mcp_calls_by_token": [ { "mcp_access_token_id": "m1…", "partner_name": "Beratungsstelle Frankfurt", "token_prefix": "Xk3f9QaB", "call_count": 85, "query_input_tokens": 1700 } ]
}
```

- `unsupported_authority_letter_count`: letters failed with `authority_not_supported`; `authority_changed_by_user_letter_count`: letters with `authority_changed_by_user_at` in the period (both count only letters that still exist). Tool and MCP counts come from `llm_tool_calls`, MCP query tokens from `token_usages` (`mcp_query`) (DATA_MODEL §3.4).

AI cost is shown as tokens; turning tokens into euros is not part of the API.

### 5.7 Users and billing overview

`GET /admin/users?search=&page=&page_size=` → paginated, the newest account first. `search` finds a customer number or an email address by its beginning, so also the whole value; it does not search in names, because they are encrypted. The text is trimmed and has 2 to 254 characters; large and small letters are the same, and `%`, `_` and `\` are normal characters. An empty text is no search. The access log shows the text only as `***` (SECURITY §15). Item:

```json
{
  "user_id": "6b0d…",
  "customer_number": "C-000123",
  "email": "rahim@example.com",
  "first_name": "Rahim",
  "last_name": "Uddin",
  "account_status": "active",
  "subscription_status": "active",
  "transaction_count": 12,
  "download_count": 9,
  "created_at": "…"
}
```

- `subscription_status`: one subscription of the user, in this order: (1) the usable one, by the rule of DATA_MODEL §5 (`trialing` or `active`); (2) the one with a failed payment (`past_due`); (3) the one that ends last (`canceled` or `expired`). With equal end times the greatest id decides. `null` only when the user never had a subscription. A trial whose time is over is shown as `expired`, also when the hourly job has not changed its stored status yet; a subscription that is canceled at the end of its period stays `active` until then. With `past_due`, `canceled` and `expired` the account is read-only: the user can still log in and read.
- `transaction_count`: all transactions of the user, also failed ones. It is not the number of the monthly limit.
- `download_count`: the locked reply versions (download or email) of letters that still exist. A deleted letter takes its versions with it, so the number goes down, and it is `0` when all letters of the user are deleted.
- A purged account shows `null` for email and names. A deleted account still shows them until it is purged (SECURITY §2).
- Every successful answer writes one audit entry `view` with the table `users`, also for an empty page and for each further page. The entry has no search text and no id of a shown user. When it cannot be saved, the answer is an error without data.

`GET /admin/invoices?invoice_status=&from=&to=&page=&page_size=` → paginated:

```json
{
  "invoice_number": "A1B2C3D4-0001",
  "customer_number": "C-000123",
  "amount_cents": 499,
  "currency": "EUR",
  "invoice_status": "paid",
  "payment_method_type": "paypal",
  "issued_at": "…",
  "paid_at": "…"
}
```

`invoice_number` and `issued_at` can be `null`, but only for a `draft`. `payment_method_type` comes from the subscription of the invoice and is `visa`, `mastercard`, `paypal`, `sepa_debit`, `other` or `null` (DATA_MODEL §3.8). The period counts `issued_at`, so a draft without this date is not in a list with a period; without a period the drafts come first, then the newest invoice. The answer never has an id or a link of Stripe. Every successful answer writes one audit entry `view` with the table `invoices`, by the same rules as for the users.

### 5.8 Audit log

`GET /admin/audit-logs?admin_user_id=&target_table=&action_type=&from=&to=&page=&page_size=` → paginated, read only (no change or delete endpoint exists):

```json
{
  "id": "al1…",
  "admin_user_id": "u1…",
  "admin_customer_number": "C-000001",
  "action_type": "update",
  "target_table": "plans",
  "target_id": "p1…",
  "change_details": { "transaction_limit": { "old": 10, "new": 15 } },
  "created_at": "…"
}
```

`admin_user_id` is the admin who acted; the page sends it back as the filter of the same name. All filters together must fit an entry. The period counts `created_at`; the newest entry is first. `action_type` is `create`, `update`, `delete` or `view`. `target_table` has at most 63 characters; an unknown table or admin gives an empty list. `target_id` and `change_details` are `null` for a `view` of a list. Reading the audit log is not itself logged.

### 5.9 MCP access tokens

MCP access token (admin view; the token itself is never returned again):

```json
{
  "id": "m1…",
  "partner_name": "Beratungsstelle Frankfurt",
  "token_prefix": "Xk3f9QaB",
  "expires_at": "2027-06-30T00:00:00Z",
  "revoked_at": null,
  "last_used_at": "2026-11-20T10:12:00Z",
  "is_valid": true,
  "created_at": "…"
}
```

| Method and path | Request | Response |
|---|---|---|
| `GET /admin/mcp-access-tokens?page=&page_size=` | — | `200` paginated McpAccessToken, newest first |
| `POST /admin/mcp-access-tokens` | `{ "partner_name": "…", "expires_at": null }` | `201` McpAccessToken plus `"token": "<full token>"`, **only in this response** (SECURITY §10a.2) |
| `POST /admin/mcp-access-tokens/{mcp_access_token_id}/revoke` | — | `200` McpAccessToken with `revoked_at` |

- `is_valid` = not revoked and not expired (DATA_MODEL §3.11). At exactly `expires_at` a token is no longer valid. The check of the MCP server uses the same function. Tokens are never deleted.
- The list has the revoked and expired tokens too. With equal times the id decides the order. Reading it writes no audit entry.
- Several tokens for one partner are allowed: a partner gets the new one before the old one is revoked.
- An expired token can still be revoked. A revoke cannot be taken back.
- Create and revoke are written to the audit log (`target_table = mcp_access_tokens`): create with `partner_name` and `expires_at`, revoke as an update of `revoked_at`; never the token, its hash or its prefix. When the entry fails, nothing is changed.

| Status | `code` | When |
|---|---|---|
| 404 | `not_found` | No token has this id |
| 409 | `invalid_state` | Token already revoked; also the second of two revokes at the same moment |
| 422 | `validation_failed` | A value breaks a limit of §1.12, or an unknown field |

## 6. MCP Endpoint

The MCP server for external AI clients (PRD §6.11, ARCHITECTURE §7.12). It gives access only to public official information (SECURITY §10a.2).

| Item | Detail |
|---|---|
| Path | Exactly **`/mcp`** (outside `/api/v1`, §1.1), without a redirect: `/mcp/` gives `404`. It is not in the OpenAPI file |
| Transport | MCP Streamable HTTP; headers as defined by the MCP specification and handled by the MCP Python SDK. Version 2026-07-28 without a handshake, and older clients that send `initialize` (MEMORY K-24) |
| Method | Only `POST`; every other one gets `405` with `Allow: POST`. No session and no stream: each answer is plain JSON. A client sends `Accept: application/json, text/event-stream` and `Content-Type: application/json` |
| Body | One JSON-RPC message, at most 64 KB. A list of messages gets `400`, so one request never carries more than one call. The body must arrive within 10 seconds |
| Access | **MCP token**: exactly one `Authorization: Bearer <MCP access token>` on every request (§2.2) |
| Rate limit | **mcp** (30 per minute and 1,000 per day per token); failed token checks: 10 per 15 minutes per IP address, with a counter of their own (§1.9, SECURITY §11) |
| At the same time | At most 4 requests per token (`429` at once) and 8 per server process (`503` after 10 seconds) |
| Time limit | 60 seconds per request in total. A tool call then gives `internal_error` |
| Browser requests | A request with an `Origin` header is refused (`403`), also a preflight and our own frontend; `/mcp` has no CORS permission |
| stdio | `python -m app.command_line run_mcp_server_local` offers the same tools, resource and prompt without HTTP and without a token; development and tests only (refuses to start in production) |

**What it offers** (definitions: RAG §7.8, §7.10)

| Kind | Name | Input |
|---|---|---|
| Tool | `list_authorities` | none |
| Tool | `get_authority_details` | `authority_id` |
| Tool | `search_official_sources` | `authority_id`, `query` (at most 500 characters) |
| Resource | Authority catalog, `behoerdenbrief://authority-catalog` (JSON) | — |
| Prompt | `explain_official_topic`: explain an official topic of an authority in simple Bengali | `authority_name` (at most 100 characters), `topic` (at most 300); each on one line, without hidden signs |

The output of a tool is one text block with JSON. The catalog is `{"authorities": [{"id", "display_name", "description", "sources": [{"title", "source_url", "last_indexed_at"}]}]}`.

**Errors**

| Level | Format | Codes |
|---|---|---|
| HTTP (before the MCP request is handled) | Problem Details (§3), with `WWW-Authenticate: Bearer` on `401` | In the order of the checks: `403 browser_origin_not_allowed`; `404 not_found` (`/mcp/`); `405 method_not_allowed`; `401 invalid_mcp_access_token` (missing, wrong, revoked or expired token, or two headers; the same answer for every case); `429 rate_limited` (too many failed checks of this address, the limits of the token, or too many requests at the same time); `503 service_unavailable` (Redis is down, or no free place); `413 request_too_large`; `400 request_timeout` (the body came too slowly) |
| HTTP (from the SDK) | JSON-RPC error, or an empty body | `400` for a body that is no single message; `406` for a wrong `Accept` |
| MCP protocol | JSON-RPC errors | `-32601` for an unknown method; `-32602` for an unknown resource or prompt and for wrong values of the prompt; `-32603` when the catalog cannot be read or the prompt cannot be built. Our own errors have a fixed text that repeats nothing from the client. For an unknown method the SDK puts the name of the method into `data`; it goes only back to the client that sent it, and into no log |
| Tool | A tool result marked as an error, with only `{"error_code": …}` (RAG §7.8) | `invalid_tool_input`, `unknown_tool`, `not_found`, `internal_error` (the embedding model has failed, or an unexpected error) |

## 7. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-19 | 0.1 | First draft from developer decisions: `/api/v1`, snake_case JSON, ISO 8601 UTC timestamps, page-number pagination, RFC 9457 Problem Details with `code` extension, polling through normal `GET` endpoints, all letter pages in one multipart upload, verification code checked by the backend, admin audit log readable, retry of failed letters in the same transaction (failed letters not counted), read-only accounts blocked from all AI work, account deletion after re-entering the password, last activity updated once per day |
| 2026-11-19 | 0.2 | Final review: field limits (incl. minimum age 18, German postal code), 30 MB request limit, `Cache-Control: no-store` on all responses, schema naming `<Resource><Action>Request` / `<Resource>Response`, complete list of background error codes and where codes live, "send again" email endpoint, `draft.is_outdated` with chat blocked during draft generation, letter deletion in any status, address fields sent together, `is_read_only` meaning, reply state for letters not ready, lock idempotency, empty pages beyond the last, health response, statistics default period, fixed broken references |
| 2026-11-20 | 0.3 | Naming reference points to the developer's user-level instructions and RULES §2 |
| 2026-11-21 | 0.4 | LLM tool calling and MCP (PRD, ARCHITECTURE, DATA_MODEL, SECURITY, RAG): upload without authority (AI recognition), total limit at upload and per-authority limit in the background; letter fields `authority_recognition_confidence`, `authority_changed_by_user_at`, `can_change_authority`, `explanation.official_sources_found`; new `POST /letters/{letter_id}/authority-change` (also for a wrong `authority_not_supported`); background codes `authority_not_supported` and `transaction_limit_reached`; chat answers with `answer_basis` and `sources`; admin `alternative_names`, statistics for recognition, tools and MCP, MCP access token endpoints (§5.9); new §6 MCP endpoint (MCP token access level, `mcp` rate-limit group, Problem Details for HTTP errors) |
| 2026-11-21 | 0.5 | Aligned with RULES 0.4: command `run_mcp_server_local`; `deadline.extracted_deadline` (was `ai_deadline`, naming rule) |
| 2026-11-21 | 0.6 | Final review: MCP query tokens per access token in the statistics |
| 2026-11-22 | 0.7 | §1: naming reference reworded without the assistant's file name; change log 0.3 reworded (MEMORY D-101) |
| 2026-11-22 | 0.8 | Document renamed to `API_DESIGN.md` with `git mv`; title line changed to match (MEMORY D-105) |
| 2026-11-23 | 0.9 | §3.1: JSON pointers for body fields and other request parts; §3.3: codes for HTTP statuses that are not listed (MEMORY D-110) |
| 2026-11-23 | 0.10 | §1.6: total_pages is 0 for an empty list (MEMORY D-114) |
| 2026-12-01 | 0.11 | §3.5: which codes get a text, `errors.fallback` (T-053, MEMORY D-143) |
| 2026-12-02 | 0.12 | §1.7: polling interval `NEXT_PUBLIC_POLL_INTERVAL_MS`; polling stops when no status is `queued`, `pending` or `processing`; knowledge sources (`pending`, `indexed`) and data exports (`expired`) named; version emails in the reply row (T-057, MEMORY D-147) |
| 2026-12-03 | 0.13 | §2.1: setting a new password moves from the browser to the backend (`POST /me/password`, from the reset link or the settings page; added in T-391); §4.2 `POST /password-resets` points to it (T-070, MEMORY D-170) |
| 2026-12-04 | 0.14 | §2.4: the recent login uses the `password` timestamp in the `amr` claim; no `password` entry → `403 recent_login_required`; "verify the claim name" removed (T-071, MEMORY D-172) |
| 2026-12-04 | 0.15 | §4.2: the backend checks the signup code with `POST /auth/v1/verify` and ends the returned session; "send the code again" uses `POST /auth/v1/resend`; "verify the server-side code check API" removed (T-072, MEMORY D-173) |
| 2026-12-05 | 0.16 | §1.12: authority texts are saved trimmed; an empty `description` is saved as `null` (T-074, MEMORY D-175) |
| 2026-12-05 | 0.17 | §2.2: no account for the token, or status `registered` → `401 invalid_token`; §3.3: both `401` answers send `WWW-Authenticate: Bearer` (T-076, MEMORY D-177) |
| 2026-12-06 | 0.18 | §2.5: "older than one day" means more than 24 hours; only accounts that pass the User level are written; the write is part of the request's transaction; no query for a fresh value, one conditional `UPDATE` for an outdated one (T-078, MEMORY D-179) |
| 2026-12-09 | 0.19 | §1.9: the general group covers every request except `/health` and CORS preflights (per IP address, and also per user on every endpoint that needs a login), `Retry-After` is the seconds until the window ends, rounded up, and the Redis-down answer per group; §3: `503 service_unavailable` also for Redis when a limit fails closed (T-080, MEMORY D-181) |
| 2026-12-10 | 0.20 | §2.2: `401 session_expired` for a session that started 30 days ago or earlier; §3.3: new row `401 session_expired`, all three `401` answers send `WWW-Authenticate: Bearer` (T-393, MEMORY D-184) |
| 2026-12-11 | 0.21 | §3.3: Supabase Auth named among the services of `503 service_unavailable`; §4.2: new row `503 service_unavailable` for `POST /registrations` (T-396, MEMORY D-187) |
| 2026-12-11 | 0.22 | §1.12: allowed name characters with the period; `date_of_birth` as ISO text, at least 18 on today's date in Berlin; the email check with `email-validator`; password at most 72 bytes (T-085, MEMORY D-189) |
| 2026-12-11 | 0.23 | §4.2: new rows `422 validation_failed` (a code that is not exactly 6 ASCII digits) and `503 service_unavailable` for `POST /registrations/verify` (T-086, MEMORY D-190) |
| 2026-12-11 | 0.24 | §4.2: new row `429 rate_limited` for `POST /registrations/verify` (at most 5 code checks per email in 15 minutes, over all IP addresses, with `Retry-After`); `503 service_unavailable` also when Redis is down (T-398, MEMORY D-191) |
| 2026-12-12 | 0.25 | §4.2: `POST /registrations/verification-code`: a code is sent only for a `registered` account; `202` also when Supabase Auth is down (one WARNING line, nothing sent); errors `422`, `429` (3 per 15 minutes per email over all IP addresses, or the limit per IP address, with `Retry-After`) and `503` when Redis is down (T-087, MEMORY D-192) |
| 2026-12-12 | 0.26 | §4.2: `POST /password-resets`: a reset email is sent only for a `verified` or `active` account; `202` also when Supabase Auth is down (one WARNING line, nothing sent); errors `422` (also for a new password in the body), `429` (3 per 15 minutes per email over all IP addresses, or the limit per IP address, with `Retry-After`) and `503` when Redis is down (T-088, MEMORY D-193) |
| 2026-12-12 | 0.27 | §2.1: `POST /me/password` is in §4.3; §2.4: the 5-minute rule also for a new password, where an `otp` entry also counts; §3.3: new row `403 recent_login_required`; §4.1, §4.3: new endpoint `POST /me/password` (`204`, authentication rate limit, other sessions ended, the current one kept) (T-391, MEMORY D-194) |
| 2026-12-13 | 0.28 | §4.3: `GET /me` does not return `is_read_only` before T-206 (T-091, MEMORY D-197) |
| 2026-12-13 | 0.29 | §4.3: `PATCH /me` for name and date of birth: the own account may match, any other account gives `409`; a sent `null`, an address field before T-093 and a date of birth under 18 give `422`; an empty body changes nothing (T-092, MEMORY D-198) |
| 2026-12-13 | 0.30 | §1.12: the postal code has only the digits `0`–`9`; §4.3: `PATCH /me` takes the address (all three fields or none, `required` per missing field, after the age check); the first address of a `verified` account makes it `active`, sets `profile_completed_at` and calls the trial hook; the identity is written first (T-093, MEMORY D-199) |
| 2026-12-13 | 0.31 | §4.3: `GET /me/reference-numbers` also lists the numbers of inactive authorities, ordered by the authority name without case, then by the authority id (T-095, MEMORY D-201) |
| 2026-12-14 | 0.32 | §4.3: `PATCH` and `DELETE /me/reference-numbers/{reference_number_id}` also work on numbers of inactive authorities; an empty `PATCH` body changes nothing and returns the stored number (T-096, MEMORY D-202) |
| 2026-12-15 | 0.33 | §4.4: `GET /authorities` lists only active authorities, ordered by `display_name` without case, then by `id`; `description` is `null` when empty (T-113, MEMORY D-207) |
| 2026-12-15 | 0.34 | §5.2: `GET /admin/authorities` sorted by `display_name` without case, then `id`; both knowledge source counts `0` until T-167; `POST` requires `display_name` and `is_active`, saves an empty `description` as `null`, refuses `alternative_names` that are equal without case with `invalid_format`, and writes a `create` audit entry; `GET` writes none (T-114, MEMORY D-208) |
| 2026-12-15 | 0.35 | §5.2: `PATCH /admin/authorities/{authority_id}` with any subset; `description` `null` or empty removes it; `null` for the other fields and unknown fields give `invalid_format`; an empty body or the same values write nothing; unknown id `404 not_found`; another authority's name `409 authority_name_exists`; audit entry with only the changed fields (T-115, MEMORY D-209) |
| 2026-12-18 | 0.36 | `/me/reference-numbers` removed (§4.1, §4.3, §1.12); §4.4: `GET /cases` and `GET /cases/{case_id}` with contact history; §4.5: letter header endpoints with versions, letter chat, `POST /letters/composed`, `translation` in the letter detail, `PATCH /letters` for the deadline only (single-field `Request:`); §4.6: `header_not_confirmed`, `missing_reference_number` removed, the delete text covers cases; §5: admin never returns headers, translations, cases or contacts (MEMORY D-250–D-256) |
| 2026-12-23 | 0.37 | §3.4: `internal_error` also for a knowledge source, and when it is set (T-126, T-127, MEMORY D-273) |
| 2026-12-23 | 0.38 | §2.2, §3.3, §4.3 `POST /me/password`: `403 mfa_required` also for a user with 2FA whose session has no 2FA step (T-432, MEMORY D-211) |
| 2026-12-23 | 0.39 | §4.5: `invalid_pdf` also for a damaged PDF, and signature fields are allowed (T-133, MEMORY D-213) |
| 2026-12-23 | 0.40 | §1.8, §4.7: `503` and `500` of the download endpoint, `Accept-Ranges: none`, `HEAD`, the same `404` also for a deleted file, `***` in `instance` (T-139, T-140, MEMORY D-215) |
| 2026-12-24 | 0.41 | §5.2: the two source counts are real; §5.3: the ASCII form of `source_url` and `409 knowledge_source_url_exists` (T-167, MEMORY D-218) |
| 2026-12-24 | 0.42 | §1.12: limit of `source_url` counted in the saved form, limit of the re-crawl interval; §5.3: full form of `source_url` and the refused addresses, rules of `POST`, `PATCH` and `DELETE`, `404 not_found`, where `text_content` is `null`; §5.4: default 30, strict whole number, broken value (T-170, T-171, T-172, T-174, MEMORY D-219) |
| 2026-12-24 | 0.43 | §3.3: `malformed_request` and `validation_failed` for forms; §5.3: rules and errors for PDF files, 500 pages with `knowledge_source_pdf_too_long`, the malware scan is not part of the request, corrected (T-173, MEMORY D-220) |
| 2026-12-25 | 0.44 | §4.8, §5.7: `invoice_number` and `issued_at` are `null` only for a draft; payment method type `other` (T-203, MEMORY D-223) |
| 2026-12-25 | 0.45 | §2.2: when an account is a Plan user; §4.3: `GET /me` and `PATCH /me` return `is_read_only`, the first completed profile starts the trial (T-205, T-206, MEMORY D-224) |
| 2026-12-25 | 0.46 | §3.1: `file_position`; §3.3: a cut-off form; §4.5: order of the upload, `503` when the files cannot be stored, rules of the history and of the detail answer, fields that come later (T-215 to T-218, MEMORY D-225) |
| 2026-12-25 | 0.47 | §1.8: no token for a HEIC page; §1.9: letter uploads at the same time; §3.3: `400 request_timeout`; §4.5: upload place and 2 minutes for the body, rules of the deadline and of the page view; §4.8: order of the plans, a `past_due` subscription is shown, corrected, own price, usage per authority (T-209, T-235, T-236, MEMORY D-226) |
| 2026-12-26 | 0.48 | §4.5: required header `Idempotency-Key` for the upload, the answers for a known key, `404` and `422 validation_failed` in the error table, filter `upload_key` of the history; §1.9: the same key in several server processes (T-461, MEMORY D-227) |
| 2026-12-26 | 0.49 | §5.3: `page_count`, `empty_page_count` and `skipped_document_count` of a source, one task `index_knowledge_source` that is sent after the commit; §3.4: error codes `pdf_not_readable` and `malware_detected` of a source (T-184 – T-186, MEMORY D-330) |
| 2026-12-26 | 0.50 | §5.3: the rules of `reindex`; a daily job deletes files without a source, in place of `delete_source_files` (T-187, T-189, MEMORY D-331) |
| 2026-12-26 | 0.51 | §5.3: `searchable_until`, until when the search uses a web page (T-201, MEMORY D-352) |
| 2026-12-26 | 0.52 | §1.12: an address of the header has at most 200 characters, limits for the name of the receiver (100) and the quote of a deadline (300) (T-221, MEMORY D-334) |
| 2026-12-26 | 0.53 | §4.5: `latest_version_number` and `is_sent` of the history have real values, and `is_sent` belongs to the newest version; §4.6: `is_outdated` and `preview.updated_at` use `text_changed_at`, order of the chat messages (T-245 – T-247, MEMORY D-336) |
| 2026-12-26 | 0.54 | §4.6: the preview token and the lock of a draft name the generation that the page has shown (`generation_requested_at`); another one gets `409 invalid_state` (T-266, T-267, MEMORY D-336) |
| 2026-12-27 | 0.55 | §4.3: rules and field errors of the reminder settings, order of the days; §4.5: a new deadline reschedules the reminders in the same transaction, a new authority deletes the scheduled ones (T-316 – T-318, MEMORY D-228) |
| 2026-12-27 | 0.56 | §1.12: signs of `partner_name`, form and latest value of `expires_at`; §5.9: order, several tokens, expired tokens, what the audit log holds, `404` and `422` (T-287, MEMORY D-229) |
| 2026-12-27 | 0.57 | §1.12: signs of the texts of an authority and of the title and the text of a knowledge source (MEMORY D-229) |
| 2026-12-27 | 0.58 | §1.12: `address_line` and `city` refuse invisible signs (T-465, MEMORY D-338) |
| 2026-12-27 | 0.59 | §4.6: what `user_messages_used` counts, `user_message_limit` is `null` for a read-only account, only the messages of the reply chat (T-251, MEMORY D-344) |
| 2026-12-27 | 0.60 | §4.6: `error_code` of a chat answer, order of the checks of a question, how its length is counted, which answer can be tried again and its `404`; §3.4: new code `preview_changed`; the task is `answer_chat_message` (T-255 – T-258, MEMORY D-345) |
| 2026-12-28 | 0.61 | §3.4, §4.6: usage limit of a letter: `letter_usage_limit_reached` for a question, a retry and a failed answer, new field `chat.is_usage_limit_reached` (T-466, MEMORY D-346) |
| 2026-12-28 | 0.62 | §1.4: rules of `from` and `to`; §1.5: the audit entry of the admin views; §4.8, §5.6 – §5.8: order, search, `token_counts_complete`, `null` values, counts and audit entries of the five lists (T-306, T-325, T-327, T-328, T-331, MEMORY D-370) |
| 2026-12-28 | 0.63 | §5.8: new field `admin_user_id` of an audit entry; §5.7: `subscription_status` of a subscription that is canceled at the end of its period (T-333, T-334, MEMORY D-353) |
| 2026-12-29 | 0.64 | §4.3: a data export has one or more ZIP files (`parts`), the download token needs a `part_number`, an open export is given back, `404`, what counts for the limit; §1.8: new file name (T-339 – T-341, MEMORY D-371) |
| 2026-12-29 | 0.65 | §4.3: access, rate limit, all answers and the exact body of `DELETE /me`; §4.5: `DELETE /letters/{letter_id}` ends the data exports, one `404`, how long an old page token works (T-234, T-337, MEMORY D-373) |
| 2026-12-29 | 0.66 | §4.6: `POST …/reply/preview` with its rate limit, the order of its checks, a letter without a text and `403 letter_usage_limit_reached` for a new try; §3.4: retry of a preview (T-249, T-250, T-252, MEMORY D-349) |
| 2026-12-30 | 0.67 | §4.2: a permission for a false identity match, and which `409` code comes with several matches; §4.3: a new spelling when two people share an identity (T-397, MEMORY D-375) |
| 2026-12-30 | 0.68 | §4.3: rules and errors of the push subscriptions, and `DELETE /me` deletes them; §1.12: no control characters in `device_description`; §3.3: `503` also for a function that is off (T-320, MEMORY D-377) |
| 2026-12-30 | 0.69 | §6: protocol versions, address and form of the catalog, name and limits of the prompt, `internal_error` and the JSON-RPC errors (T-288, T-289, MEMORY D-275, D-276) |
| 2026-12-30 | 0.70 | §6: the MCP server over HTTP: only `POST`, body limit, calls at the same time, time limit, all refusals in their order; corrected: for an unknown method the SDK repeats its name to the client; §1.9: the two limits of the group mcp (T-290 – T-292, MEMORY D-277) |
| 2026-12-31 | 0.71 | §4.5: the letter chat is built: `explanation_chat` in every answer that is a letter, when it is `null`, both routes with their errors, and that the reply never stops this chat (T-416, MEMORY D-390) |
| 2026-12-31 | 0.72 | §4.4: `source_letter_date` and `newest_letter_date` can be `null`; rows and cases without a date come last (T-410, MEMORY D-382) |
| 2026-12-31 | 0.73 | §1.12, §4.5: the letter header is built: its checks, its errors with the limit of 100 versions, and `is_header_confirmed` (T-409). §4.4: every number of the newest letter with a kind is current, and each tie has a fixed order (T-412). §4.3: `cases.json` in the export (T-413, MEMORY D-383) |
| 2026-12-31 | 0.74 | §4.5: a letter from a case is built: `Idempotency-Key`, both limits, the values of its header, `409` for an authority that is not active and for a key of the other kind (T-418). §4.6: both `422` errors of the header come before the model (T-417, MEMORY D-384) |
| 2027-01-01 | 0.75 | §4.8: both payment routes are built: also open for a read-only account, an open payment page is given again, `503` when payments are off; the version in the header fits the change log again (T-304, T-305, MEMORY D-282) |
| 2027-01-02 | 0.76 | §4.8: the webhook is built, it answers `200` without a body; new field `access_ends_at`; §2.2: a `past_due` user keeps the access for 7 days (T-307 to T-310, MEMORY D-283) |
| 2027-01-02 | 0.77 | §4.3: `DELETE /me` also ends the paid subscription, without a refund; §4.8: a payment page of an account that is deleted meanwhile (T-338, MEMORY D-385) |
| 2027-01-02 | 0.78 | §4: three texts name the hourly job in place of a daily one; no route, field or answer changes (T-469, MEMORY D-284) |
