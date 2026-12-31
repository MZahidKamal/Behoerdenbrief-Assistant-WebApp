# SCREENS

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.53
**Status:** Draft
**Last updated:** 2026-12-31

> This document answers **what every page contains**: route, purpose, sections, components, API data, loading / empty / error states, actions, PRD feature IDs and a text wireframe.
> Look and feel, tokens, components, layout rules, accessibility: UI_DESIGN.md · Features: PRD §6 · Flows: PRD §7, ARCHITECTURE §7 · Endpoints and fields: API_DESIGN §4, §5 · Frontend folders: ARCHITECTURE §6 · Frontend tasks: TASKS M03, M05 and later · Design status of each screen: DESIGN_HANDOFF §6
> **Wireframes are drawn for desktop first** (1440 px, UI_DESIGN §7). Each screen then says how it changes on tablet (768 px) and phone (375 px).
> Wireframe labels are in **English for readability**. The real texts are keys in `messages/bn.json` and `messages/en.json`; Bengali examples in this document are not final wording. Symbols in wireframes (`[i]`, `(!)`, `↗`) only stand for lucide icons (UI_DESIGN §8).
> API paths are shown without the `/api/v1` prefix.

---

## 1. Screen Map

| ID | Screen | Route | Area | Access (API_DESIGN §2.2) | Main tasks |
|---|---|---|---|---|---|
| S-01 | Landing page | `/` | Public | Public | T-459 |
| S-02 | Legal pages | `/legal/impressum`, `/legal/datenschutz`, `/legal/agb` | Public | Public | T-379 |
| S-03 | Login (with 2FA step) | `/login` | Auth | Public | T-100, T-108 |
| S-04 | Register | `/register` | Auth | Public | T-097, T-098 |
| S-05 | Verification code | `/verify-code` | Auth | Public | T-099, T-103 |
| S-06 | Reset password | `/reset-password` | Auth | Public | T-102 |
| S-07 | Reactivate account | `/reactivate` | Auth | Public | T-103 |
| S-08 | Complete profile | `/complete-profile` | User | User | T-105 |
| S-09 | Home | `/dashboard` | User | User | T-104, T-210, T-211, T-421, T-422, T-462 |
| S-10 | Upload letter | `/upload` | User | Plan user | T-237–T-239 |
| S-11 | Letter history | `/letters` | User | User | T-240 |
| S-12 | Letter detail (tabs) | `/letters/[id]?tab=explanation\|reply\|original` | User | User | T-241–T-244, T-274–T-278, T-283 |
| S-13 | Profile | `/profile` | User | User | T-106–T-108, T-350, T-351 |
| S-14 | Reminder settings | `/notifications` | User | User | T-322, T-323 |
| S-15 | Subscription | `/subscription` | User | User | T-210, T-311–T-313 |
| S-16 | Admin access gate | `/admin` (layout state) | Admin | Admin | T-117, T-118 |
| S-17 | Authorities | `/admin/authorities` | Admin | Admin | T-119 |
| S-18 | Knowledge sources | `/admin/sources` | Admin | Admin | T-199–T-201 |
| S-19 | Plans | `/admin/plans` | Admin | Admin | T-335 |
| S-20 | Usage | `/admin/usage` | Admin | Admin | T-332 |
| S-21 | Users | `/admin/users` | Admin | Admin | T-333 |
| S-22 | Billing | `/admin/billing` | Admin | Admin | T-333 |
| S-23 | MCP access tokens | `/admin/mcp-tokens` | Admin | Admin | T-299 |
| S-24 | Audit log | `/admin/audit-log` | Admin | Admin | T-334 |
| S-25 | Not found / general error | any | Global | — | T-400 (404 part) |
| S-26 | Account deleted | `/account-deleted` | Public | Public | T-350 |

All routes are named in ARCHITECTURE §6 (0.48); the place of the 2FA set-up is still open (§9 SC-O4).

### 1.1 Redirect rules (after login and on every user page)

| Condition (from `GET /me`) | Goes to |
|---|---|
| Not logged in, user or admin route | `/login?next=<route>` |
| `account_status = verified` and `is_profile_complete = false` | `/complete-profile` (all other user routes redirect here) (TASKS T-104) |
| `role = admin` | Lands on `/dashboard` like a user; the navigation shows an "Admin" link |
| `is_read_only = true` | Pages open normally with the read-only banner (UI_DESIGN §10) |
| API returns `403 account_deleted` | Logout → `/login` with the info "account deleted; you can reactivate it" and a link to S-07 |
| Logged in, opens `/`, `/login` or `/register` | `/dashboard` |

Built in T-104 (MEMORY D-237): the client guard `UserRouteGuard` in `app/(user)/layout.tsx` checks every user page; `next` holds path, query and hash, and is only set when the user was never logged in on the page (an ending session follows §2.3). An `active` account on `/complete-profile` goes to `/dashboard`. On `/`, `/login` and `/register` the redirect to `/dashboard` happens only when the first known status is logged in, so a login on the page keeps its own redirect. The `403 account_deleted` row works from every page except `/login`. Admin routes follow with S-16. Until the browser knows the login status, `/login` and `/register` show "Checking your login …" instead of the form, so a logged-in user never sees the form before `/dashboard` opens. Every end of a session on a user or admin page leads to `/login` with exactly one page load, also when it ends in the middle of a password change that waits for its 2FA code. `/login` and `/reset-password` keep their own steps (TASKS T-464, MEMORY D-355). When a session is stored but its old token cannot be refreshed within about 10 seconds, a user page does not go to `/login`: it shows the error of the guard with "Try again", and it continues by itself when the refresh succeeds later. `/login` and `/register` show their form then, and a late session never takes the user away from it (TASKS T-467, MEMORY D-356).

## 2. Global Patterns

### 2.1 App shell (user area)

**As built (basic part, §2.4; TASKS T-458, MEMORY D-328):** one navigation on every user page except S-08, inside the route guard and above the read-only banner. It is not on the auth pages, S-25 and the admin area.

- **Items, in this order:** Home (S-09), Letters (S-11), New letter (S-10), Subscription (S-15), Profile (S-13) and, only for the role `admin`, Admin (S-17). A task that builds a new page adds its item to the one list in `client_side/features/users/user-navigation.ts`; there is no link to a page that is not built. S-14 has no item, because a sixth one needs a second row in the bottom bar at 375 px in English; its link card is on S-09 (MEMORY D-354). The item of the open page, or of a page above it, is marked.
- **From 768 px:** a horizontal bar under the site header, as wide as the page content. It is not sticky. Items without space go to a second line.

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│ [logo] Behördenbrief Assistant                                  Log out   EN ▾   [theme]    │
├─────────────────────────────────────────────────────────────────────────────────────────────┤
│  [i]▌Home   [i] Letters   [i] New letter   [i] Subscription   [i] Profile   ([i] Admin)     │
│                                                                                             │
│  [Read-only banner, only when is_read_only]                                                 │
│  Page title                                                                                 │
│  content (max 1180 px)                                                                      │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Below 768 px:** a bar fixed at the bottom of the window, icon above the text. The end of the page scrolls above it. It is not shown while a text field has the focus. In a window under 448 px high (400 % zoom, a phone on its side) it is not fixed and stands in the page, like the bar from 768 px.

```
┌───────────────────────────┐
│ [logo] Behördenbrief  …    │  site header
│ [Read-only banner]         │
│ Page title                 │
│ content                    │
├───────────────────────────┤
│ [i]  [i]  [i]  [i]    [i]  │  bottom bar (a second line
│ Home Lett. New Subscr. Prof│  when needed; full words)
└───────────────────────────┘
```

**Planned, not built:** the sidebar, the icon rail, the page header and the top bar below wait for the final design round (DESIGN_HANDOFF §1.2). The developer decided for the bar on 2026-12-25: the page keeps its full content width of 1180 px (MEMORY D-316, D-328).

Desktop (≥ 1024 px):

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ [logo] Behördenbrief │  Page title                                   [ Main action ]         │
│        Assistant     │  Breadcrumb (detail pages only)                                       │
│                      ├───────────────────────────────────────────────────────────────────────┤
│  ▌Home               │  [Read-only banner, only when is_read_only]                           │
│   Letters            │                                                                       │
│   New letter         │                                                                       │
│   Subscription       │                         content (max 1280 px)                         │
│   Reminders          │                                                                       │
│   Profile            │                                                                       │
│                      │                                                                       │
│   (Admin)            │                                                                       │
│ ──────────────────── │                                                                       │
│   বাংলা | English     │                                                                       │
│   [RU] Rahim Uddin ▾ │                                                                       │
└──────────────────────┴───────────────────────────────────────────────────────────────────────┘
 sidebar 256 px, secondary background; ▌= active item (secondary-strong + primary mark)
