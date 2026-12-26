# UI_DESIGN

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.31
**Status:** Draft
**Last updated:** 2026-12-26

> This document answers **how the app looks and feels**: design principles, colour, type, spacing, layout, icons, components, navigation, states, forms, accessibility, motion, UI text, brand and performance rules.
> Every page with its content and states: SCREENS.md · Product rules and feature IDs: PRD.md · Frontend stack and folders: ARCHITECTURE §3.2, §6 · Endpoints and fields: API_DESIGN.md · Frontend code rules: RULES §3.3, §5 · Web security rules: SECURITY §12, §14a · Design handoff to the design team: DESIGN_HANDOFF.md
> Items marked **(verify)** must be confirmed in the library or browser documentation during implementation.
> Where this document needs a change in another document, it is listed in §20 and is not yet approved there.

---

## 1. Users and Emotional Context

The typical user has just received a letter from a German authority. They often:

- do not understand the German text,
- fear a fine, a cut in money or a missed deadline,
- feel time pressure and confusion.

The design therefore aims to **calm first, then guide**. Every rule below serves this goal.

Note: research on the psychological effect of colours is mixed. Blue is often reported as calm and trustworthy, and red as linked to anxiety, but results do not always replicate. The colour choices here are guidance, not proven effects.

## 2. Design Principles

| # | Principle | What it means in the UI |
|---|---|---|
| 1 | **Reassurance first, details after** | Every explanation starts with one short block: what happened, what to do, how much time is left. Details follow below |
| 2 | **Deadline is never red** | Deadlines use the amber "deadline" colour with an icon and text (e.g. "12 দিন বাকি"). Red is used only for real errors and destructive actions |
| 3 | **Soft, slow motion** | Animations 150–300 ms; no shaking, bouncing or flashing; reduced motion is respected (§13) |
| 4 | **Honest about uncertainty** | When the AI is unsure or finds no official source, the UI says so plainly (PRD E-05, RAG §8.2) in a calm info style, not as an error |
| 5 | **Never colour alone** | Status is always shown with colour **and** icon **and** text (WCAG 1.4.1) |
| 6 | **Desktop first, responsive everywhere** | Layouts are designed for desktop first (1440 and 1024 px) and adapt to tablet (768 px) and phone (375 px) without losing any feature (§7). The upload screen is built for the phone camera as well (SCREENS S-10) |
| 7 | **Trust and privacy visible** | Disclaimer on every explanation and reply (PRD §10); no personal data in notifications or file names (SECURITY §14a) |
| 8 | **Quiet by default** | One primary action per view; few colours; whitespace instead of lines and boxes |

Style direction: minimal and clean. No purple or pink "AI" gradients, no glassmorphism, no emoji as icons, no stock photos of people. *(Superseded by Design System v2.1, MEMORY D-294; built today until TASKS T-433 – T-435.)*

## 3. Colour

### 3.1 Palette: Design System v1.1 and the 60-30-10 rule

> Superseded by Design System v2.1 (MEMORY D-294, D-297): TASKS T-433 built the v2.1 light and dark colour values; the values in §3.1 and §3.2 are the old v1.1 values, and DESIGN_HANDOFF §3.2 holds the built ones. `--midnight`, `--midnight-foreground`, `--midnight-muted` and `--glow` are gone. TASKS T-437 built the theme switch (Light, Dark, System; MEMORY D-299); TASKS T-436 built the v2.1 type and fonts (§4, MEMORY D-298).

The palette follows the **60-30-10 rule**, adapted for an app:

| Share | Role | Colours | Where |
|---|---|---|---|
| **60 %** | Base | `background` `#F6F7FB`, `card` `#FFFFFF` | Page background, cards, inputs, dialogs |
| **30 %** | Secondary | `secondary` `#ECEBFD`, text colours, borders | Sidebar, selected rows and menu items, soft highlight blocks, info notes, all text |
| **10 %** | Accent | `primary` `#4338CA` | Primary buttons, links, focus ring, active navigation mark, progress |

The status colours (deadline, danger, success) are **outside** the 60-30-10 shares: they appear only when there is a real status to show.

### 3.2 Tokens

All colours are CSS variables in `app/globals.css`, so the themes change without changing components (§19 UI-O3). Light, dark and system theme are built (TASKS T-437, MEMORY D-299); the dark values are in the `.dark` block of `app/globals.css`.

The token names follow the **shadcn/ui theme variables** (§9), so its components use our palette without changes **(verify the variable names in the shadcn/ui version in use)**. Project tokens that shadcn/ui does not have are marked "own".

Every text pair below was computed against WCAG 2.2 AA (text at least 4.5:1, UI parts at least 3:1).

| Token | Hex | Use | Contrast |
|---|---|---|---|
| `--background` | `#F6F7FB` | Page background (60 %) | — |
| `--foreground` | `#0B1220` | Main text | 17.49 on background, 18.72 on white, 15.93 on secondary |
| `--card`, `--popover` | `#FFFFFF` | Cards, menus, dialogs, inputs | — |
| `--card-foreground`, `--popover-foreground` | `#0B1220` | Text on cards | 18.72 |
| `--primary` | `#4338CA` | Main buttons, links, active marks (10 %) | 7.38 on background, 7.90 on white, 6.72 on secondary |
| `--primary-foreground` | `#FFFFFF` | Text on primary | 7.90 |
| `--primary-hover` (own) | `#3730A3` | Hover of primary | white text 9.93 |
| `--primary-pressed` (own) | `#312E81` | Pressed primary button, pressed link | white text 11.42 |
| `--secondary` | `#ECEBFD` | Sidebar, selected items, soft blocks (30 %) | — |
| `--secondary-strong` (own) | `#DDDBFB` | Active sidebar item, hover on secondary | secondary-foreground text 8.49, foreground text 13.91 |
| `--secondary-pressed` (own) | `#D0CDF9` | Pressed secondary button | secondary-foreground text 7.50 |
| `--secondary-foreground` | `#312E81` | Text on secondary when it carries a label | 9.72 on secondary, 8.49 on secondary-strong, 11.42 on white |
| `--muted` | `#F1F2F7` | Disabled backgrounds, skeletons | — |
| `--muted-foreground` | `#4A5368` | Secondary text, hints, meta data | 7.19 on background, 7.70 on white, 6.88 on muted |
| `--accent` | `#ECEBFD` | Hover background of ghost buttons and menu items (shadcn/ui name; same value as `secondary`) | — |
| `--accent-foreground` | `#312E81` | Text on accent | 9.72 |
| `--border` | `#DDE1EC` | Card borders and dividers (decorative only) | decorative, not essential UI |
| `--input` | `#5B6478` | Borders of inputs, checkboxes, selects, switches | 5.93 on white, 5.54 on background |
| `--ring` | `#4338CA` | Focus ring | 7.90 on white, 7.38 on background |
| `--destructive` | `#B42318` | Destructive buttons (delete) and error text | white text 6.57; 6.57 on white |
| `--destructive-hover` (own) | `#912018` | Hover of destructive button | white text 8.66 |
| `--destructive-pressed` (own) | `#7A1A12` | Pressed destructive button | white text 10.58 |
| `--danger-background` (own) | `#FEF3F2` | Error alert background | danger text 6.05 |
| `--deadline` (own) | `#92400E` | Deadline text and icon | 6.37 on deadline background, 7.09 on white |
| `--deadline-background` (own) | `#FEF3C7` | Deadline badge and banner | — |
| `--success` (own) | `#067647` | Success text and icon | 5.40 on success background |
| `--success-background` (own) | `#ECFDF3` | Success alert background | — |
| `--info` (own) | `#3730A3` | Info notes, "the app is not sure", disclaimer icon | 8.77 on info background |
| `--info-background` (own) | `#EEF0FF` | Info alert background | — |
| `--disabled-foreground` (own) | `#94A3B8` | Disabled text only (exempt from contrast rules) | 2.29 on muted, 2.56 on white (exempt) |
| `--midnight` (own) | `#0E1530` | Auth info panel, toast | — |
| `--midnight-foreground` (own) | `#FFFFFF` | Text on midnight | 17.97 |
| `--midnight-muted` (own) | `#C7CCE0` | Muted text on midnight | 11.25 on midnight |
| `--glow` (own) | `#A5B4FC` | Step numbers, icons and orbit rings on midnight | 9.01 on midnight |
| `--focus-halo` (own) | `#E0E7FF` | 4 px halo around a focused input | decorative |
| `--brand-indigo` (own) | `#4338CA` (dark `#8E95FF`) | Logo colours, unused in the UI until T-439 (logo v1.0 `spec.md` §5, MEMORY D-310) | logo, not text |
| `--brand-sky` (own) | `#0284C7` (dark `#38BDF8`) | Logo colours, unused in the UI until T-439 | logo, not text |
| `--brand-amber` (own) | `#B45309` (dark `#F5B94A`) | Logo colours, unused in the UI until T-439 | logo, not text |
| `--sidebar` and `--sidebar-*` | as `secondary`, `foreground`, `primary`, `ring` | shadcn/ui sidebar variables mapped to the same values | as above |

