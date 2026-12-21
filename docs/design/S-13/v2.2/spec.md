# S-13 Profile v2.2

- **Version:** S-13 v2.2 (approved 21.12.2026; v2.1 approved 20.12.2026)
- **Design System:** v2.2
- **Built on:** site-header v2.1, logo v1.0, S-08 v1.1 (fields, alerts, account check)
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.

## 2. Layout and components

- **Wide user page (new):**
  - The logged-in site header (Log out, language switch, theme switch) on the aurora field.
  - The content is as wide as the header row: at most 1180 px, with the same padding as the header (16 / 24 / 40 px left and right). Top padding is 32 / 48 / 56 px.
  - The narrow user page of S-08 (one column, at most 640 px) stays for S-08.
- **Profile head:**
  - **Avatar:** a circle with the initials of first and last name ("RU"). 72 px; 104 px from 768 px.
    - Fill: a gradient from `--brand-indigo` to `--brand-amber` (140°). The initials are in `--background`, Instrument Serif, 30 px (44 px from 768 px).
    - Ring: 5 px (6 px from 768 px) in `--background` at 60 %. Glow: 36 px (40 px) in `--brand-indigo` at 45 % (50 %).
    - It is a placeholder only: `aria-hidden="true"`, no picture and no upload. A real picture needs a new API field and the developer's approval.
  - Beside it:
    - `profile.title` is the page `h1` (`text-display`), the whole word as the accent word.
    - Under it, `{firstName} {lastName}` in Instrument Serif (`text-h2`, `--foreground`).
    - Then the email in 14 px, `--muted-foreground`.
  - The head wraps on narrow screens; the gap is 20 px (24 px from 768 px).
- **Settings sheet:** one glass card (as in S-03, 14 px corners) with two sections, Account and Personal data. A 1 px `--border` line divides them.
  - Each section has a title column and the content.
    - From 1024 px: two columns, title column up to 300 px, 40 px between them, padding 40 px.
    - Below 1024 px the title sits above the content. Padding is 32 px from 768 px and 24 px below.
  - Section titles are `h2` (`text-h2`).
- **Account section:**
  - Title `profile.accountTitle`.
  - Content: a list (`dl`), two columns from 768 px.
    1. `profile.customerNumberLabel`, value `C-000123` in Geist Mono, hint `profile.customerNumberHint`
    2. `profile.emailLabel`, value the email, hint `profile.emailHint`
  - **Value well (new):** each value sits in a quiet read-only box, not an input. Min height 40 px, 10 px corners, `--foreground` 4 % fill, inner 1 px `--border`, 14 px text in `--foreground`. Long values wrap.
- **Personal data section:**
  - Title column:
    - title `profile.personalDataTitle`
    - text `profile.personalDataText`
    - button `profile.editButton`
    - the status line, under the button
  - **Read view:** a list (`dl`), three columns from 768 px.
    - First name, last name and date of birth in one row.
    - Then the address in one line over the full width, with a 1 px `--border` line above it and `lang="de"`.
    - Values are 16 / 24 px, weight 400 (Bengali line height 26 px).
  - **Labels in the read view (decided 21.12.2026):** the name shows as two values, with the labels `registration.firstNameLabel` and `registration.lastNameLabel`, instead of one value with `profile.nameLabel`. The date of birth uses `registration.dateOfBirthLabel`, and the address uses `profile.addressLabel`. No new text.
  - **Edit form:**
    - It opens in place of the read view. The Edit button is hidden while the form is open; it is not removed.
    - Fields in the order of DESIGN_HANDOFF §7.11: first name; last name; date of birth with the hint `registration.dateOfBirthHint`; street and number; postal code with the hint `completeProfile.postalCodeHint`; city.
    - Labels come from `registration.*` and `completeProfile.*`.
    - **Field grid (new):** 1 column; 2 columns from 768 px; 3 columns from 1280 px.
      - Each field spans three subgrid rows (label, input, messages). So all inputs in one row stay on one line, even with a long Bengali label or an error. The rule selects `.field-grid > .field-cell`, so it wins over the `field-cell` rule (which sets its own rows).
      - 16 px between columns, 16 px after each field.
    - The address fields have `lang="de"`. Autocomplete, `inputmode` and `maxlength` are as in S-08; the date of birth field has no `inputmode` and no `autocomplete`.
    - The German words inside Bengali labels are wrapped in `<span lang="de">`.
    - **Buttons:**
      - `profile.saveButton`: Button `default`, size `default`, 36 px (44 px on touch).
      - `profile.cancelButton`: Button `outline`.
      - They are stacked on phones, side by side from 768 px.
      - While saving, Save shows the spinner after its text and Cancel is disabled.
- **Outline button:** transparent, inner 1 px `--border-strong`; hover `--card-glass`; pressed `--foreground` 10 %; disabled `--disabled-foreground`. The same as in S-13 v1.0.
- **Status line:**
  - `profile.savedText` has a `circle-check` icon in `--success`; it goes away after 5 s.
  - `profile.noChangesText` has an `info` icon in `--muted-foreground`.
  - Both are 13 px.
  - They sit in one `role="status"` region that is always in the page; only its text changes, so screen readers announce it.
- **Alerts above the form:**
  - Error summary after a failed submit.
  - Error alert with `profile.apiErrorTitle` and `profile.possibleExistingAccountText`.
  - General error: `profile.apiErrorTitle` and the text of `errors.<code>`.
