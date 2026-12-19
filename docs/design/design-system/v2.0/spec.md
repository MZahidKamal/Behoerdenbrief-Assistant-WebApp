# Design System v2.0 — spec

## 1. Version

| Item | Value |
|---|---|
| Title | Behördenbrief Assistant · Design System |
| Version | design-system v2.0 (replaces v1.1) |
| Date | 19.12.2026, approved by the developer |
| Direction | Bold compact: compact sizes, glass cards on an aurora field, serif titles with one italic accent word, light and dark theme |
| Design decisions | Taken by the developer and the design chat (19.12.2026). From DESIGN_HANDOFF only the technical parts apply: stack, routes, fields and their order, validation, text keys, data, behaviour, output format |

## 2. Source

- Built in the design chat on 19.12.2026; `design.html` is the source. Earlier drafts: the design chat's visual-direction canvas (not in the repo), page "Design System v2.0 (draft)" (superseded by this file).

## 3. Themes, layout and focus

### 3.1 Theme

- Three choices: **Light**, **Dark**, **System** (default; follows `prefers-color-scheme`). The choice is stored per user.
- Tokens live on `.light` and `.dark` (class on `<html>`). The theme never depends on the language: English and Bengali use the same values.
- Theme switch: icon button (`sun` / `moon` / `monitor`) in the site header after the language switch; menu 220 px, items 8 px corners, check mark on the active item.

### 3.2 Focus and touch

- Buttons, links, menu items: 2 px `--ring` outline, 2 px offset.
- Inputs: 1 px `--accent-text` border plus a 4 px halo of `--accent-text` at 22 %.
- Controls 36–40 px with a mouse, 44 px on touch (`pointer: coarse`).
- Motion: the light sweep on the main button, the pulsing status dot and the spinner stop with `prefers-reduced-motion: reduce`; hover lift 1 px, 150–200 ms.

### 3.3 Page patterns shown

- **Auth (Login):** two columns from 1024 px (title and the three numbered points left, glass card right, 56 px gap); one column below 1024 px. Orbit rings are hidden below 768 px.
- **Home:** concept only (bento grid 2 : 1 : 1, then 2 columns, then 1). The Home cards are planned and need texts and keys first.

## 4. New text keys

Proposed for the theme switch (English / Bengali):

- `themeSwitch.triggerLabel` (screen reader): Theme: {name} / থিম: {name}
- `themeSwitch.menuLabel`: Theme / থিম
- `themeSwitch.light`: Light / লাইট
- `themeSwitch.dark`: Dark / ডার্ক
- `themeSwitch.system`: System / সিস্টেম

The Home concept uses example texts without keys; they are not part of this version.

## 5. Tokens

### 5.1 Colour (light / dark)

Contrast: text on `--background` / on `--card`.

| Token | Light | Dark | Use | Contrast light | Contrast dark |
|---|---|---|---|---|---|
| `--background` | `#F5F6FA` | `#0E1530` | Page | — | — |
| `--muted` | `#ECEEF5` | `#131B3A` | Disabled, soft fills | — | — |
| `--card` | `#FFFFFF` | `#121A36` | Solid cards, menus | — | — |
| `--card-glass` | `rgb(255 255 255 / .75)` | `rgb(255 255 255 / .04)` | Glass surfaces | — | — |
| `--glass` | `rgb(255 255 255 / .72)` | `rgb(18 26 54 / .66)` | Glass card fill (with 18 px blur) | — | — |
| `--foreground` | `#0B1220` | `#ECEEF6` | Main text | 17.3 / 18.7 | 15.5 / 14.8 |
| `--muted-foreground` | `#4A5368` | `#A7AEC4` | Secondary text, labels | 7.1 / 7.7 | 8.1 / 7.7 |
| `--subtle-foreground` (new) | `#5B6478` | `#8A93AD` | Meta, eyebrows, legal links | 5.5 / 5.9 | 5.9 / 5.6 |
| `--border` | `rgb(11 18 32 / .08)` | `rgb(255 255 255 / .08)` | Hairlines (decorative) | — | — |
| `--border-strong` (new) | `rgb(11 18 32 / .14)` | `rgb(255 255 255 / .14)` | Ghost buttons, chips | — | — |
| `--input` | `#737B90` | `#6B7598` | Field borders | 3.9 / 4.2 | 4.0 / 3.8 |
| `--input-background` (new) | `#FFFFFF` | `rgb(255 255 255 / .04)` | Field fill | — | — |
| `--primary` | `#4338CA` | `#8E95FF` | Main button, links | 7.3 / 7.9 | 6.8 / 6.4 |
| `--primary-highlight` (new) | `#3730A3` | `#B9BDFF` | Top of the button gradient | — | — |
| `--primary-foreground` | `#FFFFFF` | `#0E1530` | Text on primary | 7.9 – 9.9 | 6.8 – 10.1 |
| `--accent-text` (new) | `#4338CA` | `#A5B4FC` | Links, italic accent, input focus | 7.3 / 7.9 | 9.0 / 8.6 |
| `--ring` | `#4338CA` | `#A5B4FC` | Focus outline | 7.3 | 9.0 |
| `--deadline` | `#92400E` | `#F5B94A` | Deadline text, icon; end of the accent gradient | 6.6 / 7.1 | 10.2 / 9.7 |
| `--success` | `#067647` | `#5BD08A` | Success | 5.3 / 5.7 | 9.3 / 8.8 |
| `--destructive` | `#B42318` | `#FF8A80` | Errors, delete | 6.1 / 6.6 | 7.9 / 7.5 |
| `--info` | `#3730A3` | `#AAB4FF` | Info | 9.2 / 9.9 | 9.1 / 8.7 |