### 3.3 Rules

- Never use a light grey such as `#94A3B8` for essential text or borders; it is only for disabled text.
- Status colours always come with an icon and a text label (§2 principle 5).
- Red (`destructive`) only for: form errors, failed uploads or processing, destructive actions and their confirmation.
- Primary indigo is used sparingly: at most **one primary button per view**; other buttons are secondary, outline or ghost.
- Chart colours (admin statistics) use the primary indigo and neutral greys; no rainbow palettes.

## 4. Typography

> Built with Design System v2.1 `spec.md` §5.3 in TASKS T-436 (MEMORY D-294, D-298). Bengali line height is at least 1.6 for every text style.

| Item | Value |
|---|---|
| Fonts | **Geist** (Latin text, German umlauts), **Instrument Serif** (English titles), **Noto Sans Bengali** (Bengali text and titles), **Geist Mono** (numbers, codes, dates, reference numbers) and **Tiro Bangla** (the accent word of a Bengali title), loaded from files in the repository with `next/font/local` (§16) |
| Font stack | Text: `Geist, "Noto Sans Bengali", system-ui, sans-serif`; English titles: `"Instrument Serif", "Noto Sans Bengali", serif` |
| Base size | **14 px** body text (`text-body`); hints, labels and meta data 13 px (`text-small`). The v1.1 rule "never below 14 px for content" was a look rule; it is no longer binding (MEMORY D-294, D-298) |
| Line height | English as `spec.md` §5.3; Bengali never below 1.6 (Bengali conjuncts and vowel signs need room), raised to the next whole pixel where `spec.md` is lower (MEMORY D-297 Q3) |
| Weights | 300 light (text, Bengali titles), 400 regular (English titles, captions, buttons), 500 medium (`text-h3` in English, labels) |
| Numbers | Tabular numbers (`font-variant-numeric: tabular-nums`) in tables, counters and amounts |
| Reading width | Long text (explanation, legal pages) at most 720 px wide, about 65–75 characters per line |
| Long German words | Elements with German text get `lang="de"` and `hyphens: auto`; names and file references may break with `overflow-wrap: anywhere` (§15) |

Type scale (phone / from 768 px; Design System v2.1, MEMORY D-298):

| Token | English | Bengali | Use |
|---|---|---|---|
| `text-display` | 40 / 44 px · 60 / 63 px | 32 / 52 px · 46 / 74 px | Auth and landing hero; page title on the wide user page (S-08, S-09, S-13), of the admin 2FA gate (S-16) and of the 404 page (S-25) (MEMORY D-322, D-323, D-324) |
| `text-h1` | 32 / 36 px · 40 / 44 px | 26 / 42 px · 32 / 52 px | Page title on the other pages |
| `text-h2` | 22 / 26 px · 26 / 30 px | 20 / 32 px · 22 / 36 px | Section title |
| `text-h3` | 16 / 22 px | 16 / 26 px | Card title |
| `text-lead` | 16 / 24 px | 16 / 26 px | Reassurance block, first line of the summary |
| `text-body` | 14 / 20 px | 14 / 23 px | Default text |
| `text-small` | 13 / 18 px | 13 / 21 px | Hints, meta data, table cells |
| `text-caption` | 12 / 16 px | 12 / 20 px | Only badges and tiny labels; never for content |
| `text-button` | 15 / 20 px | 15 / 24 px | Buttons (used from TASKS T-434) |
| `text-eyebrow` | 11 / 16 px, uppercase | 12 / 20 px | Small label above a title |

A link or button in small text still needs the 24 px target size (§12): the error summary links are one 24 px line (MEMORY D-298).

## 5. Spacing, Radius, Shadow

> Superseded by Design System v2.1 (MEMORY D-294, D-297): TASKS T-433 built the v2.1 radius and shadow values (shadows per theme; DESIGN_HANDOFF §3.5), so the radius and shadow values below are the old v1.1 values. Page padding and content width below are the built values of site-header v2.1 (TASKS T-439). TASKS T-436 built the v2.1 type and fonts (§4, MEMORY D-298).

