# Site footer v1.0

- **Version:** site-footer v1.0 (approved 22.12.2026; new)
- **Design System:** v2.3
- **Goes with:** site-header v2.2
- **Logo:** logo v1.0
- **Date:** 22.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. What the footer is

- One footer at the end of every page, logged in or out: user pages, auth pages and admin pages.
- On pages that are shorter than the window, the footer sits at the bottom of the window (the page is a column at least as high as the window, the content grows, the footer comes last).
- It replaces the centred legal links under the card of the auth pages (DESIGN_HANDOFF §7.2). The auth pages keep their card; only the links move into the footer.
- Content up to 1180 px with the header padding: 40 / 24 / 16 px (from 1024 px, from 768 px, below 768 px), so its edges line up with the header and the page content.
- Padding: 24 px top and bottom, 28 px from 768 px.
- A quiet 1 px line on top over the full width: `--border-strong`, fading out at both ends (transparent → `--border-strong` from 18 % to 82 % → transparent). No glass, no glow: the footer stays calmer than the header.
- No background of its own; the aurora field shows through.

## 3. Parts

| Part | Look |
|---|---|
| Logo | logo v1.0 mark, 20 px, still (no motion), decorative (`aria-hidden="true"`), 1 px down to sit on the first text line |
| Copyright line | `text-small` (13 / 18; Bengali 13 / 21), weight 400, `--subtle-foreground`; 8 px after the logo; wraps under itself, not under the logo |
| Legal links | Impressum, Datenschutz, AGB, in this order, German in both languages (`lang="de"`), `text-small`, 20 px apart (4 px between rows when they wrap) |
| Legal navigation | a `nav` landmark named `authLayout.footerNavigationLabel` (Legal pages / আইনি পাতা), with a list of the three links |

Layout:

- From 768 px: one row. The logo and the copyright line on the left, the links on the right, 24 px at least between them, centred on one line.
- Below 768 px: two rows, both left-aligned. The copyright line first, the links 12 px under it.

## 4. Links

| State | Look |
|---|---|
| Rest | `--subtle-foreground`, no underline |
| Hover | `--foreground`, underline in the text colour, 3 px offset |
| Pressed | `--primary-highlight`, underline |
| Focus | 2 px `--ring` outline with 2 px offset, 4 px corners |
| Touch | at least 44 × 44 px (`pointer: coarse`) |
| Motion | colour and underline change in 150 ms, `--ease-enter` |

- The links open the legal pages. Where they open (same tab or a new tab) stays as built for the auth pages today.
- The `@utility` rule `foot-link` in the style block holds these values. `foot-link-hover`, `foot-link-focus` and `foot-link-pressed` only draw the states in the layouts.

## 5. Text

| Text | English | Bengali |
|---|---|---|
| Copyright line | © 2026 Behördenbrief Assistant. All rights reserved. | © 2026 Behördenbrief Assistant. সর্বস্বত্ব সংরক্ষিত। |
| Navigation name | `authLayout.footerNavigationLabel`: Legal pages | আইনি পাতা |
| Links | `authLayout.footerImpressum`, `footerDatenschutz`, `footerAgb`: Impressum, Datenschutz, AGB | the same German words |

- The copyright line is a **new text**. It is not in DESIGN_HANDOFF §7. The English text is the developer's (22.12.2026). The Bengali text is a translation by the design team and still needs the developer's check.
- "Behördenbrief Assistant" in the line is the app name (`layout.appName`) with `lang="de"`.
- The year is the current year.
- The legal link texts and the navigation name are today keys of `authLayout`, used on the auth pages only. On every page they are needed outside that group; where the keys live is the developer's choice.

## 6. Focus behaviour

- The footer comes last in the focus order of every page: after the page content, the links Impressum → Datenschutz → AGB.
- The copyright line and the logo take no focus.

## 7. Tokens

No token is new or changed. The style block holds every Design System v2.3 token. The footer uses `--subtle-foreground`, `--foreground`, `--primary-highlight`, `--ring`, `--border-strong`, `--radius-button` (header home link in the layouts), `--ease-enter`, and the brand tokens of logo v1.0 for the mark.

Every text and UI pair on `--background` (the aurora field is a soft glow over it), light / dark, all AA:

| Pair | Light | Dark |
|---|---|---|
| Copyright line, links at rest: `--subtle-foreground` on `--background` | 5.5 | 5.9 |
| Link hover: `--foreground` on `--background` | 17.3 | 15.5 |
| Link pressed: `--primary-highlight` on `--background` | 9.2 | 10.1 |
| Focus ring: `--ring` on `--background` (non-text 3:1) | 7.3 | 9.0 |

The top line (`--border-strong`) is a decorative divider, not a boundary of a control. The logo is a brand mark.

`@utility` rules: new `site-foot` (the top line), `foot-link`, `foot-link-hover`, `foot-link-focus`, `foot-link-pressed`; `page-frame` (a column at least 640 px high) only lays out the layouts of `design.html`. The layouts' header uses `home-link`, `home-link-focus` and `home-link-pressed` of site-header v2.2.

Bengali type uses the built scale (DESIGN_HANDOFF §3.3): every Bengali text has line height 1.6 or more.

## 8. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 9. Changes

### v1.0

- New. One footer on every page, logged in or out: logo, copyright line, legal links.
- The auth pages lose their centred legal links under the card; the footer carries them.

## 10. States shown in `design.html`

Live preview (logged in and logged out, light and dark; the links stay on the page; the header menus are in site-header v2.2), then 6 labelled layouts:

- user page with the footer (light English, dark Bengali)
- auth page with the footer, logged out (light English, dark Bengali)
- footer links: hover, focus and pressed (dark English, light Bengali)

The page content in the layouts is a grey placeholder; the real pages are in their own folders. Below 768 px the footer stacks (resize the window or use `screens.html`). Touch sizes (44 px) show only on a touch screen.
