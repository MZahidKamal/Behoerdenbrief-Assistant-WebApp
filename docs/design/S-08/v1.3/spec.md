# S-08 Complete profile v1.3

- **Version:** S-08 v1.3 (approved 21.12.2026; replaces v1.2, v1.1 and v1.0)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0, S-13 v2.2 (wide user page, avatar)
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.

## 2. Layout and components

- **Wide user page (as S-13 v2.2):**
  - The logged-in site header (Log out, language switch, theme switch) on the aurora field.
  - The content is as wide as the header row: at most 1180 px, with the same padding as the header (16 / 24 / 40 px left and right). Top padding is 32 / 48 / 56 px.
  - The narrow user page of S-08 v1.0 (one column, at most 640 px) is no longer used.
- **Page head (the same head as S-13):**
  - **Avatar:** the initials of first and last name ("RU"), as in S-13 v2.2: 72 px, 104 px from 768 px; gradient `--brand-indigo` → `--brand-amber`; ring and glow as in S-13. A placeholder only, `aria-hidden="true"`.
  - Beside it, in one column (gap 4 px):
    1. `completeProfile.title` as the page `h1` (`text-display`). The last word is the accent word: "Complete your *profile*", "আপনার প্রোফাইল সম্পূর্ণ *করুন*". The app shows the title key as one text and wraps its last word (after the last space) in `<em>`; no extra key.
    2. **Identity line:** `completeProfile.identityText` as read-only text, 14 / 20 px (Bengali 14 / 23 px), `--muted-foreground`; the values `{firstName} {lastName}` and `{dateOfBirth}` in `--foreground`. It sits where S-13 shows the email. No box and no icon (v1.1 had both).
    3. `completeProfile.introText` in `text-lead` (weight 300, `--muted-foreground`), at most 640 px wide, 8 px below the identity line.
  - The head wraps on narrow screens; the gap is 20 px (24 px from 768 px).
- **Address sheet** (own `addr-sheet`): one glass card (14 px corners, `--shadow-float`), the full content width. Padding 24 px, 32 px from 768 px, 40 px from 1024 px (as the S-13 sheet sections). 20 px between the alert and the form.
  - **Fields, in this order:**
    1. `completeProfile.addressLineLabel`
    2. `completeProfile.postalCodeLabel`, with the hint `completeProfile.postalCodeHint` under the input
    3. `completeProfile.cityLabel`
  - **Address grid** (own `addr-grid`):
    - below 768 px: one column, 16 px between fields;
    - from 768 px: the street on its own row; postal code and city share the next row (widths 1 : 2);
    - from 1024 px: all three in one row (widths 2 : 1 : 2), so the postal code hint stays on one line;
    - from 768 px every field spans three subgrid rows (label, input, messages), 16 px between columns and after each field. So all inputs of a row stay on one line, even with a long Bengali label or an error.
  - All three inputs have `lang="de"`. "Straße und Hausnummer", "Postleitzahl" and "Ort" inside Bengali labels are wrapped in `<span lang="de">`.
  - **Autocomplete:** `street-address`, `postal-code`, `address-level2`.
  - **Postal code (decided 21.12.2026):** `inputmode="numeric"` and `maxlength="5"`. The validation stays the same.
  - **Sheet footer** (own `sheet-foot`): a 1 px `--border` line over the full width of the card's content, 20 px above the button. 24 px between the last field and the line on phones (8 px plus the 16 px after each field from 768 px).
  - **Main button:** `completeProfile.submit` with the `arrow-right` icon. Button `default`, size `lg` (44 px); full width below 768 px, its own width from 768 px (24 px padding). While submitting: disabled, `aria-busy="true"`, spinner in place of the icon.
- **Account check (DESIGN_HANDOFF §7.8):** in one **status sheet**: a glass card over the full content width (at most 1180 px), padding 24 / 32 / 40 px, at least 280 px high, its content in the middle (as S-16 v1.3).
  - Loading: `userRouteGuard.loadingText`, then a spinner in `--accent-text`.
  - Error: an error alert with the title `userRouteGuard.errorTitle` and the button `userRouteGuard.retryButton`: the Design System secondary button, size `sm` (32 px, 44 px on touch), `rotate-cw` icon (14 px): fill `--secondary`, text `--secondary-foreground`, hover `--secondary-strong`, pressed `--secondary-pressed` with scale .98.
- **After saving:** the app opens Home; there is no success view.
- **Text sizes:** all 13 px texts use the `text-small` token (English 13 / 18 px, Bengali 13 / 21 px). Titles, lead and body use the built Bengali type scale.
- **Invalid field with keyboard focus** (Design System v2.2): 2 px `--destructive` border plus the 4 px focus halo (`--accent-text` 22 %); without focus a 1 px border and a `--destructive` 14 % halo.
- **Primary button pressed:** flat `--primary`, scale .98 (no scale with reduce motion).

