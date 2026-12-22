# S-16 Admin access gate v1.3

- **Version:** S-16 v1.3 (approved 21.12.2026; replaces v1.2, v1.1 and v1.0)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0, S-13 v2.2 (wide user page), S-05 v1.2 (code field), S-08 v1.2 (user check), S-04 v2.1 (fields with show / hide)
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.
- The technical facts (routes, keys, texts, states, focus) are those of DESIGN_HANDOFF §7.13 (TASKS T-117, T-118; MEMORY D-293, D-300), as the developer sent them on 21.12.2026.

## 2. Layout and components

### 2.1 Page and checks

- Every admin page uses the wide user page of S-13 v2.2: the logged-in site header on the aurora field, content at most 1180 px wide.
- Two checks run first, in this order:
  1. **User check** (DESIGN_HANDOFF §7.8): loading text with spinner; on error the error alert with Try again. The same as S-08 and S-13.
  2. **Admin check:** see 2.3.
- While a check runs, there is no navigation yet. Loading texts, alerts and their buttons sit in one **status sheet** (`status-sheet`, own): a glass card over the full content width (at most 1180 px, as S-13 and S-08), padding 24 px, 32 px from 768 px, 40 px from 1024 px, at least 280 px high, its content in the middle of that height, 20 px between its parts. No part of S-16 uses a narrow centred column.
- `/admin` has no content of its own. It opens `/admin/authorities`.

### 2.2 Admin layout (after both checks)

- **Grid** (`admin-grid`):
  - below 768 px: one column, the navigation above the admin page, 24 px between them;
  - from 768 px: the navigation is a 248 px column on the left, the page fills the rest, gap 32 px;
  - from 1024 px: gap 40 px.
- There is no menu button and no drawer. The navigation is always fully visible.
- **Navigation rail** (`admin-rail`, own): a `<nav>` landmark with `aria-label` = `adminNavigation.navigationLabel`.
  - Glass card: `--card-glass`, inner 1 px `--border`, `--shadow-float`, 14 px corners, blur 18 px; padding 12 px on top, 10 px on the sides and the bottom.
  - On top, a 2 px line in the brand gradient (`--brand-indigo` → `--brand-sky` → `--brand-amber`), decorative.
  - From 768 px the rail is sticky, 24 px from the top of the viewport.
  - **Contents, in order:**
    1. **Admin badge** (`admin-badge`; shadcn Badge, own variant info): `adminNavigation.adminLabel` with the `info` icon (12 px). As the Design System v2.2 status chip: 24 px high, 8 px corners, inner 1 px `--border-strong`, 12 px text at weight 400 (Bengali line height 20 px), text and icon in `--info`.
    2. **List of admin pages** (`admin-list`, a `ul` with `role="list"`). Built today: only `/admin/authorities` with `adminNavigation.authoritiesLink`.
       - One column at every width. 2 px between links.
    3. **Link back** (`admin-back`): `adminNavigation.userAreaLink` to `/dashboard`, with the `arrow-left` icon. A 1 px `--border` line sits 6 px above it.
- **Navigation link** (`admin-link`, as the Design System v2.2 navigation link). Later admin pages add their links when they are built; their texts, keys and icons come from the developer.
  - 36 px (44 px on touch), 8 px corners, padding 0 12 px, 10 px between icon and text.
  - Text 14 / 20 px (Bengali 14 / 23 px), weight 400, `--muted-foreground`. The label wraps when it is too long; it is never cut. A label on two lines gets 6 px above and below.
  - Icon 15 px in `--subtle-foreground` (decorative, `aria-hidden`). Icons are not built today; they come with this design: `building` for Authorities and `arrow-left` for the link back (lucide-react 1.91.0).
  - **States:**
    - hover: `--accent` fill, text and icon `--foreground`;
    - focus: 2 px `--ring` inside the link (offset −2 px), text `--foreground`;
    - pressed: `--foreground` 10 % fill, `--foreground` text, scale .98 (no scale with reduce motion);
    - open page: `aria-current="page"`, `--primary` 16 % fill, `--foreground` text at weight 500, icon in `--accent-text`, and a straight 2 px `--accent-text` bar on the left, 8 px from the top and the bottom, 2 px corners.
  - Colour changes take 150 ms with `--ease-standard`.
- **Admin page:** the right column (below the rail on phones). S-17 and every later admin page bring their own design. The dashed box in `design.html` only marks the place (preview only, not built).

### 2.3 Admin check states

