# Design System v2.3 — spec

## 1. Version

| Item | Value |
|---|---|
| Title | Behördenbrief Assistant · Design System |
| Version | design-system v2.3 (v2.2 plus modal menus, the field row spacing, the disabled input text and the contrast on `--glass`) |
| Date | 21.12.2026, approved 21.12.2026 (v2.2: approved 21.12.2026; v2.1: approved 19.12.2026) |
| Direction | Bold compact: compact sizes, glass cards on an aurora field, serif titles with one italic accent word, light and dark theme |
| Design decisions | Taken by the developer and the design team. From DESIGN_HANDOFF only the technical parts apply: stack, routes, fields and their order, validation, text keys, data, behaviour, output format |

## 2. Source

- This `design.html` is the source of the design. Sections 1–10 are those of v2.1, with the changes listed in §7; sections 11–12 (new states) and 13–14 (logo) are new in v2.2; sections 15–16 are new in v2.3 (§3.8). `screens.html` shows it at the four widths.

## 3. Themes, layout and focus

### 3.1 Theme

- Three choices: **Light**, **Dark**, **System** (default; follows `prefers-color-scheme`). The choice is stored per user.
- Tokens live on `.light` and `.dark` (class on `<html>`). The theme never depends on the language: English and Bengali use the same values.
- Theme switch: icon button (`sun` / `moon` / `monitor`) in the site header after the language switch; menu 220 px, items 8 px corners, check mark on the active item.

### 3.2 Focus, touch and motion

- Focus look: buttons, links, checkboxes, menu items, nav links and focus-taking alerts get a 2 px `--ring` outline with 2 px offset (menu items: −2 px, inside). Inputs get a 1 px `--accent-text` border plus a 4 px halo (`--focus-halo`); an invalid input keeps its `--destructive` border, 2 px, plus the same halo (v2.2).
- Focus order: page order, top to bottom: site header (Logout, language switch, theme switch) → page title → alert or error summary (when shown) → fields in their order, each field before its show/hide button → checkboxes, then the disclosure summary, then the privacy link → main button → secondary links → legal links.
- Which element takes the focus after an action:
  - failed submit: the error summary (`tabindex="-1"`); each of its links moves the focus to its field or checkbox;
  - alerts marked "takes the focus" in DESIGN_HANDOFF §7 (session ended, password changed, account deleted, possible existing account, deleted account exists, request sent, verification success): the alert itself;
  - general error alerts and the logout error: the focus stays where it was (`role="alert"` announces them);
  - menus (language, theme): opening moves the focus to the active item; Escape, a choice or a click outside closes the menu and returns the focus to its trigger; arrow keys move between items. Menus are modal (v2.3, §3.8 item 1): a click outside only closes the menu; the control under the click gets neither the focus nor the click;
  - the disclosure keeps the focus on its summary when it opens or closes;
  - S-13 edit form: opening moves the focus to first name; Save or Cancel returns it to "Edit personal data".
- Touch: every control is 44 px high on `pointer: coarse`; the checkbox has a 44 px click area.
- Motion: hover lift 1 px; a menu opens in 150 ms (`menu-in`: opacity 0 → 1, 4 px down to its place, `--ease-enter`) and closes in 150 ms (`menu-out`: opacity 1 → 0, 4 px up, `--ease-exit`), then it is removed from the page. The focus returns to the trigger at once, not after the animation. With "reduce motion" a menu opens and closes without animation. Ambient loops (light sweep on the main button, pulsing status dot, skeleton shimmer, spinner) stop with `prefers-reduced-motion: reduce`; the spinner keeps turning only where it is the sole loading cue.

### 3.3 Page patterns shown

- **Auth (Login):** two columns from 1024 px (title and the three numbered points left, glass card right, 56 px gap); one column below 1024 px. Orbit rings are hidden below 768 px.
- **Home:** concept only (bento grid 2 : 1 : 1, then 2 columns, then 1). The Home cards are planned and need texts and keys first.

### 3.4 Components (new in v2.1, sections 7 and 8 of `design.html`)

