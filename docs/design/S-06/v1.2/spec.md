# S-06 Reset password v1.2

- **Version:** S-06 v1.2 (approved 21.12.2026; v1.1 approved 21.12.2026, v1.0 approved 20.12.2026)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0, and the auth page of S-03 v2.1
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout and components

- **Page:** the same auth page as S-03 v2.1: tagline and points, the glass card, the legal links. One route with three steps.
- **Title:** the page `h1` (`text-h1`), with the last word as the accent word.
- **Accent word:** the app shows the title key as one text and wraps its last word (after the last space) in `<em>`; no extra key. Screen readers read the title as one text.
- **Invalid field with keyboard focus** (Design System v2.2): the border stays `--destructive` and grows to 2 px, and the normal 4 px focus halo (`--accent-text` 22 %) shows around it; without focus an invalid field has a 1 px border and a `--destructive` 14 % halo.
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
- **Fields, buttons, alerts, error summary:** as in S-03 v2.1 and S-04 v2.1. Error summary links are one 24 px line, 44 px on touch.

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

The four show / hide buttons have their real screen reader names (`passwordReset.showNewPassword`: Show new password / নতুন পাসওয়ার্ড দেখান, and the other three, DESIGN_HANDOFF §7.7); the error alert shows the real text of `errors.service_unavailable` (§7.14).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2. The titles and the body text use the Bengali type scale as built (DESIGN_HANDOFF §3.3).
- **13 px texts:** every 13 px text uses the `text-small` token: English 13 / 18 px, Bengali 13 / 21 px (Design System v2.2). No Bengali text is below line height 1.6.
- **New `@utility` rules:** none. The style block holds the rules of S-03 v2.1, S-04 v2.1 and S-05 v1.1.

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

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v1.1 → v1.2

- Built on Design System v2.3 (modal menus; field margins; no change to this page's look).
- The four show / hide buttons carry their real screen reader names (DESIGN_HANDOFF §7.7), not their keys.
- The error alert shows the real text of `errors.service_unavailable` (DESIGN_HANDOFF §7.14), not the key.

### Earlier: Changes from the previous version

### v1.0 → v1.1

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- Invalid field with keyboard focus: 2 px `--destructive` border plus the focus halo (Design System v2.2); v1.0 showed it the same as without focus.
- Every labelled layout has its own ids, so every label and error summary link works in every layout.
- A contrast table of every text and UI pair (§5).
- Bengali: every 13 px text uses `text-small` (13 / 21); v1.0 had 13 / 18.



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

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