Alerts and chips use their status colour at 10 % (fill) and 28 % (inner border) with `color-mix`; the text keeps the full colour. Status is never colour alone: icon or dot plus text.

### 5.2 Surfaces and effects (new)

- **Aurora field** (`.aurora`): three soft radial glows (amber bottom-left 22 %, indigo bottom-right 42 %, sky top 12 %), blurred 10 px; 55 % in light. Plus a 22 px dot grid, masked to the centre.
- **Glass card** (`.ghair`): `--glass` fill, `backdrop-filter: blur(18px) saturate(140%)`, a 1 px gradient hairline (indigo → transparent → amber), shadow `0 30px 80px -30px rgb(0 0 0 / .55)`.
- **Primary button:** vertical gradient `--primary-highlight` → `--primary`, inner top highlight, coloured glow; slow light sweep every 3.5 s.
- **Italic accent word:** gradient text `--accent-text` → `--deadline`; one word per title at most.

### 5.3 Type

Fonts: **Geist** (300, 400, 500, 600), **Geist Mono** (400, 500), **Instrument Serif** (400, italic), **Noto Sans Bengali** (300, 400, 500), **Tiro Bangla** (italic, only for the Bengali accent word). Stack: Geist, Noto Sans Bengali, system-ui, sans-serif.

| Token | English | Bengali |
|---|---|---|
| `text-display` | Instrument Serif 400 · 60/63 (phone 40) | Noto Sans Bengali 300 · 46, line height 1.35 |
| `text-h1` | Instrument Serif 400 · 52/55 (phone 40) | Noto Sans Bengali 300 · line height 1.35 |
| `text-h2` (card title) | Instrument Serif 400 · 38/40 | Noto Sans Bengali 300 · 30 |
| `text-body` | Geist 300 · 14/20 | Noto Sans Bengali 300 · 14, line height 1.6 |
| `text-label` (new) | Geist 400 · 13/18 | same size, 300, line height 1.6 |
| `text-button` (new) | Geist 400 · 15 | same |
| `text-caption` | Geist 400 · 12 | same |
| `text-eyebrow` (new) | Geist Mono 11/16, 0.12 em, uppercase | — (English only) |
| `text-mono` (new) | Geist Mono · numbers, codes, dates, reference numbers | — |

- Serif titles: letter spacing −0.02 em. The italic word uses `<em>`; in Bengali (`:lang(bn)`) the `<em>` switches to Tiro Bangla Italic.
- Bengali line height never below 1.6 (vowel signs and conjuncts).

### 5.4 Radius

| Token | Value | Use |
|---|---|---|
| `--radius-button` | 10 px | Buttons, header switches |
| `--radius-input` | 10 px | Inputs, menus |
| `--radius-menu-item` (new) | 8 px | Items inside menus |
| `--radius-chip` (new) | 8 px | Status chips |
| `--radius-alert` | 10 px | Alerts |
| `--radius-card` | 14 px | Cards, glass card |

No pill shapes.

### 5.5 Spacing and sizes

- Header 64 px, content up to 1180 px, page padding 40 / 24 / 16 px.
- Card padding 32 px (auth), 22 px (bento); gaps 16 px between fields and cards.
- Inputs 40 px, buttons 36 px (large 44 px), header buttons 32 px; all 44 px on touch.

## 6. Tailwind and fonts

- `design.html` uses plain CSS classes for this version (tokens as CSS variables with the names above). The implementation maps them to Tailwind 4 theme tokens (`@theme inline`) and shadcn/ui variants; every component is marked with a `<!-- shadcn: … -->` or `<!-- own: … -->` comment.
- **Fonts:** for the preview only, `design.html` loads the five families from Google Fonts (one link). This is the only external request. In the app, load them with `next/font/google` (self-hosted at build), not from Google at run time.
- Theme: the app needs a theme class on `<html>` before first paint (no flash). How it is stored (`next-themes` or own script) is an implementation decision.

## 7. Changes from v1.1

- New: dark theme and the theme switch (Light / Dark / System).
- Fonts: Noto Sans → Geist, Geist Mono, Instrument Serif; Bengali Noto Sans Bengali 300/400 plus Tiro Bangla Italic for the accent word.
- Compact type: body 16 → 14 px light; labels 14 → 13 px; buttons 14 → 15 px.
- New surfaces: aurora field, glass card with gradient hairline, glowing gradient button, status chips with dots.
- Radius: buttons and inputs stay 10 px; menu items and chips 8 px; cards 16 → 14 px.
- Midnight panel replaced by the dark navy page itself (`#0E1530`), the same in every language.
- All page designs of v1.x (S-03 … S-25) need a new version on v2.0.