| Component | shadcn / own | Look | States shown |
|---|---|---|---|
| Button primary | Button `default` | Gradient `--primary-highlight` → `--primary`, glow, 10 px, 36 px (44 touch), text 15/400 | default, hover (lift 1 px), pressed (scale .98, flat `--primary`), focus, loading (spinner after the text, `aria-busy`), disabled (`--muted` / `--subtle-foreground`) |
| Button secondary | Button `secondary` | `--primary` at 14 % fill, hover 22 %, pressed 30 % and scale .98 (v2.2) | default, hover, disabled with countdown (mono); v2.2: focus, pressed, disabled (`--muted`, `--disabled-foreground`) |
| Button outline | Button `outline` | Inner 1 px `--border-strong`, transparent | default, hover (`--card-glass`), pressed (`--foreground` 10 %), focus, disabled |
| Button destructive | Button `destructive` | Outline style, `--destructive` text, border at 40 % | default |
| Link | — | `--accent-text`, underline at 40 %, offset 3 px; hover full underline; pressed `--primary-highlight`; focus 2 px `--ring`, 2 px offset | default, hover, focus, pressed, external with `external-link` 13 px; v2.2: disabled (see §3.6) |
| Input | Input | 40 px, 10 px, 1 px `--input`, `--input-background`, text 14/300 | empty, focus (border `--accent-text` + 4 px halo 22 %), filled, error (`--destructive` border + halo 14 %, message under it with `circle-alert`), v2.2: error with focus (2 px `--destructive` border + the 4 px focus halo `--accent-text` 22 %), disabled (`--muted`, 1 px `--border-strong`, text `--disabled-foreground`), password with show/hide |
| Field structure | Label + Input + messages | Order: **label → input → messages**. Messages hold the error (if any) first, then the hint (12/16, 300, `--subtle-foreground`; Bengali line height 20). The input is always directly under the label, so a hint never moves it | with hint, without hint, with error and hint |
| Field rows | CSS grid with `subgrid` | Fields that share a row (from 768 px) span 3 grid rows (label / input / messages) with `grid-template-rows: subgrid`; labels align to the bottom of their row, so inputs stay on one line even when one label wraps or one field has a hint or an error. v2.3: the 6 px between label, input and messages are margins and the subgrid row gap is 0; an empty messages block takes no space (§3.8 item 2) | — |
| Checkbox | Checkbox (Base UI), native button with the field id | 20 px box, 6 px corners, 1.5 px `--input`; checked: primary gradient, white `check` 14 px; click area 44 px | unchecked, checked, focus, error (2 px `--destructive`, message indented 32 px), disabled; v2.2: checked and disabled (`--muted` fill, 1.5 px `--border-strong`, `check` in `--disabled-foreground`, label in `--disabled-foreground`) |
| Disclosure (disclaimer) | native `details` | Summary 13 px `--accent-text` with `chevron-right` (turns 90°, 200 ms); body: `--foreground` 5 %, 1 px `--border`, 10 px, text 13/20 | open, closed |
| Alert | Alert `info` / `success` / `error` / `deadline` | Status colour 10 % fill, 28 % inner border, 10 px; icon 16 px; title 13/500 in the status colour, text 13 `--muted-foreground`; links or a secondary button inside | info with two links, info with button, success with link, error with `errors.<code>`, deadline |
| Neutral note | own | `--foreground` 5 %, 1 px `--border`, `info` icon, `--muted-foreground` | — |
| Error summary | own ErrorSummary | Error alert with 45 % border, title 13/500, list of links (one per field); takes the focus (2 px `--ring`) | focused |
| Loading text | own | Text then spinner (`--accent-text`) | — |
| Dropdown menu | DropdownMenu (Base UI Menu) | 220 px, 6 px padding, `--card`, 10 px, 1 px `--border-strong`, shadow; eyebrow title; items 36 px, 8 px corners, 2 px apart (v2.2, as the admin navigation); active: `--primary` 16 % + check; hover: `--accent` (v2.2: light `--foreground` 6 %, dark 10 %); modal: a click outside only closes it (v2.3, §3.8 item 1) | language (flags), theme |
| Button ghost / link | Button `ghost` / `link` | Ghost: no border, hover `--accent`; link: `--accent-text` underline | default, hover, focus, disabled; v2.2: ghost pressed (`--foreground` 10 %, scale .98) |
| Sizes | Button | default 36 px, sm 32 px (13 px text), icon 36 × 36; all 44 px on touch | — |
| Code field | Input | max 200 px, Geist Mono 18 px, letter spacing 0.4 em, `inputmode="numeric"`, `autocomplete="one-time-code"` | focus, error |
| Card | Card / own glass | Solid: `--card`, 1 px `--border`, 14 px, no shadow; glass: §5.2, padding 24 px, 32 px from 768 px; compact (bento) 22 px | glass in both themes (v2.2: section 11–12, with the padding marked) |
| Skeleton | Skeleton | `--muted` with a slow shimmer, 8 px (10 px for button shapes) | — |
| Badge, status chip | Badge / own | 24 px, 8 px, 1 px `--border-strong`, text 12; an icon and the status text, never colour alone (v2.2): success `circle-check`, info `info`, in progress `loader-circle` (turns; still with reduce motion), error `circle-alert`, deadline `clock`, neutral a 6 px dot (no status) | success, info, in progress, error, deadline, neutral (v2.2: sections 11–12) |
| Navigation link | own (admin nav) | 36 px, 8 px, 2 px apart, icon 15 px, `--muted-foreground`; hover `--accent` and `--foreground` text; focus: 2 px `--ring` inside the item (offset −2 px, as menu items) and `--foreground` text (v2.2); current page: `--primary` 16 % fill, a straight 2 × 20 px `--accent-text` bar on the left, 8 px from the top and bottom, 2 px corners (v2.2; v2.1 drew it as an inner shadow, which bent with the item corners), `aria-current="page"` | default, hover, focus, current |
| Site header | own | 64 px page header (56 px in the sample row), logo v1.0 (§3.7) and the app name in Instrument Serif with the accent word, `lang="de"`; logged out: language + theme; logged in: Log out + language + theme | logged out, logged in, logout error |
| Header controls | Button `ghost` | 32 px, 10 px | language trigger, language saving (stays enabled, muted text, spinner instead of the chevron), theme trigger, Log out, logout error (compact error alert) |