| Item | Value |
|---|---|
| Spacing scale | 4 px base: 4, 8, 12, 16, 24, 32, 48, 64 (Tailwind default scale) |
| Page padding | 40 px desktop (from 1024 px), 24 px tablet, 16 px phone (TASKS T-439, MEMORY D-311) |
| Content width | App content at most 1180 px, the same for the site header, the logout alert and the page (TASKS T-439, MEMORY D-311); reading text at most 720 px; auth card 400 px below 1024 px, 760 px from 1024 px, 800 px from 1280 px |
| Gaps | 24 px between cards on desktop, 16 px on phone; 8 px between related controls |
| Radius | Tokens: `--radius-checkbox` 6 px (checkboxes), `--radius-button` 10 px (buttons, language switch), `--radius-input` 10 px (inputs, menus, toasts), `--radius-alert` 12 px (alerts, error summary), `--radius-card` 16 px (cards, auth card, panels), `--radius-pill` full (badges and avatars); utilities `rounded-checkbox`, `rounded-button`, `rounded-input`, `rounded-alert`, `rounded-card`, `rounded-pill`. Menu items inside a dropdown use 8 px |
| Shadow | Two levels only: `--shadow-menu` `0 8px 24px rgb(14 21 48 / 0.12)` for menus, popovers and toasts; `--shadow-float` `0 12px 32px rgb(14 21 48 / 0.10)` for the floating auth card and dialogs (utilities `shadow-menu`, `shadow-float`). Normal cards use the `border` colour, not a shadow |

## 6. Layers (z-index)

Overlays follow the shadcn/ui defaults; own elements stay below them **(verify the z-index values of the components in use)**.

| Layer | Elements | Rule |
|---|---|---|
| 0 | Page content | — |
| 10 | Sticky page header, sticky chat input, sticky table header | Never above a menu or dialog |
| 20 | Sidebar, top bar, phone bottom tab bar | — |
| Overlay layer (shadcn/ui default) | Dropdown menu, popover, select, tooltip, dialog, sheet, drawer | At most **two** floating layers at the same time (for example a dialog with a select inside); never a menu over a menu |
| Top layer | Toasts | Always visible above everything |

## 7. Layout and Breakpoints

### 7.1 Breakpoints and test widths

| Name | Width | Tailwind | Layout (planned; the navigation as built is in §7.2) |
|---|---|---|---|
| Desktop large | ≥ 1280 px | `xl` | Sidebar 256 px; content up to 1180 px; detail pages may show a right side column |
| Desktop | 1024–1279 px | `lg` | Sidebar 256 px; one main content column |
| Tablet | 768–1023 px | `md` | Collapsed sidebar (icon rail with short labels, 80 px); content full width |
| Phone | < 768 px | default | Top bar and bottom tab bar; one column |

- All Tailwind breakpoints stay at their defaults (`sm` 640, `md` 768, `lg` 1024, `xl` 1280, `2xl` 1536 px) **(verify in the Tailwind version in use)**. Layout changes happen only at `md`, `lg` and `xl` (the table above). `sm` and `2xl` are used only for small adjustments, for example two short form fields in one row on a large phone (`sm`), or more whitespace around the 1180 px content on very wide screens (`2xl`).
- Test widths: **1440** and **1024** (desktop), **768** (tablet, iPad), **375** (phone) (ARCHITECTURE §9.3).
- The design is drawn **desktop first** (§2 principle 6). Tailwind writes its classes mobile-first (base classes for the phone, `md:`, `lg:`, `xl:` for larger screens); this is only the coding style and does not change the design priority.
- No feature may be missing on a smaller screen. Tables become stacked cards below 768 px; two-column pages become one column.
- At 200 % zoom and 320 px width there is no horizontal scrolling, except inside admin tables (§12).

### 7.2 User area

**Built today (basic part, TASKS T-458, MEMORY D-328); it replaces the table below until the final design round:**

- One list of links with the look of the admin rail (`navigation-link` in `app/globals.css`); the open page has a fill, weight 500 and a 2 px line.
- From 768 px: a horizontal bar in the page, under the site header, on the glass panel of the admin rail; not sticky; the page keeps its 1180 px. Items wrap to a second line, no text is cut.
- Below 768 px: a bar fixed at the bottom of the window (layer 20), on `--card` without glass, icon 20 px above a `text-caption` label, each link at least 48 px high, plus the safe area of the phone. The page keeps the measured height of the bar free at its end and when the focus scrolls (WCAG 2.4.11).
- The bottom bar is not shown while a text field has the focus. In a window under 448 px (28rem) high it is not fixed and stands in the page.
- The page uses `viewport-fit=cover`; the body keeps the safe areas free on every page.

**Planned for the final design round:**

| Width | Navigation |
|---|---|
| Desktop (≥ 1024 px) | **Left sidebar** (256 px, `secondary` background): logo, Home, Letters, New letter, Subscription, Reminders, Profile; at the bottom the language switch, the user menu (name, logout) and, for admins, a link "Admin". Content area to the right with a page header (title, breadcrumb on detail pages, main action) |
| Tablet (768–1023 px) | The same sidebar collapsed to an **icon rail** with short labels under each icon; the user menu opens from the rail |
| Phone (< 768 px) | **Top bar** (title, back arrow on detail pages, menu) and **bottom tab bar** with 4 tabs: Home · Letters · New letter · Profile. Subscription and Reminders are reached from Profile. Bottom bar 64 px plus the safe-area inset |

### 7.3 Admin area

- Same shell as the user area, with its own sidebar items: Authorities · Sources · Plans · Usage · Users · Billing · MCP tokens · Audit log, and a link back to the user area.
- Built so far (S-16 v1.3, TASKS T-449, MEMORY D-324): a glass rail with the links of the built admin pages, above the page on phones and 248 px wide beside it from 768 px, where it stays in view.
- A visible "Admin" label at the top of the rail, so admin and user areas are never confused.
- Tables are the main element; on phones they become stacked cards.

### 7.4 Public and auth pages

- Every page, also in the user and admin area, ends with the one site footer (site-footer v1.0, TASKS T-454): the still 20 px logo mark, the copyright line and the links Impressum · Datenschutz · AGB, in `--muted-foreground`. Behind every page lies the aurora field (TASKS T-451, MEMORY D-321), decoration only and one window high.
- Text that lies directly on the aurora field never uses `--subtle-foreground` or `--success`, because both can fall below 4.5:1 there (on a card they are fine); every new page joins the list in `client_side/tests/e2e/support/built-pages.ts`, so the contrast test covers it.
- Public pages: top bar (logo, language switch, login link), content up to 1180 px, the site footer.
- Auth pages (S-03 v2.1, TASKS T-440, MEMORY D-312): **no info panel**. From 1024 px two columns 1.1fr / .9fr: the tagline and the three numbered points (Bengali help, privacy, EU data; 11 px mono numbers) on the left, the glass card on the right. Below 1024 px one centred column of at most 480 px with the tagline and the points (one wrapping row) above the card. Orbit rings behind the tagline from 768 px, decoration only. The legal links are in the site footer. The last word of the page title and the tagline text after its last comma are in the italic accent (`accent-word`: gradient text, `line-height: 1`, so a Bengali title line keeps its height). The submit button has one light sweep (`btn-sweep`, off when disabled or with reduced motion); the help and legal links are 44 px high on touch (`tap-target`); the show/hide password button is 32 px, 44 px on touch. The form title is the page `h1` (TASKS T-435).

## 8. Icons

