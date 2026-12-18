# Design System — spec

## 1. Version

| Item | Value |
|---|---|
| Title | Behördenbrief Assistant · Design System |
| Version | design-system v1.1 |
| Design System version | v1.1 (this file; replaces v1.0) |
| Based on | DESIGN_HANDOFF.md 0.3 |
| Date | 18.12.2026 (v1.1 approved by the developer) |

## 2. Source artifact

- Canvas: "Behördenbrief Assistant – Visual directions", https://claude.ai/artifact/RhUSxnLaaJ8JKq2ibJXcfg
- Page "Design System v1": artboards *Foundations*, *Components*, *Motion* (v1.0) and *Compact density* (the v1.1 changes, side by side with v1.0).
- Page "Directions": the approved look is the artboard *Direction B · Chosen: Orbit with Preview buttons*.

## 3. Focus behaviour

- **Every focusable element** shows a visible focus indicator on keyboard focus (`:focus-visible`); it is never removed.
- **Buttons and links:** 2 px outline in `--ring` with 2 px offset. The destructive button uses its own colour (`--destructive`) for the outline.
- **Inputs:** 2 px border in `--ring` plus a 4 px halo in `--focus-halo` (no outline offset, so the field keeps its shape inside forms). An invalid field keeps its 2 px `--destructive` border while focused. *This replaces today's offset outline on inputs; it was approved with the design.*
- **Checkbox:** the native checkbox stays in the DOM (visually hidden); the 20 px box shows the 2 px `--ring` outline with 2 px offset when the checkbox has keyboard focus. Click area at least 44 px high.
- **Error summary:** takes the focus after a failed submit (`tabindex="-1"`, `role="alert"`), shown with the 2 px `--ring` outline. Each entry is a link to its field.
- **Dropdown menu (language switch):** focus moves into the menu on open, arrow keys move between the radio items, `Esc` closes and returns the focus to the trigger (Base UI behaviour, unchanged).
- **Icon-only buttons** (show/hide password) have an `aria-label` from the message files.
- Focus order follows the reading order; this file adds no own order rules. Page files name the element that takes the focus after each action.

## 4. New text keys

None. The design system uses only existing texts as examples. Labels in `design.html` such as "Default" or "Hover" are documentation, not app texts.

## 5. Changed and new tokens (compared with handoff §3)

Contrast is the text colour on the named background (WCAG 2.2 AA: 4.5:1 text, 3:1 UI parts).

### 5.1 Colour: changed

| Token | Previous | New | Contrast |
|---|---|---|---|
| `--background` | `#F8FAFF` | `#F6F7FB` | `--foreground` 17.49 |
| `--foreground`, `--card-foreground`, `--popover-foreground` | `#0F172A` | `#0B1220` | 18.72 on `--card` |
| `--primary` | `#1D4ED8` | `#4338CA` | white 7.90 · 7.90 on `--card` · 7.38 on `--background` |
| `--primary-hover` | `#1E40AF` | `#3730A3` | white 9.93 · 9.93 on `--card` |
| `--ring` | `#1D4ED8` | `#4338CA` | 7.90 on `--card` |
| `--secondary` | `#E6EEFF` | `#ECEBFD` | `--secondary-foreground` 9.72 |
| `--secondary-strong` | `#D6E2FF` | `#DDDBFB` | `--secondary-foreground` 8.49 · `--foreground` 13.91 |
| `--secondary-foreground` | `#1E3A8A` | `#312E81` | 11.42 on `--card` |
| `--accent` | `#E6EEFF` | `#ECEBFD` | `--accent-foreground` 9.72 · `--foreground` 15.93 |
| `--accent-foreground` | `#1E3A8A` | `#312E81` | — |
| `--muted` | `#F1F5F9` | `#F1F2F7` | `--muted-foreground` 6.88 |
| `--muted-foreground` | `#475569` | `#4A5368` | 7.70 on `--card` · 7.19 on `--background` |
| `--border` | `#DCE3F0` | `#DDE1EC` | decorative only |
| `--input` | `#64748B` | `#5B6478` | 5.93 on `--card` · 5.54 on `--background` (UI part) |
| `--info` | `#1E40AF` | `#3730A3` | 8.77 on `--info-background` |
| `--info-background` | `#EFF4FF` | `#EEF0FF` | — |

Unchanged: `--card`, `--popover` `#FFFFFF`, `--primary-foreground` `#FFFFFF`, `--destructive` `#B42318` (white 6.57, 6.05 on `--danger-background`), `--destructive-hover` `#912018` (white 8.66), `--danger-background` `#FEF3F2`, `--deadline` `#92400E` (6.37 on `--deadline-background`, 7.09 on `--card`), `--deadline-background` `#FEF3C7`, `--success` `#067647` (5.40 on `--success-background`, 5.69 on `--card`), `--success-background` `#ECFDF3`, `--disabled-foreground` `#94A3B8` (disabled text only; 2.29 on `--muted`, exempt under WCAG 1.4.3).

If the code maps shadcn/ui `--sidebar-*` variables, they keep pointing to the same roles (`--secondary`, `--foreground`, `--primary`, `--ring`) and so take the new values.

### 5.2 Colour: new

| Token | Value | Use | Contrast |
|---|---|---|---|
| `--primary-pressed` | `#312E81` | Pressed primary button, pressed link | white 11.42 |
| `--secondary-pressed` | `#D0CDF9` | Pressed secondary button | `--secondary-foreground` 7.50 |
| `--destructive-pressed` | `#7A1A12` | Pressed destructive button | white 10.58 |
| `--midnight` | `#0E1530` | Auth info panel, toast | `--midnight-foreground` 17.97 |
| `--midnight-foreground` | `#FFFFFF` | Text on midnight | — |
| `--midnight-muted` | `#C7CCE0` | Muted text on midnight | 11.25 on `--midnight` |
| `--glow` | `#A5B4FC` | Step numbers, icons and orbit rings on midnight | 9.01 on `--midnight` |
| `--focus-halo` | `#E0E7FF` | 4 px halo around a focused input | decorative |