### 3.5 Consistency rules (v2.1)

- **Hint position:** under the input, never between label and input (replaces DESIGN_HANDOFF §7.5 "a hint sits between the label and the input"). The input keeps `aria-describedby` pointing to the error and the hint.
- **No placeholder as hint:** a placeholder disappears while typing and is hard to read; hints stay visible under the field. Inputs have no placeholder text.
- **Font inside inputs:** Geist (or Noto Sans Bengali) with tabular numbers for every typed value, dates and postal codes included. Geist Mono only in the 6-digit code field and for read-only numbers (customer number, reference numbers, countdown).
- **Page title:** the form title on auth pages is the page `h1` (`text-h1`); the auth tagline is a paragraph in `text-display`, not a heading.
- **Links** take the size of the text around them (13 px in form helper rows, 14 px in body text).
- **Eyebrows** in Bengali use Noto Sans Bengali 12/20, no uppercase, no letter spacing.
- **Header** is 64 px everywhere.
- **Button sizes:** default 36, sm 32, icon 36 × 36, **lg 44** (new: the full-width main button on auth pages); all 44 on touch.

### 3.6 New in v2.2 (sections 11–12 of `design.html`)

Sections 11 (dark, English) and 12 (light, Bengali) show each item below, plus every state of the secondary button. The numbers in the sections are their own; the list below follows the developer's numbering.

1. **Menu close** (the click outside is made exact in v2.3, §3.8 item 1)**:** 150 ms, `--ease-exit`, opacity 1 → 0 and 4 px up (`@keyframes menu-out { to { opacity: 0; transform: translateY(-4px) } }`), then the menu is removed. Escape, a choice or a click outside start it; the focus goes back to the trigger at once. With "reduce motion": no animation. The section shows open, the middle (75 ms) and closed, and a live menu: opening moves the focus to the active item, the arrow keys move between items, Escape, Enter or a click closes it and the focus returns to the trigger.
2. **Checkbox checked and disabled:** `--muted` fill, 1.5 px `--border-strong`, the `check` icon in `--disabled-foreground`; the label in `--disabled-foreground`; `disabled` on the native button; not focusable. Shown with unchecked, checked and disabled; in sections 11–12 the checkboxes are native buttons with `role="checkbox"` and can be toggled.
3. **Button ghost pressed:** `--foreground` 10 % fill and scale .98 (as the primary and outline buttons). All ghost states: default (transparent), hover `--accent`, focus 2 px `--ring` with 2 px offset, pressed, disabled (`--disabled-foreground` text, no fill).
4. **Link disabled:** a link that cannot be used is rendered as text, not as `<a href>`: a `<span>` (or `<a>` without `href`) with `aria-disabled="true"`, `--disabled-foreground`, dotted underline in the same colour, not focusable. Better: hide the link or explain why it is not available. All link states: default, hover (full underline), focus, pressed, disabled.
5. **Glass card:** padding 24 px, 32 px from 768 px; compact cards (Home bento) 22 px. Shadow `--shadow-float`: light `0 30px 80px -30px rgb(11 18 32 / .35)`, dark `0 30px 80px -30px rgb(0 0 0 / .55)`. Changes in the older sections: the Login cards (sections 1–3) take the shadow from the theme (v2.1 used the dark value in the light Login too) and the padding of 24 / 32 px (v2.1 kept 32 px on phones); the compact glass cards of sections 4–6 now show the glass shadow, as §5.2 already said.
6. **Invalid field with focus:** without focus: 1 px `--destructive` border and a 4 px `--destructive` 14 % halo. With keyboard focus: the border grows to 2 px (`inset 0 0 0 1px --destructive`) and the halo becomes the normal focus halo (`--accent-text` 22 %). So the colour still says "error" and the halo always says "focus". The error message under the field does not change.
7. **Badges and status chips:** every status chip has an icon and its text; colour is never the only cue (table in §3.4). Sections 7–10 now show icons for success, info and "in progress" (v2.1 used dots there).

