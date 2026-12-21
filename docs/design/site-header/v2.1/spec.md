# Site header v2.1

- **Version:** site-header v2.1 (approved 21.12.2026; v2.0 approved 20.12.2026)
- **Design System:** v2.2
- **Logo:** logo v1.0
- **Date:** 21.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. What the header is

- 64 px glass bar (`--glass`, 18 px blur) on the aurora field, with a 1 px glowing hairline under it (`--accent-text` → `--deadline`). The header is not sticky.
- Content up to 1180 px, page padding 40 / 24 / 16 px (Design System v2.2 `spec.md` §5.5).
- Left: the logo (logo v1.0, 32 px, inline SVG, decorative, `aria-hidden="true"`) and the app name `layout.appName` with `lang="de"`.
  - The name is set in Instrument Serif 23 px (19 px below 768 px). The last word ("Assistant") is the accent word: italic with the gradient `--accent-text` → `--deadline`.
  - The full name stays one text for screen readers (a visually hidden copy). The visible copy is split into two spans and is `aria-hidden`.
  - Below 768 px the name stacks on two lines.
- Right, in this order: Log out (only while logged in), the language switch, the theme switch.
  - All three are Button `ghost`: 32 px high, 10 px corners, 13 px text at weight 400; hover `--accent`, pressed `--foreground` 10 % and scale .98 (v2.1; no scale with "reduce motion"); 44 px on `pointer: coarse`.
  - Below 768 px Log out shows its `log-out` icon only. Its text `logout.button` stays its accessible name (`aria-label`).
  - Below 768 px the language switch shows its flag and chevron only. The short code stays for screen readers.
- Menus (language, theme): DropdownMenu, 220 px wide, 6 px padding, `--popover`, 10 px corners, 1 px `--border-strong`, `--shadow-menu`.
  - The menu label is an eyebrow: Geist Mono 11 px uppercase; in Bengali Noto Sans Bengali 12 px, no uppercase.
  - Items are 36 px high (44 px on touch), 8 px corners, 2 px apart (v2.1). Active item: `--primary` 16 % and a `check` icon. Hover: `--accent` (dark `#242B44`, Design System v2.2).
  - Opening: 150 ms, `--ease-enter`, opacity 0 → 1 and 4 px down to its place (`menu-in`).
  - Closing (v2.1): 150 ms, `--ease-exit`, opacity 1 → 0 and 4 px up (`menu-out`), then the menu is removed. The focus goes back to the trigger at once, not after the animation; `aria-expanded` turns `false` at once.
  - With "reduce motion" a menu opens and closes without animation.
- Language saving: the trigger stays enabled, with `aria-busy="true"`, a 1 px `--border` ring, `--muted-foreground` text and a spinner in place of the chevron.
- Logout failed: a compact error alert under the header, aligned right inside the content, with `role="alert"`.
  - Look: `--destructive` at 10 % fill and 28 % inner border, 10 px corners, `circle-alert` 16 px, text 13 px / 500.
- Logo motion: in the header the logo plays the "once" motion of logo v1.0 when the page loads (1 s), then stands still. With "reduce motion" the app renders the still logo (SVG animation cannot be stopped by CSS).

## 3. Focus behaviour

- Focus order: Log out → language switch → theme switch → page content.
- Focus look: 2 px `--ring` outline with 2 px offset; menu items −2 px (inside).
- Opening a menu moves the focus to its active item. Arrow keys, Home and End move between items.
- Escape, a choice or a click outside closes the menu. Escape and a choice return the focus to the trigger.
- Choosing a language: the focus stays on the language trigger while it saves.
- Logout failed: the alert is announced (`role="alert"`); the focus stays where it was.

## 4. New text keys

None. The header uses the keys of DESIGN_HANDOFF §7.1 (`layout.*`, `logout.*`, `languageSwitch.*`, `themeSwitch.*`).

## 5. Changed or new tokens

The style block of `design.html` holds every Design System v2.2 token (v2.1 as built in TASKS T-433, plus the dark `--accent` of v2.2), including `--theme-shadow-menu` and `--theme-shadow-float` read by `--shadow-menu` and `--shadow-float`. New in v2.0 and kept:

| Token | Light | Dark | Use | Contrast |
|---|---|---|---|---|
| `--brand-indigo` | `#4338CA` | `#8E95FF` | Logo gradient start | no text |
| `--brand-sky` | `#0284C7` | `#38BDF8` | Logo gradient middle, ripple | no text |
| `--brand-amber` | `#B45309` | `#F5B94A` | Logo gradient end, deadline point, spark | no text |
| `--aurora-opacity` | `.55` | `1` | Strength of the aurora glows (55 % in light, Design System v2.2 §5.2) | — |
| `--dot-grid` | `rgb(11 18 32 / .08)` | `rgb(255 255 255 / .10)` | Dot grid of the aurora field | — |

Text pairs in the header use existing tokens only. Every pair (light / dark), all AA:

| Pair | Light | Dark |
|---|---|---|
| App name, Log out text: `--foreground` on `--glass` | 18.3 | 15.1 |
| Theme icon, Log out at rest: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Chevron: `--subtle-foreground` on `--glass` (non-text 3:1) | 5.8 | 5.7 |
| Menu items: `--popover-foreground` on `--popover` | 18.7 | 14.4 |
| Menu label: `--subtle-foreground` on `--popover` | 5.9 | 5.5 |
| Active item: `--foreground` on `--primary` 16 % over `--popover` | 14.4 | 11.0 |
| Check icon: `--accent-text` on the active item (non-text 3:1) | 6.1 | 6.4 |
| Hover (controls and items): `--foreground` / `--muted-foreground` on `--accent` | 15.3 / 6.3 | 12.1 / 6.3 |
| Pressed: `--foreground` on `--foreground` 10 % over `--glass` | 14.9 | 11.7 |
| Logout error: `--destructive` on `--destructive` 10 % over `--background` | 5.2 | 6.8 |
| Focus ring `--ring` on `--glass` / on `--popover` (non-text 3:1) | 7.7 / 7.9 | 8.7 / 8.4 |

The app name gradient word and the logo are decorative or brand marks; the name stays readable as one text for screen readers.

New `@utility` rules: `glass-bar`, `brand-glow`, `menu-surface` (v2.1: flex column, 2 px gap), `menu-label`, `animate-menu-in`, `animate-menu-out` (v2.1, with `@keyframes menu-out`), `alert-error`, `text-accent-gradient`; `aurora` as in Design System v2.2.

Changed token (Design System v2.2): dark `--accent` `#242B44` (was `#1B223C`). Bengali type uses the built scale (DESIGN_HANDOFF §3.3): every Bengali text has line height 1.6 or more; 13 px texts use `text-small` (13 / 21).

## 6. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 7. Changes

### v2.0 → v2.1

- Built on Design System v2.2.
- Menus close with `menu-out` (150 ms, `--ease-exit`); two new layouts show a closing menu, with the focus back on the trigger.
- Menu items are 2 px apart.
- Ghost pressed: scale .98 as well as `--foreground` 10 %.
- Dark `--accent` `#242B44`, so hover shows on `--popover`.
- Bengali: the built type scale; no Bengali text below line height 1.6 (v2.0 had the 13 / 18 menu label line and older title values in its style block).
- A contrast table of every text and UI pair (§5).

### v1.1 → v2.0

- Built on Design System v2.1: light and dark theme, glass bar, aurora field, 64 px.
- New: logo v1.0 next to the app name; the app name in the serif with the accent word.
- New: theme switch after the language switch (Light / Dark / System).
- Header controls are ghost buttons (32 px, 10 px; 44 px on touch); the language switch is no longer outline.
- Phone: stacked app name, icon-only Log out, flag-only language switch.
- Content width 1180 px and page padding 40 / 24 / 16 px (v1.1: 1280 px, 32 / 24 / 16 px).

## 8. States shown in `design.html`

Live preview (mouse and keyboard; menus open and close with their motion), then 20 labelled layouts:

- logged out
- logged in (Bengali with the longest Log out text)
- language menu open
- theme menu open
- language saving
- logout failed
- focus on each control
- hover
- pressed
- touch screen
- theme menu closing, language menu closing (v2.1)

Together the layouts show both themes and both languages.