## 3. Focus behaviour

- **Focus order:** site header (Log out, language switch, theme switch) → alert or error summary (when shown) → street and number → postal code → city → Save address.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the field.
- **General error (`errors.<code>`) and the account check error:** `role="alert"`; the focus stays where it was.
- **Try again:** the focus stays on the button while the account loads again.

## 4. Text keys

No new keys. The page uses the keys of DESIGN_HANDOFF §7.3, §7.8 and §7.9. The general error shows the real text of `errors.network_error` (DESIGN_HANDOFF §7.14).

## 5. Tokens, rules and contrast

- **Tokens:** none beyond site-header v2.1 and Design System v2.2.
- **New `@utility` rules** (in addition to S-03 to S-13):
  - `addr-sheet`: the padding of the address sheet;
  - `addr-grid`: the 1 / 2 / 3 column address grid with subgrid;
  - `sheet-foot`: the line above the button;
  - `btn-secondary-pressed`: the pressed Try again (Design System v2.2 values).
- **From S-13 v2.2:** `avatar`. The S-08 v1.1 rules `identity` and `field-row-12` are no longer used.

Contrast of every text and UI pair on this page (light / dark; glass over the page colour, without the aurora glows). All pass AA:

| Pair | Light | Dark |
|---|---|---|
| Title: `--foreground` on `--background` | 17.3 | 15.5 |
| Identity line and intro: `--muted-foreground` on `--background` | 7.1 | 8.1 |
| Identity values: `--foreground` on `--background` | 17.3 | 15.5 |
| Labels: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Hints: `--subtle-foreground` on `--glass` | 5.8 | 5.7 |
| Typed text: `--foreground` on `--input-background` | 18.7 | 13.6 |
| Input border: `--input` on `--glass` (non-text 3:1) | 4.1 | 3.8 |
| Field errors: `--destructive` on `--glass` | 6.4 | 7.6 |
| Focus ring: `--ring` on `--glass` (non-text 3:1) | 7.7 | 8.7 |
| Primary button: `--primary-foreground` on `--primary` (bottom of the gradient, and pressed) | 7.9 | 6.8 |
| Primary button: `--primary-foreground` on `--primary-highlight` (top of the gradient) | 9.9 | 10.1 |
| Secondary button: `--secondary-foreground` on `--secondary` / hover `--secondary-strong` / pressed `--secondary-pressed` | 8.4 / 7.3 / 6.4 | 11.5 / 9.9 / 8.4 |
| Error alert and summary: `--destructive` / `--muted-foreground` on `--destructive` 10 % | 5.4 / 6.4 | 6.6 / 6.8 |

- **Avatar initials** (decorative, hidden from screen readers): as S-13 v2.2, light 7.32 (indigo end) to 4.65 (amber end), dark 6.75 to 10.20.
- **Footer line:** `--border`, decorative (the form does not depend on it).

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v1.2 → v1.3

- Built on Design System v2.3: field rows use margins (the 6 px between label, input and messages); a row without messages adds no space.
- The account check sits in a full-width glass status sheet, as S-16 v1.3 (v1.2: a centred column of 560 px). Every page after the login uses the full content width.
- "Try again" is the Design System secondary button (v1.2: the page tint `--primary` 14 %).
- The general error shows the real text of `errors.network_error` (DESIGN_HANDOFF §7.14), not the key.

### Earlier: Changes from the previous version

### v1.1 → v1.2

- The wide user page of S-13 replaces the narrow column of 640 px.
- The page head is the S-13 head: avatar with initials, title in `text-display`, then the identity line where S-13 shows the email, then the intro.
- The identity line is plain text in the head (v1.1: a box with an icon inside the card).
- One address sheet over the full width: from 1024 px street, postal code and city in one row (2 : 1 : 2); from 768 px street on its own row, postal code and city 1 : 2.
- A 1 px line above the button; the button has its own width from 768 px (v1.1: full width).
- New layouts: hover and pressed on Save address, pressed on Try again; a live preview.
- Everything else of v1.1 stays: Design System v2.2, invalid field with focus, ids per layout, the postal code decision.


- **v1.1:** built on Design System v2.2 and site-header v2.1; invalid field with keyboard focus; ids per layout; contrast table; shared field rows select `.field-row > .field-cell`; the postal code field keeps `inputmode="numeric"` and `maxlength="5"`.
- **v1.0:** first version.

## 8. States shown in `design.html`

16 labelled layouts and a live preview (submit empty to see the error summary; a full address shows the spinner):

- account check: loading; error
- form, empty (English and Bengali)
- filled (focus in City, hover on Street)
- failed submit: street and postal code; city
- invalid postal code with keyboard focus
- submitting
- general error
- Try again: focus, hover, pressed
- Save address: focus, hover, pressed

Together the layouts show both themes and both languages. Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
