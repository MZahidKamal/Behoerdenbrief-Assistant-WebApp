# S-03 Login — spec

## 1. Version

| Item | Value |
|---|---|
| Title | Behördenbrief Assistant · S-03 Login (`/login`), with the auth frame |
| Version | S-03 v1.0 |
| Design System version | design-system v1.1 |
| Site header | site-header v1.1 (logged out: language switch only) |
| Based on | DESIGN_HANDOFF.md 0.8, §7.2, §7.3, §7.4 |
| Date | 19.12.2026 (approved by the developer) |

## 2. Source artifact

- Canvas: "Behördenbrief Assistant – Visual directions", https://claude.ai/artifact/RhUSxnLaaJ8JKq2ibJXcfg
- Page "S-03 Login": artboards *S-03 Login · 1440 px*, *1024 px*, *768 px*, *375 px* and *S-03 Login · all states*.

## 3. Layout and focus behaviour

### 3.1 Auth frame (S-03 to S-06)

The auth frame is shared by S-03 to S-06; S-04 to S-06 reuse it.

| Width | Layout |
|---|---|
| Phone (< 768 px) | Page padding 16 px, 24 px above the card. One card, full width (at most 400 px): the info panel as a band on top, then the form (24 px padding) |
| Tablet (768–1023 px) | Page padding 24 px, 40 px above the card. Same card, 400 px wide, form padding 32 px |
| Desktop (1024–1279 px) | Page padding 32 px, 56 px above the card. Card 760 px wide: info panel as a 320 px column on the left, form on the right (40 px padding) |
| Desktop large (≥ 1280 px) | Card 800 px wide, info panel 360 px |

- **Card:** `--card`, 1 px `--border`, `--radius-card`, `--shadow-float`, content clipped to the corners. Its height follows the form; the info panel never stretches to the window.
- **Info panel** (one element, two layouts): `--midnight` background, `--midnight-foreground` text, orbit rings (decoration, `aria-hidden`) in `--glow` at falling opacity in the bottom-right corner.
  - From 1024 px: `authLayout.tagline` 24 / 36 px, 600; then the three points as an ordered list, each with its number `01`–`03` (20 px, 600, `--glow`, tabular numbers) and its text (16 / 26 px).
  - Below 1024 px: tagline 17 / 26 px, 600; the three points in one wrapping row, 13 px, numbers in `--glow`, texts in `--midnight-muted`.
  - The numbers replace today's check icons; the texts and their keys stay. *Change from today:* tablet and phone now show the panel (as a band) instead of hiding it; the developer approved this with the design.
- **Legal links** (`authLayout.footer*`): centred under the card, 14 px, `--muted-foreground`, underlined, 16 px apart, inside `<nav>` named by `authLayout.footerNavigationLabel`.

### 3.2 Login form

- Order: `login.title` (h1, `text-h1`), the alert or error summary (when shown), email, password (with show/hide), the "Log in" button, then the links: forgot password, "No account yet?" with the register link, the email-code link. 16 px between blocks; label → field 6 px.
- Inputs, buttons and links as Design System v1.1 (40 px with a mouse, 44 px on touch). The submit button is full width and carries `arrow-right`; while submitting it shows `loader-circle` before the text, is disabled and has `aria-busy="true"`.
- **Checking the login** (`loggedInUserRedirect.loadingText`): only the spinner and the text, centred, without the card and the legal links (as today, handoff 0.7).

### 3.3 Focus

- Page order: site header (language switch) → the form in reading order → legal links.
- After a failed submit, the error summary takes the focus; its links move the focus to their fields.
- Session ended, password changed and account deleted: the alert takes the focus (as today).
- Wrong login: the error alert gets the same treatment as today; this design does not change which element takes the focus.
- Every focusable element shows the Design System focus (inputs: 2 px `--ring` border and `--focus-halo`; others: 2 px `--ring` ring with 2 px offset).

## 4. New text keys

None. The page uses only the keys of handoff §7.2, §7.3 and §7.4.

## 5. Changed or new tokens

None compared with Design System v1.1. Note for handoff §3.5: the auth form is no longer "at most 440 px"; the card is 400 px wide below 1024 px and 760 / 800 px (with the panel) from 1024 px.

## 6. Tailwind browser script

`https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`. It is the only external request in `design.html`. Fonts are not loaded: install Noto Sans and Noto Sans Bengali to compare with the app.

## 7. Changes from the previous version

None: this is the first version.