- **lucide** (`lucide-react`), the default icon set of shadcn/ui **(verify the licence at install)**.
- Outline style, stroke width 2 (lucide default).
- Sizes: 16 px in small text and badges, 20 px in buttons and inputs, 24 px in navigation.
- Icon-only buttons need an `aria-label` from the message files; decorative icons get `aria-hidden="true"`.
- Fixed icon meaning in the whole app (examples): deadline `CalendarClock`, uncertainty `Info`, success `CircleCheck`, error `CircleAlert`, source link `ExternalLink`, delete `Trash2`, upload `Upload`, camera `Camera` **(verify the icon names in the installed version)**.
- No emoji as icons.
- Exception to lucide: the language switch shows small round flags as our own inline SVGs (`components/ui/FlagIcons.tsx`). They are decorative (`aria-hidden`) and always stand next to the language name (MEMORY D-140).

## 9. Component Library

### 9.1 shadcn/ui with Base UI

- **shadcn/ui** (MIT licence): the components are **copied into the repository** (`components/ui/`) with its command-line tool and become our own code. Styling is Tailwind CSS; there is no component package to update.
- **Base UI** (MIT licence) is the primitive layer underneath: it gives behaviour and accessibility (keyboard, focus, screen reader) without any look. It is the default primitive of new shadcn/ui projects; Radix is not used **(verify the `--base` option of the shadcn/ui command-line tool at setup)**.
- Components are added **one by one, only when a task needs them**; every added component is read before it is committed.
- Each shadcn/ui component brings its own npm packages (for example the Base UI package, `class-variance-authority`, `cn`, `lucide-react`). **Every new package needs the developer's approval** before it is added (RULES §1.2) and must appear in ARCHITECTURE §3.2 (§20).
- shadcn/ui code that we copy follows our rules after the copy: JSDoc on exported components and a comment before each logical block (RULES §3.3), texts from the message files (RULES §5).
- Setup without `shadcn init`: `components.json` is written by hand with the style `base-nova` (Base UI), so the tool never touches `app/globals.css`; the tokens of §3.2 stay the only theme variables (MEMORY D-135).
- `shadcn add` always runs first with `--dry-run`, and never with `--overwrite` (RULES §5).

### 9.2 Components used and their states

Names follow the shadcn/ui documentation; some components may not exist in the Base UI variant **(verify each component when it is first needed)**.

| Component | Used for | Required states |
|---|---|---|
| Button | Primary, secondary, outline, ghost, destructive (outline look in red), destructive-filled (filled red: only the submit that removes something, for example "Turn off 2FA"; the button that opens such a step stays outline; MEMORY D-323), link | default, hover, focus, pressed, disabled, loading (spinner and text kept) |
| Input, Textarea | Forms, chat input | default, focus, filled, error, disabled; label above, hint below |
| Label, Field | Labels, hints and field errors together | — |
| Select | Authority change, filters | as input; keyboard usable |
| Checkbox, Radio Group | Consents, delivery method | default, checked, focus, error, disabled |
| Switch | Email and push reminders | on, off, focus, disabled |
| Input OTP | 6-digit verification and 2FA codes | default, focus, error, paste of the whole code |
| Calendar with Popover (date picker) | Deadline correction, "sent on" date | shows `DD.MM.YYYY`; Europe/Berlin day |
| Alert | Inline info, success, warning, error | always icon, title and text |
| Toast (Base UI Toast in `@base-ui/react`; built by the first task that needs it; no Sonner, MEMORY D-245) | Short confirmations ("সংরক্ষিত হয়েছে") | auto-hide after 5 s; never for errors that need an action |
| Badge | Letter status, deadline, version status | icon and text |
| Tabs | Letter detail tabs | active, focus; arrow keys move between tabs |
| Toggle Group | Small choices (for example the source type in the admin area) | as tabs |
| Dialog, Alert Dialog | Confirmations (delete, lock, email warning), authority change | focus trapped; `Esc` closes non-destructive dialogs |
| Sheet | Admin create and edit forms (from the right on desktop) | as dialog |
| Drawer | Page actions and filters on phones | as dialog |
| Dropdown Menu | Row actions, user menu, page actions, language switch (radio items, MEMORY D-140) | keyboard usable; radio items mark the chosen one with a check mark and `aria-checked` |
| Tooltip | Extra information on desktop only, never essential | — |
| Table | Admin lists, invoices, letter history on desktop | sortable headers where needed, empty state row |
| Pagination | Letter history, admin tables | — |
| Progress | Upload progress, monthly usage | the value also as text |
| Accordion | Landing page questions, long source lists | — |
| Avatar | User menu initials | — |
| Separator | Section breaks | — |
| Skeleton | Loading placeholders | respects reduced motion |
| Sidebar | User and admin navigation (§7) | expanded, icon rail, phone hidden |
| Breadcrumb | Letter detail, admin sub-pages | — |

### 9.3 Own shared components

Built from the components above, in `components/ui/`:

| Component | Content |
|---|---|
| `LanguageSwitch` | Outline dropdown trigger with 10 px corners (`--radius-button`), a round flag, a short code ("EN", "বাং") and a chevron; while the choice is saved it stays enabled, with a `--border` border, `--muted-foreground` text and a spinner in place of the chevron; menu with flag and language name in its own language and a check mark for the current one; saves the choice with a Server Action (MEMORY D-139, D-140, D-247, D-249) |
| `ErrorSummary` | The error Alert with a 2 px `--destructive` border and `rounded-alert`: title with icon, then one underlined link per field in the form order; `role="alert"` and `tabIndex` -1; takes the focus after a failed submit and shows the 2 px `--ring` ring; the form decides when it shows (§11, MEMORY D-248) |
| `LoadingText` | Spinner (`--primary`) and text in `--muted-foreground`, `role="status"`; the spinner is hidden from screen readers and stands still with reduce motion (§13) |
| `Badge` | Chip (`rounded-chip`, 12 px caption text, a 1 px inner `--border-strong` ring, no fill) with the text in the status colour and the fixed 12 px icon of its status: deadline (amber, clock), success (circle check), info (info), in progress (`--accent-text`, loader circle; it turns 5 times and then stands still, and not at all with reduce motion), destructive (circle alert); neutral (`--muted-foreground`) shows a 6 px dot without glow. The icon and the dot are hidden from screen readers; the text wraps (Design System v2.2, TASKS T-448, MEMORY D-307) |
| `DisabledLink` | A link that cannot be used now: a `span` with `aria-disabled="true"`, no `href` and not in the Tab order; the text in `--disabled-foreground` with a dotted underline and the "not allowed" cursor (Design System v2.2 `spec.md` §3.6, MEMORY D-307). No page uses it yet |
| `MidnightPanel` | Removed in TASKS T-440 (MEMORY D-312): the auth pages of S-03 v2.1 have no info panel; the orbit rings are part of the auth frame |
| `Skeleton` | Block in `--muted` with 8 px corners, hidden from screen readers; pulses and stands still with reduce motion (§10, §13) |
| `PageHeader` | Title, optional breadcrumb, optional main action on the right |
| `DeadlineBadge` | Built in T-240 (MEMORY D-350): always the amber badge with the clock icon, a text and the date `DD.MM.YYYY`: "12 দিন বাকি", "আগামীকাল শেষ দিন", "আজ শেষ দিন", and for a date in the past the calm text "সময়সীমা পার হয়ে গেছে". The days are calendar days in Berlin |
| `ReassuranceBlock` | The first block of an explanation (§2 principle 1) |
| `UncertaintyNote` | Info style: fixed text, the AI's note and the authority contact (RAG §8.2) |
| `SourceList` | Official sources with title, external link, "source updated" mark |
| `DisclaimerNote` | Small info text with icon (PRD §10; placement in §18.2) |
| `ReadOnlyBanner` | Read-only account message with a link to the subscription page (PRD B-09): an info alert in a named region, never read out as an alert; its pages: SCREENS §2.2 (MEMORY D-327) |
| `ProgressBar` | The Progress of §9.2: a bar from 0 to 100 %, named by the text beside it that says the same value (MEMORY D-327) |
| `EmptyState` | Illustration icon, one sentence, one main action (§17) |
| `ErrorState` | What happened, what to do, retry button when possible |
| `ConfirmDialog` | Built (T-201, MEMORY D-352) on `ModalDialog`, with the role `alertdialog`: a clear title, a text that names the thing, "Cancel" with the first focus, and a filled destructive button. While the request runs, both buttons are blocked and Escape does nothing. An error shows inside, and the dialog stays open. A click beside it never closes it |
| `ProcessingSteps` | Calm step display for background work (§10) |

