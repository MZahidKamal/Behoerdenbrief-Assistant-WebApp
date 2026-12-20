# Logo v1.0 (Snap)

- **Version:** logo v1.0 (approved 20.12.2026)
- **Design System:** v2.1
- **Date:** 20.12.2026

## 1. Source

- This `design.html` is the source of the design. The files in `svg/` and `png/` are the deliverables.

## 2. The mark

- A monogram B made of two speech bubbles on a 32 × 32 grid.
  - The upper bubble is the letter from the authority.
  - The lower bubble, with its tail, is the answer in Bengali.
  - Inside the lower bubble: a short text line (`--foreground`) and the amber deadline point. A small amber spark sits top right.
- Line: 2.2 units, round joins, a gradient `--brand-indigo` → `--brand-sky` → `--brand-amber`. In the dark theme the mark may carry a soft indigo glow.
- **Small mark (below 24 px):** 2.6-unit line, no text line, no spark, a larger deadline point.

## 3. Motion

- **Loop** (`logo-mark-loop-*.svg`): 4.5 s, endless. The two bubbles fly in from top left and bottom right and click together. A soft ripple of `--brand-sky` spreads from the joint, the spark appears, then the bubbles part. For the loading screen, the splash and the landing page.
- **Once** (site header): the same fly-in, 1 s, then the ripple and the spark; then the mark stands still.
- **Reduce motion:** the app renders the still mark (`logo-mark-*.svg`). SVG animation cannot be stopped by CSS, so the app checks `prefers-reduced-motion` and picks the still file.
- No bouncing, no shaking. The ripple shows once per cycle, not a flash.

## 4. Use

- **Clear space:** ¼ of the mark size on every side.
- **Smallest size:** 16 px, with the small mark.
- **Next to the app name:** mark 32 px in the 64 px header, 8–10 px gap. The mark is decorative there (`aria-hidden="true"`), because the name follows.
- **Alone:** the SVG carries `role="img"` and the title "Behördenbrief Assistant".
- **Do not:** stretch, turn or outline the mark; use colours outside the brand tokens; set it on a busy photo; let the loop run in the header.

## 5. Tokens (new)

| Token | Light | Dark | Use |
|---|---|---|---|
| `--brand-indigo` | `#4338CA` | `#8E95FF` | Gradient start (= `--primary`) |
| `--brand-sky` | `#0284C7` | `#38BDF8` | Gradient middle, ripple |
| `--brand-amber` | `#B45309` | `#F5B94A` | Gradient end, deadline point, spark |

The mark is a logo, not text: the WCAG contrast rule for text does not apply. The text line inside uses `--foreground`.

## 6. Files

**`svg/`**

| File | Use |
|---|---|
| `logo-mark-dark.svg`, `logo-mark-light.svg` | Still mark, from 24 px up |
| `logo-mark-small-dark.svg`, `logo-mark-small-light.svg` | Below 24 px |
| `logo-mark-loop-dark.svg`, `logo-mark-loop-light.svg` | Endless motion |
| `logo-mark-mono-black.svg`, `logo-mark-mono-white.svg` | One colour, for print and letters |
| `app-icon-dark.svg`, `app-icon-light.svg` | Navy or white tile, 7/32 corners, gradient hairline |
| `app-icon-small-dark.svg` | Tile with the small mark |
| `app-icon-maskable-dark.svg` | Full square; the mark sits inside the 80 % safe zone |
| `favicon.svg` | Switches between the light and dark colours with `prefers-color-scheme` |

**`png/`**

| File | Use |
|---|---|
| `app-icon-dark-192.png`, `app-icon-dark-512.png`, `app-icon-light-192.png`, `app-icon-light-512.png` | Web app manifest |
| `app-icon-maskable-dark-512.png` | Manifest, `purpose: "maskable"` |
| `apple-touch-icon.png` | 180 px full square; iOS rounds it |
| `favicon.ico` | 16, 32, 48 px, for older browsers |

## 7. External links in `design.html`

- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500&family=Geist+Mono:wght@400&family=Instrument+Serif:ital@0;1&display=swap`

## 8. Changes from the previous version

First version. It replaces the placeholder gradient tile of Design System v2.1 and closes UI_DESIGN UI-O2 (logo open).
