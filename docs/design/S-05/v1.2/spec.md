# S-05 Verification code v1.2

- **Version:** S-05 v1.2 (approved 21.12.2026; v1.1 approved 21.12.2026, v1.0 approved 20.12.2026)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0, and the auth page of S-03 v2.1
- **Date:** 21.12.2026
- **Not in this version:** the reactivation mode (planned, DESIGN_HANDOFF §6).

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout and components

- **Page:** the same auth page as S-03 v2.1: tagline and points, the glass card, the legal links.
- **Title:** `verificationCode.title` is the page `h1` (`text-h1`). The last word is the accent word: "Confirm your *email*", "আপনার ইমেইল নিশ্চিত *করুন*".
- **Accent word:** the app shows the title key as one text and wraps its last word (after the last space) in `<em>`; no extra key. Screen readers read the title as one text.
- **Invalid field with keyboard focus** (Design System v2.2): the border stays `--destructive` and grows to 2 px, and the normal 4 px focus halo (`--accent-text` 22 %) shows around it; without focus an invalid field has a 1 px border and a `--destructive` 14 % halo.
- **Lead sentence** under the title (`text-body`, `--muted-foreground`):
  - Email known: `verificationCode.sentToText`. The `{email}` value is set in `--foreground`, weight 500.
  - Email unknown: `verificationCode.emailNeededText`.
- **Fields:**
  - Email unknown only: an email field above the code (as in S-03: `type="email"`, `autocomplete="email"`).
  - The code field: Input at most 200 px wide, Geist Mono 18 px, 0.4 em letter spacing, tabular numbers. It has `inputmode="numeric"`, `pattern="[0-9]*"`, `maxlength="6"` and `autocomplete="one-time-code"`, and no placeholder.
  - The code digits are Geist Mono 18 px at weight 400 (Geist Mono has no 300; decided 21.12.2026), letter spacing 0.4 em.
  - The code field is 40 px high (44 px on touch). Its states are focus (border `--accent-text` plus the halo) and error (`--destructive`).
  - Under the code field: the error (when shown), then the hint `verificationCode.codeHint`. The input points to both with `aria-describedby`.
- **Buttons:** stacked, full width, 10 px apart.
  - `verificationCode.submit`: Button `default` at size `lg`, as in S-03.
  - `verificationCode.resendButton`: the Design System secondary button at size `default`, 36 px (44 px on touch), `text-button` (15 px, weight 400): fill `--secondary`, text `--secondary-foreground`, hover `--secondary-strong`, pressed `--secondary-pressed` with scale .98 (no scale with reduce motion), focus 2 px `--ring` with 2 px offset (decided 21.12.2026; v1.1: the page tint `--primary` 14 %, `--foreground`, 14 px).
  - **While it waits (60 s):** the secondary button is disabled, with a `--muted` fill and `--subtle-foreground` text. Its label is `verificationCode.resendCountdown` with the seconds counting down. In English the label is Geist Mono 13 px; in Bengali it is Noto Sans Bengali with tabular numbers (Geist Mono has no Bengali letters).
- **Resend notice:** `verificationCode.resendNoticeText` in a neutral note above the form: `--foreground` 5 % fill, 1 px `--border`, 10 px corners, an `info` icon, text 13 px in `--muted-foreground`, `role="status"`.
- **Success:** the lead sentence, the note and the form go away. Only the title and the success alert stay: `verificationCode.successTitle`, `verificationCode.successText` and the link `verificationCode.loginLink` (to `/login`).
- **Error alert:** `verificationCode.apiErrorTitle` with the text of `errors.<code>`, for example `errors.invalid_verification_code`.

## 3. Focus behaviour

- **Focus order:** site header → page title → alert, note or error summary (when shown) → email (when shown) → code → Confirm email → Send code again → legal links.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the email or the code field.
- **Wrong code and other `errors.<code>`:** `role="alert"`; the focus stays where it was.
- **Success:** the success alert takes the focus (`tabindex="-1"`) and keeps `role="status"`, as every focused info and success alert on S-03, S-04 and S-06 (decided 21.12.2026).
- **Resend notice:** `role="status"`.
- **After "Send code again" (decided 21.12.2026):** the button becomes disabled, so its focus would be lost. The focus moves to the code field; the neutral note (`role="status"`) announces that a new code was sent. DESIGN_HANDOFF §7.6 did not say where the focus goes; this decision is added to it.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.2, §7.3 and §7.6.

The error alert shows the real text of `errors.invalid_verification_code` (DESIGN_HANDOFF §7.14).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2. The titles and the body text use the Bengali type scale as built (DESIGN_HANDOFF §3.3).
- **13 px texts:** every 13 px text uses the `text-small` token: English 13 / 18 px, Bengali 13 / 21 px (Design System v2.2). No Bengali text is below line height 1.6.
- **New `@utility` rules** (in addition to S-03 v2.1 and S-04 v2.1): `code-field`, `code-input`, `note-neutral`, `btn-secondary-disabled`, `countdown`.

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
| Neutral note: `--muted-foreground` / `--foreground` on `--foreground` 5 % | 6.8 / 16.5 | 7.0 / 13.3 |
| Secondary button: `--secondary-foreground` on `--secondary` / hover `--secondary-strong` / pressed `--secondary-pressed` | 8.4 / 7.3 / 6.4 | 11.5 / 9.9 / 8.4 |
| Waiting button: `--subtle-foreground` on `--muted` | 5.1 | 5.5 |
| Success alert: `--success` / `--muted-foreground` on `--success` 10 % | 4.8 / 6.5 | 7.5 / 6.6 |
The waiting button is disabled; disabled controls have no contrast rule, but it passes anyway.

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v1.1 → v1.2

- Built on Design System v2.3 (modal menus; no change to this page's look).
- The error alert shows the real text of `errors.invalid_verification_code` in English and Bengali (DESIGN_HANDOFF §7.14), not the key.
- Answers to the developer's questions of 21.12.2026:
  1. "Send code again" is the Design System secondary button: `--secondary`, `--secondary-foreground`, `text-button` 15 px, hover `--secondary-strong`, pressed `--secondary-pressed` (v1.1: the page tint `--primary` 14 %, `--foreground`, 14 px). The waiting look stays `--subtle-foreground` on `--muted`, so the countdown stays readable. The same rule answers S-04 G2.
  2. §3 is right: after "Send code again" the focus moves to the code field. The comment of the neutral note now says that the note itself never takes the focus.
  3. The focused success alert keeps `role="status"` with `tabindex="-1"`.
  4. The code digits are Geist Mono 400.

### Earlier: v1.0 → v1.1

- Decided 21.12.2026: after "Send code again" the focus moves to the code field (v1.0 showed this as a proposal).

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- Invalid field with keyboard focus: 2 px `--destructive` border plus the focus halo (Design System v2.2); v1.0 showed it the same as without focus.
- Every labelled layout has its own ids, so every label and error summary link works in every layout.
- A contrast table of every text and UI pair (§5).
- The contrast of `--muted-foreground` on the neutral note is given (light 6.8, dark 7.0); v1.0 named the pair without a value.
- Bengali: every 13 px text uses `text-small` (13 / 21); v1.0 had 13 / 18.
- New layout: invalid code field with focus (dark, Bengali).

### Earlier: Changes from the previous version


First version.

## 8. States shown in `design.html`

Live preview (digits only, validation, countdown, success), then 15 labelled layouts:

- email known
- email unknown
- filled
- failed submit (code only; email and code)
- submitting
- wrong code
- code sent again, with the countdown
- success
- focus and hover on both buttons
- invalid code field with keyboard focus (v1.1)

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
