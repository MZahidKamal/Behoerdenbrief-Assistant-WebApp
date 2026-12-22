# S-09 Home v2.2

- **Version:** S-09 v2.2 (approved 21.12.2026; v2.1 approved 21.12.2026, v2.0 approved 20.12.2026)
- **Design System:** v2.3
- **Built on:** site-header v2.1, logo v1.0, S-13 v2.2 (wide user page, account check)
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.

## 2. Layout and components

- **Scope:** only the part of Home that is built today (DESIGN_HANDOFF §7.10): the account check, the title, and the link to the profile. The planned cards are not drawn; they come in a later version, when the developer asks.
- **Wide user page (as in S-13 v2.2):**
  - The logged-in site header on the aurora field.
  - The content is as wide as the header row, at most 1180 px. Padding is 16 / 24 / 40 px left and right, and 32 / 48 / 56 px on top. There is 32 px between the title and the link grid.
- **Title:** `dashboard.title` is the page `h1` (`text-display`), the whole word as the accent word.
- **Link grid (new):**
  - 1 column; 2 columns from 768 px; 3 columns from 1024 px; 16 px gap.
  - Today it holds only the profile link, in the first cell. Later links and cards sit beside it.
- **Link card (new):** the profile link (`dashboard.profileLink`, `href="/profile"`) is drawn as a glass card. The whole card is one link.
  - **Card:** min height 88 px, padding 20 px top and bottom, 24 px left and right, 14 px corners.
    - Fill `--glass` with an 18 px blur; inner 1 px `--border-strong`; shadow `--theme-shadow-float`.
    - 16 px between the parts. No underline: the card shape and the arrow show that it is a link.
  - **Icon tile:** 44 × 44 px, 10 px corners, a gradient from `--brand-indigo` to `--brand-sky` (140°), and a `user-round` icon (20 px) in `--background`. Decorative (`aria-hidden="true"`).
  - **Label:** `dashboard.profileLink` in Instrument Serif, `text-h2`, `--foreground`. In Bengali it uses weight 300 and the built Bengali scale (20 / 32 px).
  - **Arrow:** `arrow-right`, 18 px, `--muted-foreground`. Decorative.
  - **Hover:** the fill becomes `--brand-indigo` 8 % over `--glass`. The arrow turns `--foreground` and moves 3 px to the right in 150 ms; with "reduce motion" it does not move.
  - **Pressed:** `--brand-indigo` 14 % over `--glass`.
  - **Focus:** 2 px `--ring` ring with a 2 px offset.
  - In the app it stays a plain link to `/profile`. It is not a button and not a heading.
- **Account check (DESIGN_HANDOFF §7.8):** as in S-08 v1.3 (loading text with spinner; error alert with Try again, the Design System secondary button), in one **status sheet**: a glass card over the full content width (at most 1180 px), padding 24 / 32 / 40 px, at least 280 px high, its content in the middle (as S-16 v1.3).

## 3. Focus behaviour

- **Focus order:** site header (Log out, language switch, theme switch) → profile link.
- **Account check error:** `role="alert"`; the focus stays where it was. Try again keeps the focus while the account loads again.

## 4. New text keys

None. The page uses `dashboard.title` and `dashboard.profileLink` (§7.10) and the keys of §7.8.

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2.
- **New `@utility` rules** (in addition to S-03 to S-13):
  - `link-card`, `link-card-hover`, `link-card-pressed`: the link card and its frame classes;
  - `link-tile`: the icon tile;
  - `link-arrow`: the arrow and its hover move.

Contrast of every text and UI pair on this page (light / dark; glass over the page colour, without the aurora glows). All pass AA:

| Pair | Light | Dark |
|---|---|---|
| Link card: `--foreground` at rest / hover (indigo 8 %) / pressed (indigo 14 %) | 18.3 / 16.0 / 14.6 | 15.1 / 13.3 / 12.0 |
| Labels, body text: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Focus ring: `--ring` on `--glass` (non-text 3:1) | 7.7 | 8.7 |
| Text on the page: `--foreground` / `--muted-foreground` on `--background` | 17.3 / 7.1 | 15.5 / 8.1 |
| Error alert and summary: `--destructive` / `--muted-foreground` on `--destructive` 10 % | 5.4 / 6.4 | 6.6 / 6.8 |
| Secondary button: `--secondary-foreground` on `--secondary` / hover `--secondary-strong` / pressed `--secondary-pressed` | 8.4 / 7.3 / 6.4 | 11.5 / 9.9 / 8.4 |
- **Icon in the tile** (decorative):
  - light: 7.32 at the indigo end, 3.79 at the sky end;
  - dark: 6.75 at the indigo end, 8.39 at the sky end.

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v2.1 → v2.2

- Built on Design System v2.3 (no change to the link card).
- The account check sits in a full-width glass status sheet, as S-16 v1.3 (v2.1: a centred column of 640 px). Every page after the login uses the full content width.
- "Try again" is the Design System secondary button (v2.1: the page tint `--primary` 14 %).

### Earlier: Changes from the previous version

### v2.0 → v2.1

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- A contrast table of every text and UI pair (§5); v2.0 gave only the icon tile.
- Every labelled layout has its own ids.
- No change to the look of the page.



- S-09 v1.0 was a draft on Design System v1.1 and was never approved.
- v2.0 is a new design on Design System v2.1:
  - the wide user page;
  - the title as `text-display`;
  - the profile link as a link card in a link grid, instead of a plain text link.

## 8. States shown in `design.html`

12 labelled layouts and a live preview:

- account check: loading; error; focus on Try again; hover on Try again
- Home (English and Bengali, light and dark)
- hover on the profile link (light and dark)
- focus on the profile link
- pressed profile link

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