## 10. States

Every data area has these states. Texts come from the message files.

| State | Pattern |
|---|---|
| Loading (first load) | `Skeleton` in the shape of the content; no full-page spinner |
| Loading (page check) | `LoadingText` while the login, the account or a reset link is checked; no full-page spinner |
| Loading (background job) | `ProcessingSteps` with the step text from `processing_step` (for example "চিঠি পড়া হচ্ছে… (ধাপ ২/৩)"); polling with TanStack Query `refetchInterval` (ARCHITECTURE §6, API_DESIGN §1.7) |
| Empty | `EmptyState`: icon, one sentence, one main action |
| Error | `ErrorState` or an inline Alert: the text for `errors.<code>` (API_DESIGN §3.5), what to do next, a retry button when `is_retryable` is true; input is never lost |
| Read-only account | `ReadOnlyBanner` at the top; blocked AI actions are disabled with a reason text, not hidden (PRD B-09) |
| Offline | Banner "ইন্টারনেট সংযোগ নেই"; no offline content, because API answers are never cached (API_DESIGN §1.3) |

## 11. Forms

- The label is always visible above the field; no placeholder-only labels. A placeholder, if any, shows a real example.
- Hint text below the label when a format matters (for example "৫ সংখ্যার postal code").
- Validation with Zod using the limits of API_DESIGN §1.12 (RULES §5); validate on blur and on submit.
- On submit with errors: an **error summary** at the top (`role="alert"`, links to each field) and the message under each field; focus moves to the summary.
- Server field errors (`errors[]` in Problem Details, API_DESIGN §3.1) are shown at the same fields, using the JSON pointer.
- Submit buttons show a loading state and are disabled while the request runs (no double submit, API_DESIGN §4.5). In a form with a check on blur the submit button uses `keepFieldFocusOnMouseDown`, so a new error text cannot move it away under the mouse (MEMORY K-86, D-323).
- Password fields have a show and hide toggle.
- Forms on the pages after the login use the full content width (1180 px, §5), with no narrow centred column (MEMORY D-316); S-08 (MEMORY D-322) and S-13 (MEMORY D-323) are built like this. Forms on the auth pages fill the auth card (§7). Short related fields (postal code and city) may share a row; on phones every field has its own row.

## 12. Accessibility (WCAG 2.2 AA)

| Area | Rule |
|---|---|
| Contrast | Text at least 4.5:1, large text and UI parts at least 3:1 (all tokens in §3.2 pass; directly on the aurora field: §7.4) |
| Touch targets | At least **44 × 44 px** on touch screens, 8 px gap between targets; at least 24 × 24 px with a mouse (WCAG 2.5.8) |
| Focus | Visible focus on every focusable element, never removed (the look below is built today; Design System v2.1 `spec.md` §3.2 supersedes it in TASKS T-434, MEMORY D-294): inputs show a 2 px `--ring` border plus the 4 px `--focus-halo` and no outline; every other element shows a 2 px `--ring` outline with 2 px offset; focused elements are never hidden under sticky bars (WCAG 2.4.11) |
| Keyboard | Everything usable by keyboard; logical tab order; a "skip to content" link; dialogs trap focus and return it on close |
| Screen readers | Semantic HTML first; `aria-live="polite"` for background job progress and new chat answers; `role="alert"` for errors |
| Language | `<html lang="bn">` or `lang="en"` by the chosen language; German text inside a page (authority names, quotes from the letter, file references) gets `lang="de"` |
| Motion | `prefers-reduced-motion: reduce` turns off all non-essential animation |
| Zoom and reflow | Works at 200 % zoom and at 320 px width without horizontal scrolling (except admin tables) |
| Images | Letter page previews have alt text ("চিঠির পাতা ১"); decorative icons are hidden from screen readers |
| Dragging | Every drag action (reordering pages) also has buttons (up and down) (WCAG 2.5.7) |
| Time limits | No time limit inside a form without a warning |

## 13. Motion

- Durations: 150 ms (hover, press, colour change), 200 ms (fade, alert, toast, small move), 300 ms (dialog, sheet, drawer, tab change); tokens `--duration-fast`, `--duration-base` and `--duration-slow` in `:root` of `app/globals.css`, used as `duration-(--duration-fast)`, because Tailwind has no duration theme namespace.
- Easing (built today; Design System v2.1 changes `--ease-enter` to `cubic-bezier(.2,.7,.2,1)` in TASKS T-433, MEMORY D-294): `--ease-enter` `cubic-bezier(0, 0, 0.2, 1)` for entering, `--ease-exit` `cubic-bezier(0.4, 0, 1, 1)` for leaving (utilities `ease-enter`, `ease-exit`).
- Allowed: fade, short slide (at most 8 px, `--motion-distance`), progress bar growth, the shadcn/ui open and close animations.
- Menus (Design System v2.2, TASKS T-448, MEMORY D-307): a menu closes in `--duration-fast` with `ease-exit`; it fades out and moves 4 px up. Escape and a choice give the focus back to the trigger at once, while the menu still fades out; after a click outside, the trigger takes the focus once the click is done. With reduce motion the menu closes without animation.
- Loops stop by themselves within 5 s: the "in progress" badge icon turns 5 times (1 s each), then stands still; with reduce motion it does not turn (MEMORY D-305 Q4, D-307).
- Not allowed: shaking on error, bouncing, flashing, auto-playing carousels, parallax.

## 14. UI Text and Language