Every state, both themes and both languages:

| Component | default | hover | focus | pressed | disabled | loading | error |
|---|---|---|---|---|---|---|---|
| Button primary | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | n/a (errors show in alerts) |
| Button secondary | ✓ | ✓ | ✓ (v2.2) | ✓ (v2.2: `--primary` 30 %, scale .98) | ✓ (with countdown) | n/a | n/a |
| Button outline | ✓ | ✓ | ✓ | ✓ | ✓ | n/a (no outline button starts a request) | n/a |
| Button ghost | ✓ | ✓ | ✓ | ✓ (v2.2) | ✓ | n/a | n/a |
| Link | ✓ | ✓ | ✓ | ✓ | ✓ (v2.2) | n/a | n/a |
| Input | ✓ | ✓ | ✓ | n/a | ✓ | n/a | ✓, with focus (v2.2) |
| Checkbox | ✓ | n/a | ✓ | n/a | ✓, checked + disabled (v2.2) | n/a | ✓ |
| Menu item | ✓ | ✓ | ✓ | n/a | n/a | n/a | n/a |
| Menu | open, closing, closed (v2.2) | — | — | — | — | — | — |
| Badge | each status (v2.2 icons) | n/a | n/a | n/a | n/a | in progress | error |

n/a: the component has no such state in this app (it is not interactive in that way, or the state is shown by another component).

Contrast of the new pairs (light / dark; text on `--background` / on `--card` where both apply):

| Pair | Light | Dark |
|---|---|---|
| Ghost hover, menu item hover, nav hover: `--foreground` on `--accent` | 15.3 | 12.1 |
| Nav and menu `--muted-foreground` on `--accent` | 6.3 | 6.3 |
| State captions in the preview: `--subtle-foreground` on `--card` | 5.9 | 5.6 |
| Secondary: `--foreground` on `--primary` 14 % / 22 % / 30 % (`--secondary` / `-strong` / `-pressed`) | 13.8 / 12.0 / 10.5 | 12.4 / 10.7 / 9.1 |
| Ghost pressed: `--foreground` on `--foreground` 10 % (page / card) | 14.1 / 15.2 | 12.1 / 11.4 |
| Link: `--accent-text` (page / card) | 7.3 / 7.9 | 9.0 / 8.6 |
| Link pressed: `--primary-highlight` (page / card) | 9.2 / 9.9 | 10.1 / 9.6 |
| Focus ring `--ring` (page / card), non-text 3:1 | 7.3 / 7.9 | 9.0 / 8.6 |
| Invalid border `--destructive` (page / card), non-text 3:1 | 6.1 / 6.6 | 7.9 / 7.5 |
| Checkbox border `--input` on `--card`, non-text 3:1 | 4.2 | 3.8 |
| Checked mark `--primary-foreground` on `--primary` | 7.9 | 6.8 |
| Glass card: `--foreground` / `--muted-foreground` on `--glass` over the page | 18.3 / 7.5 | 15.1 / 7.9 |
| Glass card (v2.3): `--subtle-foreground` (hints, meta) / `--destructive` (field errors) on `--glass` over the page | 5.8 / 6.4 | 5.7 / 7.6 |
| Menu: `--foreground` on `--card` / active item / hovered item | 18.7 / 14.4 / 16.6 | 14.8 / 11.3 / 12.7 |
| Menu: `--muted-foreground` (eyebrow) on `--card` | 7.7 | 7.7 |
| Badge success `--success` (page / card) | 5.3 / 5.7 | 9.3 / 8.8 |
| Badge info `--info` (page / card) | 9.2 / 9.9 | 9.1 / 8.7 |
| Badge in progress `--accent-text` (page / card) | 7.3 / 7.9 | 9.0 / 8.6 |
| Badge error `--destructive` (page / card) | 6.1 / 6.6 | 7.9 / 7.5 |
| Badge deadline `--deadline` (page / card) | 6.6 / 7.1 | 10.2 / 9.7 |
| Badge neutral `--muted-foreground` (page / card) | 7.1 / 7.7 | 8.1 / 7.7 |
| Disabled text `--disabled-foreground` (page / card / `--muted`) | 2.9 / 3.1 / 2.7 | 3.1 / 3.0 / 2.9 |

Disabled controls are exempt from the contrast rule (WCAG 1.4.3); the values are given for information. All other pairs of the components are in §5.1 and §5.6.

The badge texts in sections 11–12 are examples without keys, in both languages.