- **Loading:** `adminRouteGuard.loadingText`, then the spinner (`loader-circle`, 16 px, `--accent-text`) in a `role="status"` line, 14 px `--muted-foreground`.
- **No access** (not an admin, or the API answer `forbidden`): the app goes straight to `/dashboard`, replacing the history entry. No layout.
- **Error:**
  - Error alert: title `adminRouteGuard.errorTitle`, text `errors.<code>` (the design shows the text of `errors.network_error`).
  - Then the primary button `adminRouteGuard.retryButton` with the `rotate-cw` icon: Button `default`, size `lg` (44 px), full width below 768 px, auto width from 768 px.
  - `role="alert"`; the focus does not move.
- **Session ended or account deleted:** the login page with its own info message (S-03). No layout here.
- **Login waiting for its 2FA code:** the app goes to `/login`, which shows the 2FA step (S-03), then comes back. No layout here.

### 2.4 2FA gate (the API says `mfa_required`)

- **Full content width** (own TwoFactorGate): the head, then the 2FA settings card, 32 px between them; both as wide as the header row (at most 1180 px), as S-13 and S-08.
- **Head** (the same head as S-13 and S-08, with the 2FA mark in place of the avatar): the mark beside one column of title and text; the head wraps on narrow screens, gap 20 px (24 px from 768 px).
  - **Mark** (`gate-mark gate-mark-lg`, decorative, `aria-hidden`): 72 px tile, 104 px from 768 px (the size of the S-13 avatar), 14 px corners (`--radius-card`), the `shield-check` icon (34 px) in `--background` on a gradient from `--brand-indigo` to `--brand-sky` (140°). Ring 5 px `--background` at 60 %, glow 36 px `--brand-indigo` at 45 %.
  - `adminRouteGuard.twoFactorSetupTitle` is the page `h1` (`text-display`, as the S-13 and S-08 titles). The last word is the accent word: "2FA" in English, "লাগে" in Bengali.
  - `adminRouteGuard.twoFactorSetupText` as the lead text (`text-lead`, weight 300, `--muted-foreground`), at most 720 px wide, 8 px under the title.
- **2FA settings** (own TwoFactorSettings, the 2FA settings of the profile page S-13): one glass card over the full content width, padding 24 px (32 px from 768 px, 40 px from 1024 px), 20 px between its parts.
  - Title row: an icon tile (`tf-icon`, decorative: 36 px, 10 px corners, `--primary` 14 % fill, `shield-check` 18 px in `--accent-text`), then `profile.twoFactorTitle` as `h2` (`text-h2`), with `id` for `aria-labelledby` of the section.
  - Under the content: one `role="status"` region that is always in the page (see "Status text").
- **States of the 2FA settings, in order:**
  1. **Loading:** `profile.twoFactorLoadingText` with the spinner, as the loading text above.
  2. **Load error:** error alert with `profile.twoFactorErrorTitle` and `errors.<code>`.
  3. **2FA off:**
     - text `profile.twoFactorOffText` (14 / 22 px, Bengali 14 / 23 px, `--muted-foreground`);
     - the outline button `profile.turnOnTwoFactorButton` with the `shield-check` icon (size default, 36 px; 44 px on touch).
     - **Setup starts:** the button is disabled with `aria-busy="true"` and shows the spinner after its text in place of the icon.
  4. **Setup:**
     - text `profile.twoFactorSetupText`;
     - **Setup grid** (`setup-grid`): the QR tile, then the form. Stacked below 768 px; from 768 px side by side (QR tile at its own width, the form fills the rest), gap 32 px (40 px from 1024 px).
     - **Setup form** (`setup-form`): one column, 16 px between its parts, below 1024 px. From 1024 px the setup key and the code field sit side by side (1 : 1, 24 px apart) on three subgrid rows (label, input, messages), so the two inputs stay on one line; the 6 px between label, input and messages are margins (Design System v2.3), 20 px under the fields; Confirm code and Cancel sit under both.
     - **QR tile** (`qr-tile`): the QR code image of the API, 192 × 192 px, with `alt` = `profile.twoFactorQrCodeAlt`. Always on white (`#FFFFFF`) in both themes, so every app can scan it: padding 12 px, 14 px corners, a 1 px `--border` ring and a soft shadow.
     - **Field "setup key":** label `profile.twoFactorSecretLabel`, hint `profile.twoFactorSecretHint`.
       - Read-only input (`readonly`, `autocomplete="off"`), hidden like a password by default, value in Geist Mono 400 with 0.06 em letter spacing (`secret-input`).
       - The eye button inside the field (shadcn Button `ghost`, size `icon-sm`, 32 px; 44 px on touch) as in S-04: `aria-pressed`, `aria-controls`, and the screen reader name `profile.showTwoFactorSecret` or `profile.hideTwoFactorSecret`.
     - **Field "code":** label `profile.twoFactorCodeLabel`, hint `profile.twoFactorCodeHint`.
       - The code field of S-05 v1.2: at most 200 px, Geist Mono 18 px at weight 400, 0.4 em letter spacing.
       - `inputmode="numeric"`, `pattern="[0-9]*"`, `maxlength="6"`, `autocomplete="one-time-code"`.
     - **Buttons:** `profile.confirmTwoFactorButton` (Button `default`, size `default`, 36 px; 44 px on touch; type submit) and `profile.cancelButton` (Button `outline`, 36 px). Stacked and full width on phones, side by side from 768 px.
     - **Checking the code:** Confirm shows the spinner after its text, `aria-busy="true"`; Confirm and Cancel are disabled.
  5. **Status text:** `profile.twoFactorTurnedOnText` with the `circle-check` icon (15 px) in `--success`, 13 px. It goes into the status region. In the gate the admin page replaces the setup after a good code, so the gate does not show this text; it is for the profile page S-13.
