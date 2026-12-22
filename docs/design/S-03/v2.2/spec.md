# S-03 Login v2.2

- **Version:** S-03 v2.2 (approved 21.12.2026; v2.1 approved 21.12.2026, v2.0 approved 20.12.2026)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0
- **Date:** 21.12.2026
- **Not in this version:** the 2FA step (TASKS T-108). Its facts are in DESIGN_HANDOFF §7.4 now; its design comes when the developer asks for it.

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout

- The auth pattern of Design System v2.2 §3.3, replacing the v1.0 auth frame with the info panel.
- **From 1024 px:** two columns, `1.1fr .9fr`, 56 px gap, content up to 1180 px, padding 72 px top and bottom, 40 px left and right.
  - Left: the tagline `authLayout.tagline` as a paragraph in `text-display` (Instrument Serif; Bengali Noto Sans Bengali 300). The part after the comma is the accent (italic, gradient `--accent-text` → `--deadline`; Bengali in Tiro Bangla Italic).
  - Under the tagline: the three points `authLayout.point*`, numbered 01–03 (Geist Mono 11 px, `--accent-text`), separated by 1 px `--border` lines.
  - Decorative orbit rings (`--accent-text`, falling opacity) behind the left column, from 768 px only.
- **Below 1024 px:** one column, max 480 px, centred. The tagline and the points come first, then the card. The points sit in one wrapping row.
- **Glass card:**
  - `--glass` fill, 18 px blur, 1 px gradient hairline (`--accent-text` → `--deadline`), `--shadow-float`, 14 px corners.
  - Padding 32 px from 768 px, 24 px below.
  - Inner order: the title (h1), then the alert or error summary (when shown), the form, the helper links.
- **Title:** `login.title` is the page `h1` in `text-h1`. The last word is the accent word: "Log *in*", "লগইন *করুন*".
- **Accent word:** the app shows the title key as one text and wraps its last word (after the last space) in `<em>`; no extra key. Screen readers read the title as one text.
- **Fields:**
  - Label above (`text-small`, 400, `--muted-foreground`), the input, then the messages (the error first). No hint and no placeholder.
  - **Invalid field with keyboard focus** (Design System v2.2): the border stays `--destructive` and grows to 2 px, and the normal 4 px focus halo (`--accent-text` 22 %) shows around it; without focus an invalid field has a 1 px border and a `--destructive` 14 % halo.
  - Input: 40 px (44 px on touch), 10 px corners, 1 px `--input`, `--input-background`, Geist 14 / 300 with tabular numbers.
  - Hover: border `--muted-foreground`. Focus: border `--accent-text` plus a 4 px halo (22 %). Error: `--destructive` border plus a 4 px halo (14 %), with the message under the field (12 px, `circle-alert` 14 px).
  - Email: `type="email"`, `autocomplete="email"`. Password: `autocomplete="current-password"`.
  - Show / hide password: icon button (`eye` / `eye-off`) inside the field, 32 px (44 px on touch), with `aria-pressed`, `aria-controls`, and `login.showPassword` / `login.hidePassword` as its name.
- **Main button:** Button `default` at size `lg`, 44 px, full width, `text-button` (15 px / 400), with an `arrow-right` icon after the text.
  - Look: gradient `--primary-highlight` → `--primary`, coloured glow, a slow light sweep every 3.5 s.
  - Hover: lifts 1 px with a stronger glow. Pressed: scale .98, flat `--primary`.
  - Submitting: disabled, `aria-busy`, the text stays, a spinner in place of the arrow (after the text).
- **Links:** `--accent-text`, underline at 40 %, offset 3 px, 13 px in the helper rows; pressed `--primary-highlight`.
  - Order: `login.forgotPasswordLink`; `login.registerPrompt` + `login.registerLink`; `login.verifyEmailLink`.
  - On touch every link is at least 44 px high (utility `tap-target`).
- **Legal links:** under the main area, centred, 12 px, `--subtle-foreground`, `lang="de"`, in a `nav` with `authLayout.footerNavigationLabel`. 44 × 44 px on touch.
- **Alerts:** status colour at 10 % fill and 28 % inner border (error summary 45 %), 10 px corners, icon 16 px; title 13 / 500 in the status colour, text 13 px `--muted-foreground`.
- **Checking the login:** only the centred `loggedInUserRedirect.loadingText`, then a spinner in `--accent-text`; no card. The site header stays.

## 3. Focus behaviour

- **Focus order:** site header (language switch, theme switch) → page title → alert or error summary (when shown) → email → password → show / hide password → Log in → forgot password → create an account → confirm your email → legal links.
- **Failed submit (empty or wrong fields):** the error summary takes the focus (`tabindex="-1"`). Each of its links moves the focus to its field.
- **Wrong login (`login.invalidLoginText`):** the error alert takes the focus (`tabindex="-1"`).
- **General error (`errors.<code>`):** the alert has `role="alert"`; the focus stays where it was.
- **Session ended, password changed, account deleted:** the alert takes the focus on page load.
- **Show / hide password:** the focus stays on the button.
- **Focus look:**
  - buttons and links: 2 px `--ring` outline with 2 px offset;
  - alerts that take the focus: the same outline;
  - inputs: the `--accent-text` border plus the halo.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.2, §7.3 and §7.4 (`authLayout.*`, `loggedInUserRedirect.loadingText`, `login.*`, `fieldErrors.required`, `fieldErrors.invalid_format`).

