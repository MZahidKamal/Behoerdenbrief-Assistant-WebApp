# S-04 Register v2.0

- **Version:** S-04 v2.0 (approved 20.12.2026)
- **Design System:** v2.1
- **Built on:** site-header v2.0, logo v1.0, and the auth page of S-03 v2.0
- **Date:** 20.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout and components

- **Page:** the same auth page as S-03 v2.0. Tagline and points on the left from 1024 px (above the card below 1024 px), the glass card on the right, the legal links below.
- **Title:** `registration.title` is the page `h1` (`text-h1`). The last word is the accent word: "Create an *account*", "অ্যাকাউন্ট তৈরি *করুন*".
- **Fields, in this order:**
  1. email
  2. first name and last name, in one row from 768 px
  3. date of birth with its hint
  4. password with its hint and show / hide
  5. consent "disclaimer", with the disclosure below it
  6. consent "privacy", with the privacy link below it
- **Field:** label → input → messages. The messages hold the error first, then the hint.
  - Hint: 12 / 16 px, weight 300, `--subtle-foreground`; Bengali line height 20 px.
  - The input keeps `aria-describedby` pointing to the error and the hint.
  - Inputs look as in S-03: 40 px (44 px on touch), halo focus, error border.
- **Name row:** from 768 px two equal columns. Each field spans three CSS subgrid rows (label, input, messages), and the labels sit at the bottom of their row. So both inputs stay on one line when one label wraps or one field shows an error. On phones every field has its own row.
- **Date of birth:** `type="text"`, no `inputmode`, no `autocomplete`, no placeholder (built rule).
- **Autocomplete:**
  - email: `email`;
  - first name: `given-name`;
  - last name: `family-name`;
  - password: `new-password`.
- **Checkbox:**
  - A native button with `role="checkbox"` that carries the field id (`disclaimerConsent`, `privacyConsent`), so an error summary link moves the focus to it.
  - The box is 20 px with 6 px corners and a 1.5 px `--input` border, on `--input-background`. The click area is 44 px.
  - Checked: the primary gradient with a white `check` (14 px).
  - Hover: border `--muted-foreground`. Focus: 2 px `--ring` with 2 px offset. Error: 2 px `--destructive` border, with the message indented 32 px.
  - The label (13 / 20 px; Bengali 21 px) is linked with `aria-labelledby` and toggles the box on click.
- **Disclosure (disclaimer):**
  - A native `details` element. The summary `registration.disclaimerToggle` is 13 px in `--accent-text`, underlined, with `chevron-right`, which turns 90° in 200 ms when open (no motion with "reduce motion"). It is 44 px high on touch.
  - Body: `--foreground` 5 % fill, 1 px `--border`, 10 px corners, 13 / 20 px in `--muted-foreground`, holding the five `registration.disclaimer*` sentences.
- **Privacy link:** `registration.privacyTermsLink` with `target="_blank"` and `rel="noopener noreferrer"`, followed by an `external-link` icon (13 px).
- **Main button:** `registration.submit`. Button `default`, size `lg`, full width, as in S-03.
- **Helper line:** `registration.loginPrompt` + `registration.loginLink` (to `/login`).
- **Account alerts:** both are info alerts that take the focus.
  - "You may already have an account": `registration.loginLink` (to `/login`) and `registration.resetPasswordLink` (to `/reset-password`), side by side and wrapping.
  - "A deleted account exists": `registration.reactivateAccountButton` is a link to `/reactivate`, styled as Button `secondary` at size `sm`: 32 px (44 px on touch), 13 px text, padding 12 px. Its fill is `--primary` at 14 %, 22 % on hover and 30 % when pressed.
- **Error summary:** as in S-03, with each link on one 24 px line (`inline-block leading-6`). On touch screens the links are 44 px high (10 px padding), because DESIGN_HANDOFF §5 asks for 44 px on touch. This is above the built 24 px rule.

## 3. Focus behaviour

- **Focus order:** site header → page title → alert or error summary (when shown) → email → first name → last name → date of birth → password → show / hide → disclaimer checkbox → disclaimer summary → privacy checkbox → privacy link → Create account → Log in link → legal links.
- **Failed submit:** the error summary takes the focus. Each link moves the focus to its field or checkbox.
- **"You may already have an account", "A deleted account exists":** the alert takes the focus.
- **General error (`errors.<code>`):** `role="alert"`; the focus stays where it was.
- **Disclosure:** the focus stays on its summary when it opens or closes.
- **Checkbox and show / hide:** the focus stays on the control.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.2, §7.3 and §7.5.

Two kinds of text are not in the handoff and show as their key:

- the five disclaimer sentences (`registration.disclaimerSupportingTool`, `disclaimerNotLegalAdvice`, `disclaimerCheckInformation`, `disclaimerUserDecides`, `disclaimerContactHelp`);
- `errors.<code>`, shown as `[errors.service_unavailable]`.

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.0.
- **Type scale:** the titles and the body text use the Bengali type scale as built (DESIGN_HANDOFF §3.3, TASKS T-436). For example, `text-h1` is 32 / 52 px from 768 px and 26 / 42 px below.
- **13 px texts:** 13 px texts in Bengali (field labels, alert titles and texts, the disclaimer summary, the privacy link and the helper links) are set at 13 / 18 px in this file. The built `text-small` token gives Bengali 13 / 21 px; the developer decides which one the app uses.
- **New `@utility` rules** (in addition to S-03 v2.0): `field-cell`, `field-row`, `hint`, `cbox`, `cbox-on`, `cbox-hover`, `cbox-error`, `disc`, `disc-summary`, `disc-hover`, `disc-body`, `btn-secondary`, `btn-secondary-hover`.
- **Changed `@utility`:** `tap-target` now also sets a 44 px minimum width on touch.
- **Text pairs:** only existing tokens of Design System v2.1, and all AA.
  - The two new pairs are:
    - `--subtle-foreground` (hints): light 5.49 on `--background`, 5.79 on `--glass`; dark 5.87 on `--background`, 5.70 on `--glass`;
    - `--foreground` on `--primary` at 14 % over `--glass` (secondary button): 14.57 light, 11.96 dark.

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes from v1.0

- Built on Design System v2.1, site-header v2.0 and the S-03 v2.0 auth page: light and dark theme, glass card, no info panel.
- Hints moved under the inputs; the name row uses CSS subgrid.
- New looks: checkbox with the primary gradient, disclosure with a tinted body, secondary button with a primary tint, alerts with tinted fills.
- Touch: every control and link is at least 44 px, including the error summary links.

## 8. States shown in `design.html`

17 labelled layouts:

- checking the login
- form, empty (disclaimer closed)
- filled, with the disclaimer open and the password shown (longest texts)
- failed submit, with the error summary and every field and checkbox error
- password not safe
- date does not exist
- submitting
- general error
- you may already have an account
- a deleted account exists, including hover on its button
- focus on a checkbox and hover on the disclaimer
- focus on the disclaimer and hover on a checkbox
- focus on the privacy link
- focus on Reactivate account and hover on Create account

Each in the light and the dark theme and in English and Bengali. The checkboxes, the disclaimer and show / hide can be clicked.