- **Validation:**
  - The code must be exactly 6 digits, checked when the field loses focus and on submit: `fieldErrors.six_digits_required`.
  - A wrong or expired code: `fieldErrors.second_factor_code_wrong`.
  - Field errors show under the field (error first, then the hint) and in the error summary at the top of the card's content (title `*.errorSummaryTitle` of §7.3: "Please fix the following:"; the handoff does not name the key prefix for the 2FA settings; one link to the code field).
  - Other errors: the error alert `profile.twoFactorErrorTitle` with `errors.rate_limited`, `errors.network_error` or `errors.service_unavailable`, at the top of the card's content.
- **Invalid field with keyboard focus** (Design System v2.2): 2 px `--destructive` border plus the 4 px focus halo (`--accent-text` 22 %).

### 2.5 Admin session ended (the API says `admin_session_expired`)

- The status sheet of §2.1 over the full content width.
- **Expired row** (`expired-row`, own): below 768 px the mark, then the alert and the button; from 768 px the mark on the left and the alert with the button beside it, 24 px apart.
- **Mark** (`gate-mark gate-mark-amber`, decorative, `aria-hidden`): 56 px, 14 px corners, with the `clock` icon (26 px) on a gradient from `--brand-amber` to `--brand-indigo`.
- Error alert: title `adminRouteGuard.sessionExpiredTitle`, text `adminRouteGuard.sessionExpiredText`.
- Then the primary button `adminRouteGuard.logInAgainButton` with the `log-in` icon: Button `default`, size `lg` (44 px), full width below 768 px.
  - While the app logs out: spinner in place of the icon, `aria-busy="true"`, disabled; then the login page opens.
  - If the logout fails, the button works again. No message.
- `role="alert"`; the focus does not move. There are no fields here.

### 2.6 Shared parts

- Buttons, alerts, error summary, fields and the spinner are those of S-03 to S-13 on Design System v2.2.
  - Primary button: gradient, pressed flat `--primary` and scale .98, hover lift, focus ring.
  - Secondary button (Try again of the user check, size `sm`, 32 px; 44 px on touch): the Design System secondary, `--secondary` with `--secondary-foreground`, hover `--secondary-strong`, pressed `--secondary-pressed` and scale .98.
  - Outline button: hover `--card-glass`, pressed `--foreground` 10 %, disabled `--disabled-foreground`.
- **Text sizes:** all 13 px texts use the `text-small` token (English 13 / 18 px, Bengali 13 / 21 px). Titles, lead and body use the built Bengali type scale; no Bengali text has a line height below 1.6.
- Every labelled layout in `design.html` has its own ids (suffix `-fN`), so every label and summary link works.

## 3. Focus behaviour

- **Focus order, admin layout:** site header (Log out, language switch, theme switch), the admin page links in list order, the link back, then the admin page.
- **Focus order, 2FA gate:** site header; Turn on 2FA; in the setup: the alert or error summary (when shown), the setup key's eye button, the code field, Confirm code, Cancel.
- **Turn on 2FA:** the setup opens and the focus goes to the code field.
- **Failed submit:** the error summary takes the focus; its link moves the focus to the code field.
- **Cancel:** the setup closes and the focus goes back to Turn on 2FA.
- **Good code:** the admin page replaces the setup; the focus goes to the page `h1`.
- **Admin check error, other 2FA errors, admin session ended:** `role="alert"`; the focus does not move.