- **Account check (DESIGN_HANDOFF §7.8):** as in S-08 (loading text with spinner; error alert with Try again), centred in a column of at most 640 px.
- **Text sizes:** all 13 px texts use the `text-small` token (English 13 / 18 px, Bengali 13 / 21 px). Titles, lead and body use the built Bengali type scale.
- **Invalid field with keyboard focus** (Design System v2.2): the border stays `--destructive` and grows to 2 px, and the normal 4 px focus halo (`--accent-text` 22 %) shows around it; without focus an invalid field has a 1 px border and a `--destructive` 14 % halo.

## 3. Focus behaviour

- **Focus order:**
  - site header (Log out, language switch, theme switch)
  - Edit personal data
  - in the form: the alert or error summary (when shown), first name, last name, date of birth, street and number, postal code, city, Save changes, Cancel
- **Edit:** the form opens and the focus goes to first name.
- **Cancel, Save, nothing changed:** the form goes away, the read view comes back, and the focus goes back to the Edit button.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the field.
- **Details match another account, general error, account check error:** `role="alert"`; the focus stays where it was.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.5, §7.8, §7.9 and §7.11. `profile.nameLabel` is not used in this design (see §2). The texts of `errors.*` are not in the handoff; the design shows the key (`[errors.network_error]`).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2.
- **New `@utility` rules** (in addition to S-03 to S-08):
  - `avatar`: the initials circle;
  - `sheet-sec`: one section of the settings sheet;
  - `value-well`: the read-only value box;
  - `field-grid`: the 1 / 2 / 3 column field grid with subgrid;
  - `dl-row`, `btn-outline` and its frame classes: from S-13 v1.0.

Contrast of every text and UI pair on this page (light / dark; glass over the page colour, without the aurora glows). All pass AA:

| Pair | Light | Dark |
|---|---|---|
| Title and values: `--foreground` on `--glass` | 18.3 | 15.1 |
| Labels, body text: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Hints: `--subtle-foreground` on `--glass` | 5.8 | 5.7 |
| Typed text: `--foreground` on `--input-background` | 18.7 | 13.6 |
| Input border: `--input` on `--glass` (non-text 3:1) | 4.1 | 3.8 |
| Field errors: `--destructive` on `--glass` | 6.4 | 7.6 |
| Focus ring: `--ring` on `--glass` (non-text 3:1) | 7.7 | 8.7 |
| Read-only values: `--foreground` on the value well (`--foreground` 4 %) | 16.9 | 13.7 |
| Primary button: `--primary-foreground` on `--primary` (bottom of the gradient) | 7.9 | 6.8 |
| Primary button: `--primary-foreground` on `--primary-highlight` (top of the gradient) | 9.9 | 10.1 |
| Outline button: `--foreground` at rest and hover (`--card-glass`) / pressed (`--foreground` 10 %) | 18.3 / 18.6 / 14.9 | 15.1 / 13.6 / 11.7 |
| Success alert: `--success` / `--muted-foreground` on `--success` 10 % | 4.8 / 6.5 | 7.5 / 6.6 |
| Error alert and summary: `--destructive` / `--muted-foreground` on `--destructive` 10 % | 5.4 / 6.4 | 6.6 / 6.8 |
| Text on the page: `--foreground` / `--muted-foreground` on `--background` | 17.3 / 7.1 | 15.5 / 8.1 |
- **Avatar initials** (decorative, hidden from screen readers):
  - light: 7.32 at the indigo end, 4.65 at the amber end;
  - dark: 6.75 at the indigo end, 10.20 at the amber end.

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v2.1 → v2.2

- Decided 21.12.2026, so these are no longer open: the read view shows first name and last name as two values; the avatar shows initials only (a real picture would need a new API field); the email shows in the head and in the Account section; the Edit button is hidden while the form is open; the status text sits under the Edit button in a status region that is always in the page.

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- Invalid field with keyboard focus: 2 px `--destructive` border plus the focus halo (Design System v2.2); v2.1 showed it the same as without focus.
- Every labelled layout has its own ids, so every label and error summary link works in every layout.
- A contrast table of every text and UI pair (§5).
- New layout: invalid date of birth with focus (dark, English).

### Earlier: Changes from the previous version


- **v2.1 (fix of v2.0):** in v2.0 the `field-cell` rule came later in the style block and replaced the subgrid rows of the field grid. So in Bengali the street input sat 20 px lower than postal code and city, because its label wraps to two lines. v2.1 selects `.field-grid > .field-cell`; now every input in a row is on one line. Nothing else changed.
- **v2.0 compared with S-13 v1.0 (a draft, never approved) and DESIGN_HANDOFF §7.11:**
  - **Layout:** the wide user page and one settings sheet replace two cards in one 640 px column.
  - **Profile head:** the avatar with initials, the name and the email are new.
    - The email now shows twice, in the head and in the Account section.
    - No new data; the initials come from the saved name.
  - **Read view:** the name shows as first name and last name (see §2); the address is on its own row.
  - **Edit form:** the field grid with 3 columns from 1280 px replaces the field-row layout. The order of the fields is the same.
  - **Edit button:** it sits in the title column and is hidden while the form is open.
  - **Status:** the status text sits under the Edit button, in a status region that is always in the page.

## 8. States shown in `design.html`

21 labelled layouts and a live preview:

- account check: loading; error; focus on Try again; hover on Try again
- read view (English and Bengali)
- edit form (English and Bengali)
- failed submit (English; Bengali with the longest error texts)
- saving
- saved (English and Bengali)
- nothing changed
- details match another account
- general error
- hover on Edit; pressed Edit
- hover on Street with focus in City
- hover on Save with focus on Cancel
- invalid date of birth with keyboard focus (v2.2)

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
