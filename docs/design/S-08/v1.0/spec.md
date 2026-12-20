# S-08 Complete profile v1.0

- **Version:** S-08 v1.0 (approved 20.12.2026)
- **Design System:** v2.1
- **Built on:** site-header v2.0, logo v1.0
- **Date:** 20.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.

## 2. Layout and components

- **User page (new; S-09 and S-13 use it too):**
  - The logged-in site header (Log out, language switch, theme switch) on the aurora field.
  - One centred column, at most 640 px wide, inside the 1180 px content area. Padding is 16 / 24 / 40 px left and right, and 32 / 48 / 64 px on top.
- **Page head, above the card:**
  - `completeProfile.title` is the page `h1` (`text-h1`). The last word is the accent word: "Complete your *profile*", "আপনার প্রোফাইল সম্পূর্ণ *করুন*".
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
  - **Postal code (design proposal, not in DESIGN_HANDOFF):** `inputmode="numeric"` and `maxlength="5"`, so phones show the number keypad. The validation stays the same.
  - **Main button:** `completeProfile.submit`. Button `default`, size `lg`, full width, as in S-03.
- **Account check (DESIGN_HANDOFF §7.8):**
  - Loading: the centred `userRouteGuard.loadingText`, then a spinner in `--accent-text`. No card.
  - Error: an error alert with the title `userRouteGuard.errorTitle` and the button `userRouteGuard.retryButton`.
    - The button is Button `secondary` at size `sm`: 32 px (44 px on touch), with a `rotate-cw` icon (14 px). Its fill is `--primary` at 14 % (22 % on hover).
- **After saving:** the app opens Home; there is no success view.
- **Text sizes:** all 13 px texts use the `text-small` token (English 13 / 18 px, Bengali 13 / 21 px). Titles, lead and body use the built Bengali type scale.

## 3. Focus behaviour

- **Focus order:** site header (Log out, language switch, theme switch) → page title → alert or error summary (when shown) → street and number → postal code → city → Save address.
- **Failed submit:** the error summary takes the focus. Its links move the focus to the field.
- **General error (`errors.<code>`) and the account check error:** `role="alert"`; the focus stays where it was.
- **Try again:** the focus stays on the button while the account loads again.

## 4. New text keys

None. The page uses the keys of DESIGN_HANDOFF §7.3, §7.8 and §7.9. The texts of `errors.*` are not in the handoff; the design shows the key (`[errors.network_error]`).

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.0.
- **New `@utility` rules** (in addition to S-03 to S-06):
  - `field-row-12`: the 1 : 2 row from 768 px;
  - `identity`: the read-only box.
- **Text pairs:** only existing tokens of Design System v2.1, all AA (the same pairs as S-04 and S-05).

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes from the previous version

First version.

## 8. States shown in `design.html`

12 labelled layouts:

- account check: loading; error
- form, empty (English and Bengali)
- filled
- failed submit: street and postal code; city
- submitting
- general error
- focus on Try again; hover on Try again
- focus on Save address

Each in the light and the dark theme and in English and Bengali.