## 4. Text keys

- **Used (DESIGN_HANDOFF §7.13, §7.3, §7.8):** `adminNavigation.navigationLabel`, `adminNavigation.adminLabel`, `adminNavigation.authoritiesLink`, `adminNavigation.userAreaLink`, `adminRouteGuard.loadingText`, `adminRouteGuard.errorTitle`, `adminRouteGuard.retryButton`, `adminRouteGuard.twoFactorSetupTitle`, `adminRouteGuard.twoFactorSetupText`, `adminRouteGuard.sessionExpiredTitle`, `adminRouteGuard.sessionExpiredText`, `adminRouteGuard.logInAgainButton`, `profile.twoFactor*` (title, loading, error title, off text, setup text, QR alt, secret label, secret hint, show / hide secret, code label, code hint, turned on), `profile.turnOnTwoFactorButton`, `profile.confirmTwoFactorButton`, `profile.cancelButton`, `fieldErrors.six_digits_required`, `fieldErrors.second_factor_code_wrong`, `userRouteGuard.loadingText` and the user check error of §7.8.
- **Error texts:** the alerts show the real texts of `errors.network_error`, `errors.rate_limited` and `errors.service_unavailable` (DESIGN_HANDOFF §7.14).

## 5. Tokens, rules and contrast

- **Tokens:** none beyond site-header v2.1 and Design System v2.2 (incl. the brand tokens).
- **New `@utility` rules** (in addition to S-03 to S-13):
  - `admin-grid`: the layout grid;
  - `admin-rail`: the navigation rail;
  - `admin-badge`: the Admin badge;
  - `admin-list`: the link list;
  - `admin-link`, `admin-link-label`, `admin-back`, and the frame classes `admin-link-hover`, `admin-link-focus`, `admin-link-pressed` (preview only);
  - `admin-slot`: the place of the admin page (preview only, not built);
  - `gate-mark`, `gate-mark-amber`: the decorative marks;
  - `tf-icon`: the icon tile beside the 2FA title;
  - `setup-grid`, `setup-form`, `qr-tile`, `secret-input`: the 2FA setup;
  - `status-sheet`, `expired-row`, `gate-mark-lg`: the full-width checks, the session end and the large mark of the head (v1.3).

Contrast of every text and UI pair on this page (light / dark; glass over the page colour, without the aurora glows). All pass AA:

| Pair | Light | Dark |
|---|---|---|
| Titles: `--foreground` on `--background` / on `--glass` | 17.3 / 18.3 | 15.5 / 15.1 |
| Lead and body text: `--muted-foreground` on `--background` / on `--glass` | 7.1 / 7.5 | 8.1 / 7.9 |
| Hints: `--subtle-foreground` on `--glass` | 5.8 | 5.7 |
| Nav link at rest: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Nav link hover: `--foreground` on `--accent` | 15.3 | 12.1 |
| Nav link pressed: `--foreground` on `--foreground` 10 % | 14.9 | 11.7 |
| Open page: `--foreground` on `--primary` 16 % | 14.1 | 11.6 |
| Open page icon and bar: `--accent-text` on `--primary` 16 % (non-text 3:1) | 5.9 | 6.7 |
| Nav icons at rest: `--subtle-foreground` on `--glass` (decorative) | 5.8 | 5.7 |
| Focus ring: `--ring` on `--glass` (non-text 3:1) | 7.7 | 8.7 |
| Admin badge: `--info` on `--glass` | 9.7 | 8.9 |
| 2FA title icon: `--accent-text` on `--primary` 14 % (decorative) | 6.2 | 7.0 |
| Typed text and setup key: `--foreground` on `--input-background` | 18.7 | 13.6 |
| Input border: `--input` on `--glass` (non-text 3:1) | 4.1 | 3.8 |
| Field errors: `--destructive` on `--glass` | 6.4 | 7.6 |
| QR code: `#0B1220` on `#FFFFFF` (both themes) | 18.7 | 18.7 |
| Primary button: `--primary-foreground` on `--primary` / on `--primary-highlight` | 7.9 / 9.9 | 6.8 / 10.1 |
| Secondary button (Try again of the user check): `--secondary-foreground` on `--secondary` / `--secondary-strong` / `--secondary-pressed` | 8.4 / 7.3 / 6.4 | 11.5 / 9.9 / 8.4 |
| Outline button: `--foreground` at rest / hover / pressed | 18.3 / 18.6 / 14.9 | 15.1 / 13.6 / 11.7 |
| Error alert and summary: `--destructive` / `--muted-foreground` on `--destructive` 10 % | 5.4 / 6.4 | 6.6 / 6.8 |
| Success status text: `--success` on `--glass` | 5.6 | 9.0 |

