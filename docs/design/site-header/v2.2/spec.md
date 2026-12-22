# Site header v2.2

- **Version:** site-header v2.2 (approved 22.12.2026; v2.1 approved 21.12.2026, v2.0 approved 20.12.2026)
- **Design System:** v2.3
- **Logo:** logo v1.0
- **Goes with:** site-footer v1.0
- **Date:** 22.12.2026

## 1. Source

- This `design.html` is the source of the design.

## 2. What the header is

- 64 px glass bar (`--glass`, 18 px blur) on the aurora field, with a 1 px glowing hairline under it (`--accent-text` → `--deadline`). The header is not sticky.
- Content up to 1180 px, page padding 40 / 24 / 16 px (Design System `spec.md` §5.5).
- Left: the **home link** (new in v2.2). The logo and the app name are one link.
  - The logo: logo v1.0, 32 px, inline SVG, decorative, `aria-hidden="true"`.
  - The app name: `layout.appName` with `lang="de"`, in Instrument Serif 23 px (19 px below 768 px). The last word ("Assistant") is the accent word: italic with the gradient `--accent-text` → `--deadline`.
  - The full name stays one text for screen readers (a visually hidden copy). The visible copy is split into two spans and is `aria-hidden`. So the link's accessible name is the app name. No new text key.
  - Below 768 px the name stacks on two lines.
- Right, in this order: Log out (only while logged in), the language switch, the theme switch.
  - All three are Button `ghost`: 32 px high, 10 px corners, 13 px text at weight 400; hover `--accent`, pressed `--foreground` 10 % and scale .98 (no scale with "reduce motion"); 44 px on `pointer: coarse`.
  - Below 768 px Log out shows its `log-out` icon only. Its text `logout.button` stays its accessible name (`aria-label`).
  - Below 768 px the language switch shows its flag and chevron only. The short code stays for screen readers.
- Menus (language, theme): DropdownMenu, 220 px wide, 6 px padding, `--popover`, 10 px corners, 1 px `--border-strong`, `--shadow-menu`.
  - The menu label is an eyebrow: Geist Mono 11 px uppercase; in Bengali Noto Sans Bengali 12 px, no uppercase.
  - Items are 36 px high (44 px on touch), 8 px corners, 2 px apart. Active item: `--primary` 16 % and a `check` icon. Hover: `--accent`.
  - Opening: 150 ms, `--ease-enter`, opacity 0 → 1 and 4 px down to its place (`menu-in`).
  - Closing: 150 ms, `--ease-exit`, opacity 1 → 0 and 4 px up (`menu-out`), then the menu is removed. The focus goes back to the trigger at once, not after the animation; `aria-expanded` turns `false` at once.
  - With "reduce motion" a menu opens and closes without animation.
- Language saving: the trigger stays enabled, with `aria-busy="true"`, a 1 px `--border` ring, `--muted-foreground` text and a spinner in place of the chevron.
- Logout failed: a compact error alert under the header, aligned right inside the content, with `role="alert"`.
  - Look: `--destructive` at 10 % fill and 28 % inner border, 10 px corners, `circle-alert` 16 px, text 13 px / 500.
- Logo motion: the logo plays the "once" motion of logo v1.0 when the page loads (1 s), then stands still. With "reduce motion" the app renders the still logo (SVG animation cannot be stopped by CSS).

## 3. The home link (new in v2.2)

| Item | Value |
|---|---|
| Target, logged in | `/dashboard` (S-09 Home) |
| Target, logged out | `/` (S-01 Landing page) |
| Accessible name | the app name `layout.appName` (the visually hidden copy); the logo stays `aria-hidden` |
| On the page it opens | `aria-current="page"`; no change to the look |
| Area | the logo and the name together, 4 px / 6 px padding, pulled back by 6 px so the logo stays where it was; 10 px corners (`--radius-button`) |
| Touch | at least 44 px high on `pointer: coarse` |
| Hover | no change to the look; the cursor is a hand |
| Pressed | scale .98, 150 ms, `--ease-enter`; no scale with "reduce motion" |
| Focus | 2 px `--ring` outline with 2 px offset |
| Link element | the app's locale-aware link (next-intl `Link`), so the language stays |

- The `@utility` rule `home-link` in the style block holds these values. `home-link-focus` and `home-link-pressed` only draw the states in the layouts.

## 4. Focus behaviour

- Focus order: home link → Log out → language switch → theme switch → page content.
- Focus look: 2 px `--ring` outline with 2 px offset; menu items −2 px (inside).
- Opening a menu moves the focus to its active item. Arrow keys, Home and End move between items.
- Menus are modal (Design System v2.3): while a menu is open, a click outside only closes it. The focus goes back to the trigger, and the control under the click (for example the home link) gets neither the focus nor the click.
- Escape and a choice close the menu and return the focus to the trigger. Tab closes the menu and moves on.
- Choosing a language: the focus stays on the language trigger while it saves.
- Logout failed: the alert is announced (`role="alert"`); the focus stays where it was.