```

The sidebar colours in the wireframe are the Design System v1.1 names; superseded by Design System v2.1 (navigation link look, `spec.md` §3.4; MEMORY D-294).

Tablet (768–1023 px): the sidebar becomes an 80 px icon rail with short labels under the icons.
Phone (< 768 px):

```
┌───────────────────────────┐
│ ←  Page title          ⋮   │  top bar
├───────────────────────────┤
│ [Read-only banner]         │
│          content           │
├───────────────────────────┤
│ Home  Letters  +New  Profile│  bottom tab bar
└───────────────────────────┘
```

### 2.2 Shared components (UI_DESIGN §9.3)

`PageHeader`, `ReadOnlyBanner`, `DeadlineBadge`, `ReassuranceBlock`, `DisclaimerNote`, `SourceList`, `UncertaintyNote`, `ProcessingSteps`, `EmptyState`, `ErrorState`, `ConfirmDialog`, `ErrorSummary`, `LoadingText` (`MidnightPanel` was removed in TASKS T-440, MEMORY D-312), toasts (Base UI Toast, MEMORY D-245).

**`ReadOnlyBanner`** (T-211, MEMORY D-327): at the top of every user page when `is_read_only` of `GET /me` is true, with a link to S-15. Its text fits a failed payment and an account without a plan. It is a named region, not an alert. It is not shown on S-08 (no trial has started yet), on S-15 (that page has its own part) and in the admin area.

### 2.3 Error handling on every screen

- Problem Details errors are shown by `code` with the text `errors.<code>` (API_DESIGN §3, TASKS T-053).
- `401` → session ended: this browser signs out, then `/login?next=…&reason=session_ended` with the info "Please log in again"; the Logout button leads to `/login` without `next` (T-101, MEMORY D-234); `403 account_read_only` → upgrade message with a link to S-15; `429 rate_limited` → "একটু পরে আবার চেষ্টা করুন" with the `Retry-After` time; `503` or network error → `ErrorState` with retry.
- After every logout and every `401`, user pages and admin pages show at once only "You are being logged out …" / "আপনাকে লগআউট করা হচ্ছে …" until the logout has ended, at most 3 seconds, also with an old token and without a network. Then `/login` loads. If another tab has logged in meanwhile, `/dashboard` loads instead. A logout in another tab leads to `/login` at once, also for a page from the back/forward cache. When the browser refuses to remove the session, the page comes back with the text "Logout failed. Please try again." under the site header (SECURITY §4.2, MEMORY D-351, D-355).
- After `403 mfa_required` the page first waits for running changes, at most 10 seconds, and for a running letter upload until it ends. Then it goes to S-03, without a question of the browser. No change is sent twice.
- When a change was refused with `403 mfa_required`, or was still running at an end of the session that the user did not start, `/login` gets `reason=change_unconfirmed` in place of `session_ended`: the same info alert with the text "Your last change may not have been saved. Please check it after you log in." / "আপনার শেষ পরিবর্তনটি হয়তো সংরক্ষিত হয়নি। লগইন করার পর অনুগ্রহ করে তা দেখে নিন।". The Logout button, a new password and a deleted account keep their own page (TASKS T-464, MEMORY D-355).
- Supabase Auth gives no answer: each request ends after 10 seconds, then the button is free again and the existing error text of the form shows, never "wrong password" or "wrong code". When only the refresh of the login failed, an open page keeps its content, and loading or saving shows the normal network error. "Try again" and a new save really try the refresh again (TASKS T-467, MEMORY D-356).
- `404 not_found` on a detail page → S-25 (also for resources of other users, API_DESIGN §2.3).

### 2.4 Basic pages (pages without an approved design)

A page or a part of a page without an approved design (DESIGN_HANDOFF §6) is built as a basic page, together with its backend (MEMORY D-320). It gets its final look in the one design round at the end (DESIGN_HANDOFF §1.2).

- **Parts:** only the approved Design System parts (tokens, fonts, buttons, cards, forms). The wireframes in this document show the content and its order, not the look.
- **Files:** the logic (hooks, API calls, validation, state) is in other files than the look, so that the final design changes only the look.
- **Tests:** functions, roles, texts and focus, not the look; no visual baselines (RULES §10.4, §10.5).
- **Right from the start:** accessibility (UI_DESIGN §12), English and Bengali, the light and the dark theme, and all four widths (1440, 1024, 768 and 375 px).

### 2.5 Document titles

Every page has its own document title in the UI language (WCAG 2.4.2, MEMORY D-328): the text of its title key, without the app name, given by `getPageTitleMetadata` (`client_side/lib/page-title-metadata.ts`). One title per route, also for S-06 with its steps. `/` keeps the app name until T-459, and `/admin` only redirects. A new page adds its title there.

---

## 3. Public Screens

### S-01 Landing page — `/`

**Purpose:** explain calmly what the app does and lead to registration. Logged-in users go to `/dashboard`.
**PRD:** not a PRD feature yet (§9 SC-O1); disclaimer PRD §10; authorities PRD §4.
**API:** none (static page).

| Section | Content | Components |
|---|---|---|
| Top bar | Logo, language switch, "Log in" | `LanguageSwitch` (Dropdown Menu), Button (ghost) |
| Hero | Left: one reassuring sentence and one short line; primary button "Start free" → S-04, link "Log in". Right: a calm illustration of the three steps (icons in soft circles, UI_DESIGN §17) | Button |
| How it works | Three steps: take a photo → get the Bengali explanation → get the German reply letter | Cards |
| Supported authorities | Static list from the message files (the authority endpoint needs login) | Badges |
| Privacy | "Admin can never see your letters" (PRD AD-10); "data stays in the EU" (PRD §12) | Alert (info) |
| Price | Trial and monthly plan in short text (static; values from PRD §9, checked before launch) | Card |
| Questions | 4–6 questions | Accordion |
| Disclaimer | Short form | `DisclaimerNote` |
| Footer | Impressum · Datenschutz · AGB | Links |

```
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ [logo] Behördenbrief Assistant                                   বাংলা | English   Log in    │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                              │
│   Understand official letters and reply —           ┌──────────────────────────────────┐     │
│   in Bengali.                                        │  (camera)  →  (text)  →  (letter) │     │
│   Short line about help and privacy.                 │   photo      explain     reply    │     │
│   [ Start free ]   Log in                            └──────────────────────────────────┘     │
│                                                                                              │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│  ┌ 1 Take a photo ───────┐  ┌ 2 Read in Bengali ────┐  ┌ 3 Get the German reply ─┐           │
│  │ icon + one sentence   │  │ icon + one sentence   │  │ icon + one sentence      │           │
│  └───────────────────────┘  └───────────────────────┘  └──────────────────────────┘           │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│  Supported: [TK] [Jobcenter] [Agentur für Arbeit] [Wohngeldstelle] [Wohnungsamt] [Familienkasse]
│  [i] Admin never sees your letters. Your data stays in the EU.                               │
│  Price: free trial, then 4,99 € / month                                                      │
│  ▸ Question 1   ▸ Question 2   ▸ Question 3                                                  │
│  [i] Disclaimer (short)                                                                      │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│  Impressum · Datenschutz · AGB                                                               │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

**Tablet / phone:** hero becomes one column (text first, illustration below or hidden on phone); step cards stack.

### S-02 Legal pages — `/legal/impressum`, `/legal/datenschutz`, `/legal/agb`

**Purpose:** legal texts (PRD L-01, L-02). **Content:** static text, reading width at most 720 px, headings with anchors; on desktop a small table of contents on the right. The binding language is decided with the lawyer (§9 SC-O5). **API:** none.

---

## 4. Auth Screens

All auth screens share the auth frame of S-03 v2.1 (TASKS T-440, MEMORY D-312), without an info panel: from 1024 px the tagline (one sentence, the part after its last comma in the italic accent) and three numbered points (Bengali help, privacy, EU data) on the left and the glass card on the right; below 1024 px the tagline and the points above the card in one centred column. Orbit rings behind the tagline from 768 px (decoration). Language switch in the site header, legal links in the site footer (every page, TASKS T-454). The form title is the page `h1` (TASKS T-435); S-03 and S-04 (TASKS T-441, MEMORY D-313) put their last word in the italic accent, S-05 and S-06 get it in their own tasks (T-442, T-443).

### S-03 Login — `/login`