- UI in **Bengali and English** with a language switch (PRD §4, MEMORY D-004). All texts in `messages/bn.json` and `messages/en.json`; no text in components (RULES §5). Without a language cookie the UI is in **English**; the browser language is not used (MEMORY D-137).
- Language switch: in the public top bar, in the sidebar and in Profile; a dropdown with a round flag, a short code ("EN", "বাং") and the language names in their own language ("English", "বাংলা"), the same in both message files (MEMORY D-140). The choice is saved by a Server Action in the cookie `NEXT_LOCALE` (`HttpOnly`, `SameSite=Lax`, 1 year, `Secure` in production), which the server reads; the language is not part of the URL (MEMORY D-136, D-139).
- The explanation, the reply preview and the chat answers (letter chat and reply chat) are always in Bengali, whatever the UI language (MEMORY D-138).
- Tone: polite form "আপনি", short sentences, simple words, no blaming ("ফাইলটি পড়া যায়নি" instead of "আপনি ভুল ফাইল দিয়েছেন").
- German terms the user will see on paper stay German with a short Bengali explanation the first time, for example "Frist (শেষ তারিখ)", "Aktenzeichen (ফাইল নম্বর)".
- Buttons start with a verb and say what happens ("চিঠি আপলোড করুন", not "ঠিক আছে").
- Dates: **DD.MM.YYYY**, Europe/Berlin (API_DESIGN §1.4). Money: `4,99 €` (German format).
- Error texts: one per `error.code` under `errors.<code>`, plus a general fallback (API_DESIGN §3.5).
- Notifications and emails: generic text only, no authority or letter details (PRD N-04, SECURITY §14a).

## 15. Text Length and Long Words

- Bengali text is often longer than English, and German words from letters can be very long ("Familienversicherung", "Versichertennummer").
- No fixed widths for buttons, tabs, badges or table columns with text; they grow or wrap.
- Navigation labels are short (one or two words); if a label does not fit, it wraps to a second line instead of being cut.
- Long German words and file references may break (`overflow-wrap: anywhere`); German text uses `hyphens: auto` with `lang="de"`.
- Every screen is checked with the longest texts of both message files at 375 px and 1024 px.

## 16. Fonts and Performance

| Topic | Rule |
|---|---|
| Font loading | The 21 font files are in the repository (`client_side/app/fonts/`, one folder per family with its licence `OFL.txt`) and load with `next/font/local` from our own domain. No build and no browser calls Google, and the frontend CSP needs no font host (SECURITY §12, TASKS T-370, T-460). Each subset is a file of its own with a unicode range; the browser loads it only when a text needs it. The hashes are in the table below; `font-definitions.test.ts` checks them. A new font file needs new hashes in both places and new visual baselines |
| Font subsets and weights | Geist, Geist Mono and Instrument Serif load only the `latin` and `latin-ext` (umlauts, ß) subsets; Noto Sans Bengali and Tiro Bangla only the `bengali` subset. Only the weights and styles of Design System v2.1 `spec.md` §5.3 load (TASKS T-436, MEMORY D-298). Geist Mono and Tiro Bangla are not preloaded, because few texts use them |
| Font display | `display: swap`, so text is visible at once with the fallback font |
| Images | Letter page thumbnails are made in the browser from the selected files; no large images on public pages; icons are SVG |
| Code | Components are added only when needed (§9.1); heavy parts (the crop tool, the PDF preview frame) load only on the screens that use them |
| Targets | Largest Contentful Paint under 2.5 s, layout shift under 0.1 and interaction delay under 200 ms on a mid-range phone (Core Web Vitals "good") **(verify with Lighthouse before launch)** |

**Font files** (TASKS T-460; SHA-256). They are the files that the visual baselines were made with. Cyrillic, Vietnamese and the symbols were declared before too; the browser loads them only for such letters.

| File in `client_side/app/fonts/` | SHA-256 |
|---|---|
| `geist/geist-cyrillic-ext.woff2` | `b7a545bbb08256bd809f11cfe66d88da3e22d169ea4407737b1ef0ec1ed3d791` |
| `geist/geist-cyrillic.woff2` | `6129fc8571c3e0cb0a4c41f5160c974a843b055009dc4ad8858bd808e18a2d86` |
| `geist/geist-vietnamese.woff2` | `f689f638f29fff460a2d5749edb5d5c38d7bef0389f32032d871f23fc6ebb008` |
| `geist/geist-latin-ext.woff2` | `58a6b173d5ca1dec92166ea3c6cb1a84a4144556d10928ac14e8e6b40e4787bd` |
| `geist/geist-latin.woff2` | `9b6f5ff45b278c744b5f379a2c4ecbaf858a842b8eaf82ac8d21b699ca16c608` |
| `geist-mono/geist-mono-cyrillic-ext.woff2` | `e27f657e38d52887baa3b6b2f812bef93dfdd356f0810e40edd4ee284cc7e9f6` |
| `geist-mono/geist-mono-cyrillic.woff2` | `75b3bedbebc35f347c0ae3b416aa871941555357e7b0f83767eb5987875589ed` |
| `geist-mono/geist-mono-symbols2.woff2` | `d67e4a94ba498635f764ddca7d1ec4271f5642f032eb24b426764480f66f8497` |
| `geist-mono/geist-mono-vietnamese.woff2` | `16e1d48b6dd29eb240aec5db36184eb182933c082cd43de7f35af686d58087d2` |
| `geist-mono/geist-mono-latin-ext.woff2` | `745994b5cd950ec201b66526375f057d540847cccfc70f4f24f5f571d26d3923` |
| `geist-mono/geist-mono-latin.woff2` | `5f3d6ad60f29d6cb708414ec6887163d63bf197377ef5417d2483ff31ace6c3b` |
| `instrument-serif/instrument-serif-italic-latin-ext.woff2` | `a04fc7ed18a8037149ce0bfda58076709d8e0840e136ed00abbdc196b7992443` |
| `instrument-serif/instrument-serif-italic-latin.woff2` | `6ee678c33f388dd7ba59700ebea635deb98821baafd817b09891f7927177f702` |
| `instrument-serif/instrument-serif-latin-ext.woff2` | `a8c4bd7cd7073180e740d2d83a616b5cb0845579b73207eeafeae8532e70c901` |
| `instrument-serif/instrument-serif-latin.woff2` | `60c06664b5a95c7de6cc3e00d1f9034d78bd1e40b564016b241674449a067d4d` |
| `noto-sans-bengali/noto-sans-bengali-bengali.woff2` | `d8cebde0595ce46cfbf85911792fc7cb5525d8ba61e1a2f8979cb4389d40c948` |
| `noto-sans-bengali/noto-sans-bengali-latin-ext.woff2` | `85c9d29c51eac14ad63c004c90a538d5f231ffe3ee0755ea2b8c029ccf08a4ff` |
| `noto-sans-bengali/noto-sans-bengali-latin.woff2` | `58c6bc805295744df0cf1c11a2fab1f9aabc5edeabfd0cb32a5705e19967f006` |
| `tiro-bangla/tiro-bangla-italic-bengali.woff2` | `f0c28b95ce37f2ca0147dad28d0556bac42a7b615107c8033938819392c594c8` |
| `tiro-bangla/tiro-bangla-italic-latin-ext.woff2` | `f4b068e61629cd340aa6e9088204e0e573c9eac63686b4b31edf0433c19fa05f` |
| `tiro-bangla/tiro-bangla-italic-latin.woff2` | `92fe98104822bc7c54411151b984595d3bfc4715d40ce37fe9efb7f82360c8bf` |

