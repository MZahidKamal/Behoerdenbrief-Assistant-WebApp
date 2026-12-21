# S-25 Not found v2.1

- **Version:** S-25 v2.1 (approved 21.12.2026; v2.0 approved 20.12.2026)
- **Design System:** v2.2
- **Built on:** site-header v2.1, logo v1.0
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design. `screens.html` shows it at the four widths.

## 2. Layout and components

- **Scope:** the built 404 page (DESIGN_HANDOFF §7.12). The planned general error page and the offline banner are not drawn.
- **Header:** the site header v2.0. The page can show to logged-out users (no Log out) and logged-in users (with Log out); both are drawn.
- **Page:**
  - The content area is at most 1180 px wide, with the padding of the header row (16 / 24 / 40 px).
  - Top padding is 40 / 56 / 64 px; bottom padding is 64 / 80 / 96 px.
  - `overflow-x: clip`, so the decorative thread never makes the page scroll sideways.
- **Grid (new, `nf-grid`):**
  - One column, 40 px gap.
  - From 1024 px: two equal columns (text, then the picture), 48 px gap, centred vertically, at least 560 px high.
  - Below 1024 px the picture sits under the text.
- **Text column:** at most 520 px wide, 20 px between the parts.
  1. **Label "404":** Geist Mono, 13 / 18 px (no Bengali text), weight 500, letter spacing 0.14 em, `--brand-amber`. Decorative (`aria-hidden="true"`).
  2. **Title:** `notFound.title` is the page `h1` (`text-display`, Instrument Serif; Bengali weight 300 and the built Bengali scale). The last word is the accent word ("Page not *found*", "পাতাটি খুঁজে পাওয়া *যায়নি*").
  3. **Text:** `notFound.text` (`text-lead`, weight 300, `--muted-foreground`).
  4. **Link:** `notFound.startPageLink` with an `arrow-right` icon (16 px), styled as Button `default`, size `lg`. Target (decided 21.12.2026): `/dashboard` when the user is logged in, `/login` when not (`/` is an empty placeholder today). The text stays "Go to the start page".
     - 44 px high, 20 px side padding, 15 px text.
     - As wide as its text from 768 px; full width on phones.
     - Hover, pressed and focus are those of the primary button. It stays a link (`<a>`), not a button.
- **Picture "the lost letter" (new, decorative):** the whole picture is `aria-hidden="true"` and the SVG has `focusable="false"`.
  - **Box (`nf-art`):** 320 px high on phones, 440 px from 768 px, 540 px from 1024 px. A soft glow behind it: `--brand-indigo` 22 % fading to transparent.
  - **Orbits (`nf-orbits`, `nf-ring`):** three rings around the centre.
    - Outer: 1 px `--brand-indigo` 22 %.
    - Middle (76 %): dashed 1 px `--brand-sky` 25 %.
    - Inner (52 %): 1 px `--brand-amber` 18 %.
    - Size of the outer ring: 300 px; 420 px from 768 px; 440 px from 1024 px; 520 px from 1280 px.
  - **Moving points (`nf-spin`, `nf-dot`):** each with a soft glow in its own colour.
    - Amber, 12 px, on the outer ring: one turn in 38 s.
    - Sky, 8 px, on the middle ring: one turn in 60 s, the other way.
    - Indigo, 6 px, on the inner ring: one turn in 24 s.
  - **Letter (`nf-letter`, `nf-env`):** 250 px wide; 320 px from 768 px; 360 px from 1280 px; turned −8°.
    - Fill `--card`. Edge and front flap: 2 px with a gradient `--brand-indigo` → `--brand-sky` → `--brand-amber`.
    - Folds: 1.5 px `--border-strong`.
    - Postmark: two amber circles (`--brand-amber`, the outer one dashed) with "404" in Instrument Serif italic, 20 px.
  - **Float (`nf-float`):** the letter moves 14 px up and turns from −8° to −5° and back, 6 s each way.
  - **Thread (`nf-thread`):** a dotted curve (2 px, dots every 12 px, `--brand-indigo` 35 %) from below left to the letter, starting at a 5 px `--brand-sky` point. It does not move.
  - **Reduce motion:** with "reduce motion" the points and the letter stand still.