## 5. New text keys

None. The home link uses `layout.appName`; the header uses the keys of DESIGN_HANDOFF §7.1 (`layout.*`, `logout.*`, `languageSwitch.*`, `themeSwitch.*`).

## 6. Changed or new tokens

No token is new or changed. The style block holds every Design System v2.3 token (the same values as v2.2), including `--theme-shadow-menu` and `--theme-shadow-float`, and the brand tokens of logo v1.0:

| Token | Light | Dark | Use | Contrast |
|---|---|---|---|---|
| `--brand-indigo` | `#4338CA` | `#8E95FF` | Logo gradient start | no text |
| `--brand-sky` | `#0284C7` | `#38BDF8` | Logo gradient middle, ripple | no text |
| `--brand-amber` | `#B45309` | `#F5B94A` | Logo gradient end, deadline point, spark | no text |
| `--aurora-opacity` | `.55` | `1` | Strength of the aurora glows | — |
| `--dot-grid` | `rgb(11 18 32 / .08)` | `rgb(255 255 255 / .10)` | Dot grid of the aurora field | — |

Every text and UI pair (light / dark), all AA:

| Pair | Light | Dark |
|---|---|---|
| App name (home link), Log out text: `--foreground` on `--glass` | 18.3 | 15.1 |
| Theme icon, Log out at rest: `--muted-foreground` on `--glass` | 7.5 | 7.9 |
| Chevron: `--subtle-foreground` on `--glass` (non-text 3:1) | 5.8 | 5.7 |
| Menu items: `--popover-foreground` on `--popover` | 18.7 | 14.4 |
| Menu label: `--subtle-foreground` on `--popover` | 5.9 | 5.5 |
| Active item: `--foreground` on `--primary` 16 % over `--popover` | 14.4 | 11.0 |
| Check icon: `--accent-text` on the active item (non-text 3:1) | 6.1 | 6.4 |
| Hover (controls and items): `--foreground` / `--muted-foreground` on `--accent` | 15.3 / 6.3 | 12.1 / 6.3 |
| Pressed: `--foreground` on `--foreground` 10 % over `--glass` | 14.9 | 11.7 |
| Logout error: `--destructive` on `--destructive` 10 % over `--background` | 5.2 | 6.8 |
| Focus ring `--ring` on `--glass` / on `--popover` (non-text 3:1), also around the home link | 7.7 / 7.9 | 8.7 / 8.4 |

The app name gradient word and the logo are decorative or brand marks; the name stays readable as one text for screen readers.

`@utility` rules: `glass-bar`, `brand-glow`, `menu-surface` (flex column, 2 px gap), `menu-label`, `animate-menu-in`, `animate-menu-out`, `alert-error`, `text-accent-gradient`, `aurora`; new in v2.2: `home-link`, `home-link-focus`, `home-link-pressed`.

Bengali type uses the built scale (DESIGN_HANDOFF §3.3): every Bengali text has line height 1.6 or more; 13 px texts use `text-small` (13 / 21).

## 7. External links in `design.html`

- Tailwind browser script: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`
- Google Fonts (preview only): `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap`

## 8. Changes

### v2.1 → v2.2

- Built on Design System v2.3.
- New: the logo and the app name are one link, the home link (§3). Logged in it opens `/dashboard`, logged out `/`.
- Focus order: the home link comes first.
- The live preview's menus are modal (Design System v2.3, as built): a click outside only closes the menu and returns the focus to the trigger. v2.1's preview closed the menu and let the click through.
- Four new layouts: home link focus (logged in, logged out), on the Home page (`aria-current`), pressed.
- No colour, font, size or radius of v2.1 changed.

### v2.0 → v2.1

- Built on Design System v2.2.
- Menus close with `menu-out` (150 ms, `--ease-exit`); two layouts show a closing menu, with the focus back on the trigger.
- Menu items are 2 px apart.
- Ghost pressed: scale .98 as well as `--foreground` 10 %.
- Dark `--accent` `#242B44`, so hover shows on `--popover`.
- Bengali: the built type scale; no Bengali text below line height 1.6.
- A contrast table of every text and UI pair.

### v1.1 → v2.0

- Built on Design System v2.1: light and dark theme, glass bar, aurora field, 64 px.
- New: logo v1.0 next to the app name; the app name in the serif with the accent word.
- New: theme switch after the language switch (Light / Dark / System).
- Header controls are ghost buttons (32 px, 10 px; 44 px on touch); the language switch is no longer outline.
- Phone: stacked app name, icon-only Log out, flag-only language switch.
- Content width 1180 px and page padding 40 / 24 / 16 px (v1.1: 1280 px, 32 / 24 / 16 px).

## 9. States shown in `design.html`

Live preview (mouse and keyboard; menus open and close with their motion and are modal; the home link stays on the page), then 24 labelled layouts:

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
- theme menu closing, language menu closing
- home link: focus logged in, on the Home page, focus logged out, pressed (v2.2)

Together the layouts show both themes and both languages.