### 3.7 Logo (new in v2.2, sections 13–14 of `design.html`)

The approved logo v1.0 (Snap) is now part of the Design System. Its files and full rules stay in `logo/v1.0/` (`spec.md`, `svg/`, `png/`); this section gives the rules every design must follow.

- **Every header of this file** now shows the logo: the still mark (32 px in the 64 px header, 28 px in the 56 px sample row) and the app name in Instrument Serif with "Assistant" as the italic accent word, as in site-header v2.0. v2.1 used a placeholder gradient tile and the name in Geist.
- **Mark:** two speech bubbles forming a B on a 32 × 32 grid; 2.2-unit line with the gradient `--brand-indigo` → `--brand-sky` → `--brand-amber`; a text line in `--foreground`; the amber deadline point and spark. In the dark theme a soft glow: `drop-shadow(0 0 5px --brand-indigo 55 %)`.
- **Small mark:** below 24 px (2.6-unit line, no text line, no spark). Smallest size 16 px.
- **Clear space:** ¼ of the mark size on every side.
- **With the app name:** mark 32 px, gap 10 px; the mark is decorative there (`aria-hidden="true"`), the name is read once (`.sr-only` text, `lang="de"`).
- **Alone:** `role="img"` with the title "Behördenbrief Assistant".
- **Motion:** the header plays the "once" motion on load (1 s); loaders and the splash use the loop (4.5 s). With "reduce motion" the still mark shows; this file pauses every SVG animation then.
- **App icon:** navy (dark) or white (light) tile, 7/32 corners, gradient hairline; the small app icon uses the small mark. One-colour mark for print and letters.
- **Do not:** stretch, turn or outline the mark; use colours outside the brand tokens; set it on a busy photo; let the loop run in the header.
- The mark is a logo, not text: the WCAG text contrast rule does not apply. Its text line uses `--foreground`.

### 3.8 New in v2.3 (sections 15–16 of `design.html`)

Section 15 (dark, English) and section 16 (light, Bengali) show each item. They answer the open items of DESIGN_HANDOFF 0.30 §6.

1. **Menus are modal.** While a menu (language, theme) is open, a click outside it only closes the menu: the menu closes with `menu-out` (§3.6 item 1), the focus goes to the trigger at once, and the control under the click (an input, a link, a button, a checkbox) gets neither the focus nor the click. A second click uses that control. Escape and a choice also close the menu and return the focus to the trigger. This is the built behaviour of the app (DESIGN_HANDOFF 0.30 §6) and keeps the binding rule "menus keep the focus inside" (DESIGN_HANDOFF §5). The live menu of sections 15–16 has an input and a link next to it to try it; the live menus of sections 11–12 behave the same.
2. **Field rows: the 6 px are margins.** A field is label, input, then its messages. An empty messages block is not shown, so it adds no gap (in `design.html`: `.msgs:empty { display: none }`, as in v2.2). The 6 px between them are margins: the input has `margin-top: 6px`, and the messages have `margin-top: 6px` only when they hold a message. A row gap of 6 px is not used. So a row without messages adds nothing under the inputs, and the next field starts 16 px below (the form gap). Two fields in one row (from 768 px) span three subgrid rows (label, input, messages), so their inputs stay on one line when a label wraps or one field shows an error; the row gap of the subgrid is 0. Below 768 px every field has its own row and the form gap of 16 px. This is the built rule (DESIGN_HANDOFF §5, TASKS T-435); the page files S-04 v2.1, S-08 v1.2 and S-13 v2.2 still add space under a row without messages (DESIGN_HANDOFF names 27 px in place of 16 px), and their next versions follow this rule.
3. **Disabled input text:** `--disabled-foreground` on `--muted`, border `--border-strong`, as `.inp.dis` (§3.4). The drawn samples of sections 7–8 used `--subtle-foreground`; v2.3 draws them with `--disabled-foreground`, as built. A disabled input is exempt from the contrast rule (WCAG 1.4.3): `--disabled-foreground` on `--muted` is 2.7 (light) and 2.9 (dark).
4. **Contrast on `--glass`:** `--subtle-foreground` 5.8 (light) and 5.7 (dark); `--destructive` 6.4 and 7.6 (table in §3.6). Hints, meta texts and field errors may sit on a glass card.

## 4. New text keys

Proposed for the theme switch (English / Bengali):

- `themeSwitch.triggerLabel` (screen reader): Theme: {name} / থিম: {name}
- `themeSwitch.menuLabel`: Theme / থিম
- `themeSwitch.light`: Light / লাইট
- `themeSwitch.dark`: Dark / ডার্ক
- `themeSwitch.system`: System / সিস্টেম