### 5.3 Type: changed

| Token | Previous (from 768 px) | New (from 768 px) | Phone |
|---|---|---|---|
| `text-h1` (`--text-h1`, `--text-h1--line-height`) | 30 / 38 px | 28 / 36 px | 24 / 32 px (unchanged) |
| `text-h2` | 24 / 32 px | 22 / 30 px | 20 / 28 px (unchanged) |
| `text-h3` | 20 / 28 px | 18 / 26 px | 18 / 26 px (unchanged) |

`text-body` stays 16 / 26 px (rule: body text never below 16 px; Bengali needs the room). `text-lead`, `text-small`, `text-caption` and the weights (400, 500, 600) are unchanged. In `design.html` the phone values sit in `@theme`, and the values from 768 px override `:root` in a media query.

### 5.4 Radius: new (replace the Tailwind defaults of handoff §3.5)

| Token | Value | Utility | Use |
|---|---|---|---|
| `--radius-checkbox` | 6 px | `rounded-checkbox` | Checkbox (was 4 px) |
| `--radius-button` | 10 px | `rounded-button` | Buttons and the language switch (was 8 px buttons, pill switch) |
| `--radius-input` | 10 px | `rounded-input` | Inputs, menus, toast (was 8 px / 12 px) |
| `--radius-alert` | 12 px | `rounded-alert` | Alerts, error summary (was 8 px) |
| `--radius-card` | 16 px | `rounded-card` | Cards, auth card, panels (was 12 px) |
| `--radius-pill` | 9999 px | `rounded-pill` | Badges and avatars only |

Menu items inside a dropdown use 8 px corners.

### 5.5 Shadow: new

| Token | Value | Use |
|---|---|---|
| `--shadow-menu` | `0 8px 24px rgb(14 21 48 / 0.12)` | Menus, popovers, toasts (was Tailwind `shadow-md`) |
| `--shadow-float` | `0 12px 32px rgb(14 21 48 / 0.10)` | Floating auth card, dialogs |

Normal cards keep a 1 px `--border` and no shadow.

### 5.6 Motion: new

| Token | Value | Use |
|---|---|---|
| `--duration-fast` | 150 ms | Hover, press, colour change |
| `--duration-base` | 200 ms | Fade, alert, toast, small move |
| `--duration-slow` | 300 ms | Dialog, sheet, drawer, tab change |
| `--ease-enter` | `cubic-bezier(0, 0, 0.2, 1)` | Things that come in (utility `ease-enter`) |
| `--ease-exit` | `cubic-bezier(0.4, 0, 1, 1)` | Things that leave (utility `ease-exit`) |
| `--motion-distance` | 8 px | Largest slide |

Rules: CSS only, no animation library. Pressed buttons scale to 0.98. With `prefers-reduced-motion: reduce`, nothing fades, slides, scales or spins; spinners and skeletons stand still; focus and colour changes still show. Never: shaking, bouncing, flashing, auto-playing carousels, parallax, gradient shimmer. The looping animations in `design.html` are for viewing only; in the app each runs once, when it happens.

A longer product demo on the landing page (S-01) is **not** part of v1.0. It needs an approved exception to UI_DESIGN §13 and handoff §5 first.

### 5.7 Sizes and density (v1.1)

No new tokens; these are the component sizes in `design.html`.

| Item | Size |
|---|---|
| Button, input, password field | 40 px high with a mouse; 44 px on touch screens (`pointer-coarse:` variant). Buttons `px-4`, text 14 px / 500 |
| Input text | 16 px on phones (below 768 px, so iOS does not zoom), 15 px from 768 px |
| Label | 14 px / 500, line height 20 px; 6 px gap to the field (hint between) |
| Link | 14 px, `--primary`, underlined |
| Language switch | outline button, `--radius-button`, 36 px high with a mouse, 44 px on touch screens; flag, short code, chevron |
| Dropdown menu item | 40 px high with a mouse, 44 px on touch screens; 14 px text |
| Checkbox | 20 px box; label 14 px; click area at least 44 px high |
| Badge | pill, 14 px text (unchanged) |

Density guidance for the page designs: 16 px between form fields; auth card 400 px wide with 32 px padding; header 56 px high. Each page design confirms its own values.

## 6. Tailwind browser script

`https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5` (Tailwind CSS 4.3.5, the version of the app). It is the only external request in `design.html`. Fonts are not loaded: install Noto Sans and Noto Sans Bengali on the computer to compare with the app.

## 7. Changes from the previous version (v1.0 → v1.1)

Approved by the developer on 18.12.2026 after the first look at v1.0 in the app ("too large, too spread out").

- Headings smaller from 768 px: h1 32/40 → 28/36, h2 24/32 → 22/30, h3 20/28 → 18/26. Body text unchanged (16 px).
- Controls 48 px → 40 px with a mouse, 44 px on touch screens. Labels, buttons and links 15–16 px → 14 px; input text 16 px → 15 px from 768 px.
- Radius: button 12 → 10, input 14 → 10, alert 14 → 12, card 24 → 16 px.
- The language switch uses `--radius-button` instead of the pill shape, so it matches the buttons (Direction B Chosen took its buttons from variation B3).
- Colours, contrast, shadows, motion and focus rules are unchanged.