## 3. Focus behaviour

- **Focus order:** site header (Log out when logged in, language switch, theme switch) → start page link.
- The picture and the "404" label are not focusable and are hidden from screen readers.

## 4. New text keys

None. The page uses `notFound.title`, `notFound.text` and `notFound.startPageLink` (§7.12).

- **Title and accent word (exact keys):** no new key. The `h1` shows `notFound.title` and wraps its last word (after the last space) in `<em>`, the same rule as every page title:
  - English: `notFound.title` "Page not found" → "Page not " + `<em>`"found"`</em>`.
  - Bengali: `notFound.title` "পাতাটি খুঁজে পাওয়া যায়নি" → "পাতাটি খুঁজে পাওয়া " + `<em>`"যায়নি"`</em>`.
  - Screen readers read the title as one text. If the developer prefers keys, they would be `notFound.titleStart` ("Page not" / "পাতাটি খুঁজে পাওয়া") and `notFound.titleAccent` ("found" / "যায়নি"), with `notFound.title` kept for the document title.
- **"404":** the label and the postmark are a number, not a text, so they need no key and no translation.

## 5. Changed or new tokens

- **Tokens:** none beyond site-header v2.1 and Design System v2.2.
- **New `@utility` rules** (in addition to S-03 to S-13):
  - `nf-grid` (layout);
  - `nf-art`, `nf-orbits`, `nf-ring`, `nf-ring-2`, `nf-ring-3` (picture box and orbits);
  - `nf-spin`, `nf-spin-2`, `nf-spin-3`, `nf-dot`, `nf-dot-1`, `nf-dot-2`, `nf-dot-3` (moving points);
  - `nf-letter`, `nf-float`, `nf-env`, `nf-fold`, `nf-stamp` (letter);
  - `nf-thread`, `nf-thread-end` (thread).
- **New keyframes:** `nf-spin` (one full turn) and `nf-float` (14 px up, −8° to −5°).

Contrast of every text and UI pair on this page (light / dark; glass over the page colour, without the aurora glows). All pass AA:

| Pair | Light | Dark |
|---|---|---|
| Text on the page: `--foreground` / `--muted-foreground` on `--background` | 17.3 / 7.1 | 15.5 / 8.1 |
| Primary button: `--primary-foreground` on `--primary` (bottom of the gradient) | 7.9 | 6.8 |
| Primary button: `--primary-foreground` on `--primary-highlight` (top of the gradient) | 9.9 | 10.1 |
| Focus ring: `--ring` on `--background` (non-text 3:1) | 7.3 | 9.0 |
| "404" label: `--brand-amber` on `--background` (decorative) | 4.6 | 10.2 |

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v2.0 → v2.1

- Decided 21.12.2026: the link goes to `/dashboard` when logged in and to `/login` when logged out; the layouts use these targets (v2.0: `/`).

- Built on Design System v2.2 and site-header v2.1 (menus close with a fade, items 2 px apart, dark `--accent` `#242B44`).
- The exact keys of the title and its accent word (§4): no new key; the app wraps the last word of `notFound.title`.
- A contrast table of every text and UI pair (§5).
- Every labelled layout has its own ids.
- No change to the look of the page.

### Earlier: Changes from the previous version


- S-25 v1.0 was a draft on Design System v1.1 and was never approved.
- v2.0 is a new design on Design System v2.1:
  - the lost letter picture;
  - the decorative "404" label;
  - the accent word in the title;
  - the start page link styled as the primary button at size `lg`.
- Additions that need the developer's approval (§5 of the handoff: nothing added without approval):
  - the "404" label and the picture;
  - the title split for the accent word;
  - the link target: the handoff does not name it, and the design uses `/`, which is an empty placeholder today. For logged-in users `/dashboard` may fit better.

## 8. States shown in `design.html`

7 labelled layouts and a live preview:

- Not found, logged out (English and Bengali)
- Not found, logged in (English and Bengali)
- hover on the start page link
- focus on the start page link
- pressed start page link

Together the layouts show both themes and both languages.

Each labelled layout has its own ids (suffix `-f1`, `-f2`, …), so every label, hint and error summary link points to the field of its own layout.