The Home concept and the status chip texts are examples without keys; they are not part of this version. The admin navigation shows its labels as `[adminNav.*]` placeholders: use the keys the app already has.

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
| `--brand-indigo` (v2.2, from logo v1.0) | `#4338CA` | `#8E95FF` | Logo gradient start (= `--primary`) | 7.3 / 7.9 | 6.8 / 6.4 |
| `--brand-sky` (v2.2) | `#0284C7` | `#38BDF8` | Logo gradient middle, ripple | 3.8 / 4.1 (graphics only) | 8.4 / 8.0 |
| `--brand-amber` (v2.2) | `#B45309` | `#F5B94A` | Logo deadline point, spark | 4.6 / 5.0 | 10.2 / 9.7 |

Alerts and chips use their status colour at 10 % (fill) and 28 % (inner border) with `color-mix`; the text keeps the full colour. Status is never colour alone: icon or dot plus text.

### 5.2 Surfaces and effects (new)

- **Aurora field** (`.aurora`): three soft radial glows (amber bottom-left 22 %, indigo bottom-right 42 %, sky top 12 %), blurred 10 px; 55 % in light. Plus a 22 px dot grid, masked to the centre.
- **Glass card** (`.ghair`): `--glass` fill, `backdrop-filter: blur(18px) saturate(140%)`, a 1 px gradient hairline (indigo → transparent → amber), shadow `--shadow-float` (light `0 30px 80px -30px rgb(11 18 32 / .35)`, dark `0 30px 80px -30px rgb(0 0 0 / .55)`), padding 24 px, 32 px from 768 px (v2.2).
- **Primary button:** vertical gradient `--primary-highlight` → `--primary`, inner top highlight, coloured glow; slow light sweep every 3.5 s.
- **Italic accent word:** gradient text `--accent-text` → `--deadline`; one word per title at most.

### 5.3 Type

Fonts: **Geist** (300, 400, 500, 600), **Geist Mono** (400, 500), **Instrument Serif** (400, italic), **Noto Sans Bengali** (300, 400, 500), **Tiro Bangla** (italic, only for the Bengali accent word). Stack: Geist, Noto Sans Bengali, system-ui, sans-serif.

| Token | English (from 768 px / phone) | Bengali (from 768 px / phone) | Replaces |
|---|---|---|---|
| `text-display` (new) | Instrument Serif 400 · 60/63 / 40/44 | Noto Sans Bengali 300 · 46/74 / 32/52 (v2.2) | — (auth and landing hero) |
| `text-h1` | Instrument Serif 400 · 40/44 / 32/36 | Noto Sans Bengali 300 · 32/52 / 26/42 (v2.2) | v1.1 `text-h1` |
| `text-h2` | Instrument Serif 400 · 26/30 / 22/26 | Noto Sans Bengali 300 · 22/36 / 20/32 (v2.2) | v1.1 `text-h2` |
| `text-h3` | Geist 500 · 16/22 | Noto Sans Bengali 400 · 16/26 | v1.1 `text-h3` |
| `text-lead` | Geist 300 · 16/24 | Noto Sans Bengali 300 · 16/26 | v1.1 `text-lead` |
| `text-body` | Geist 300 · 14/20 | Noto Sans Bengali 300 · 14/23 (v2.2) | v1.1 `text-body` |
| `text-small` | Geist 300 · 13/18 (labels 400) | Noto Sans Bengali 300 · 13/21 (labels 400) | v1.1 `text-small` |
| `text-caption` | Geist 400 · 12/16 | Noto Sans Bengali 300 · 12/20 | v1.1 `text-caption` |
| `text-button` (new) | Geist 400 · 15/20 (sm 13) | Noto Sans Bengali 400 · 15/24 | — |
| `text-eyebrow` (new) | Geist Mono 400 · 11/16, 0.12 em, uppercase | Noto Sans Bengali 400 · 12/20, no uppercase | — |
| `text-mono` (new) | Geist Mono 400 · numbers, codes, dates, reference numbers | same (digits stay Latin) | — |

- Serif titles: letter spacing −0.02 em. The italic word uses `<em>`; in Bengali (`:lang(bn)`) the `<em>` switches to Tiro Bangla Italic.
- Bengali line height never below 1.6 (vowel signs and conjuncts). v2.2 takes the Bengali values the app builds (DESIGN_HANDOFF §3.3); v2.1 had lower values for display, h1, h2 and body. In `design.html` every Bengali text uses line height 1.6 (`.th :lang(bn)`), which rounds to the values above within 1 px.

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
- Card padding: glass and form cards 24 px, 32 px from 768 px; compact cards (bento) 22 px; gaps 16 px between fields and cards.
- Inputs 40 px, buttons 36 px (large 44 px), header buttons 32 px; all 44 px on touch.

