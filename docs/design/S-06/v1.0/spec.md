# S-06 Reset password v1.0

- **Version:** S-06 v1.0 (approved 20.12.2026)
- **Design System:** v2.1
- **Built on:** site-header v2.0, logo v1.0, and the auth page of S-03 v2.0
- **Date:** 20.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout and components

- **Page:** the same auth page as S-03 v2.0: tagline and points, the glass card, the legal links. One route with three steps.
- **Title:** the page `h1` (`text-h1`), with the last word as the accent word.
  - `passwordReset.title`: "Reset *password*" / "পাসওয়ার্ড রিসেট *করুন*".
  - In the new password step it changes to `passwordReset.newPasswordTitle`: "Set a new *password*" / "নতুন পাসওয়ার্ড সেট *করুন*".
- **Step 1 · request:** in this order:
  1. the sentence `passwordReset.requestText` (`text-body`, `--muted-foreground`);
  2. the email field (`type="email"`, `autocomplete="email"`);
  3. `passwordReset.requestSubmit` (Button `default`, size `lg`, full width);
  4. the link `passwordReset.backToLoginLink` (to `/login`, 13 px, 44 px on touch).
- **Request sent:** the info alert `passwordReset.requestSentTitle` with `passwordReset.requestSentText` replaces the sentence and the form. The Back to login link stays below it.
- **Step 2 · checking the link:** under the title only the loading text `passwordReset.checkingLinkText`, followed by a spinner in `--accent-text` (the same loading text as S-03; with "reduce motion" the spinner stands still).
  - **Link does not work:** the error alert `passwordReset.invalidLinkTitle` / `invalidLinkText`, then the request form of step 1.
  - **Time is up:** the error alert `passwordReset.linkTooOldTitle` / `linkTooOldText`, then the request form of step 1.
- **Step 3 · new password:**
  1. `passwordReset.newPasswordLabel` with the hint `passwordReset.passwordHint` under the input;
  2. `passwordReset.passwordRepeatLabel`;
  3. `passwordReset.newPasswordSubmit`.

  Both password fields use `autocomplete="new-password"` and have a show / hide button (`eye` / `eye-off`, 32 px, 44 px on touch, `aria-pressed`, `aria-controls`). The button names come from `passwordReset.showNewPassword`, `hideNewPassword`, `showRepeatedPassword` and `hideRepeatedPassword`.
- **Fields, buttons, alerts, error summary:** as in S-03 v2.0 and S-04 v2.0. Error summary links are one 24 px line, 44 px on touch.

## 3. Focus behaviour

- **Focus order:**
  - Request step: site header → page title → alert or error summary (when shown) → email → Send link → Back to login → legal links.
  - New password step: site header → page title → alert or error summary (when shown) → new password → its show / hide → repeat → its show / hide → Save new password → legal links.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the field.
- **Request sent:** the info alert takes the focus (`tabindex="-1"`).
- **Link does not work, time is up, and `errors.<code>`:** `role="alert"`; the focus stays where it was (DESIGN_HANDOFF §7.7 names no focus target here).
- **Show / hide:** the focus stays on the button.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.2, §7.3 and §7.7.

Not in the handoff, shown as their keys:

- the screen reader names of the four show / hide buttons;
- `errors.<code>`, shown as `[errors.service_unavailable]`.

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.0. The titles and the body text use the Bengali type scale as built (DESIGN_HANDOFF §3.3).
- **13 px texts:** 13 px texts in Bengali (field labels, alert titles and texts, the Back to login link) are set at 13 / 18 px in this file. The built `text-small` token gives Bengali 13 / 21 px; the developer decides which one the app uses.
- **New `@utility` rules:** none. The style block holds the rules of S-03 v2.0, S-04 v2.0 and S-05 v1.0.
- **Text pairs:** only existing tokens of Design System v2.1, all AA.

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes from the previous version

First version.

## 8. States shown in `design.html`

Live preview (validation and request sent), then 18 labelled layouts:

- start
- request form: empty; filled; failed submit; submitting
- request sent (English and Bengali)
- checking the link
- link does not work
- time is up
- new password: empty; filled and shown; failed submit; not safe; saving; general error
- focus on Back to login and on Save new password

Each in the light and the dark theme and in English and Bengali.

A note on the preview file: many layouts share one file, so field ids repeat. A summary link in a lower layout may jump to the first field with that id. This does not affect the design; the app has one form per page.
