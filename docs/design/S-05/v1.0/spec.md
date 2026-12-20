# S-05 Verification code v1.0

- **Version:** S-05 v1.0 (approved 20.12.2026)
- **Design System:** v2.1
- **Built on:** site-header v2.0, logo v1.0, and the auth page of S-03 v2.0
- **Date:** 20.12.2026
- **Not in this version:** the reactivation mode (planned, DESIGN_HANDOFF §6).

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout and components

- **Page:** the same auth page as S-03 v2.0: tagline and points, the glass card, the legal links.
- **Title:** `verificationCode.title` is the page `h1` (`text-h1`). The last word is the accent word: "Confirm your *email*", "আপনার ইমেইল নিশ্চিত *করুন*".
- **Lead sentence** under the title (`text-body`, `--muted-foreground`):
  - Email known: `verificationCode.sentToText`. The `{email}` value is set in `--foreground`, weight 500.
  - Email unknown: `verificationCode.emailNeededText`.
- **Fields:**
  - Email unknown only: an email field above the code (as in S-03: `type="email"`, `autocomplete="email"`).
  - The code field: Input at most 200 px wide, Geist Mono 18 px, 0.4 em letter spacing, tabular numbers. It has `inputmode="numeric"`, `pattern="[0-9]*"`, `maxlength="6"` and `autocomplete="one-time-code"`, and no placeholder.
  - The code field is 40 px high (44 px on touch). Its states are focus (border `--accent-text` plus the halo) and error (`--destructive`).
  - Under the code field: the error (when shown), then the hint `verificationCode.codeHint`. The input points to both with `aria-describedby`.
- **Buttons:** stacked, full width, 10 px apart.
  - `verificationCode.submit`: Button `default` at size `lg`, as in S-03.
  - `verificationCode.resendButton`: Button `secondary` at size `default`, 36 px (44 px on touch), 14 px text, `--primary` at 14 % (22 % on hover).
  - **While it waits (60 s):** the secondary button is disabled, with a `--muted` fill and `--subtle-foreground` text. Its label is `verificationCode.resendCountdown` with the seconds counting down. In English the label is Geist Mono 13 px; in Bengali it is Noto Sans Bengali with tabular numbers (Geist Mono has no Bengali letters).
- **Resend notice:** `verificationCode.resendNoticeText` in a neutral note above the form: `--foreground` 5 % fill, 1 px `--border`, 10 px corners, an `info` icon, text 13 px in `--muted-foreground`, `role="status"`.
- **Success:** the lead sentence, the note and the form go away. Only the title and the success alert stay: `verificationCode.successTitle`, `verificationCode.successText` and the link `verificationCode.loginLink` (to `/login`).
- **Error alert:** `verificationCode.apiErrorTitle` with the text of `errors.<code>`, for example `errors.invalid_verification_code`.

## 3. Focus behaviour

- **Focus order:** site header → page title → alert, note or error summary (when shown) → email (when shown) → code → Confirm email → Send code again → legal links.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the email or the code field.
- **Wrong code and other `errors.<code>`:** `role="alert"`; the focus stays where it was.
- **Success:** the success alert takes the focus (`tabindex="-1"`).
- **Resend notice:** `role="status"`.
- **After "Send code again" (proposal, needs the developer's decision):** the button becomes disabled, so the focus would be lost. The design moves the focus to the code field. DESIGN_HANDOFF §7.6 does not say where the focus goes.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.2, §7.3 and §7.6.

The text of `errors.invalid_verification_code` is not in the handoff; the design shows the key.

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.0. The titles and the body text use the Bengali type scale as built (DESIGN_HANDOFF §3.3).
- **13 px texts:** 13 px texts in Bengali (field labels, alert titles and texts, the login link) are set at 13 / 18 px in this file. The built `text-small` token gives Bengali 13 / 21 px; the developer decides which one the app uses.
- **New `@utility` rules** (in addition to S-03 v2.0 and S-04 v2.0): `code-field`, `code-input`, `note-neutral`, `btn-secondary-disabled`, `countdown`.
- **Text pairs:** only existing tokens of Design System v2.1, all AA. New in this page:
  - `--muted-foreground` on the neutral note (5 % `--foreground` over `--glass`);
  - `--subtle-foreground` on `--muted` (waiting button): 5.12 light, 5.51 dark (disabled controls have no contrast rule, but it passes anyway).

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes from the previous version

First version.

## 8. States shown in `design.html`

Live preview (digits only, validation, countdown, success), then 14 labelled layouts:

- email known
- email unknown
- filled
- failed submit (code only; email and code)
- submitting
- wrong code
- code sent again, with the countdown
- success
- focus and hover on both buttons

Each in the light and the dark theme and in English and Bengali.