### 5.6 App tokens of v1.1 and their v2.1 values

Contrast of text pairs: `--secondary-foreground` on `--secondary` / `-strong` / `-pressed`: light 8.4 / 7.4 / 6.4, dark 11.5 / 9.9 / 8.4. `--foreground` on `--accent`: 15.3 / 12.1 (v2.2). Status text on its own background: light 5.2 (danger), 5.7 (deadline), 4.6 (success), 7.8 (info); dark 6.8, 8.6, 7.8, 7.6. `--muted-foreground` on every status background: 6.0 or more. On `--popover` (dark): foreground 14.4, muted 7.6, subtle 5.5. Primary hover and pressed with `--primary-foreground`: light 9.9 / 11.4, dark 8.5 / 5.5. Destructive hover and pressed with white (light): 8.7 / 10.6; dark with navy text: 9.4 / 10.9.

| Token | Light | Dark | Note |
|---|---|---|---|
| `--card-foreground`, `--popover-foreground`, `--accent-foreground` | `#0B1220` | `#ECEEF6` | same as `--foreground` |
| `--popover` | `#FFFFFF` | `#141C3A` | menus, dialogs |
| `--secondary` | `#DCDBF3` | `#20274D` | secondary button (`--primary` 14 % on the page) |
| `--secondary-strong` | `#CECCEF` | `#2A315E` | hover (22 %) |
| `--secondary-pressed` | `#C0BDEC` | `#343B6E` | pressed (30 %) |
| `--secondary-foreground` | `#312E81` | `#E2E4FF` | |
| `--accent` | `#E7E8ED` | `#242B44` | hover of ghost buttons, menu items, nav links (light `--foreground` 6 %; dark 10 %, v2.2: was `#1B223C`, too close to `--card`) |
| `--primary-hover` | `#3730A3` | `#A5ABFF` | |
| `--primary-pressed` | `#312E81` | `#7C84F5` | |
| `--destructive-hover` | `#912018` | `#FFA39B` | |
| `--destructive-pressed` | `#7A1A12` | `#FFB8B2` | |
| `--danger-background` | `#EEE1E3` | `#262138` | solid equivalent of `--destructive` 10 % |
| `--deadline-background` | `#EBE4E2` | `#252533` | `--deadline` 10 % |
| `--success-background` | `#DDE9E8` | `#162839` | `--success` 10 % |
| `--info-background` | `#E2E2F1` | `#1E2545` | `--info` 10 % |
| `--disabled-foreground` | `#8A92A6` | `#5C6584` | disabled text only (no contrast rule) |
| `--focus-halo` | `#CECCEF` | `#2F385D` | 4 px input halo (`--accent-text` 22 %) |
| `--shadow-menu` | `0 16px 40px -16px rgb(11 18 32 / .25)` | `0 16px 40px -16px rgb(0 0 0 / .55)` | |
| `--shadow-float` | `0 30px 80px -30px rgb(11 18 32 / .35)` | `0 30px 80px -30px rgb(0 0 0 / .55)` | glass card, dialogs |
| `--duration-fast` / `-base` / `-slow` | 150 / 200 / 300 ms | same | unchanged |
| `--ease-enter` | `cubic-bezier(.2,.7,.2,1)` | same | changed from `(0,0,.2,1)` |
| `--ease-exit` | `cubic-bezier(.4,0,1,1)` | same | unchanged |
| `--motion-distance` | 8 px | same | enter motion; hover lift is 1 px |
| `--radius-checkbox` | 6 px | same | unchanged |
| `--radius-pill` | 9999 px | same | kept only for avatars and status dots; no pill buttons, badges or chips |

Retired tokens:

| Token | Replacement |
|---|---|
| `--midnight` | none needed: the auth info panel is gone; the dark page uses `--background` `#0E1530`. Toasts use `--popover` |
| `--midnight-foreground` | `--foreground` / `--popover-foreground` |
| `--midnight-muted` | `--muted-foreground` |
| `--glow` | `--accent-text` (orbit rings and step numbers) |

The design shows status fills with `color-mix()` on the status colour; the solid `*-background` values above are the same colours for code that needs a fixed value.

## 6. Tailwind and fonts

- Widths: the breakpoints in `design.html` are written as `max-width: 1023px` and `max-width: 767px`; they switch at exactly the same widths as Tailwind `lg` (1024) and `md` (768). Resize the window to 1440, 1024, 768 and 375 px to see the four layouts.
- `design.html` uses plain CSS classes for this version (tokens as CSS variables with the names above). The implementation maps them to Tailwind 4 theme tokens (`@theme inline`) and shadcn/ui variants; every component is marked with a `<!-- shadcn: … -->` or `<!-- own: … -->` comment.
- **Fonts:** for the preview only, `design.html` loads the five families from Google Fonts (one link). This is the only external request. In the app, load them with `next/font/google` (self-hosted at build), not from Google at run time.
- Theme: the app needs a theme class on `<html>` before first paint (no flash). How it is stored (`next-themes` or own script) is an implementation decision.