The general error shows the real text of `errors.network_error` in English and Bengali (DESIGN_HANDOFF §7.14).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2 (`--brand-*`, `--aurora-opacity`, `--dot-grid`).
- **New `@utility` rules:** `glass-card`, `accent-word`, `btn-primary`, `btn-hover`, `btn-pressed`, `btn-sweep`, `field`, `field-hover`, `field-focus`, `field-error`, `field-error-focus` (v2.1), `field-input`, `msgs`, `link-accent`, `link-pressed`, `link-destructive`, `tap-target`, `alert-info`, `alert-success`, `alert-summary`.

Contrast of every text and UI pair on this page (light / dark; glass over the page colour, without the aurora glows). All pass AA:

| Pair | Light | Dark |
|---|---|---|
| Title and values: `--foreground` on `--glass` | 18.3 | 15.1 |
| Labels, body text: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Hints: `--subtle-foreground` on `--glass` | 5.8 | 5.7 |
| Typed text: `--foreground` on `--input-background` | 18.7 | 13.6 |
| Input border: `--input` on `--glass` (non-text 3:1) | 4.1 | 3.8 |
| Field errors: `--destructive` on `--glass` | 6.4 | 7.6 |
| Links: `--accent-text` on `--glass` | 7.7 | 8.7 |
| Pressed link: `--primary-highlight` on `--glass` | 9.7 | 9.8 |
| Focus ring: `--ring` on `--glass` (non-text 3:1) | 7.7 | 8.7 |
| Primary button: `--primary-foreground` on `--primary` (bottom of the gradient) | 7.9 | 6.8 |
| Primary button: `--primary-foreground` on `--primary-highlight` (top of the gradient) | 9.9 | 10.1 |
| Error alert and summary: `--destructive` / `--muted-foreground` on `--destructive` 10 % | 5.4 / 6.4 | 6.6 / 6.8 |
| Text on the page: `--foreground` / `--muted-foreground` on `--background` | 17.3 / 7.1 | 15.5 / 8.1 |
| Step numbers and legal links: `--subtle-foreground` on `--background` | 5.5 | 5.9 |
| Info alert: `--info` / `--muted-foreground` on `--info` 10 % | 8.2 / 6.3 | 7.3 / 6.5 |
| Success alert: `--success` / `--muted-foreground` on `--success` 10 % | 4.8 / 6.5 | 7.5 / 6.6 |

## 6. Built rules

- **13 px texts:** every 13 px text uses the `text-small` token: English 13 / 18 px, Bengali 13 / 21 px (Design System v2.2). No Bengali text is below line height 1.6.
- **Bengali titles:** the built type scale (DESIGN_HANDOFF §3.3): `text-display` 32 / 52 and 46 / 74, `text-h1` 26 / 42 and 32 / 52, `text-h2` 20 / 32 and 22 / 36, `text-body` 14 / 23.
- **Error summary links:** each link is one 24 px line (`inline-block leading-6`), 44 px high on touch screens.

## 7. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 8. Changes

### v2.1 → v2.2

- Built on Design System v2.3 (modal menus; no change to this page's look).
- The general error shows the real text of `errors.network_error` (DESIGN_HANDOFF §7.14), not the key.

### Earlier: Changes from the previous version

### v2.0 → v2.1

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- Invalid field with keyboard focus: 2 px `--destructive` border plus the focus halo (Design System v2.2); v2.0 showed it the same as without focus.
- Every labelled layout has its own ids, so every label and error summary link works in every layout.
- A contrast table of every text and UI pair (§5).
- Bengali: the style block now holds the built type scale (`text-h1` 32 / 52, `text-display` 46 / 74 and the phone values), and every 13 px text uses `text-small` (13 / 21). v2.0 had 13 / 18 and the older title values; §6 of v2.0 ("Built rules that win over this file") is no longer needed.
- Error summary links: one 24 px line (`inline-block leading-6`), 44 px on touch, as in S-04 to S-13.

### Earlier: Changes from v1.0


- Built on Design System v2.1 and site-header v2.0: light and dark theme, aurora field, glass card.
- The info panel (MidnightPanel) is gone. The tagline and the points sit in the left column from 1024 px, and above the card below 1024 px.
- The form title is the page `h1`; the tagline is a paragraph (`text-display`).
- New looks: gradient main button with glow and light sweep; inputs with halo focus; alerts with tinted fills.
- Touch: every control and link is at least 44 px.

## 9. States shown in `design.html`

Live preview (validation, show / hide, submitting, wrong login), then 16 labelled layouts:

- checking the login
- form, empty
- filled, with the password shown
- failed submit with the error summary
- field error
- submitting
- wrong login
- general error
- session ended
- password changed
- account deleted
- focus on the Log in button
- hover and pressed on the Log in button
- focus on show / hide
- focus and pressed on a link

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
