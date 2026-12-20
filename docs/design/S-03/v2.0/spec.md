# S-03 Login v2.0

- **Version:** S-03 v2.0 (approved 20.12.2026)
- **Design System:** v2.1
- **Built on:** site-header v2.0, logo v1.0
- **Date:** 20.12.2026
- **Not in this version:** the 2FA step (TASKS T-108). Its fields, states and texts are not in DESIGN_HANDOFF §7.4 yet; it comes in a later version.

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout

- The auth pattern of Design System v2.1 §3.3, replacing the v1.0 auth frame with the info panel.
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
- **Fields:**
  - Label above (13 px / 400, `--muted-foreground`), the input, then the messages (the error first). No hint and no placeholder.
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

The general error shows `[errors.network_error]` as a placeholder: the texts of `errors.*` are not in the handoff.

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.0 (`--brand-*`, `--aurora-opacity`, `--dot-grid`).
- **New `@utility` rules:** `glass-card`, `accent-word`, `btn-primary`, `btn-hover`, `btn-pressed`, `btn-sweep`, `field`, `field-hover`, `field-focus`, `field-error`, `field-input`, `msgs`, `link-accent`, `link-pressed`, `link-destructive`, `tap-target`, `alert-info`, `alert-success`, `alert-summary`.
- **Text pairs:** only existing tokens, all from Design System v2.1 §5.1 and §5.6, and all AA:
  - `--foreground`, `--muted-foreground`, `--accent-text`, `--destructive`, `--info` and `--success` on `--glass` / `--background`;
  - `--primary-foreground` on `--primary`.

## 6. Built rules that win over this file (DESIGN_HANDOFF v0.20, MEMORY D-298)

These came after this design was drawn. The implementation keeps the built values:

- **Bengali line heights of the titles** (§3.3, built in TASKS T-436): never below 1.6.
  - `text-display`: 32 / 52 px on phones, 46 / 74 px from 768 px.
  - `text-h1`: 26 / 42 and 32 / 52 px.
  - `text-h2`: 20 / 32 and 22 / 36 px.
  - `text-body`: 14 / 23 px.

  The `@layer base` block in this `design.html` still holds the older Design System v2.1 values (for example `text-h1` 32 / 44). Do not copy those Bengali lines; keep the built ones.
- **Error summary links:** each link is one 24 px line (`inline-block leading-6`), so its target is 24 px high.
- **13 px texts:** 13 px texts in Bengali (field labels, alert titles and texts, the error summary title and links, the helper links) are set at 13 / 18 px in this file. The built `text-small` token gives Bengali 13 / 21 px; the developer decides which one the app uses.

## 7. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 8. Changes from v1.0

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

Each in the light and the dark theme and in English and Bengali.