**Purpose:** log in (PRD A-01, A-03, A-11).
**Fields:** email, password (show and hide). Links: "Forgot password?" → S-06, "Create an account" → S-04.
**Auth:** Supabase Auth in the browser (API_DESIGN §2.1). If the user has 2FA, a second step asks for the 6-digit code from the authenticator app: after the password the session is at level `aal1` with next level `aal2` (`mfa.getAuthenticatorAssuranceLevel`); the code goes through `mfa.challenge` and `mfa.verify`, and only then `GET /me` runs (MEMORY D-292).
**After login:** `GET /me` → redirect rules §1.1, or `next`. `next` is used only when it starts with exactly one `/` (never `//` or `/\`), stays on the same origin and is not `/login`; every Supabase refusal, also `user_banned` for a deleted account, gets the general message, and when `GET /me` fails the session is ended (`403 account_deleted` → the info with a link to S-07) (T-100, MEMORY D-233).
**Password changed:** after a new password from S-06, the page opens with `reason=password_changed` and shows the success info "Password changed" with the focus (T-102, MEMORY D-236).
**Errors:** every failed login (wrong email or password, email not confirmed yet) → one general message, which never reveals whether an account exists (SECURITY §4.1); too many tries → rate-limit text. A link "Confirm your email with a code" → S-05 is always shown under the form, so unconfirmed users find the code page without a special error.
**Built so far:** T-108 adds the 2FA code step in the same card, built only from Design System v1.1 parts (its own look comes later): title, text, one code field (6 digits, `one-time-code`), "Verify" and "Cancel". A wrong or expired code shows at the field and in the error summary; Cancel ends the waiting login in this browser and shows the password form again. A reload during the step shows the step again (session status `second_factor_required`, MEMORY D-292).
**From another page:** when a user endpoint answers `403 mfa_required`, the user comes here with `next=<page>`. If this browser knows the 2FA of the user, for example after a wrong code in the password form of S-13, the code step shows at once. If 2FA was turned on in another browser, this browser logs out first, and the page asks for the password and then the code, with `reason=session_ended`. The answer of an admin endpoint stays with S-16 (T-432, MEMORY D-211). With `reason=change_unconfirmed` the info that the last change may not be saved shows above the form, and above the code step when the user comes only for the code; it takes the focus (§2.3). When "Cancel" fails, the button works again and an error alert says that the logout failed (TASKS T-464, MEMORY D-355).

```
┌──────────────────────────────────────────────┬───────────────────────────────────────────────┐
│ [logo]                                       │                         বাংলা | English        │
│                                              │                                               │
│  Help with official letters, *in             │   Log *in*                                    │
│  Bengali.*                                   │   Email     [                              ]  │
│                                              │   Password  [                          (eye)]  │
│  01  Explanation in Bengali                  │   [               Log in ->                ]  │
│  02  Admin never sees your letters           │   Forgot password?  No account yet? Create    │
│  03  Data stays in the EU                    │   an account                                  │
│  (orbit rings behind, from 768 px)           │   Confirm your email with a code              │
│                                              │   (glass card)                                │
│ (aurora field behind the page)               │                                               │
└──────────────────────────────────────────────┴───────────────────────────────────────────────┘
[logo mark] © 2026 Behördenbrief Assistant. …     Impressum · Datenschutz · AGB (site footer)
Below 1024 px: the tagline and the points above the card, in one centred column.
2FA step (same column): "Enter the code from your authenticator app"  [_ _ _ _ _ _]  [ Verify ]
```

### S-04 Register — `/register`

**Purpose:** create an account (PRD A-01, A-06, A-07, A-11).
**Fields:** email, first name, last name, date of birth (`DD.MM.YYYY`), password (at least 12 characters, hint), checkbox "I accept the disclaimer" (full text in an expandable block, PRD §10), checkbox "privacy terms and consent to process health and social data" (link to S-02). Limits: API_DESIGN §1.12. On desktop first name and last name share one row.
**API:** `POST /registrations` → `201 { "next_step": "enter_verification_code" }` → S-05 with the email kept in memory (not in the URL, not in browser storage; MEMORY D-231).

| Response | UI |
|---|---|
| `409 possible_existing_account` | Info alert: "You may already have an account. Log in or reset your password.", with links "Log in" → S-03 and "Reset password" → S-06; it takes the focus. No email shown (PRD A-07) |
| `409 reactivation_available` | Info alert "You can reactivate it. There is no new free trial." with button "Reactivate account" → S-07; it takes the focus |
| `422 validation_failed` | Error summary and field errors (`minimum_age_not_met`, `consent_required`, `password_too_short`) |
| `422 password_rejected` | Field error under the password: "This password is not safe. Please choose another password." (the password is in a leaked-password list or was rejected by Supabase Auth) |

```
                                               ┌───────────────────────────────────────────────┐
  (info column as S-03)                        │  Create an account                            │
                                               │  [(!) Please fix: …]   ← only after submit     │
                                               │  Email          [                          ]  │
                                               │  First name [            ] Last name [     ]  │
                                               │  Date of birth  [DD.MM.YYYY]                  │
                                               │  Password       [                      (eye)] │
                                               │                 At least 12 characters        │
                                               │  ☐ I accept the disclaimer   ▸ read           │
                                               │  ☐ Privacy terms and data consent  ↗          │
                                               │  [          Create account            ]       │
                                               │  Already have an account? Log in              │
                                               └───────────────────────────────────────────────┘
```

### S-05 Verification code — `/verify-code`

**Purpose:** confirm the email (PRD A-08). Also used after a reactivation request (S-07), then with the reactivation endpoint.
**Content:** "We sent a code to <email>", one numeric code field (6 digits, `autocomplete="one-time-code"`), "Send code again" (disabled for 60 s with the seconds shown after use; a neutral notice that never confirms an account; MEMORY D-232).
**API:** `POST /registrations/verify` (or `POST /reactivations/verify`); resend: `POST /registrations/verification-code` (always `202`).
**Success:** "Email confirmed" alert with the focus and a link "Log in" → S-03. **Error:** `400 invalid_verification_code` → one message for wrong, expired or used; `422 validation_failed` with `invalid_format` on the field `code` → field message "Enter the 6 digits".
**Edge case:** page opened without an email in memory → an email field above the code.

### S-06 Reset password — `/reset-password`

**Purpose:** PRD A-02. Three states on one route, and a fourth one for users with 2FA (T-102, T-432, MEMORY D-211, D-236):

1. **Request:** email field → `POST /password-resets` → always the same notice ("If an account with this email exists, we sent a link …"), which never shows the email; link "Back to login".
2. **Link check:** the reset email links to `/reset-password?token_hash=…&type=recovery` (own template `supabase/templates/recovery.html`, valid for 1 hour). The page removes the token hash from the URL, then checks it once with Supabase Auth in the browser (`verifyOtp`, type `recovery`) and shows "Checking the link …". A link that does not work → state 1 with "This link does not work".
3. **2FA code, only for a user with 2FA:** the code step of S-03 in the same card. A right code → state 4. A wrong or expired code shows at the field and in the error summary, and the step stays. Cancel ends the session in this browser → S-03. The 5 minutes of state 4 already run from the opened link.
4. **New password:** new password and repeat, each with its own show/hide button; sent to the backend with `POST /me/password` (API_DESIGN §2.1, MEMORY D-170) within 5 minutes after the link was opened (else `403 recent_login_required` → state 1 with "The time is up") → success → this browser's session ends → S-03 with the info "Password changed".

### S-07 Reactivate account — `/reactivate`

**Purpose:** PRD A-10. Text: a deleted account can be reactivated; there is no new free trial. Email field → `POST /reactivations` (always `202`) → S-05 (reactivation mode) → login → S-08 (the address must be entered again).

---

## 5. User Screens

### S-08 Complete profile — `/complete-profile`

**Purpose:** enter the address so the trial can start (PRD A-09, B-01).
**Content:** short reason (the reply letter needs your address; the free trial starts after this step), name and date of birth read-only from `GET /me`, fields: street and number, postal code (5 digits), city.
**API:** `PATCH /me` with all three address fields together → `200`.
**After:** → S-09, which shows one message with the answer of `GET /billing/subscription`: "Your free trial has started. It ends on DD.MM.YYYY."; without a trial (reactivated accounts) "Your profile is complete. You have no active plan." with a link to S-15; when the subscription cannot be loaded only "Your profile is complete." It shows once, takes no focus and does not come back after a reload (MEMORY D-327).
**Layout:** the full content width (1180 px, no narrow centred column; S-08 v1.3, MEMORY D-316, D-322) inside the app shell without the sidebar items (only logo and logout), because nothing else works before this step. A page head with the initials, the title, name and date of birth and the short reason; under it one card with the address fields (three in one row from 1024 px, one per row on phones).
**Built so far:** T-105 adds the form (MEMORY D-238), T-444 the layout of S-08 v1.3 (MEMORY D-322); after saving, the route guard leads to S-09. T-210 adds the message on S-09 (MEMORY K-66, D-327). The navigation of §2.1 is not on this page (T-458, MEMORY D-328).

```
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ [logo]                                                                        Log out        │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│  (RU)  Complete your profile                                                                 │
│        Name: Rahim Uddin · born 14.05.1990                                                   │
│        Your reply letters need your address. Your free trial starts after this step.          │
│ ┌──────────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ Street and number              Postal code       City                                    │ │
│ │ [                           ]  [            ]    [                                     ] │ │
│ │ ──────────────────────────────────────────────────────────────────────────────────────── │ │
│ │ [ Save address ]                                                                         │ │
│ └──────────────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

### S-09 Home — `/dashboard`

**Purpose:** show first what needs attention.
**PRD:** E-03, H-01, B-02, B-09, C-03, C-04.
**Built so far:** T-104 adds the route with the page title "Home" (MEMORY D-237); T-445 gives it the layout of S-09 v2.2 with one link card to S-13 (MEMORY D-322). T-210 adds the usage card beside it: the numbers of this month and a link to S-15; a read-only account sees only the link; the loading text and an error with "Try again" stay inside the card. It also adds the message after the profile completion (S-08). T-211 adds the read-only banner (§2.2, MEMORY D-327). T-322 adds a second link card "Reminders" to S-14 beside the one to S-13 (MEMORY D-354). T-421 adds "My authorities" below the cards as a basic part with the title "Your cases": two selects and the case panel; the letter of each value is a text until S-12 exists (T-242), and "Write a new letter" comes with T-422 (MEMORY D-357). The other sections, the trial-ending note and "New letter" follow in later tasks.

| Section | Content | Data |
|---|---|---|
| Banners | Read-only banner; trial-ending note when the trial ends within a few days | `GET /me` (`is_read_only`), `GET /billing/subscription` |
| Page header | "Home" and the main action "New letter" (disabled with a reason when read-only) | — |
| Nearest deadline | Card: authority, `DeadlineBadge` ("12 দিন বাকি · 03.12.2026"), button "Open letter" | `GET /letters` (§9 SC-O2) |
| Reply still open | Letters with `reply_needed = true` and `is_sent = false` | `GET /letters` |
| Recent letters | Last 5 letters (authority, date, status, deadline), link "All letters" → S-11 | `GET /letters?page_size=5` |
| Usage | "3 of 5 letters left this month · resets 01.12.2026", Progress, link → S-15 | `GET /billing/subscription` |
| My authorities | Select of the authorities that have cases (`GET /cases`, grouped by authority) → list of its cases (reference label and number) → case panel: newest contact (department, officer, phone, email, address) with the letter it came from and its date, current reference numbers, "Older details" (collapsed, marked "older", each with source letter and date), button "Write a new letter" (disabled with a reason when read-only) → `POST /letters/composed` → S-12b of the new letter | `GET /cases`, `GET /cases/{case_id}`, `POST /letters/composed` |

**States:** skeleton cards; no letters → `EmptyState` "No letters yet" and "Upload your first letter"; an error in one card does not block the others.

**States of "My authorities"** (MEMORY D-357):
- No case, or the first load of the list: the section does not show. It is the last part of the page, so nothing above it moves.
- Error of the list: a small card with "Try again"; the other cards stay usable.
- Exactly one authority, or exactly one case at the chosen authority: it is chosen already. Another authority resets the case.
- Case panel: its own loading text and its own error with "Try again". Only values that exist show; a case without a contact says so in one sentence. A value without a letter date says "From a letter without a date".
- The case is gone (`404`): a short message, and the list loads again. After the last case is gone, the title and the message stay until the page opens again.

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ (sidebar)            │  Home                                              [ + New letter ]   │
│                      ├───────────────────────────────────────────────────────────────────────┤
│                      │ ┌ Nearest deadline (amber) ────────────────┐ ┌ This month ───────────┐ │
│                      │ │ Techniker Krankenkasse                   │ │ 2 of 5 letters used    │ │
│                      │ │ [calendar] 12 days left · 03.12.2026     │ │ ▓▓▓▓░░░░░░             │ │
│                      │ │ [ Open letter ]                          │ │ Resets 01.12.2026  →   │ │
│                      │ └──────────────────────────────────────────┘ └───────────────────────┘ │
│                      │ ┌ Reply still open (2) ──────────────────────────────────────────────┐ │
│                      │ │ TK · letter of 19.11.2026 · deadline 03.12.2026              Open → │ │
│                      │ │ Jobcenter · letter of 12.11.2026 · deadline 15.12.2026       Open → │ │
│                      │ └────────────────────────────────────────────────────────────────────┘ │
│                      │ ┌ Recent letters ──────────────────────────────────── All letters → ┐ │
│                      │ │ Authority          Uploaded     Status        Deadline     Reply    │ │
│                      │ │ TK                 19.11.2026   ✓ Ready       03.12.2026   v1 sent  │ │
│                      │ │ —                  18.11.2026   ⟳ Reading…    —            —        │ │
│                      │ └────────────────────────────────────────────────────────────────────┘ │
└──────────────────────┴───────────────────────────────────────────────────────────────────────┘
```

**Tablet:** the two top cards stay side by side; lists full width. **Phone:** one column in this order: deadline card, "New letter" button (full width), reply open, recent letters as cards, usage.

### S-10 Upload letter — `/upload`

**Purpose:** add 1–10 pages and send them (PRD U-01–U-09, B-07). **Built for desktop and for the phone camera** (UI_DESIGN §2 principle 6).

| Section | Content | Components |
|---|---|---|
| Info line | "You do not need to choose the authority — the app finds it" (U-08) | Alert (info) |
| Add pages | Desktop: large drop zone ("Drag files here or choose files") (U-03) and a "Choose files" button; phone: two large buttons "Take a photo" (camera, `capture`) and "Choose file" (U-01, U-02). JPEG, PNG, HEIC, PDF; at most 10 MB per file and 10 pages (U-09) | File input |
| Page list | Thumbnails with page number; reorder by dragging **and** with up/down buttons (UI_DESIGN §12); rotate, crop, remove, retake (U-04–U-06) | Cards, icon buttons |
| Crop / rotate | Dialog on desktop, full-screen Drawer on phone | Dialog, Drawer |
| Tips | Short tips for good photos (flat, bright, whole page) | Accordion |
| Send | "Send (2 pages)"; disabled with 0 pages and while running; upload progress | Button (loading), Progress |

**Checks in the browser before sending:** type, 10 MB per file, 10 pages, image compression (ARCHITECTURE §6), HEIC accepted (U-07) **(verify the HEIC preview in browsers; a placeholder thumbnail may be needed)**.
**API:** `POST /letters` (multipart `pages`, header `Idempotency-Key`) → `202` Letter → S-12 (`tab=explanation`), which polls. After an unclear end: `GET /letters?upload_key=`.

| Error | UI |
|---|---|
| `403 transaction_limit_reached` | Dialog: this month's limit is used up, button "See plans" → S-15 (B-07) |
| `403 account_read_only` | Same pattern with the read-only text |
| `413 file_too_large`, `413 request_too_large`, `415 unsupported_file_type`, `422 too_many_pages`, `422 invalid_pdf` | Inline error at the page card or above the list; pages stay |
| Network error | Pages stay; "Try again" |

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ (sidebar)            │  New letter                                                           │
│                      │  [i] You do not need to choose the authority — the app finds it.      │
│                      ├───────────────────────────────────┬───────────────────────────────────┤
│                      │ ┌ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┐   │ Pages (2 of 10)                   │
│                      │   [upload]                         │ ┌──────┐ Page 1                   │
│                      │   Drag files here                  │ │ img  │ [↑] [↓] [rotate] [crop]   │
│                      │   or [ Choose files ]              │ └──────┘ [remove]                 │
│                      │   JPEG, PNG, HEIC, PDF ·           │ ┌──────┐ Page 2                   │
│                      │   max 10 MB per file, 10 pages     │ │ img  │ [↑] [↓] [rotate] [crop]   │
│                      │ └ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┘   │ └──────┘ [remove]                 │
│                      │ ▸ Tips for good photos             │                                   │
│                      │                                    │ [      Send (2 pages)      ]      │
└──────────────────────┴───────────────────────────────────┴───────────────────────────────────┘
```

Phone:

```
┌───────────────────────────┐
│ ←  New letter              │
│ [i] No need to choose the  │
│     authority              │
│ ┌───────────┐┌───────────┐ │
│ │ [camera]  ││ [file]    │ │  two large buttons
│ │Take photo ││Choose file│ │
│ └───────────┘└───────────┘ │
│ Pages (2 of 10)            │
│ [img] Page 1 [↑][↓][⟳][…] │
│ [img] Page 2 [↑][↓][⟳][…] │
│ ▸ Tips for good photos     │
├───────────────────────────┤
│ [    Send (2 pages)     ]  │  sticky at the bottom
└───────────────────────────┘
```

On the phone, `[…]` opens a Drawer with crop, retake and remove.
**Tablet:** drop zone above the page list (one column); camera button shown when the device has a camera.
**Built so far** (T-237, T-239, MEMORY D-329; T-238, MEMORY D-350), as a basic page (§2.4): the info line, adding files, the list with all its actions, the tips and the sending. The look comes with the final design round.

- Adding: "Choose files" everywhere, dropping with a mouse, "Take a photo" on touch devices. The type comes from the first bytes, like on the server. A refused file is named with its reason; the good ones stay. A file dropped beside the zone does nothing.
- List: each entry is called "File 1", "File 2" …, because one PDF can hold several pages. A photo has a small picture; a PDF, and a HEIC photo that the browser cannot show, has an icon. Every entry has a handle to drag it with the mouse or a finger, the buttons up, down and remove, and "Choose another file"; a photo has "Take again" on touch devices. The new file takes the same place; a refused or cancelled choice changes nothing.
- Rotate and cut: only for JPEG and PNG; a short text says so at the other files. "Rotate" turns the photo a quarter to the right. "Cut" opens a dialog on every width: the picture with four corners to drag, a slider for each side, "Apply", "Reset" and "Cancel". At least 10 percent of each side stay. The small picture shows the result; the chosen file never changes. When the browser cannot draw pictures, both are off and a text gives the reason.
- Sending: photos (JPEG, PNG) are drawn again (rotation mark of the camera, then the rotation of the user, then the cut, at most 4000 px, no metadata), then the limits of 10 MB per file and 30 MB together are checked. The page shows the progress and "Stop sending"; the list is locked. Another page of the app does not stop the upload.
- Failed drawing: a rotated or cut photo that cannot be drawn is never sent as the original. Nothing is sent, all files stay, and the message marks this file.
- Errors: the wrong file is marked in the list and the message stands above "Send". `transaction_limit_reached` and `account_read_only` have a link to S-15 (an alert, no dialog). `rate_limited` says that another upload may still be running.
- One key for one list (MEMORY D-227): the app sends a random key with the files, so the same list makes only one letter, also when the browser or the user sends it twice. A new key comes when the list changes (add, remove, order, rotate, cut, another file), after an arrived letter and after a logout. Every other answer keeps the key. A change that is taken back gives the old list and its old key.
- Unknown result (connection lost, no answer in time, stopped by the user): the app looks for the letter with this key after 2, 5 and 10 seconds. Found → success. Not found → "The letter did not arrive", and the user can send again. The look failed → "We do not know whether the letter arrived" with "Check again"; "Send" stays off.
- Success: the letter number and "Add another letter". T-241 replaces this with the way to S-12.
- Read-only: the banner of §2.2 gives the reason; adding and sending are off.

### S-11 Letter history — `/letters`

**Purpose:** all letters (PRD H-01).
**API:** `GET /letters?page=&page_size=20` (newest first).
**Built** (T-240, MEMORY D-350) as a basic page (§2.4): one card for each letter on every width, no table.

- **Card:** the authority as its title ("Authority not recognised yet" when `null`; "Authority not recognised" for a failed letter), then status (`processing_status`, icon and text), deadline (`effective_deadline`, only when there is one), reply, upload date (`created_at`, the day in Berlin) and letter number. No link yet: S-12 does not exist (T-241).
- **Reply:** "v2" (`latest_version_number`) and "sent" (`is_sent`); "reply needed" when a reply is needed and there is none; nothing when it is not needed or not known.
- **Deadline (`DeadlineBadge`):** "12 days left", "Tomorrow is the last day", "Today is the last day" or "The deadline has passed", always with the date and always amber. The days are calendar days in Berlin.
- **Pages:** 20 letters, "Previous" and "Next" with "Page 1 of 3". The number is in the address (`?page=2`). A wrong number shows page 1; a number after the last page goes to the last page. After a page change the focus goes to the title of the list.
- **Loading again:** by itself while a letter on the page is `queued` or `processing` (API_DESIGN §1.7), and after a new letter arrived. It moves no focus and is not read out.
- **States:** loading text; empty → a short text and a button to S-10; error → alert with "Try again", a list that was loaded before stays. A read-only account sees the same; S-10 gives its reason.

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│  Letters                                                                                    │
│  Your letters                                                                               │
│ ┌─────────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ Techniker Krankenkasse                                                                  │ │
│ │ Status       ✓ Ready               Deadline        [clock] 12 days left · 03.12.2026    │ │
│ │ Reply        v2  ✓ sent            Uploaded on     19.11.2026                           │ │
│ │ Letter number  TX-2026-000123                                                           │ │
│ └─────────────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌─────────────────────────────────────────────────────────────────────────────────────────┐ │
│ │ Authority not recognised yet                                                            │ │
│ │ Status       [i] Waiting           Uploaded on     20.11.2026                           │ │
│ │ Letter number  TX-2026-000124                                                           │ │
│ └─────────────────────────────────────────────────────────────────────────────────────────┘ │
│  [ Previous ]  Page 1 of 3  [ Next ]                                                        │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
```

**Phone:** the same card with one value per line.

### S-12 Letter detail — `/letters/[id]`

**Before the build (MEMORY D-320):** S-12 is the most complex page. Before its first frontend task (TASKS T-241) the reviewer shows the developer a simple sketch, for desktop and for phone: which part sits where (tabs, translation, letter chat, reply). The page is built only after the developer approves the sketch; the approved arrangement is then written here. Until then the layouts and wireframes below are a draft.

**Purpose:** everything about one letter in three tabs. The tab is kept in the URL (`?tab=`), so back, forward and links work.
**Header (all tabs):** breadcrumb "Letters / Techniker Krankenkasse", authority name, transaction number, `DeadlineBadge` with "Change" link, page actions menu: "Delete letter content" (H-04).
**Tabs:** Explanation · Reply · Original pages.
**API:** `GET /letters/{letter_id}` (poll while `queued` or `processing`); the reply tab adds `GET /letters/{letter_id}/reply` (poll while anything is `queued` or `processing`).

#### S-12 processing state (letter `queued` or `processing`)

In the explanation tab instead of the content: `ProcessingSteps` with three steps from `processing_step` (scanning → reading → analysing) and `aria-live="polite"`, the note "You can close this page; the work continues", and "Delete letter". The reply tab is disabled with a reason (TASKS T-241).

#### S-12 failed state (letter `failed`)

| `error_code` | UI |
|---|---|
| `invalid_llm_output`, `llm_unavailable`, `internal_error` (`is_retryable = true`) | Error alert and "Try again" → `POST /letters/{letter_id}/retry`; text "This does not count as a new letter" (E-08) |
| `letter_unreadable` | "The letter could not be read", tips for better photos and "Upload again" → S-10 |
| `malware_detected` | "The file was not safe and was removed" and a new upload |
| `authority_not_supported` | Info style (not an error): "Letters from this authority are not supported yet; this letter was not counted" and "Wrong? Choose the authority" → authority change (E-10, T-283) |
| `transaction_limit_reached` | "This authority's monthly limit is used up; the letter was not counted" and a link to S-15 (B-07) |

#### S-12a Tab "Explanation" (letter `ready`)

**PRD:** E-01–E-07, E-09, E-11–E-14. **Layout on desktop (≥ 1280 px):** main column (max 720 px) with the header box, the translation and the explanation, and a right side column (360 px) with the letter chat (sticky, own scroll area), the deadline card, the reply card and the sources. **1024–1279 px and tablet:** one column; the chat follows the translation. **Phone:** one column with a segmented switch at the top "Letter | Chat".

| Order | Section | Content / rule |
|---|---|---|
| 1 | Authority check note | Only when `authority_recognition_confidence = low`: info "Please check that the authority is right" |
| 2 | Recognised authority | Name and "Wrong authority?" (only when `can_change_authority = true`) → authority change dialog (E-09) |
| 2a | **Header box** | Current header from `GET /letters/{letter_id}/header`: sender (authority name read-only, department, officer, phone, email, address), receiver, letter date, deadlines, reference numbers (label: value). Not confirmed yet → note "Please check these details" with "Confirm" (`POST …/header/confirmation`) and "Edit". Edit turns the same box into a form with the current values (reference numbers as a list: kind, label, value; add and remove rows); the deadlines stay read-only in the form, with the link "Correct the deadline" to the deadline card (E-07); "Save" → `POST …/header/versions` and the box shows the read view again; "Cancel" restores the read view. Confirmed → "Edit" stays for corrections; "Earlier versions" (collapsed) lists the versions with date and source (E-11, E-12) |
| 2b | **Translation** | `translation.paragraphs[]`; segments with `reference_value` in bold (`<strong>`); `lang="bn"` (E-13) |
| 2c | **Letter chat** (side column) | Like the reply chat (S-12b) without "preview updated": messages oldest first, sources, "not found in the official sources", retry; input 1–1,000 characters; counter shared with the reply chat (E-14) |
| 3 | **Reassurance block** | `ReassuranceBlock`: first sentence of `summary`, the deadline in words, reply needed yes or no (UI_DESIGN §2 principle 1) |
| 4 | Deadline (side column) | `DeadlineBadge` and date; "Correct the date" → date picker → `PATCH /letters/{letter_id}` with `user_deadline`; "Use the date from the letter again" when a user date exists (sends `null`) (E-07). A deadline in the past has a warning (RAG §8.1) |
| 5 | Summary | Full `summary` (E-01) |
| 6 | What to do | `required_actions[]`: action, needed documents, due date, shown like a checklist (not saved) (E-02) |
| 7 | Reply (side column) | `reply_needed` and `reply_needed_reason`; button "Prepare the reply" → reply tab (E-06) |
| 8 | Uncertainty | `UncertaintyNote` when `is_uncertain` (fixed text, `uncertainty_note`, the contact of the current header: phone, email, officer); fixed sentence when `official_sources_found = false` (E-05, RAG §8.2) |
| 9 | Sources (side column) | `SourceList` from `sources[]`; `is_still_available = false` → "source updated" (E-04) |
| 10 | Disclaimer | `DisclaimerNote` (PRD §10) |

**Authority change dialog (E-09, E-10):** `GET /authorities` → Select; warning "The reply preview, chat and draft will be removed. This is not counted again." → `POST /letters/{letter_id}/authority-change`. Errors: `403 transaction_limit_reached`, `409 authority_change_not_allowed`, `422 authority_unchanged`, `422 authority_not_found`. After success the page shows the processing state again.

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ (sidebar)            │ Letters / Techniker Krankenkasse                                      │
│                      │ Techniker Krankenkasse   TX-2026-000123   [cal] 12 days left · 03.12. ⋮│
│                      │ [ Explanation ]  Reply   Original pages                               │
│                      ├──────────────────────────────────────────────┬────────────────────────┤
│                      │ Authority: Techniker Krankenkasse  Wrong? →  │ ┌ Letter chat ─────────┐│
│                      │ ┌ Header (not confirmed yet) ──────────────┐ │ │ You: ei number ta ki?││
│                      │ │ TK · Abt. Familienversicherung           │ │ │ App: এটি আপনার …     ││
│                      │ │ Frau Müller · 040 4606 0 · fv@tk.example │ │ │ Sources ↗            ││
│                      │ │ Letter of 12.11.2026 · deadline 03.12.   │ │ │ [ Write …       ][➤] ││
│                      │ │ Versichertennummer: A123456789           │ │ └──────────────────────┘│
│                      │ │ [ Confirm ]  [ Edit ]                    │ │ ┌ Deadline (amber) ────┐│
│                      │ └──────────────────────────────────────────┘ │ │ 03.12.2026 · Correct ││
│                      │ Translation                                  │ └──────────────────────┘│
│                      │ প্রিয় … আপনার বিমা নম্বর **A123456789** …       │ ┌ Reply ───────────────┐│
│                      │ ┌ Reassurance (secondary) ─────────────────┐ │ │ [ Prepare the reply ]││
│                      │ │ TK asks for your family insurance data.  │ │ └──────────────────────┘│
│                      │ └──────────────────────────────────────────┘ │ ┌ Sources ─────────────┐│
│                      │ Summary · What to do · Uncertainty           │ │ Familienversicherung↗││
│                      │ [i] Disclaimer                               │ └──────────────────────┘│
└──────────────────────┴──────────────────────────────────────────────┴────────────────────────┘
```

#### S-12b Tab "Reply"

**PRD:** R-01–R-13, B-09. **Data:** `GET /letters/{letter_id}/reply`.
**Layout on desktop:** two columns. Left (about 60 %): Bengali preview, recipient and file reference, "Generate letter", PDF preview, lock actions, versions. Right (about 40 %): the chat panel, sticky, with its own scroll area and the input at the bottom. **Tablet:** the chat moves under the preview with a sticky input. **Phone:** one column with a segmented switch at the top "Preview | Chat"; the chat input is sticky at the bottom.

| Section | Content / rule |
|---|---|
| No preview yet | `preview = null` (for example `reply_needed = false`): text and "Prepare a reply anyway" → `POST /letters/{letter_id}/reply/preview` |
| Bengali preview | `preview_text`; `open_questions[]` as a soft list ("This information would make the reply better"); `queued` / `processing` → skeleton and step text; `failed` → error and retry (`POST …/reply/preview`) (R-01) |
| Recipient and references | Read view of the current header: recipient address, reference numbers, letter date; link "Correct in the header" → S-12a header box (uploaded letter) or an inline header box (composed letter) (R-03, E-12) |
| Chat | Messages oldest first; assistant answers show `SourceList` and the mark "not found in the official sources" when `answer_basis = not_found`; mark "preview updated" when `preview_was_updated`; a failed answer has "Try again" (`POST …/chat-messages/{chat_message_id}/retry`). Input: Textarea (1–1,000 characters, counter), hint "Write in Banglish, English or Bengali", send button. Counter "3 / 20 messages" from `user_messages_used` / `user_message_limit` (R-02, R-11, R-12) |
| Generate | "Generate the German letter" → `POST …/reply/draft`; disabled while a chat answer or a draft is running (R-04) |
| Draft | `generation_status` running → progress; `ready` → PDF preview in an embedded frame from `POST …/reply/draft/preview-token`, on phones with an extra link "Open in a new tab" (§9 SC-O6); `is_outdated` → warning "The preview changed — generate again" (locking is still allowed) (R-05); `failed` → retry |
| Lock actions | "Download" → `POST …/reply/draft/lock` with `download` → save dialog where supported, normal download elsewhere (R-06, ARCHITECTURE §6); "Email me" → dialog that email is less protected (SECURITY §14a) → `lock` with `email` (R-07). Both create the next version |
| Versions | List v1, v2 …: date, delivery method, `email_delivery_status`, status. Actions: download again (`…/download-token`), email again (`…/email`), "Mark as sent" with a date (`PATCH …/versions/{reply_version_id}`, not in the future, not before the lock) (R-08–R-10) |
| Disclaimer | Under the preview and under the PDF preview |

**Read-only account:** chat, preview creation and generation are disabled with a reason and a link to S-15; locking an existing draft, the versions and "Mark as sent" stay available (B-09).
**Errors:** `403 chat_message_limit_reached` → input disabled with an explanation; `409 invalid_state` → reload the reply state and show "Another step is running; try again in a moment"; `422 header_not_confirmed` → "Please confirm the letter details first" with a link to the header box; `422 recipient_address_missing` → link to the header box.
**Composed letter (C-04):** no Explanation and Original pages tabs; the page opens on the Reply tab with the header box (prefilled from the case) above an empty preview and the hint "Tell the chat what the letter should say".

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ (sidebar)            │ Techniker Krankenkasse   TX-2026-000123   [cal] 12 days left · 03.12. ⋮│
│                      │  Explanation  [ Reply ]  Original pages                               │
│                      ├─────────────────────────────────────────┬─────────────────────────────┤
│                      │ Bengali preview                         │ Chat              3 / 20    │
│                      │ উদ্দেশ্য: …                               │ ┌─────────────────────────┐ │
│                      │ বিষয়বস্তু: …                               │ │ You: amar wife er       │ │
│                      │ [i] This would make the reply better:   │ │ income 450 euro         │ │
│                      │     • Monthly income of your wife?      │ │ App: ধন্যবাদ, যোগ করেছি │ │
│                      │ Recipient: TK, 20905 Hamburg  Correct   │ │ ✓ preview updated       │ │
│                      │ File ref.: FV-2026-4711       Correct   │ │ Sources ↗               │ │
│                      │ [ Generate the German letter ]          │ └─────────────────────────┘ │
│                      │ ┌ PDF preview ────────────────────────┐ │                             │
│                      │ │                                     │ │                             │
│                      │ └─────────────────────────────────────┘ │                             │
│                      │ [ Download ]  [ Email me ]              │ ┌─────────────────────────┐ │
│                      │ Versions: v1 · 20.11.2026 · download ·  │ │ Write in Banglish,      │ │
│                      │           sent 21.11.2026  ⋮            │ │ English or Bengali  [➤] │ │
│                      │ [i] Disclaimer                          │ └─────────────────────────┘ │
└──────────────────────┴─────────────────────────────────────────┴─────────────────────────────┘
```

#### S-12c Tab "Original pages"

**PRD:** H-02. A grid of the pages (page number). Click → `POST /letters/{letter_id}/pages/{letter_page_id}/download-token` → the image or PDF opens inline in a Dialog (desktop) or full screen (phone). The token works once for 15 minutes, so a new token is requested each time (API_DESIGN §1.8). Alt text "চিঠির পাতা ১".

#### S-12 Delete letter content (H-04)

`ConfirmDialog` (destructive): images, explanation, chat, reply and all versions are deleted forever and cannot be restored; the letter still counts for the monthly limit. Button "Delete forever" → `DELETE /letters/{letter_id}` → toast → S-11.

### S-13 Profile — `/profile`

**Purpose:** personal data and account control (PRD A-03, A-04, A-05, H-05, H-06).
**Layout (S-13 v2.3, MEMORY D-323):** the full content width with a page head (initials, title, name, email), then one sheet with the sections. From 1024 px each section has its title and button on the left and its content on the right; below that they are stacked. A section navigation (Account · Personal data · Security · My data · Delete account) is planned.

| Section | Content | API |
|---|---|---|
| Account | Customer number (shown only here, A-05), email (read-only), language switch, logout | `GET /me` |
| Personal data | First name, last name, date of birth, address; edit form | `PATCH /me`; `409 possible_existing_account` |
| Links | Reminder settings → S-14, Subscription → S-15 | — |
| Security | Change password (current password again, then `POST /me/password`, T-392); 2FA on and off (optional for users, A-03, T-108): `mfa.enroll` (TOTP, QR code), then `mfa.challenge` and `mfa.verify` with a code from the app; off: a current code, then `mfa.unenroll` (MEMORY D-292) | Backend (password); Supabase Auth (2FA) |
| My data | "Prepare my data" → `POST /me/data-exports`; the open, the ready or the failed export, not the history (poll `GET /me/data-exports`); when `ready` one download button for each part ("Download part 1 of 2", with its size; a single part has no number) and the end time (7 days, Berlin time); a new export ends the older ones (MEMORY D-371, D-372) | H-06; `429` with an own text; `404`, `409`, `410 data_export_expired` load the list again |
| Delete account | Danger zone: what happens (H-05) → password again (Supabase login) → `ConfirmDialog` → `DELETE /me` with `{ "confirmation": "delete_my_account" }` → logout → S-26 | `403 recent_login_required` → ask for the password again |

**Built so far:** T-106 adds the Account card (customer number, email) and the Personal data card with read view and edit form; only changed fields are sent (MEMORY D-240). T-392 adds the Security card with "Change password": current password, new password twice; Save logs in again with the current password, then sends `POST /me/password`; the user stays logged in (MEMORY D-242). T-108 adds the 2FA part of the Security card: the state with "Turn on 2FA" or "Turn off 2FA"; the setup shows the QR code as an image, the setup key hidden like a password, and a code field; Cancel removes the unconfirmed factor; turning off asks for a current code first. For a user with 2FA the password form also asks for the code, and `POST /me/password` is sent with the `aal2` token (MEMORY D-292). T-446 and T-456 put the three parts on one sheet in the look of S-13 v2.3: first and last name as two values; "Edit personal data" and "Change password" are hidden while their form is open; the status text stands under the button; the edit form has one, two or three columns; the postal code field takes five characters. The password form follows the 2FA state of the moment: if it is not known, Save loads it first and sends nothing when that fails (MEMORY D-323). T-351 adds the section "My data" in the basic look (§2.4): the start button is not available while an export is open; the user can leave the page and come back; an open and a ready export show together, with a sentence that the new one replaces the old one; the first 10 parts, then "Show all N parts"; one download at a time inside the page, with "Cancel" and the mark "Downloaded" of this visit; leaving the page and a logout stop it. If a poll fails, the last state stays, with a warning and "Try again" (MEMORY D-372). The section navigation, the language switch and Logout in the card (they stay in the header), and the other sections come with their tasks (T-322, T-350). Reference numbers are not part of the profile; they come from the letter headers (MEMORY D-250). The navigation (§2.1) and the link card of `/dashboard` lead to this page.

```
   (RU)  Profile
         Rahim Uddin
         rahim@example.com
┌────────────────────────────────────────────────────────────────────────────────┐
│  Account               Customer number [C-000123]  Email [rahim@example.com]   │
├────────────────────────────────────────────────────────────────────────────────┤
│  Personal data         First name     Last name      Date of birth             │
│  [Edit personal data]  Rahim          Uddin          14.05.1990                │
│                        Address                                                 │
│                        Musterstraße 1, 60311 Frankfurt am Main                 │
├────────────────────────────────────────────────────────────────────────────────┤
│  Security              (password form, while it is open)                       │
│  [Change password]     Two-factor authentication (2FA)                         │
│                        2FA is off. …  [Turn on 2FA]                            │
├────────────────────────────────────────────────────────────────────────────────┤
│  My data               Your data is ready. …                                   │
│  [Prepare my data]     [Download part 1 of 2 (40.0 MB)]  Downloaded            │
│                        [Download part 2 of 2 (12.3 MB)]  [Cancel]              │
└────────────────────────────────────────────────────────────────────────────────┘
Planned below: Delete account (danger)
```

### S-14 Reminder settings — `/notifications`

**Purpose:** PRD N-01–N-04, P-03.

| Section | Content | API |
|---|---|---|
| Email reminders | Checkbox | `PATCH /me/notification-settings` |
| Push reminders | Checkbox for the whole account, saved with "Save"; it never asks for a permission | `PATCH /me/notification-settings` |
| Push on this device | State of this device and one button "Turn on" or "Turn off"; only this click asks for the permission of the browser | `POST/DELETE /me/push-subscriptions`, `PATCH /me/notification-settings` |
| Days before the deadline | Checkboxes for 7, 3 and 1 day, and the text field "Other days" for more values (1–60, commas or spaces between them, Western or Bengali digits); at least one day | `PATCH /me/notification-settings` |
| Devices with push | List (`device_description`, date, "This device"), a remove button for each | `GET/DELETE /me/push-subscriptions` |
| Privacy note | Reminders never contain the authority or letter details (N-04) | — |

The two checkboxes and the days are one form with one "Save" button (MEMORY D-354); an error stays in the form with the changes. **Desktop:** one card (max 720 px) with the settings and a second card with the devices.

**Built so far** (T-322, T-323; MEMORY D-354, D-379), as a basic page (§2.4): everything. No reminder is sent before T-321.

- **States of this device**, each with its own text: the browser has no push; iPhone or iPad in a normal tab (first add the app to the home screen, iOS 16.4 or later); messages are blocked (how to allow them again); push is not available (no public key, or `503`); on; off; on for an old key of the server (turn it on again). A button shows only when it can work.
- **Turn on:** the permission, then the device, then the switch of the account when it is off. When only the last step fails, the page says so, and the device stays on. When the server refuses the device, push is off again and an error shows.
- **Turn off** and **Remove:** without a question before, because turning on again is one click. Removing this device in the list turns it off here too.
- A change in another tab shows here without a reload. A device that was removed on another device turns off here.
- A logout ends push on this device. Another user who logs in here starts with push off (SECURITY §14a).

- "Save" sends only the changed fields. Without a change it sends nothing and says "Nothing was changed." Every stored day shows again and is never lost.
- Without a day, the error also says how to turn the reminders off. While the email is off, the days stay visible and can be changed.
- A read-only account can use the page (PRD B-09).
- The way to the page is the link card "Reminders" on S-09. The navigation has no item for it (§2.1).

### S-15 Subscription — `/subscription`

**Purpose:** PRD B-01–B-09. Stripe returns to this page after Checkout (API_DESIGN §4.8).

| Section | Content | API |
|---|---|---|
| Current plan | Plan name, trial or paid, status, renewal or end date (`current_period_end`), payment method type, price; cancel date when `canceled_at` is set | `GET /billing/subscription` |
| Usage | "x of y this month" Progress, `resets_on`; per authority when `limit_scope = per_authority` | same |
| Read-only | When `is_read_only`: what still works and what does not (B-09) | same |
| Plans | Cards from `GET /billing/plans`: price (`4,99 €` / month), letters per month, chat messages per letter; "Choose this plan" → `POST /billing/checkout-sessions` → Stripe | `409 subscription_already_active`, `409 plan_not_available` |
| Manage | "Manage payment and cancel" → `POST /billing/portal-sessions` → Stripe (B-05) | `409 no_billing_account` → hidden |
| Invoices | Table: number, date, amount, status, "PDF" (Stripe link, new tab) | `GET /billing/invoices` |

**Return from Stripe:** the subscription becomes active only through the webhook (ARCHITECTURE §7.6), so after the return the page polls `GET /billing/subscription` for a short time and shows "Checking your payment…" until the status changes (TASKS T-312; details §9 SC-O3).

**Built so far** (T-210, MEMORY D-327), as a basic page (§2.4): the sections "Current plan", "Usage" and "Read-only". "Plans", "Manage" and "Invoices" come with T-311 to T-313; until then no button and no text promises them.

- Current plan: name, trial or paid, status (a Badge with an icon and a word), date, price per month, payment method. The label of the date depends on the state: a trial "ends", an active plan "renews", a canceled but still active plan "ends", and `past_due` shows no date. An unknown status or payment type gets a neutral text. Without a subscription: "You have no active plan."
- Usage: used, limit, remaining and the reset date; the bar is full when more letters are used than the limit, and the remaining number is never below 0. With a limit per authority a list with the name, used and remaining, and an own text when no letter counts yet. A read-only account has no usage part.
- Read-only: the cause (a failed payment, or no active plan; never "your trial has ended"), what still works and what does not.
- States: a loading text, and an error with "Try again" that keeps its button while it runs; after a good answer the page title takes the focus.

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ (sidebar)            │  Subscription                                                         │
│                      ├───────────────────────────────────────┬───────────────────────────────┤
│                      │ ┌ Current plan ─────────────────────┐ │ ┌ This month ───────────────┐ │
│                      │ │ Free trial · ends 19.12.2026      │ │ │ 2 of 5 used  ▓▓▓▓░░░░░░   │ │
│                      │ │ Manage payment and cancel ↗       │ │ │ Resets 01.12.2026         │ │
│                      │ └───────────────────────────────────┘ │ └───────────────────────────┘ │
│                      ├───────────────────────────────────────┴───────────────────────────────┤
│                      │ Plans                                                                 │
│                      │ ┌ Monthly ──────────────────┐                                         │
│                      │ │ 4,99 € / month            │                                         │
│                      │ │ 15 letters · 20 messages  │                                         │
│                      │ │ [ Choose this plan ]      │                                         │
│                      │ └───────────────────────────┘                                         │
│                      │ Invoices                                                              │
│                      │ Number          Date        Amount   Status   PDF                     │
│                      │ A1B2C3D4-0001   19.12.2026  4,99 €   Paid     ↗                       │
└──────────────────────┴───────────────────────────────────────────────────────────────────────┘
```

---

## 6. Admin Screens

All admin screens use the admin shell (UI_DESIGN §7.3) with the "Admin" label. Admin screens **never show letter content, images, explanations, chat, previews or replies** (PRD AD-10). Every admin view and change is audit-logged by the backend (AD-13); the users and billing pages show a small note that viewing them is recorded.

Admin shell (desktop):

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ [logo]   [Admin]     │  Page title                                   [ + Main action ]       │
│  ▌Authorities        ├───────────────────────────────────────────────────────────────────────┤
│   Sources            │  Filters                                                              │
│   Plans              │  Table                                                                │
│   Usage              │                                                                       │
│   Users              │                                                                       │
│   Billing            │                                                                       │
│   MCP tokens         │                                                                       │
│   Audit log          │                                                                       │
│ ──────────────────── │                                                                       │
│  ← Back to the app   │                                                                       │
└──────────────────────┴───────────────────────────────────────────────────────────────────────┘
```

Create and edit forms open in a **Sheet** from the right on desktop and tablet, and in a full-screen Drawer on phones.

### S-16 Admin access gate — `/admin`

`/admin` redirects to `/admin/authorities`. The admin layout checks access with the first admin request (T-117, T-118):

| Response | UI |
|---|---|
| `403 forbidden` | `/dashboard` with a toast "No permission" |
| `403 mfa_required` | Page "Admin access needs 2FA" with the 2FA setup of S-13 (QR code, setup key, code); after a good code the admin page shows, and its title takes the focus (AD-12). A session that still waits for its 2FA code goes to the code step of S-03 instead |
| `403 admin_session_expired` | Alert "Admin session ended" ("8 hours have passed since your login …") with a "Log in again" button → `/login?next=<admin page>&reason=session_ended` |

Built in T-117 (MEMORY D-293), design-independent: `app/admin/layout.tsx` shows each admin page through UserRouteGuard (§1.1), then AdminRouteGuard. The role comes from `GET /me`: a user goes to `/dashboard` without an admin request. For an admin, `GET /api/v1/admin/authorities` is the first admin request; the page shows only after it succeeds. The 2FA page and the new login of the table above are built in T-118 (MEMORY D-300), also design-independent from Design System v1.1 parts; a session that falls back to `second_factor_required` on an open admin page goes to `/login?next=<page>` for its code; `403 forbidden` goes to `/dashboard`, and the toast waits (K-72). A logged-out visitor on `/admin` goes to `/login?next=/admin`, because the guards never render the redirect page. The look is S-16 v1.3 since T-449 (MEMORY D-324): the admin navigation (UI_DESIGN §7.3) is a rail with a visible "Admin" label, the links Authorities, Sources (since T-199), Users, Billing (since T-333), MCP tokens (since T-299), Audit log (since T-334) and a link back to `/dashboard`, above the page on phones and beside it from 768 px; the checks and "Log in again" show in one glass status sheet. The sidebar comes with the app shell (§2.1).

The check runs again when the window gets the focus. When an earlier check was good and only the new one fails (a `503`, a `429` or no connection), the page and the typed values stay. Every `401` and `403` closes the page as in the table, also with an earlier answer; so do a logout, another user, a session that waits for its 2FA code and an account that is no admin any more (MEMORY K-105, D-327).

### S-17 Authorities — `/admin/authorities`

**PRD:** AD-01. **API:** `GET/POST/PATCH /admin/authorities`.
Table: display name, active (Switch), indexed sources of total, updated. "+ New authority" → Sheet: display name, description, other names (tag input, at most 20), active. Errors: `409 authority_name_exists`, field limits API_DESIGN §1.12. No delete (deactivate only; a short text says why).

Built in T-119 (MEMORY D-301), design-independent from Design System v1.1 parts: a card list in place of the table (one card per authority with the status as plain text, other names, sources indexed of total and the updated date; Edit and Activate or Deactivate buttons on each card), a form on the page in place of the Sheet, a Checkbox for "Active" in place of the Switch, and one Input per other name with Remove and Add buttons in place of the tag input. Switch, Sheet, tag input and table come with the S-17 design. When the shown list could not be loaded again, a small alert with "Try again" shows above the list, or below an open form, which keeps its values and its focus (MEMORY K-105, D-327).

### S-18 Knowledge sources — `/admin/sources`

**PRD:** AD-02–AD-05. **API:** `GET /admin/knowledge-sources?authority_id=&indexing_status=`, single `GET` (poll while `pending` or `processing`), `POST` (text or URL), `POST …/pdf-uploads`, `PATCH`, `POST …/pdf-file`, `POST …/reindex`, `DELETE`; settings `GET/PATCH /admin/settings`.

- Settings card at the top: "Re-crawl URL sources every [30] days" (1–365) with "Save".
- Filters: authority (Select), status (pending, processing, indexed, failed).
- Table: title, type (PDF, text, URL), status badge, chunks, last indexed, next crawl, row actions (edit, re-index, delete).
- "+ Add source" → Sheet with a type switch (Toggle Group): PDF upload, text block, URL (`https://` only).
- A failed source shows its `error_code` text (`robots_disallowed`, `fetch_failed`, `no_text_layer`, `pdf_not_readable`, `malware_detected`, `empty_content`, `embedding_failed`, `internal_error`).
- Delete → `ConfirmDialog`: the source and all its knowledge are deleted forever.

**Built so far** (T-199 to T-201, MEMORY D-326, D-352), as a basic page (§2.4):

- A card for each source in place of the table: title, authority, type, status (a Badge with a word), error text, text chunks, last indexed, and for a URL the next crawl and the address as text. 20 sources per page with "Previous", "Page 1 of 3" and "Next".
- Filters: authority (also inactive ones, marked with a word) and status; the first value is "All". A new filter starts at page 1.
- States: loading, empty, empty with a filter, error with "Try again". A failed poll keeps the list below the error.
- The forms open in place of the list. "Add source": first the type (web page, text, PDF), then only its fields. "Edit": the title, and the address or the text. "Replace file": only for a PDF. Both change forms say that saving removes the old knowledge until the source is read again.
- Own texts: `409 invalid_state` (the typed values stay), `404 not_found` (the list is loaded again), and `unsupported_file_type` without pictures.
- What was not read (T-184): quiet lines at the end of a card, only when there is something to say: "3 of 12 PDF pages have no text." and "2 linked PDFs were skipped." (API: `empty_page_count`, `page_count`, `skipped_document_count`). `malware_detected` has its own text here, because the general text speaks about a letter.
- Settings card (T-201, MEMORY D-352) above "Add source": the number of days (1–365) with "Save", its own loading and error state with "Try again". The same number sends no request. After a save the source list loads again. It is hidden while a form is open.
- "Index again" in every card, without a question: the old content stays in the search. A status text says that the source waits; an error shows in the card, and `409 invalid_state` has its own text.
- "Delete" in every card and every status → `ConfirmDialog` with the name of the source. "Cancel" has the first focus; while the request runs, nothing closes the dialog; an error shows inside it. `404` is no error: the list loads again and the status text says that the source is gone. After a delete the focus goes to the page title.
- What the search uses (`searchable_until`, RAG §6.1): a line only for a source with a problem. A failed web page: until when the search still uses the old content. After that date, with every status: the search no longer uses it. A failed source without chunks: the search has nothing from it.
- When a new list takes away the card that has the focus, the focus goes to the page title (K-106).
- The Sheet, the Toggle Group and the table wait for the S-18 design.

```
┌──────────────────────┬───────────────────────────────────────────────────────────────────────┐
│ (admin sidebar)      │  Knowledge sources                                [ + Add source ]    │
│                      ├───────────────────────────────────────────────────────────────────────┤
│                      │ ┌ Re-crawl URL sources every [ 30 ] days   [ Save ] ────────────────┐ │
│                      │ └───────────────────────────────────────────────────────────────────┘ │
│                      │ Authority [ TK ▾ ]   Status [ All ▾ ]                                 │
│                      │ Title                 Type  Status         Chunks  Last indexed   ⋮   │
│                      │ Familienversicherung  URL   ✓ Indexed      14      19.11.2026     ⋮   │
│                      │ Beitragssätze         PDF   ⟳ Processing   –       –              ⋮   │
│                      │ Krankengeld           URL   (!) Failed:    –       –              ⋮   │
│                      │                             fetch failed                              │
│                      │                              ‹ 1 2 ›                                  │
└──────────────────────┴───────────────────────────────────────────────────────────────────────┘
```

### S-19 Plans — `/admin/plans`

**PRD:** AD-11. **API:** `GET/POST/PATCH /admin/plans`, `POST /admin/plans/{plan_id}/prices`.
Table: name, type (trial or paid), current price with Stripe sync status (`pending`, `synced`, `failed`), trial days, transaction limit and scope, chat limit, active. Edit Sheet (the type cannot change). "New price" is a separate action with the note "only for new subscribers" (AD-11); price history below. Errors: `409 active_trial_plan_exists`, `422 price_not_allowed_for_trial_plan`.

### S-20 Usage — `/admin/usage`

**PRD:** AD-06, AD-07. **API:** `GET /admin/statistics?from=&to=`, `GET /admin/transactions?authority_id=&from=&to=`.
Date range (default: this month). Stat cards in one row on desktop: user transaction tokens (input, output), ingestion tokens, fallback calls, unsupported-authority letters, letters with a user-changed authority. Tables: transactions per authority; tool calls per tool (calls, failed); MCP calls per token (partner, prefix, calls, query tokens). Transactions table below: number, authority (or "—"), status, input and output tokens, started, completed.

### S-21 Users — `/admin/users`

**PRD:** AD-08. **API:** `GET /admin/users?search=`.
Search by customer number or email (prefix). Table: customer number, email, name, account status, subscription status, transactions, downloads, created. Purged accounts show "—". No address, date of birth or letter data.

**Built so far** (T-333, MEMORY D-353), as a basic page (§2.4):

- A card for each account in place of the table, 20 per page. A missing email or name is "—" with the text "No value" for screen readers. The subscription uses the texts of S-15, and an account without one has "Never had one".
- One search field with the button "Search" and the Enter key, on its own card like the filters of S-22 and S-24, because its hint has too little contrast on the page background. Typing sends nothing. 2 to 254 characters after trimming, else an error at the field; an empty search shows all accounts. A new search starts at page 1. The text is never in the address, the title or the browser storage.
- A line under the title says that each load is written into the audit log. So the list loads only on opening, search, page change and "Try again": never on focus, on reconnect or by itself after an error.
- States: loading, empty, empty with a search, error with "Try again"; the old list stays while another one loads.
- When the admin leaves the page, the list and the typed text are removed.

### S-22 Billing — `/admin/billing`

**PRD:** AD-09. **API:** `GET /admin/invoices?invoice_status=&from=&to=`.
Filters: status, date range. Table: invoice number, customer number, amount, status, payment method **type only**, issued, paid.

**Built so far** (T-333, MEMORY D-353), as a basic page (§2.4), with the states and the loading rules of S-21:

- A card for each invoice. A draft has the title "Draft" and "—" for its dates.
- Filters: status, first day, last day. They apply together with "Apply filters"; "Clear filters" empties them and shows all. The days are text fields `DD.MM.YYYY`, and the hint says that the day is included. A wrong day, a day outside 01.01.2000 to 31.12.2100 or a last day before the first day is an error at the field, and nothing is sent. The period fields are one part, also for S-20 and S-24.

### S-23 MCP access tokens — `/admin/mcp-tokens`

**PRD:** AD-14, MC-05. **API:** `GET/POST /admin/mcp-access-tokens`, `POST /admin/mcp-access-tokens/{mcp_access_token_id}/revoke`.
Table: partner, prefix, expires, last used, valid or revoked badge, "Revoke". "+ New token" → Sheet (partner name, optional expiry date in the future) → **one-time result dialog**: the full token with a copy button and the warning "This token is never shown again"; the dialog closes only after the checkbox "I copied it" (T-299). Revoke → `ConfirmDialog`; `409 invalid_state` when already revoked.

**Built so far** (T-299, MEMORY D-354), as a basic page (§2.4), with the states and the loading rules of S-21:

- Cards instead of the table, with one state each: valid, expired or revoked. An expired token can be revoked too. Nothing can be deleted.
- The form stands on the page instead of in a Sheet: the partner and an optional last day. The day is included: the token ends at midnight in Berlin after it, and the card shows the same day again.
- The full token is only in the open dialog. It is gone after closing, after leaving the page and at the end of the session. Without the check mark, Escape and a click beside the dialog do nothing. When the browser refuses the copy, the token gets selected.
- When the answer to a new token is lost, the page says that a token may exist that nobody has seen, and loads the list again. It never sends the request again by itself.
- After `409` the page says that the token was already revoked, and loads the list again.

### S-24 Audit log — `/admin/audit-log`

**PRD:** AD-13. **API:** `GET /admin/audit-logs?admin_user_id=&target_table=&action_type=&from=&to=`.
Read-only table: time, admin customer number, action, table, target id, details (expandable, old → new). No edit or delete controls.

**Built so far** (T-334, MEMORY D-353), as a basic page (§2.4), with the states and the loading rules of S-21:

- A card for each entry with "table: action" as its title, the time in Berlin with seconds, the customer number of the admin and the row ID. A table without a text shows its raw name.
- "Details" opens and closes the changed fields, each with its old and its new value as plain text: yes and no, an empty text, an empty list and "—" for no value have their own form. An entry without details has no such button.
- Filters: action, table, first day, last day, as on S-22.
- "Only this admin" in each card shows only the entries of this admin. A line above the list then names the customer number, with "Show all admins". "Clear filters" removes this filter too.

---

## 7. Global Screens

### S-25 Not found / general error

- **404 / `not_found`:** "Page not found" and a button to Home (also for letters of other users, API_DESIGN §2.3). Built as `app/not-found.tsx` inside the root layout with the site header and footer (T-400, MEMORY D-235), with the look of S-25 v2.1 and the picture of a lost letter (T-447, MEMORY D-324). "Go to the start page" goes to `/dashboard` when the session is known as logged in, else to `/login`. The two parts below are still open.
- **Unexpected error:** "Something went wrong", retry and Home; the error goes to Sentry without personal data (SECURITY §15).
- **Offline:** banner "No internet connection" (no offline content, API_DESIGN §1.3).

### S-26 Account deleted — `/account-deleted`

**Purpose:** confirm the account deletion (PRD H-05, TASKS T-350). Public page (the user is logged out). Content: the account is deleted; all letters and files are removed; invoices and transaction records stay, and email, name and date of birth stay only for a limited time: 90 days without an invoice, otherwise until the end of the 8th year after the year of the newest invoice (PRD H-05; the text names both periods); the account can be reactivated with the same email until then, without a new free trial (PRD A-10, link to S-07); link to the landing page.

## 8. Responsive Summary

| Screen | Desktop (≥ 1024) | Tablet (768–1023) | Phone (< 768) |
|---|---|---|---|
| App shell | Horizontal bar under the header (planned: sidebar 256 px) | The same bar (planned: icon rail 80 px) | Bottom bar (planned: with a top bar) |
| Auth pages | Two columns | Form only, centered | Form only |
| Home | Two cards side by side, tables | Two cards side by side, lists | One column, cards |
| Upload | Drop zone and page list side by side | One column, drop zone and camera | Camera and file buttons, sticky send |
| Letter history | Table | Table, fewer columns | Cards |
| Explanation | Main column and side column (≥ 1280) | One column | One column |
| Reply | Preview left, chat right (sticky) | Chat under the preview | Switch "Preview / Chat" |
| Profile | Section navigation and cards | Cards | Cards |
| Admin tables | Tables, Sheets for forms | Tables (horizontal scroll inside the table only) | Stacked cards, Drawers for forms |

## 9. Open Points

| # | Question | Affects |
|---|---|---|
| SC-O1 | The landing page (S-01) and the "account deleted" page (S-26) are not PRD features yet | PRD §6 |
| SC-O2 | Home needs the nearest deadline and the letters with an open reply. `GET /letters` has no sort or filter by deadline or reply state; either add query parameters (for example `sort=effective_deadline`, `reply_open=true`) or use only the first page | API_DESIGN §4.5 |
| SC-O3 | Return from Stripe: how the page knows it is a return (the success and cancel URLs both point to `/subscription`), how long it polls, and what it shows when the webhook is late | API_DESIGN §4.8, TASKS T-312 |
| SC-O4 | Partly solved: the routes are named in ARCHITECTURE §6 (0.48). Still open: where the 2FA set-up lives (Profile → Security is proposed). | ARCHITECTURE §6 |
| SC-O5 | Language of the legal pages (German only, or German with a reading aid) — lawyer decision | S-02, TASKS T-380 |
| SC-O6 | **Decided 2026-12-01:** the draft PDF preview and the original page view stay in an embedded frame (ARCHITECTURE §3.2, SECURITY §7). Download responses shown inline get `frame-ancestors` with the frontend origin instead of `'none'`; every other API response keeps `frame-ancestors 'none'`. The frontend CSP allows the API origin as a frame source. On phones a "open in a new tab" link is added as a fallback, because some phone browsers show PDFs in frames badly **(verify in T-273)** | SECURITY §7, §12; MEMORY D-111 and the new decision; TASKS T-140, T-273, T-370 |

## 10. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-22 | 0.1 | First draft (not added to the repository): screen map, redirect rules, app shell, all screens with phone-first wireframes, open points |
| 2026-12-01 | 0.2 | Desktop-first wireframes for every main screen with tablet and phone rules; phone-friendly upload screen with camera buttons; task numbers per screen; new screen S-26 "Account deleted" (T-350); reply tab with a sticky chat panel on desktop; responsive summary; labels in English; aligned with the documents as of M02 |
| 2026-12-01 | 0.3 | §9 SC-O4 partly solved: the routes are named in ARCHITECTURE §6 (0.48); the 2FA set-up place is still open; §1 note on routes updated; §9 SC-O1: route part removed (routes are in ARCHITECTURE §6), only the PRD feature question stays open |
| 2026-12-01 | 0.4 | S-01 top bar: the language switch is `LanguageSwitch` (Dropdown Menu), not a Toggle Group (T-050, MEMORY D-140) |
| 2026-12-03 | 0.5 | S-06: the new password is sent to `POST /me/password`; S-13: "Change password" goes through the backend (T-070, MEMORY D-170) |
| 2026-12-11 | 0.6 | S-05: `422 validation_failed` for a code that is not exactly 6 digits, with a field message (T-086, MEMORY D-190) |
| 2026-12-15 | 0.7 | S-04: 409 alerts with links and focus; `password_rejected` text without naming the leaked-password list; email kept in memory, not in browser storage (T-098, MEMORY D-231) |
| 2026-12-15 | 0.8 | S-05: one numeric code field instead of Input OTP, 60 s resend wait, neutral resend notice, success alert with a link to S-03 (T-099, MEMORY D-232) |
| 2026-12-15 | 0.9 | S-03: rule for the `next` path, every Supabase refusal gets the general message, a failed `GET /me` ends the session (T-100, MEMORY D-233) |
| 2026-12-16 | 0.10 | §2.3: a `401` signs out this browser and leads to `/login?next=…&reason=session_ended` with an info alert; the Logout button leads to `/login` without `next` (T-101, MEMORY D-234) |
| 2026-12-16 | 0.11 | S-25: the 404 part is built (`app/not-found.tsx`, link to `/`); §1 task number for S-25 (T-400, MEMORY D-235) |
| 2026-12-16 | 0.12 | S-06: three states, reset link with a token hash, session end after the new password (T-102, MEMORY D-236); S-03: "Password changed" info |
| 2026-12-16 | 0.13 | §1.1: built as a client guard in `app/(user)/layout.tsx`, `next` only when never logged in on the page, `active` away from `/complete-profile`, first-status rule for `/`, `/login`, `/register`, `account_deleted` from every page; S-08, S-09: minimal pages (T-104, MEMORY D-237) |
| 2026-12-17 | 0.14 | S-08: the form is built; the trial message waits for T-209 (T-105, MEMORY D-238, K-66) |
| 2026-12-17 | 0.15 | S-13: Account and Personal data cards built (T-106, MEMORY D-240, K-67) |
| 2026-12-18 | 0.16 | S-09: "My authorities" with cases, contact history and "Write a new letter"; S-12a: header box with Confirm, Edit and earlier versions, translation with bold reference numbers, letter chat; S-12b: recipient and references from the header, `header_not_confirmed`, composed letters; S-08 and S-13: reference numbers removed (MEMORY D-250–D-256) |
| 2026-12-18 | 0.17 | Header: pointer to DESIGN_HANDOFF §6, the design status of each screen (MEMORY D-241) |
| 2026-12-18 | 0.18 | S-13: Security card with the password change built (T-392, MEMORY D-242) |
| 2026-12-18 | 0.19 | Component list: toasts use Base UI Toast, no Sonner (T-424, MEMORY D-245) |
| 2026-12-19 | 0.20 | Component list: `ErrorSummary`, `LoadingText`, `MidnightPanel` added (T-425, MEMORY D-248) |
| 2026-12-19 | 0.21 | Auth screens: one floating card with the MidnightPanel info panel (T-430, MEMORY D-290) |
| 2026-12-19 | 0.22 | S-03: 2FA code step built; S-13: 2FA on and off in the Security card, password change with a code; "verify" marks removed (T-108, MEMORY D-292) |
| 2026-12-19 | 0.23 | S-16: admin layout with access check and admin navigation built design-independent (T-117, MEMORY D-293) |
| 2026-12-20 | 0.24 | MEMORY D-294: notes "superseded by Design System v2.1, built today" for the sidebar colours (§2.1), `MidnightPanel` (§2.2) and the auth layout (§4) |
| 2026-12-20 | 0.25 | S-16: admin 2FA page and new login after 8 hours built design-independent; the `mfa_required` and `admin_session_expired` rows follow the build (T-118, MEMORY D-300) |
| 2026-12-20 | 0.26 | S-17: authorities page built design-independent from Design System v1.1 parts; Switch, Sheet, tag input and table come with the S-17 design (T-119, MEMORY D-301) |
| 2026-12-21 | 0.27 | §4 auth screens: the auth frame of S-03 v2.1 without the info panel, and the S-03 wireframe with the accent words, numbered points, orbit rings, glass card and the legal links under the card (T-440, MEMORY D-312); §2.2: `MidnightPanel` removed |
| 2026-12-21 | 0.28 | §4 auth screens: S-04 puts the last word of its title in the italic accent (T-441, MEMORY D-313) |
| 2026-12-22 | 0.29 | S-08: the layout uses the full content width instead of a single centered card of at most 640 px; it comes in T-444 (MEMORY D-316) |
| 2026-12-22 | 0.30 | New §2.4 Basic pages for pages without an approved design; S-12: the developer approves a sketch of the arrangement before the build (MEMORY D-320) |
| 2026-12-22 | 0.31 | §4: the legal links are in the site footer of every page, and the aurora field lies behind the page (TASKS T-454, T-451, MEMORY D-321) |
| 2026-12-22 | 0.32 | S-08: layout, "Built so far" and wireframe follow S-08 v1.3 (page head, one card, three address fields in one row); S-09: "Built so far" with the link card to S-13 (TASKS T-444, T-445, MEMORY D-322) |
| 2026-12-22 | 0.33 | S-13: layout, "Built so far" and wireframe follow S-13 v2.3 (page head, one sheet with three sections, the password form follows the 2FA state) (TASKS T-446, T-456, MEMORY D-323) |
| 2026-12-23 | 0.34 | S-16: the look follows S-16 v1.3 (navigation rail, status sheet); S-25: the 404 page follows S-25 v2.1, its link goes to `/dashboard` or `/login` (TASKS T-449, T-447, MEMORY D-324) |
| 2026-12-23 | 0.35 | S-06: a user with 2FA enters the code before the new password; S-03: the way to the login page after `403 mfa_required` (TASKS T-432, MEMORY D-211) |
| 2026-12-24 | 0.36 | S-16: the navigation has the link "Sources"; S-18: "Built so far" with the list and the three forms (TASKS T-199, T-200, MEMORY D-326) |
| 2026-12-25 | 0.37 | S-15: "Built so far" with plan, usage and read-only part; S-08, S-09: message after the profile completion and usage card; §2.2: rule of `ReadOnlyBanner`; §1, §2.1: tasks T-459 (landing page) and T-458 (navigation); S-16, S-17: a failed reload keeps the open page (TASKS T-210, T-211, MEMORY K-66, K-105, D-327) |
| 2026-12-25 | 0.38 | §2.1: the user-area navigation as built, a horizontal bar and a bottom bar; the sidebar waits for the final design round; §1.1, §8, S-08: the same; new §2.5: document titles (TASKS T-458, MEMORY D-328) |
| 2026-12-25 | 0.39 | S-10: "Built so far" with the file list, the sending, the unknown result and the errors; §2.1: item "New letter" (TASKS T-237, T-239, MEMORY D-329) |
| 2026-12-26 | 0.40 | S-10: rotate, cut, replace and dragging, the failed drawing; S-11 as built: cards on every width in place of the table, pages in the address, deadline texts; §2.1: item "Letters"; §1: S-09 with T-462 (TASKS T-238, T-240, MEMORY D-350) |
| 2026-12-26 | 0.41 | §2.3: what the pages show while a logout ends, and where they lead (TASKS T-463, MEMORY D-351) |
| 2026-12-26 | 0.42 | S-10: one key for one list of files, and the look for the letter with this key (TASKS T-461, MEMORY D-227) |
| 2026-12-26 | 0.43 | S-18: two more error texts, and quiet lines for pages without text and skipped PDFs (TASKS T-184, MEMORY D-330) |
| 2026-12-26 | 0.44 | S-18: the settings card, "Index again", "Delete" and what the search uses; nothing is open for T-201 (TASKS T-201, MEMORY D-352) |
| 2026-12-28 | 0.45 | S-21, S-22, S-24: "Built so far" as basic pages; S-16: the navigation has the links "Users", "Billing" and "Audit log" (TASKS T-333, T-334, MEMORY D-353) |
| 2026-12-29 | 0.46 | S-23, S-14: "Built so far" as basic pages; S-14: one form with "Save" instead of a save at each switch, push with T-323; S-09: link card "Reminders"; §2.1: no navigation item for S-14; S-16: the navigation has the link "MCP tokens" (TASKS T-299, T-322, MEMORY D-354) |
| 2026-12-29 | 0.47 | S-13: an export has one or more parts, each with its own download button (TASKS T-339 – T-341, MEMORY D-371) |
| 2026-12-29 | 0.48 | S-13: "Built so far" with the section "My data", button "Prepare my data", errors, wireframe (TASKS T-351, MEMORY D-372) |
| 2026-12-30 | 0.49 | §1.1: every end of a session leads to `/login` with one page load; §2.3: a logout acts at once, running changes before the way to the 2FA code, `reason=change_unconfirmed`; S-03: where this info shows, and an error of "Cancel" (TASKS T-464, MEMORY D-355). The header had stayed at 0.47 |
| 2026-12-30 | 0.50 | §1.1: a stored session that cannot be refreshed now shows an error with "Try again" in place of `/login`; §2.3: what the user sees when Supabase Auth gives no answer (TASKS T-467, MEMORY D-356) |
| 2026-12-30 | 0.51 | S-14: the push checkbox, the card "Push on your devices" with its states, and the list of devices (TASKS T-323, MEMORY D-379) |
| 2026-12-31 | 0.52 | S-26: the two periods for email, name and date of birth (TASKS T-344, MEMORY D-381) |
| 2026-12-31 | 0.53 | S-09: "My authorities" built as a basic part, with its states (TASKS T-421, MEMORY D-357); S-12a: the drawing uses an example address |