- **Decorative marks** (hidden from screen readers): the icon in `--background` on the gradient is 7.3 (indigo) to 3.8 (sky) in light and 6.8 to 8.4 in dark; the amber mark is 4.6 / 10.2 at the amber end.
- **Preview box** of the admin page: `--subtle-foreground` on `--background` 5.5 / 5.9 (preview only).

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Layouts in `design.html`

38 layouts, in both themes and both languages, plus a live preview (Turn on 2FA, show the key, enter a code: `000000` = wrong code, any other 6 digits = good, Cancel):

- checks: user check loading and error; admin check loading, error (2), Try again hover, focus, pressed;
- admin layout (2); navigation states: hover on the link back with focus on the open page, pressed on the link back, focus on the link back;
- 2FA gate: loading, load error, 2FA off (2), setup starts, setup (2), setup key shown, failed submit, wrong code, invalid code with focus, checking the code, other error, good code, hover Turn on 2FA, focus Cancel with hover Confirm, after Cancel, pressed Confirm with code field hover, pressed Turn on 2FA;
- admin session ended (2), logging out, Log in again hover, focus, pressed.

Layouts without an `h1` (checks, admin layout, session ended) have none in the app either; the admin page brings its own `h1`.

## 8. Changes

### v1.2 → v1.3

- Full width (the rule of 21.12.2026: every page after the login uses the full content width): no narrow centred column is left.
  - The checks (loading and error) and the session end sit in a glass status sheet over the full content width (v1.2: a centred column of 560 px).
  - The 2FA gate uses the full content width (v1.2: a column of 760 px). Its head is the S-13 head: the 2FA mark at the avatar size (72 / 104 px) beside the title in `text-display` (v1.2: 56 px mark above a `text-h1` title).
  - From 1024 px the setup key and the code field sit side by side under one subgrid, with Confirm code and Cancel under both.
  - The session end: the clock mark beside the alert and the button from 768 px.
- The admin layout, the navigation, every state and every text stay as in v1.2.
- §7 counts 38 layouts (the specs of v1.1 and v1.2 said 37; the list was right, the number was wrong).

### v1.1 → v1.2

- Built on Design System v2.3 (modal menus; no change to this page's look).
- As decided for S-05 v1.2 on 21.12.2026: "Try again" of the user check is the Design System secondary button (`--secondary`, `--secondary-foreground`, hover `--secondary-strong`, pressed `--secondary-pressed` with scale .98), not the page tint `--primary` 14 %; the code and the setup key use Geist Mono 400.
- Every error alert shows the real text of its `errors.*` key (DESIGN_HANDOFF §7.14), not the key: `errors.network_error`, `errors.rate_limited`, `errors.service_unavailable`.

### Earlier: Changes from the previous version

### v1.0 → v1.1

- Only the built admin pages are in the navigation: Authorities and the link back. The links of the planned pages (S-18 to S-24), with their proposed keys, texts and icons, are removed; their links come from the developer when those pages are built.
- The four layouts with all planned pages are replaced by three layouts of the navigation states on the built links (hover, focus, pressed on the link back; focus on the open page).
- The link list has one column at every width (v1.0: 2 columns below 768 px).
- The 2FA and clock marks have 14 px corners (`--radius-card`); v1.0 used 16 px, which is not a Design System token.
- Nothing else changed.



- **v1.0:** the first design of S-16. It replaces the design-independent build of TASKS T-117 and T-118 (Design System v1.1 parts).
- **Compared with the build (DESIGN_HANDOFF §7.13):**
  - the navigation becomes a glass rail with a brand line, 248 px wide from 768 px (built: 224 px);
  - icons for the links (not built);
  - the Admin badge as the Design System v2.2 info chip;
  - the 2FA gate gets a decorative mark and its settings in a glass card, with the QR code beside the fields from 768 px;
  - the admin session ended view gets a decorative clock mark;
  - Try again and Log in again are Button size `lg`.
- **Note for S-13:** the 2FA settings belong to the profile page. S-13 v2.2 does not show them yet; a later S-13 version adds them in this look. The look of "2FA on" on the profile page needs its states and texts in the handoff first.
