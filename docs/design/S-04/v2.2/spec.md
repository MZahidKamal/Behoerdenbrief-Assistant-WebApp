# S-04 Register v2.2

- **Version:** S-04 v2.2 (approved 21.12.2026; v2.1 approved 21.12.2026, v2.0 approved 20.12.2026)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0, and the auth page of S-03 v2.1
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. Layout and components

- **Page:** the same auth page as S-03 v2.1. Tagline and points on the left from 1024 px (above the card below 1024 px), the glass card on the right, the legal links below.
- **Title:** `registration.title` is the page `h1` (`text-h1`). The last word is the accent word: "Create an *account*", "অ্যাকাউন্ট তৈরি *করুন*".
- **Accent word:** the app shows the title key as one text and wraps its last word (after the last space) in `<em>`; no extra key. Screen readers read the title as one text.
- **Invalid field with keyboard focus** (Design System v2.2): the border stays `--destructive` and grows to 2 px, and the normal 4 px focus halo (`--accent-text` 22 %) shows around it; without focus an invalid field has a 1 px border and a `--destructive` 14 % halo.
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
  - The label is the Design System label: `text-small` 13 / 18 px at weight 400 (Bengali 13 / 21 px), `--foreground` (answer G1, 21.12.2026; v2.1: 13 / 20 px at weight 300). It is linked with `aria-labelledby` and toggles the box on click.
- **Disclosure (disclaimer):**
  - A native `details` element. The summary `registration.disclaimerToggle` is 13 px in `--accent-text`, underlined, with `chevron-right`, which turns 90° in 200 ms when open (no motion with "reduce motion"). It is 44 px high on touch.
  - Body: `--foreground` 5 % fill, 1 px `--border`, 10 px corners, `text-small` 13 / 18 px at weight 300 (Bengali 13 / 21 px; answer G1) in `--muted-foreground`, holding the five `registration.disclaimer*` sentences with their real texts (DESIGN_HANDOFF §7.5); "Rechtsberatung" has `lang="de"`.
- **Privacy link:** `registration.privacyTermsLink` with `target="_blank"` and `rel="noopener noreferrer"`, followed by an `external-link` icon (13 px).
- **Main button:** `registration.submit`. Button `default`, size `lg`, full width, as in S-03.
- **Helper line:** `registration.loginPrompt` + `registration.loginLink` (to `/login`).
- **Account alerts:** both are info alerts that take the focus.
  - "You may already have an account": `registration.loginLink` (to `/login`) and `registration.resetPasswordLink` (to `/reset-password`), side by side and wrapping.
  - "A deleted account exists": `registration.reactivateAccountButton` is a link to `/reactivate`, styled as the Design System secondary button at size `sm`: 32 px (44 px on touch), 13 px text, padding 12 px; fill `--secondary`, text `--secondary-foreground`, hover `--secondary-strong`, pressed `--secondary-pressed` with scale .98 (answer G2, 21.12.2026; v2.1: the page tint `--primary` 14 %).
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
- `errors.<code>`: the design shows the real text of `errors.service_unavailable` (DESIGN_HANDOFF §7.14).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2.
- **Type scale:** the titles and the body text use the Bengali type scale as built (DESIGN_HANDOFF §3.3, TASKS T-436). For example, `text-h1` is 32 / 52 px from 768 px and 26 / 42 px below.
- **13 px texts:** every 13 px text uses the `text-small` token: English 13 / 18 px, Bengali 13 / 21 px (Design System v2.2). No Bengali text is below line height 1.6.
- **New `@utility` rules** (in addition to S-03 v2.1): `field-cell`, `field-row`, `hint`, `cbox`, `cbox-on`, `cbox-hover`, `cbox-error`, `disc`, `disc-summary`, `disc-hover`, `disc-body`, `btn-secondary`, `btn-secondary-hover`.
- **Changed `@utility`:** `tap-target` now also sets a 44 px minimum width on touch.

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
| Checkbox border: `--input` on `--glass` (non-text 3:1) | 4.1 | 3.8 |
| Secondary button: `--secondary-foreground` on `--secondary` / hover `--secondary-strong` / pressed `--secondary-pressed` | 8.4 / 7.3 / 6.4 | 11.5 / 9.9 / 8.4 |
| Info alert: `--info` / `--muted-foreground` on `--info` 10 % | 8.2 / 6.3 | 7.3 / 6.5 |

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v2.1 → v2.2

- Built on Design System v2.3. Field rows: the 6 px between label, input and messages are margins; a row without messages adds no space (v2.1 added extra space under the name row).
- The five disclaimer sentences show their real texts (DESIGN_HANDOFF §7.5), not their keys; "Rechtsberatung" has `lang="de"`. The error alert shows the real text of `errors.service_unavailable` (§7.14).
- Answers to the open questions of DESIGN_HANDOFF §6:
  - G1: the consent labels are the Design System label (`text-small` 13 / 18 px at weight 400; Bengali 13 / 21 px); the disclaimer body is `text-small` at weight 300 (Bengali 13 / 21 px).
  - G2: "Reactivate account" is the Design System secondary button (`--secondary`, `--secondary-foreground`, hover `--secondary-strong`, pressed `--secondary-pressed`), not the page tint. The same rule as S-05 v1.2.

### Earlier: Changes from the previous version

### v2.0 → v2.1

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- Invalid field with keyboard focus: 2 px `--destructive` border plus the focus halo (Design System v2.2); v2.0 showed it the same as without focus.
- Every labelled layout has its own ids, so every label and error summary link works in every layout.
- A contrast table of every text and UI pair (§5).
- Shared field rows: the subgrid rule now selects `.field-row > .field-cell`, so it wins over the `field-cell` rule and the inputs of a row stay on one line when a label wraps (v2.0 only looked right while the labels had the same height).
- Bengali: every 13 px text uses `text-small` (13 / 21); v2.0 had 13 / 18.

### Earlier: Changes from v1.0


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

Together the layouts show both themes and both languages. The checkboxes, the disclaimer and show / hide can be clicked.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