## 17. Illustrations and Images

- No photos of people and no generated pictures.
- Empty states and the landing page use a lucide icon (40–48 px) inside a soft circle with the `secondary` colour, plus one sentence.
- The landing page "How it works" section shows three steps with icons, not screenshots.
- Real letter images appear only in the user's own letter screens, never on public pages, never as examples.

## 18. Brand, App Icon and Disclaimer Placement

### 18.1 Brand

- The logo is logo v1.0 (`docs/design/logo/v1.0/`, MEMORY D-303); the site header shows its 32 px mark next to the word mark "Behördenbrief Assistant" in the serif, as site-header v2.1 draws it (TASKS T-439, MEMORY D-311). The header mark is decorative (hidden from screen readers), is copied from the inline SVG of site-header v2.1 `design.html` (no provenance block), plays once, and stays still with "reduce motion".
- PWA (PRD P-01, P-02, TASKS T-058, T-438): the manifest icons of 192 and 512 px and the maskable icon of 512 px are the dark tiles of logo v1.0 in `public/icons/` (same addresses as before); the 180 px Apple touch icon is `app/apple-icon.png`. Manifest `theme_color` `#4338CA` and `background_color` `#F5F6FA`, the values of the `primary` and `background` tokens, come from `lib/brand/brand-colours.ts`. The icon files are copies of the approved files without their C2PA provenance block (no `<metadata>` and `xmlns:c2pa` in the SVG, no `caBX` chunk in the PNGs; the ICO as it is), and a later logo version is copied the same way (MEMORY D-310). **(Verify the current iOS splash screen requirements: still open, checked on an installed PWA on iPhone in TASKS T-324.)**
- Favicon: `favicon.svg` of logo v1.0 as `app/icon.svg` (light and dark colours through `prefers-color-scheme`) and `favicon.ico` (16, 32 and 48 px) as `app/favicon.ico`.

### 18.2 Disclaimer placement (PRD §10)

- `DisclaimerNote` (info style, small text, icon) at the **end of every explanation**, **under the Bengali reply preview** and **under the PDF preview**.
- Short form on the landing page; the full text at registration with the consent checkbox (PRD A-06).
- Never hidden behind a tooltip.

## 19. Open Points

| # | Question |
|---|---|
| UI-O1 | Numbers in Bengali UI text: Bengali digits (১২) or Latin digits (12)? Dates and amounts taken from German letters are proposed to stay in Latin digits |
| UI-O2 | App name and logo for the PWA icon and splash screen (PRD P-02). **Closed 2026-12-20:** by logo v1.0 (MEMORY D-303). **Built 2026-12-21:** favicon and PWA icons (TASKS T-438, MEMORY D-310); the mark in the header comes in T-439 |
| UI-O3 | Dark theme later (the tokens are prepared). **Decided 2026-12-19:** light, dark and system theme with Design System v2.1 and next-themes, stored per browser (MEMORY D-294; TASKS T-433). **Built 2026-12-20:** with an own script instead of next-themes (TASKS T-437, MEMORY D-299) |
| UI-O4 | Default UI language for new visitors: Bengali (proposal) or the browser language. **Decided 2026-12-01:** English; the browser language is not used (MEMORY D-137) |

## 20. Changes Needed in Other Documents

These changes follow from this document. They are **not made yet**; each one needs the developer's approval (RULES §1.2).

| Document | Change |
|---|---|
| ARCHITECTURE §3.2 | "Styling: Tailwind CSS (no component library) … light, mobile-first UI" → Tailwind CSS with **shadcn/ui** components (copied into `components/ui/`), **Base UI** primitives and **lucide** icons; desktop-first, responsive design. Add the packages that shadcn/ui brings (names confirmed at install) |
| ARCHITECTURE §6 | Mention `UI_DESIGN.md` and `SCREENS.md`; add the missing routes (SCREENS §9) |
| PRD §2 | Developer decision 2026-12-01: add one line "Design priority: desktop first; every screen is responsive for tablet and phone, and the upload screen is built for the phone camera (UI_DESIGN §2)." The user facts stay as they are |
| PRD §14 | Add `UI_DESIGN.md` and `SCREENS.md` to the document list |
| MEMORY | New decisions: shadcn/ui with Base UI and lucide; the "Soft azure" palette with 60-30-10; desktop-first responsive design with a phone-friendly upload screen |
| TASKS T-047, T-048 and every "Frontend:" task | Add `UI_DESIGN.md` (and `SCREENS.md` for screen tasks) to the "Read" fields; T-048 builds the components with shadcn/ui |
| RULES §5 | "Styling: Tailwind classes only; shared pieces in `components/ui/`" → add "shadcn/ui components as described in UI_DESIGN §9" |
| ARCHITECTURE (document header), RULES §1.1 table, README document list | Add pointers to `UI_DESIGN.md` and `SCREENS.md` ("Frontend screens and look → UI_DESIGN.md, SCREENS.md") |
| SECURITY §7, §12, MEMORY D-111, TASKS T-140, T-273, T-370 | Developer decision 2026-12-01 (SCREENS §9 SC-O6): inline download responses allow framing by the frontend origin only; all other API responses keep `frame-ancestors 'none'`; the frontend CSP allows the API origin as a frame source |
| Project instructions file of the AI coding assistant (local only) | Add both documents to the document table |

## 21. Change Log

