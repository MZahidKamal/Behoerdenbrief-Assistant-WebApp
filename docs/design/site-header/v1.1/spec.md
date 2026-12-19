# Site header — spec

## 1. Version

| Item | Value |
|---|---|
| Title | Behördenbrief Assistant · Site header |
| Version | site-header v1.1 |
| Design System version | design-system v1.1 |
| Based on | DESIGN_HANDOFF.md 0.8, §7.1 |
| Date | 19.12.2026 (approved by the developer) |

## 2. Source artifact

- Canvas: "Behördenbrief Assistant – Visual directions", https://claude.ai/artifact/RhUSxnLaaJ8JKq2ibJXcfg
- Page "Site header": artboards *Site header v1.1 · 1440 px*, *1024 px*, *768 px* and *375 px*.

## 3. Layout and focus behaviour

### 3.1 Layout

| Width | Header |
|---|---|
| All | 56 px high, `--card` background, 1 px `--border` line at the bottom. Content up to 1280 px, centred |
| Phone (< 768 px) | Page padding 16 px. App name 15 px / 600; it may wrap to two lines. 4 px between Logout and the language switch |
| Tablet (768–1023 px) | Page padding 24 px. App name 16 px / 600. 12 px gap |
| Desktop (≥ 1024 px) | Page padding 32 px. Same as tablet |

- **Left:** the app name (`layout.appName`), 600, letter spacing −0.01 em, with `lang="de"`. It keeps today's element (text or link); this design changes only its look.
- **Right:** Logout (only while logged in), then the language switch at the far right.
- **Language switch:** outline button with `--radius-button`, 36 px high with a mouse and 44 px on touch screens; round flag, short code, `chevron-down`. Open: `--accent` background. Saving: disabled, `aria-busy="true"`, `--border` border, `--muted-foreground` text, `loader-circle` spinning (stands still with reduce motion).
- **Language menu:** Dropdown Menu aligned to the end of the trigger (the right edge of the header content), 4 px below it, 200 px wide, `--radius-input`, `--shadow-menu`, 4 px padding. Items 40 px (44 px on touch), 14 px text, 8 px corners; the chosen item has `--accent` and a `check` icon.
- **Logout:** ghost button, `log-out` icon (18 px) before the text, 14 px / 500, 40 px high (44 px on touch). Hover: `--accent` background, `--accent-foreground` text.
- **Logout failed:** a compact destructive alert under the header, aligned right inside the 1280 px content, 12 px above it: `circle-alert` icon and `logout.errorText`, `--danger-background`, `--destructive`, `--radius-alert`. When it shows and hides does not change.

### 3.2 Focus

- Order: Logout → language switch → language menu items (when open).
- Every focusable element: 2 px `--ring` outline with 2 px offset on keyboard focus.
- Menu: opening moves the focus to the chosen item; arrow keys move between items; `Esc` closes and returns the focus to the trigger (Base UI behaviour, unchanged).
- After a language choice and after a failed logout, the focus stays where it is today. The alert is announced by `role="alert"`; this design does not move the focus.

## 4. New text keys

None. The header uses only the keys of handoff §7.1.

## 5. Changed or new tokens

None compared with Design System v1.1. New use of an existing icon set: lucide `log-out` on the Logout button.

## 6. Tailwind browser script

`https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`. It is the only external request in `design.html`. Fonts are not loaded: install Noto Sans and Noto Sans Bengali to compare with the app.

## 7. Changes from the previous version (v1.0 → v1.1)

- Button order: Logout first, then the language switch, as built in the app (handoff 0.8, T-426). The focus order follows.
- The language menu opens under the switch, now at the right edge of the header content.
- Nothing else changed.
