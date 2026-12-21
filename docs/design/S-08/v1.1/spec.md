# S-08 Complete profile v1.1

- **Version:** S-08 v1.1 (approved 21.12.2026, replaced by v1.2; v1.0 approved 20.12.2026)
- **Design System:** v2.2
- **Built on:** site-header v2.1, logo v1.0
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.

## 2. Layout and components

- **User page (new; S-09 and S-13 use it too):**
  - The logged-in site header (Log out, language switch, theme switch) on the aurora field.
  - One centred column, at most 640 px wide, inside the 1180 px content area. Padding is 16 / 24 / 40 px left and right, and 32 / 48 / 64 px on top.
- **Page head, above the card:**
  - `completeProfile.title` is the page `h1` (`text-h1`). The last word is the accent word: "Complete your *profile*", "আপনার প্রোফাইল সম্পূর্ণ *করুন*".
  - **Accent word:** the app shows the title key as one text and wraps its last word (after the last space) in `<em>`; no extra key. Screen readers read the title as one text.
  - Under it, `completeProfile.introText` in `text-lead` (weight 300, `--muted-foreground`, at most 560 px).
- **Card:** glass (as in S-03), 14 px corners. Padding 32 px from 768 px, 24 px below.
  - **Identity line:** `completeProfile.identityText` as read-only text, in a box with `--foreground` 5 % fill, a 1 px `--border` and 10 px corners. It has a `user-round` icon (16 px, `--subtle-foreground`). The values `{firstName} {lastName}` and `{dateOfBirth}` are in `--foreground`, weight 500.
  - **Fields, in this order:**
    1. `completeProfile.addressLineLabel`
    2. `completeProfile.postalCodeLabel`, with the hint `completeProfile.postalCodeHint` under the input
    3. `completeProfile.cityLabel`

    Postal code and city share one row from 768 px (widths 1 : 2, CSS subgrid with the rows label, input and messages), so both inputs stay on one line when one shows an error. On phones every field has its own row. All three inputs have `lang="de"`.
  - **German words inside Bengali labels:** "Straße und Hausnummer", "Postleitzahl" and "Ort" are wrapped in `<span lang="de">`.
  - **Autocomplete:** `street-address`, `postal-code`, `address-level2`.
  - **Postal code (decided 21.12.2026; added to DESIGN_HANDOFF):** `inputmode="numeric"` and `maxlength="5"`, so phones show the number keypad. The validation stays the same.
  - **Main button:** `completeProfile.submit`. Button `default`, size `lg`, full width, as in S-03.
- **Account check (DESIGN_HANDOFF §7.8):**
  - Loading: the centred `userRouteGuard.loadingText`, then a spinner in `--accent-text`. No card.
  - Error: an error alert with the title `userRouteGuard.errorTitle` and the button `userRouteGuard.retryButton`.
    - The button is Button `secondary` at size `sm`: 32 px (44 px on touch), with a `rotate-cw` icon (14 px). Its fill is `--primary` at 14 % (22 % on hover).
- **After saving:** the app opens Home; there is no success view.
- **Text sizes:** all 13 px texts use the `text-small` token (English 13 / 18 px, Bengali 13 / 21 px). Titles, lead and body use the built Bengali type scale.
- **Invalid field with keyboard focus** (Design System v2.2): the border stays `--destructive` and grows to 2 px, and the normal 4 px focus halo (`--accent-text` 22 %) shows around it; without focus an invalid field has a 1 px border and a `--destructive` 14 % halo.

## 3. Focus behaviour

- **Focus order:** site header (Log out, language switch, theme switch) → page title → alert or error summary (when shown) → street and number → postal code → city → Save address.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the field.
- **General error (`errors.<code>`) and the account check error:** `role="alert"`; the focus stays where it was.
- **Try again:** the focus stays on the button while the account loads again.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.3, §7.8 and §7.9. The texts of `errors.*` are not in the handoff; the design shows the key (`[errors.network_error]`).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2.
- **New `@utility` rules** (in addition to S-03 to S-06):
  - `field-row-12`: the 1 : 2 row from 768 px;
  - `identity`: the read-only box.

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
| Primary button: `--primary-foreground` on `--primary` (bottom of the gradient) | 7.9 | 6.8 |
| Primary button: `--primary-foreground` on `--primary-highlight` (top of the gradient) | 9.9 | 10.1 |
| Neutral note: `--muted-foreground` / `--foreground` on `--foreground` 5 % | 6.8 / 16.5 | 7.0 / 13.3 |
| Secondary button: `--foreground` on `--primary` 14 % / hover 22 % / pressed 30 % | 14.6 / 12.6 / 10.9 | 12.0 / 10.2 / 8.8 |
| Error alert and summary: `--destructive` / `--muted-foreground` on `--destructive` 10 % | 5.4 / 6.4 | 6.6 / 6.8 |
| Text on the page: `--foreground` / `--muted-foreground` on `--background` | 17.3 / 7.1 | 15.5 / 8.1 |

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v1.0 → v1.1

- Decided 21.12.2026: the postal code field keeps `inputmode="numeric"` and `maxlength="5"` (v1.0 showed this as a proposal).

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- Invalid field with keyboard focus: 2 px `--destructive` border plus the focus halo (Design System v2.2); v1.0 showed it the same as without focus.
- Every labelled layout has its own ids, so every label and error summary link works in every layout.
- A contrast table of every text and UI pair (§5).
- Shared field rows: the subgrid rule now selects `.field-row > .field-cell`, so postal code and city stay on one line when a label wraps (v1.0 only looked right while the labels had the same height).
- New layout: invalid postal code with focus (light, Bengali).

### Earlier: Changes from the previous version


First version.

## 8. States shown in `design.html`

13 labelled layouts:

- account check: loading; error
- form, empty (English and Bengali)
- filled
- failed submit: street and postal code; city
- submitting
- general error
- focus on Try again; hover on Try again
- focus on Save address
- invalid postal code with keyboard focus (v1.1)

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