| Date | Version | Changes |
|---|---|---|
| 2026-11-22 | 0.1 | First draft (not added to the repository): calm teal palette, Noto Sans and Noto Sans Bengali, mobile-first layout, AlignUI components, Remix Icon |
| 2026-12-01 | 0.2 | Reworked by the developer's decisions: "Soft azure" palette with the 60-30-10 rule and computed contrast; shadcn/ui with Base UI and lucide instead of AlignUI and Remix Icon; desktop-first responsive layout with a phone-friendly upload screen; new sections for layers (z-index), text length, fonts and performance, illustrations, brand and the changes needed in other documents; aligned with the documents as of M02 |
| 2026-12-01 | 0.3 | §4: the `bengali` subset name of `next/font/google` checked in Next.js 16.4.6 (T-047) |
| 2026-12-01 | 0.4 | §3.2: own token `--destructive-hover`; §9.1: setup without `init`, `add` with `--dry-run` first and never `--overwrite` (T-048); §9.1: example packages updated (`cn`) |
| 2026-12-01 | 0.5 | §14: language cookie `NEXT_LOCALE` read on the server, no language in the URL (verify note done, T-049); default UI language English (UI-O4 decided); AI content always Bengali (MEMORY D-136 – D-138) |
| 2026-12-01 | 0.6 | §8: own flag SVGs in the language switch as the exception to lucide; §9.2: language switch is a Dropdown Menu with radio items, not a Toggle Group; §9.3: `LanguageSwitch`; §14: dropdown with flags, short codes and language names, cookie attributes (T-050, MEMORY D-139, D-140) |
| 2026-12-02 | 0.7 | §18.1: icons and manifest built in T-058, all icons drawn in code from one mark (MEMORY D-148); the iOS splash screen check stays open and points to T-324 |
| 2026-12-18 | 0.8 | Header: pointer to DESIGN_HANDOFF.md, the handoff to the design team (MEMORY D-241) |
| 2026-12-18 | 0.9 | Design System v1.1 (T-423, MEMORY D-244): §3.1, §3.2 palette and colour tokens with the new contrast values, new own tokens `--primary-pressed`, `--secondary-pressed`, `--destructive-pressed`, `--midnight`, `--midnight-foreground`, `--midnight-muted`, `--glow`, `--focus-halo`; §3.3 primary indigo; §4 h1–h3 from 768 px; §5 radius and shadow tokens; §13 motion tokens; §18.1 manifest and icon colours |
| 2026-12-18 | 0.10 | T-424 (MEMORY D-245, D-247): §9.2 toast is Base UI Toast, built by the first task that needs it, no Sonner; §9.3 `LanguageSwitch` with 10 px corners, no longer pill-shaped; §12 focus: inputs show a border plus the `--focus-halo`, every other element the 2 px ring with offset |
| 2026-12-19 | 0.11 | T-425 (MEMORY D-248): §9.3 `ErrorSummary`, `LoadingText`, `Badge`, `MidnightPanel`, `Skeleton`; §10 loading state for page checks |
| 2026-12-19 | 0.12 | T-426 (MEMORY D-249): §9.3 `LanguageSwitch` saving look (enabled, `--border` border, `--muted-foreground` text) |
| 2026-12-19 | 0.13 | T-430 (MEMORY D-290): content width and auth page layout as built (floating card, MidnightPanel band or column) |
| 2026-12-20 | 0.14 | MEMORY D-294: notes "superseded by Design System v2.1, built today" in §2 (style direction), §3.1 – §3.2, §4, §5, §7.4, §9.3 (`Badge`, `MidnightPanel`), §12 (focus), §13 (easing), §16 (weights); §19 UI-O3 decided (light, dark and system theme) |
| 2026-12-20 | 0.15 | Header and row 0.8: "design team"; §14 content rule: "the chat answers (letter chat and reply chat)" (MEMORY D-296) |
| 2026-12-20 | 0.16 | Notes in §3.1 – §3.2 and §5: the v2.1 colour, radius and shadow values are built in TASKS T-433; type and fonts follow in TASKS T-436 (MEMORY D-297) |
| 2026-12-20 | 0.17 | §4 the v2.1 fonts and type scale as built in TASKS T-436, English and Bengali, the v1.1 "never below 14 px" rule dropped, the 24 px target size for links in small text; §16 the subsets, weights and preload of the five fonts; notes in §3 and §5: T-436 built the type and fonts (MEMORY D-298) |
| 2026-12-20 | 0.18 | Note in §3.1: T-437 built the theme switch; §19 UI-O3 built with an own script instead of next-themes (MEMORY D-299) |
| 2026-12-21 | 0.19 | §9.3: Badge as built in T-448 (status icons, in progress, neutral dot) and the new DisabledLink; §13: menu close, focus after close, loops stop within 5 s (MEMORY D-307) |
| 2026-12-21 | 0.20 | §18.1: logo v1.0 favicon and app icons built in T-438 as copies without the C2PA provenance block, colours in `lib/brand/brand-colours.ts`; manifest `background_color` corrected to `#F5F6FA`; the mark comes into the header in T-439; §3.2 the brand tokens `--brand-indigo`, `--brand-sky`, `--brand-amber`; §3.2 the outdated "Light theme only for now" replaced: light, dark and system theme are built (MEMORY D-299); §19 UI-O2 closed by logo v1.0 (MEMORY D-303, D-310) |
| 2026-12-21 | 0.21 | §5: page padding 40 px desktop and content 1180 px, the built values of site-header v2.1; §7: content up to 1180 px (breakpoint table, `2xl` note, public pages); §18.1: the logo mark is in the site header next to the serif word mark (T-439, MEMORY D-311) |
| 2026-12-21 | 0.22 | §7: the auth pages of S-03 v2.1 as built in T-440 (two columns from 1024 px, intro above the card below, orbit rings from 768 px, glass card, accent word, one light sweep, 44 px touch links, 32 px show/hide button); §9.3: `MidnightPanel` removed (MEMORY D-312) |
| 2026-12-22 | 0.23 | §11: forms on the pages after the login use the full content width instead of one column up to 640 px (MEMORY D-316) |
| 2026-12-22 | 0.24 | §7.4: the site footer and the aurora field on every page, the legal links of the auth pages moved into the footer, and which text colours never lie directly on the field; contrast row points to it (MEMORY D-321) |
| 2026-12-22 | 0.25 | Type scale: `text-display` is also the page title of S-08 and S-09; §11: S-08 uses the full content width, only S-13 still shows the 640 px column (TASKS T-444, T-445, MEMORY D-322) |
| 2026-12-22 | 0.26 | §9.2: new Button variant `destructive-filled` and its use; type scale: `text-display` is also the page title of S-13; §11: S-13 uses the full content width, and a submit button keeps the focus in the field while it is pressed (TASKS T-446, T-456, MEMORY D-323, K-86) |
| 2026-12-23 | 0.27 | §7.3: the navigation rail of the admin area as built, with the "Admin" label on top; type scale: `text-display` is also the title of the admin 2FA gate and the 404 page (TASKS T-449, T-447, MEMORY D-324) |
| 2026-12-25 | 0.28 | §9.3: `ReadOnlyBanner` as built and the new `ProgressBar` (TASKS T-210, T-211, MEMORY D-327) |
| 2026-12-25 | 0.29 | §7.2: the user-area navigation as built, a bar under the header and a bottom bar; the sidebar is planned for the final design round (TASKS T-458, MEMORY D-328) |
| 2026-12-25 | 0.30 | §4, §16: the font files are in the repository and load with `next/font/local`; table with their hashes (TASKS T-460, MEMORY K-114, D-329) |
| 2026-12-26 | 0.31 | §9.3: `DeadlineBadge` as built, with a calm text for a date in the past, always amber (TASKS T-240, MEMORY D-350) |
| 2026-12-26 | 0.32 | §9.3: `ConfirmDialog` as built (TASKS T-201, MEMORY D-352) |