## 7. Changes

### v2.2 → v2.3

- Menus are modal (§3.8 item 1): a click outside only closes the menu and returns the focus to the trigger; the control under the click is not used. v2.2 said "a click outside … the focus goes back to the trigger" without this case, and the live menu of `design.html` did not return the focus after a click outside.
- Field rows (§3.8 item 2): the 6 px between label, input and messages are margins, not a row gap; a row without messages adds no space.
- Disabled input (§3.8 item 3): the drawn samples of sections 7–8 use `--disabled-foreground`, as the CSS `.inp.dis` and the app.
- Contrast on `--glass` for `--subtle-foreground` and `--destructive` (§3.6 table, §3.8 item 4).
- New sections 15–16 (dark English, light Bengali) show the four items; the script of `design.html` now sits at the end of the page.
- No colour, font, radius or size changed.

### v2.1 → v2.2

- Admin navigation (sections 7–8): the current-page bar is a straight line; the focus ring sits inside the item like the menu items, and the focused text is `--foreground`; the panel is 280 px so the state captions never overlap; the state names are captions next to the item, not part of its text; the title key keeps its letter case (`[adminNav.title]`).
- Menu items are 2 px apart, the same as the admin navigation links (v2.1: no gap, so active and hovered items touched).
- Dark `--accent` (hover of ghost buttons, menu items and nav links) is now `--foreground` 10 % (`#242B44`); 6 % was hard to see on `--card`.

- The approved logo v1.0 is part of the Design System (§3.7, sections 13–14): it replaces the placeholder tile in every header of this file, and the brand tokens `--brand-indigo`, `--brand-sky` and `--brand-amber` join the colour table (§5.1).

- Added the missing states and values listed by the developer (§3.6): menu close, checkbox checked and disabled, ghost button pressed (and all its states), link disabled (and all its states), glass card padding and light shadow, invalid field with focus, badges with icons.
- Sections 1–3: the Login glass card takes `--shadow-float` from the theme (the light Login had the dark shadow) and the padding 24 / 32 px. Sections 4–6: the compact glass cards show the glass shadow.
- Sections 7–10: success, info and "in progress" chips show an icon instead of a dot.
- Every state of the secondary button (focus, pressed, disabled).
- A table of every component state (§3.6) and the contrast of every new pair.
- Bengali type: display, h1, h2 and body now have line height 1.6 or more (§5.3); every Bengali text in `design.html` follows it (v2.1 showed 13/18 labels, 46/62 display and 32/44 titles).
- No colour, font, radius or English size of v2.1 changed.
- The source note (§2) no longer names drafts outside this folder.

### v2.0 → v2.1

- Added the full set of components and states that the app uses (section 3.4), in dark and light, English and Bengali (sections 7–10 of `design.html`): incl. ghost and link buttons, sizes sm and icon, input hover, code field, two-line checkbox label, solid and glass cards, skeleton, badges and status chips, centred loading text, focus-taking alert, site header logged out and in, admin navigation links with `aria-current`, menu item states: all button variants and states, input states, checkbox, disclosure, all alert variants, neutral note, error summary, loading text, language and theme menus, header controls with saving and logout error.
- Consistency fixes (§3.5): hint under the input, aligned field rows, one input font, auth page title as `h1`, link size, Bengali eyebrows, 64 px header, button size lg.
- v2 values for every v1.1 app token, the retired tokens and their replacements (§5.6); the full type scale incl. `text-h3` and `text-lead` (§5.3); focus behaviour (§3.2).
- `--ease-enter` changed to `cubic-bezier(.2,.7,.2,1)`; no colour, font or radius of v2.0 changed.

### v1.1 → v2.0

- New: dark theme and the theme switch (Light / Dark / System).
- Fonts: Noto Sans → Geist, Geist Mono, Instrument Serif; Bengali Noto Sans Bengali 300/400 plus Tiro Bangla Italic for the accent word.
- Compact type: body 16 → 14 px light; labels 14 → 13 px; buttons 14 → 15 px.
- New surfaces: aurora field, glass card with gradient hairline, glowing gradient button, status chips with dots.
- Radius: buttons and inputs stay 10 px; menu items and chips 8 px; cards 16 → 14 px.
- Midnight panel replaced by the dark navy page itself (`#0E1530`), the same in every language.
- All page designs of v1.x (S-03 … S-25) need a new version on v2.0.
