# DESIGN_HANDOFF

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.61
**Status:** Draft
**Last updated:** 2027-01-01

> This document is the only source the **design team** reads. It says what the design may change, what it must keep, which pages exist, and which files the design team must deliver.
> The design team cannot see the code or the other documents. Everything it needs is in this file.
> **Principle (MEMORY D-294):** the look of the app is decided by the developer and the design team. The approved look is Design System v2.3 (`docs/design/design-system/v2.3/`; MEMORY D-308); the app builds v2.2, and v2.3 changes nothing in the app (§6; MEMORY D-307, D-308). This file is the single source for the technical facts only: §5 says what stays binding; the look parts of §2 to §4 describe the current state of the app.
> Source documents in the repository (for the developer and the implementation task): UI_DESIGN.md (look and rules as built today), SCREENS.md (content of every page), MEMORY D-130 – D-132, D-135, D-239, D-241, D-243 – D-249, D-290 – D-301, D-303 – D-317, D-319 – D-324, D-326, D-327.

---

## 1. Purpose and Workflow

### 1.1 Who does what

| Role | Does |
|---|---|
| Developer | Owns every decision. Reviews and approves each design. Saves the output files under `docs/design/<page-id>/v<major>.<minor>/` and tells the repository side; a docs change in the repository then updates §6 and the version and change log of this file. After every merged change of this file, the reviewer updates the copy in the shared project docs (§1.4) |
| Design team | Makes the Design System (tokens and components) and the page designs as layouts at desktop, tablet and phone size. Decides the look with the developer (§4, MEMORY D-294) and keeps the binding technical facts of §5. Delivers the files of §8 for every approved page |
| Implementation task (in the repository, later) | Builds an approved design into the web app, with all tests passing (§9) |

### 1.2 Gates

**The plan from 2026-12-22 on (MEMORY D-320):**

- **Now: the design work pauses.** All approved page designs are built since 2026-12-23 (§6). The design team makes no new page design and gets no question until the final design round. A gap in a design is decided in the repository with the Design System and recorded.
- **Meanwhile: basic pages.** Every page without an approved design is built as a basic page: all its functions, made from the approved Design System parts (tokens, fonts, buttons, cards, forms), with no look of its own. These pages are S-01, S-02, S-07, S-10, S-11, S-12, S-14, S-15, S-17 to S-24 and S-26, and the open parts of S-03 (2FA step), S-09, S-13 and S-25.
- **At the end: one final design round.** When the whole app works, the developer starts this round. The design team designs the pages above once, from the finished functions, with the gates below. After that only the look is put on the pages.
- **What the final design does not add:** no function, no form field, no route, and no change in the meaning of a text (§5). A new idea goes on a list for later; it is not drawn into the design.
- **Open questions:** the S-03 questions G1 – G3 (§6) are answered in the final design round. Also open: `bn.json` uses both "পড়ার জন্য" and "দেখার জন্য" for a read-only account; the developer chooses one word for all texts.

The gates for every design:

1. **Design System first.** No page design is approved before the Design System has an approved version.
2. **One page at a time.** The developer names the page (screen id from §6). The design team designs it for desktop, tablet and phone and shows every state of §7.
3. **Approval.** Only the developer approves. The approval names the version, for example "S-13 v1.0 approved".
4. **Output.** After approval the design team delivers the files of §8. The developer saves them under `docs/design/<page-id>/v<major>.<minor>/` (for example `docs/design/S-13/v1.0/`) and tells the repository side. A docs change in the repository (not the developer by hand) then updates the status in §6, and the version and change log of this file.
5. **Implementation.** A separate task builds the design into the app (§9). Until then the app shows its basic page (MEMORY D-239, D-320).

### 1.3 Versions

- Every output has a version: `<page-id> v<major>.<minor>`, for example `S-13 v1.0`. The Design System uses the id `design-system`.
- **Minor** (v1.0 → v1.1): small changes in look (colour shade, spacing, a variant), same layout and same components.
- **Major** (v1.1 → v2.0): a new layout, new components, or a change that needs a new Design System version.
- An approved version is never changed. A change is a new version in a new folder.
- Each page design names the Design System version it is built on.

### 1.4 Keeping this file current

When this file changes, its version goes up (line 4), the date changes (line 6), and the change log at the end gets a row. The file in the repository (`docs/DESIGN_HANDOFF.md`) is the source. A copy of this file lives in the shared project docs, and the design team reads that copy, so no upload is needed. After every merged change, the reviewer updates that copy. The design team always follows the newest version in the shared project docs.

## 2. The Product in Short

- **Users:** Bengali-speaking people in Germany who got a letter from a German authority (for example Techniker Krankenkasse, Jobcenter). They often do not understand the German text, fear a fine or a missed deadline, and feel time pressure. The design must **calm first, then guide** (UI_DESIGN §1).
- **What the app does:** the user uploads a photo of the letter; the app explains it in Bengali, shows the deadline, and helps to write a correct German reply.
- **Languages:** the whole UI is in **English** (default) or **Bengali**, switched by the user. The explanation, the reply preview and the letter chat are always in Bengali. German text from letters (authority names, reference numbers) stays German.
- **Devices:** **desktop first**, responsive for tablet and phone, with no feature missing on a small screen. The upload screen must also work well with the phone camera (UI_DESIGN §2 principle 6).
- **Design principles (UI_DESIGN §2):** reassurance first, details after · a deadline is never red (amber with icon and text) · soft, slow motion · honest about uncertainty (calm info style, not error) · never colour alone (colour + icon + text) · trust and privacy visible (disclaimer) · quiet: one primary action per view, few colours, whitespace instead of lines.
- **Look (current state, MEMORY D-294):** decided by the developer and the design team. Approved: Design System v2.3 (bold compact, glass cards on an aurora field, serif titles, light and dark theme; MEMORY D-305, D-308). Built: Design System v2.2, in TASKS T-433, T-436, T-437, T-434, T-435 and T-448 (MEMORY D-306, D-307); v2.3 changes nothing in the app (MEMORY D-308); the pages keep their v1.x layout until their page tasks (§6).

## 3. The Tech the Design Must Fit

### 3.1 Stack

- **Next.js 16.5.3** (App Router) with **React 19.3.1** and **Tailwind CSS 4.3.5** (theme tokens as CSS variables in `app/globals.css`, linked to Tailwind with `@theme inline`).
- **next-intl 4.17.4** for the English and Bengali texts (`messages/en.json`, `messages/bn.json`).
- **shadcn/ui** components in the style **`base-nova`**, built on **Base UI** (`@base-ui/react` 1.10.0) primitives (not Radix), copied into the repository; shadcn/ui itself is not an installed package. Variants use `class-variance-authority` 0.7.1. Icons: **lucide** (`lucide-react` 1.94.0, outline, stroke 2). The only own icons are the two round flags of the language switch.
- Tailwind breakpoints stay at their defaults: `sm` 640, `md` 768, `lg` 1024, `xl` 1280, `2xl` 1536 px. Layout changes happen only at `md`, `lg` and `xl`.
- **Theme:** built today: light, dark and system theme (default System), with a theme switch in the site header after the language switch (TASKS T-437; MEMORY D-294, D-299). A static file `public/theme-preference.js`, loaded by a blocking `<script src>` in the first HTML of every page, sets the theme class on `<html>` before the first paint; it uses no inline script and no `dangerouslySetInnerHTML` (SECURITY §12). next-themes is not used: it failed the development check of TASKS T-437 (MEMORY D-299). The choice is stored per browser (key `theme`), with no API change; storing it per account is still open (MEMORY D-294).

### 3.2 Colour tokens that exist today

Names follow shadcn/ui; "own" marks a project token. Built today: the light and dark values of Design System v2.1 (`spec.md` §5.1, §5.6; TASKS T-433; MEMORY D-294, D-297). The light values sit on `:root, .light`, the dark values on `.dark`. The theme switch (TASKS T-437, MEMORY D-299) sets the light or the dark theme on every page, the auth pages included (TASKS T-440 removed the always-dark info panel, MEMORY D-312). The retired tokens `--midnight`, `--midnight-foreground`, `--midnight-muted` and `--glow` are gone. All text pairs of `spec.md` §5.1 and §5.6 pass WCAG 2.2 AA in both themes.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--background` | `#F5F6FA` | `#0E1530` | Page background |
| `--foreground` | `#0B1220` | `#ECEEF6` | Main text |
| `--card` | `#FFFFFF` | `#121A36` | Solid cards, menus |
| `--card-foreground` | `#0B1220` | `#ECEEF6` | Text on cards |
| `--card-glass` (own) | `rgb(255 255 255 / 0.75)` | `rgb(255 255 255 / 0.04)` | Glass surfaces |
| `--glass` (own) | `rgb(255 255 255 / 0.72)` | `rgb(18 26 54 / 0.66)` | Glass card fill (with 18 px blur) |
| `--popover` | `#FFFFFF` | `#141C3A` | Menus, dialogs |
| `--popover-foreground` | `#0B1220` | `#ECEEF6` | Text in menus |
| `--primary` | `#4338CA` | `#8E95FF` | Main button, links |
| `--primary-foreground` | `#FFFFFF` | `#0E1530` | Text on primary |
| `--primary-highlight` (own) | `#3730A3` | `#B9BDFF` | Top of the button gradient |
| `--primary-hover` (own) | `#3730A3` | `#A5ABFF` | Hover of primary |
| `--primary-pressed` (own) | `#312E81` | `#7C84F5` | Pressed primary button |
| `--secondary` | `#DCDBF3` | `#20274D` | Secondary button |
| `--secondary-strong` (own) | `#CECCEF` | `#2A315E` | Hover on secondary |
| `--secondary-pressed` (own) | `#C0BDEC` | `#343B6E` | Pressed secondary button |
| `--secondary-foreground` | `#312E81` | `#E2E4FF` | Text on secondary |
| `--muted` | `#ECEEF5` | `#131B3A` | Disabled, soft fills |
| `--muted-foreground` | `#4A5368` | `#A7AEC4` | Secondary text, labels |
| `--subtle-foreground` (own) | `#5B6478` | `#8A93AD` | Meta, eyebrows; never directly on the aurora field (§5) |
| `--accent` | `#E7E8ED` | `#242B44` | Hover of ghost buttons, menu items, nav links |
| `--accent-foreground` | `#0B1220` | `#ECEEF6` | Text on accent |
| `--accent-text` (own) | `#4338CA` | `#A5B4FC` | Links, italic accent, input focus; step numbers and orbit rings of the auth intro column |
| `--border` | `rgb(11 18 32 / 0.08)` | `rgb(255 255 255 / 0.08)` | Hairlines (decorative) |
| `--border-strong` (own) | `rgb(11 18 32 / 0.14)` | `rgb(255 255 255 / 0.14)` | Ghost buttons, chips |
| `--input` | `#737B90` | `#6B7598` | Field borders |
| `--input-background` (own) | `#FFFFFF` | `rgb(255 255 255 / 0.04)` | Field fill |
| `--ring` | `#4338CA` | `#A5B4FC` | Focus outline |
| `--destructive` | `#B42318` | `#FF8A80` | Error text, delete buttons |
| `--destructive-hover` (own) | `#912018` | `#FFA39B` | Hover of destructive |
| `--destructive-pressed` (own) | `#7A1A12` | `#FFB8B2` | Pressed destructive button |
| `--danger-background` (own) | `#EEE1E3` | `#262138` | Error alert background |
| `--deadline` (own) | `#92400E` | `#F5B94A` | Deadline text and icon; warning alert |
| `--deadline-background` (own) | `#EBE4E2` | `#252533` | Deadline badge, warning alert background |
| `--success` (own) | `#067647` | `#5BD08A` | Success text and icon |
| `--success-background` (own) | `#DDE9E8` | `#162839` | Success alert background |
| `--info` (own) | `#3730A3` | `#AAB4FF` | Info text and icon |
| `--info-background` (own) | `#E2E2F1` | `#1E2545` | Info alert background |
| `--disabled-foreground` (own) | `#8A92A6` | `#5C6584` | Disabled text only |
| `--focus-halo` (own) | `#CECCEF` | `#2F385D` | 4 px halo around a focused input |
| `--brand-indigo` | `#4338CA` | `#8E95FF` | Logo colours, unused in the UI until T-439 |
| `--brand-sky` | `#0284C7` | `#38BDF8` | Logo colours, unused in the UI until T-439 |
| `--brand-amber` | `#B45309` | `#F5B94A` | Logo colours, unused in the UI until T-439 |

### 3.3 Type tokens that exist today

Built today: the type scale of Design System v2.1 `spec.md` §5.3 (TASKS T-436; MEMORY D-294, D-298). The Bengali values of `spec.md` below line height 1.6 are raised to the next whole pixel at or above 1.6 (MEMORY D-297 Q3); no Bengali text style goes below 1.6 (§5).

Titles (`text-display`, `text-h1`, `text-h2`) use Instrument Serif 400 with −0.02 em letter spacing in English, and Noto Sans Bengali 300 with normal letter spacing in Bengali. Text (`text-lead`, `text-body`, `text-small`) is weight 300; the body text of every page is `text-body`. Phone sizes apply below 768 px; from 768 px only the titles grow. The eyebrow is uppercase only in English.

| Token | English: phone / from 768 px | Bengali: phone / from 768 px |
|---|---|---|
| `text-display` | 40 / 44 px · 60 / 63 px | 32 / 52 px · 46 / 74 px |
| `text-h1` | 32 / 36 px · 40 / 44 px | 26 / 42 px · 32 / 52 px |
| `text-h2` | 22 / 26 px · 26 / 30 px | 20 / 32 px · 22 / 36 px |
| `text-h3` | 16 / 22 px, weight 500 | 16 / 26 px, weight 400 |
| `text-lead` | 16 / 24 px | 16 / 26 px |
| `text-body` | 14 / 20 px | 14 / 23 px |
| `text-small` | 13 / 18 px | 13 / 21 px |
| `text-caption` | 12 / 16 px, weight 400 | 12 / 20 px, weight 300 |
| `text-button` | 15 / 20 px, weight 400 | 15 / 24 px, weight 400 |
| `text-eyebrow` | 11 / 16 px, 0.12 em, uppercase; Geist Mono with `font-mono` where it is used | 12 / 20 px, no uppercase |

Built rule: a link in the error summary is one 24 px line (`inline-block leading-6`), so its target is 24 px high although `text-small` has an 18 px line; the 24 px target size of §5 wins (MEMORY D-298). Buttons use `text-button` (TASKS T-434). The components use weight 500 in place of `font-semibold`; the German app name in the site header is set in the serif, as site-header v2.1 shows it (TASKS T-439, MEMORY D-311).

### 3.4 Fonts

- Built today (TASKS T-436; MEMORY D-294, D-298): **Geist** (300, 400, 500, 600; subsets `latin`, `latin-ext`), **Geist Mono** (400, 500; `latin`, `latin-ext`), **Instrument Serif** (400, normal and italic; `latin`, `latin-ext`), **Noto Sans Bengali** (300, 400, 500; `bengali`) and **Tiro Bangla** (400 italic; `bengali`). The files are in the repository (`client_side/app/fonts/`, hashes in UI_DESIGN §16) and load with `next/font/local`, no npm package, `display: swap`, served from our own domain (TASKS T-460, MEMORY D-329). Geist Mono and Tiro Bangla are not preloaded, because few texts use them. Noto Sans (Latin) is removed.
- Font stacks: text Geist, Noto Sans Bengali, `system-ui`, `sans-serif`; English titles Instrument Serif, Noto Sans Bengali, `serif`; Bengali titles use the text stack; mono (`font-mono`) Geist Mono, `ui-monospace`, `monospace`.
- In a Bengali title (`text-display`, `text-h1`, `text-h2`), the accent word in `<em>` uses Tiro Bangla Italic (`spec.md` §5.3).
- Any other new font family is a new dependency (§5).

### 3.5 Spacing, radius, shadow and motion today

Built today. Radius, shadow and motion are the values of Design System v2.1 `spec.md` §5.4 and §5.6, built in TASKS T-433 (MEMORY D-294, D-297); the sizes of `spec.md` §5.5 are built in TASKS T-434 (the 64 px site header, Button size `lg` 44 px) and the field spacing in TASKS T-435 (§5; MEMORY D-306); spacing uses the Tailwind defaults. The components in `components/ui/` use the tokens since TASKS T-424 (MEMORY D-247); the new components of TASKS T-425 follow. The Design System v2.2 changes of `spec.md` §3.6 are built in TASKS T-448 (MEMORY D-307).

- Spacing: 4 px base (4, 8, 12, 16, 24, 32, 48, 64). Page padding 16 px phone, 24 px tablet, 40 px desktop. Content at most 1180 px, the same for the site header, the logout alert and the page (TASKS T-439, MEMORY D-311); reading text at most 720 px; the auth card at most 480 px wide below 1024 px, one centred column, and the .9fr column of the two columns 1.1fr / .9fr from 1024 px (S-03 v2.1, MEMORY D-312); S-08 and S-09 use the full 1180 px since TASKS T-444 and T-445 (MEMORY D-322); S-13 uses it since TASKS T-446 (MEMORY D-323), so no page has a 640 px column any more; on S-13 only the password form has a maximum width of its own, 520 px (§7.11). The glass card has 24 px padding, 32 px from 768 px (TASKS T-448); the address card of S-08 and the status sheet (§7.8) have 40 px from 1024 px.
- Radius: `--radius-checkbox` 6 px, `--radius-button` 10 px (buttons and the language switch), `--radius-input` 10 px (inputs, menus, toast), `--radius-menu-item` 8 px (items inside menus), `--radius-chip` 8 px (status chips), `--radius-alert` 10 px (alerts, error summary), `--radius-card` 14 px (cards, auth card, panels), `--radius-pill` 9999 px (avatars and status dots); utilities `rounded-checkbox`, `rounded-button`, `rounded-input`, `rounded-menu-item`, `rounded-chip`, `rounded-alert`, `rounded-card`, `rounded-pill`. Badges use `rounded-chip` (TASKS T-434).
- Shadow, per theme: the theme blocks hold `--theme-shadow-menu` (light `0 16px 40px -16px rgb(11 18 32 / 0.25)`, dark `0 16px 40px -16px rgb(0 0 0 / 0.55)`; menus, popovers, toasts) and `--theme-shadow-float` (light `0 30px 80px -30px rgb(11 18 32 / 0.35)`, dark `0 30px 80px -30px rgb(0 0 0 / 0.55)`; floating auth card, glass card, dialogs); `--shadow-menu` and `--shadow-float` read them, so the utilities `shadow-menu` and `shadow-float` follow the theme (MEMORY D-297). Normal cards have a 1 px border and no shadow.
- Motion: `--duration-fast` 150 ms, `--duration-base` 200 ms, `--duration-slow` 300 ms (Tailwind has no duration theme namespace, so classes read them, for example `duration-(--duration-fast)`); `--ease-enter` `cubic-bezier(0.2, 0.7, 0.2, 1)` and `--ease-exit` `cubic-bezier(0.4, 0, 1, 1)` (utilities `ease-enter`, `ease-exit`); `--motion-distance` 8 px. A menu closes in `--duration-fast` with `ease-exit`: it fades out and moves 4 px up (half of `--motion-distance`); with "reduce motion" it closes without animation. Menu items are 2 px apart (TASKS T-448).
- Heights: buttons and inputs 40 px with a mouse, 44 px on touch screens.

A design that needs other named radius, shadow or spacing values delivers them as **new** tokens (§8.1, §8.2).

### 3.6 Bengali text needs

- Bengali conjuncts and vowel signs need room: body line height at least 1.6, never cut line heights (no `leading-none` on Bengali labels).
- Bengali text is often longer than English. German words can be very long ("Familienversicherung", "Versichertennummer"). No fixed widths for buttons, tabs, badges or table columns with text; they grow or wrap.
- Navigation labels wrap to a second line instead of being cut.
- Check every design with the longest text of both languages (§7 gives both) at 375 px and 1024 px.
- Bengali labels may carry the German term in brackets, for example "পোস্ট কোড (Postleitzahl)".

## 4. What the Design May Change

The look is free: the developer and the design team decide it (MEMORY D-294). The list below names what the look covers; each point keeps the binding facts of §5.

- **Colours:** the values of every token in §3.2, and new tokens, as long as every text pair keeps the contrast of §5 and the meaning of each token stays (for example `--deadline` stays a calm amber, never red).
- **Type scale and fonts:** sizes, line heights, weights and font families (a new font family or weight needs the developer's approval, §5). Bengali line height stays at least 1.6 (§5).
- **Theme:** the light and the dark values (MEMORY D-294).
- **Spacing:** page padding, gaps, inner space of cards and forms.
- **Radius and shadows:** all values of §3.5, as new named tokens.
- **Component look:** colours, borders, radius, sizes, icon placement and the variants of buttons, inputs, alerts, cards, checkboxes, menus and the language switch, as long as all states of UI_DESIGN §9.2 stay (default, hover, focus, pressed, disabled, loading, error).
- **Layout inside a page:** the arrangement of cards, columns and sections at each breakpoint, as long as the content, the reading order and the order of meaning (§5) stay.
- **Icons:** which lucide icon is used where, and its size (16, 20 or 24 px), as long as a status keeps its icon and text.
- **The app name in the header:** its type and placement. The logo is no longer open: logo v1.0 is approved (`docs/design/logo/v1.0/`) and part of Design System v2.2 (`spec.md` §3.7); its files are approved image assets (§5, MEMORY D-303, D-305). A new logo needs the developer's approval.

## 5. What the Design Must Not Change

These technical facts are binding (MEMORY D-294): the stack and versions of §3.1 (a new library needs the developer's approval), §6 page status, §8 output format, §9 flow, and the points below. Look details marked "built today" describe the current app; they are not binding.

- **Routes:** every page keeps its route (§6). No new page, no merged pages, no route in another language.
- **Form fields:** the same fields, the same required and optional fields, and the same **order of meaning** (for example email before password, street before postal code before city). Two short fields may share a row from 768 px (today: first name and last name, postal code and city; on S-08 also the street with them from 1024 px); on phones every field has its own row.
- **Validation rules:** limits and formats stay (date `DD.MM.YYYY`, postal code 5 digits, password at least 12 characters, code 6 digits). The design shows the rules; it never changes them.
- **Texts:** the meaning of every text and its key stay. A design may shorten the wording only with the developer's approval. **Every new text needs both English and Bengali**, with a proposed key (for example `profile.newHintText`).
- **Data shown:** the same data in each state; nothing added that the API does not give, nothing left out. The customer number shows only on the profile page.
- **Accessibility (WCAG 2.2 AA):**
  - contrast at least 4.5:1 for text and 3:1 for large text and UI parts (input borders, focus ring, icons that carry meaning);
  - a visible focus indicator on every focusable element, never removed or hidden under a sticky bar (built today, Design System v2.1 `spec.md` §3.2 in TASKS T-434: inputs show a 1 px `--accent-text` border plus the 4 px `--focus-halo` and no offset ring; an invalid input shows the `--destructive` border with its 14 % halo, and with focus a 2 px `--destructive` border plus the normal focus halo (Design System v2.2 `spec.md` §3.6 item 6, TASKS T-448, MEMORY D-307); every other focusable element shows a 2 px `--ring` ring with a 2 px offset);
  - a visible label above every field, no placeholder-only labels;
  - field errors under the field they belong to, plus the error summary at the top of the form after a failed submit;
  - everything usable by keyboard, in a logical order; dialogs and menus keep the focus inside;
  - touch targets at least 44 × 44 px on touch screens, 24 × 24 px with a mouse;
  - status never by colour alone (colour, icon and text);
  - works at 200 % zoom and at 320 px width without horizontal scrolling;
  - Bengali text never below line height 1.6 (§3.6); this wins over a design value (MEMORY D-294);
  - no shaking, bouncing or flashing, and no motion at all with "reduce motion" (built today: motion 150–300 ms); this wins over a design value: a spinner or a turning badge icon stands still with "reduce motion", and a loop that runs longer than 5 s (for example the light sweep of the primary button) also stops by itself after 5 s (WCAG 2.2.2; MEMORY D-305 Q4). The picture of S-25 has no loop: it moves once, for less than 5 s, and comes to rest (MEMORY D-324).
- **Behaviour:** what a button does, where a link leads, which element takes the focus after an action (for example an alert after a failed login), and when a message shows or hides.
  - Built rules a design must keep: the language switch trigger stays enabled while saving; a button's loading spinner sits after its text; the language menu is at least 220 px wide (MEMORY D-247, D-249).
  - Field structure, built in TASKS T-435 (Design System v2.1 `spec.md` §3.4, §3.5; MEMORY D-306): every field is label, input, then its messages, 6 px apart: the error first, then the hint, 4 px between them; the input's `aria-describedby` lists them in that order. The hint is 12 px, light, in `--subtle-foreground`; the error is 12 px in `--destructive` with a 13 px `circle-alert` icon hidden from screen readers. Two fields in one row (from 768 px) use CSS subgrid, so their inputs stay on one line when a label wraps; the 6 px are margins, so a row without messages adds no space under it, and stacked on phones the row keeps the form gap. A group hint (a fieldset with a legend) stays under the legend, before the inputs, and shows and is read before the group error. Error summary links are one 24 px line, at least 44 px high on touch screens.
  - Rules to come, decided on 2026-12-21 (MEMORY D-305) and 2026-12-22 (MEMORY D-316), each built in the named task:
    - S-05 (TASKS T-442, built, MEMORY D-314): after "Send code again" the focus goes to the code field; the neutral note (`role="status"`, always in the page) announces the new code.
    - S-08 (TASKS T-444, built, MEMORY D-322): the postal code field has `inputmode="numeric"` and `maxlength="5"`; "Try again" is Button `secondary`, size `sm`, and stays in the page, busy and with the focus, while the account loads again.
    - Every page after the login (developer rule of 2026-12-22, MEMORY D-316): the content uses the full content width of 1180 px; no narrow centred column. Built on S-08, S-09 and the account check (§7.8) in TASKS T-444 and T-445 (MEMORY D-322), on S-13 in T-446 (MEMORY D-323) and on S-16 in T-449 (MEMORY D-324).
    - Show/hide buttons on every page (S-03, S-04, S-06, S-13, S-16; developer rule of 2026-12-22, MEMORY D-316): the button name changes ("Show …" / "Hide …") and the button has `aria-controls`; it has no `aria-pressed`. An `aria-pressed` in an approved `design.html` or `spec.md` is not meant. Built on every page that has such a button: S-03, S-04, S-06, and S-13 with the 2FA settings of the admin gate (S-16) in TASKS T-456 (MEMORY D-323).
    - Site header (TASKS T-453): the logo and the app name are one home link, to `/dashboard` when the session is known as logged in, else to `/`; it is first in the focus order of every page. `/` is an empty page until S-01 is built (MEMORY D-316 Q3, K-84). Built in TASKS T-453 (MEMORY D-317). Built with it: while a header menu is open, a press (mouse or touch) on another header control only closes the menu and the focus goes to its trigger; the trigger of the open menu still closes its menu by its own press (Design System v2.3 `spec.md` §3.8; MEMORY D-307, D-317).
    - Site footer (TASKS T-454, built, MEMORY D-321): one footer on every page, last in the focus order of every page. A page file that leaves out the home link or the footer in its focus order is not meant to remove them.
    - Text directly on the aurora field (TASKS T-451, built, MEMORY D-321): never `--subtle-foreground` or `--success`, because both can fall below 4.5:1 on the glows; on a card they are fine. The footer texts and links therefore use `--muted-foreground` at rest. Later designs use the same colours.
    - S-13 (TASKS T-446 and T-456, built, MEMORY D-323): the read view shows first name and last name as two values (`registration.firstNameLabel`, `registration.lastNameLabel`); the avatar shows the initials only; the email shows in the head and in the Account section; the Edit button is hidden, not removed, while the form is open; the status text sits under the Edit button in a status region that is always in the page. "Change password" and its status text follow the same two rules, and the postal code field has the rule of S-08.
    - Every form that checks a field when it loses the focus (built, MEMORY D-323, K-86): a mouse press on its submit button leaves the focus in the field, so an error text that appears cannot move the button away under the mouse. After the click the focus stays in that field, unless a rule names another place (for example the error summary).
    - S-16 (TASKS T-449, built, MEMORY D-324): "Try again" of the admin check follows the rule of S-08 (it stays, busy and with the focus), as the primary button at size `lg`.
    - S-25 (TASKS T-447, built, MEMORY D-324): "Go to the start page" goes to `/dashboard` when the session is known as logged in, else to `/login`, also while the session loads; the decorative "404" and the picture stay, hidden from screen readers and still with "reduce motion".
    - Every page title: the app wraps the last word of the title key (after the last space) in `<em>`; no new key; screen readers read the title as one text. A title of one word is wrapped as a whole on the pages after the login (built on S-09 and S-13, MEMORY D-322, D-323); on the auth pages it stays plain (MEMORY D-312). In Bengali the accent word needs room above and below for its vowel signs, or the gradient cuts them; the app has it built in (MEMORY D-324).
    - German words inside Bengali labels (S-08 v1.3, S-13 v2.3) and "Rechtsberatung" in the S-04 disclaimer (English and Bengali): a rich-text tag inside the existing message value (`bn.json`; for S-04 also `en.json`) marks them with `lang="de"`; the words and the key stay. Built with the tag `<german>`: for S-04 in TASKS T-455 (MEMORY D-319 Q1), for the three Bengali address labels in TASKS T-444 (MEMORY D-322). S-13 uses the same three labels, so its form and the error summaries have it too.
- **Dependencies:** no new font, icon set, component library, animation library or image without the developer's approval. Approved: the fonts of Design System v2.1 and v2.2 (the same five; §3.4; MEMORY D-294); the logo v1.0 files as image assets (MEMORY D-303, D-305). next-themes was approved too but is not used; the theme switch has its own script and adds no dependency (§3.1; MEMORY D-299).
- **Privacy:** no real letters, real names or real personal data in the designs; use the example data of §7.

## 6. Page Status

"Built in app": yes = the route exists in the app today; partly = the route exists but only some sections; planned = not built yet. Planned pages and open parts are built first as basic pages, and designed **only when the developer asks**: that is the final design round (§1.2). In the table, "planned: design only when the developer asks" means the same.

| Screen | Route | Built in app | Design status | Output folder | Notes |
|---|---|---|---|---|---|
| Design System | — | yes (tokens and 14 components) | Approved v2.3 | `docs/design/design-system/v2.3/` | First gate (§1.2). Built state: Implemented v2.2 (T-433, T-436, T-437, T-434, T-435, T-448; MEMORY D-307); v2.3 changes nothing in the app (MEMORY D-308). v2.3 (`spec.md` §3.8, §7) makes four built rules exact: the menus are modal (a click outside only closes the menu, the focus goes to the trigger, the control under the click gets neither the focus nor the click); in field rows the 6 px between label, input and messages are margins with a subgrid row gap of 0, so a row without messages adds no space; the disabled input text is `--disabled-foreground` on `--muted` with a `--border-strong` border; on `--glass`, `--subtle-foreground` has 5.8 (light) and 5.7 (dark) and `--destructive` 6.4 and 7.6, so hints, meta texts and field errors may sit on a glass card. Note for the page tasks: the app builds the v2.3 rule (margins) for a field row without messages, also where a page file draws more space (MEMORY D-308). Where page files differ from the app (MEMORY D-316): the disabled outline button keeps `--subtle-foreground` (S-13 v2.3 and S-16 v1.3 say `--disabled-foreground`; the app wins, Q9), and the filled red button of S-13 v2.3 is the variant `destructive-filled` next to the outline `destructive` of v2.3 (Q6; built in TASKS T-456, MEMORY D-323). v2.2 (`docs/design/design-system/v2.2/`) adds the states and values found while building v2.1 (`spec.md` §3.6, §7) and the logo (§3.7); its changes over v2.1 are built in TASKS T-448; the admin navigation link is built with S-16 in T-449 (MEMORY D-324). The theme is stored per browser, as built (MEMORY D-294, D-299); the "per user" line of `spec.md` §3.1 does not apply. v1.1 (`docs/design/design-system/v1.1/`, TASKS T-423 – T-425; v1.0 replaced by v1.1) was built before; TASKS T-434 replaced its component looks. v2.0 (`docs/design/design-system/v2.0/`) is the earlier draft that v2.1 supersedes. v2.1 goes into the app in this order: TASKS T-433 (tokens, done), T-436 (fonts and type scale, done), T-437 (theme switch, done), T-434 (component looks, done) and T-435 (form structure, done) (MEMORY D-294, D-297, D-298, D-299, D-304, D-306). No item is open for the design team (MEMORY D-308) |
| Site header | every page | yes | Implemented v2.2 (T-439, T-453) | `docs/design/site-header/v2.2/` | v2.2 replaces v2.1 (`docs/design/site-header/v2.1/`) and adds only the home link on the logo and the app name; built in TASKS T-453 (§5, §7.1; MEMORY D-317), with the hand QA (§9 steps 4–5) passed. No screenshot changed. The app uses `next/link`, not the next-intl `Link` of its `spec.md`, because the language is in a cookie and not in the URL (the app wins, MEMORY D-316 Q9). App name, Logout (logged in), language switch, theme switch; button order Logout → language switch (MEMORY D-249) → theme switch (TASKS T-437, MEMORY D-299). v2.1 (on Design System v2.2) is built in TASKS T-439 with the logo mark (MEMORY D-311); the aurora field of `spec.md` §2 is built in TASKS T-451 behind every page, one window high, then it fades out (MEMORY D-321). It replaces v1.1 (`docs/design/site-header/v1.1/`) and v2.0 (`docs/design/site-header/v2.0/`). Built rules (MEMORY D-311): the header, the logout alert and the page content share 1180 px with 16 / 24 / 40 px padding (below 768 px, from 768 px, from 1024 px); the hairline under the header is its own element, with the 60 % alpha in its gradient colours and a 27 % glow in place of `opacity: .6` (same look); the round flags are cut by an SVG clip path. Where site-header v2.1 and Design System v2.2 differ (the menu surface `--popover`, the borderless header controls), site-header v2.1 wins (MEMORY D-305 Q3). Under it stands the navigation of the user area, a basic part (TASKS T-458, §7.8, MEMORY D-328); the sidebar app shell of SCREENS §2.1 waits for the final design round |
| Site footer | every page | yes | Implemented v1.0 (T-454) | `docs/design/site-footer/v1.0/` | On Design System v2.3; built in TASKS T-454 (MEMORY D-321), with the hand QA (§9 steps 4–5) passed. **Known difference from `design.html`:** the texts and links use `--muted-foreground` at rest, not `--subtle-foreground`, because the aurora field lies behind them (§5); later designs show the footer in this colour. The Bengali copyright text is approved by the reviewer (the "still needs a check" line of its `spec.md` is answered). The keys move to the group `siteFooter` (MEMORY D-316 Q4). The year is the current year (§7.1) |
| Logo | every page, app icons | yes | Implemented v1.0 (T-438, T-439) | `docs/design/logo/v1.0/` | Mark, app icons and favicon, with the `svg/` and `png/` files of `spec.md` §6 (§8.5). Built in TASKS T-438: the SVG and ICO favicon, the Apple touch icon and the manifest icons (dark tiles), and the brand tokens of `spec.md` §5. The app files are copies without the C2PA provenance block of the approved files (no `<metadata>` and `xmlns:c2pa` in the SVG, no `caBX` chunk in the PNGs); a later logo version is cleaned the same way (MEMORY D-310). The 32 px mark in the site header is built in TASKS T-439, copied from the inline SVG of site-header v2.1 `design.html`, which has no provenance block: it plays once, and with reduced motion a still copy shows (MEMORY D-311). The logo `design.html` uses a smaller Google Fonts link (Geist, Geist Mono, Instrument Serif), named in its `spec.md` §7. `docs/design/logo/concepts/` (explorations) is not in the repository (MEMORY D-303) |
| S-03 Login | `/login` | yes | Implemented v2.2 (T-440, T-455) | `docs/design/S-03/v2.2/` | v2.2 replaces v2.1 (`docs/design/S-03/v2.1/`) with no change to the look: `role="status"` on the three focused info and success alerts, built in TASKS T-455 (MEMORY D-316 Q1, D-319). A wrong login moves no focus, as built: the app wins over `spec.md` §3 (MEMORY D-312 P2 A, D-316 Q2). Gap questions G1 – G3 of T-440 (step number colour, card hairline, title in the focus order) are not answered in v2.2 and wait for the final design round (§1.2; MEMORY D-312, D-320). With the auth page shared by S-04 to S-06. v2.1 (on Design System v2.2 and site-header v2.1) is built in TASKS T-440 (MEMORY D-312) and replaces v1.0 (T-430, MEMORY D-290) and v2.0 (`docs/design/S-03/v2.0/`); the aurora field is built in T-451 (MEMORY D-321), and the Card keeps the Design System v2.3 glass hairline until the design team answers the open gap questions (MEMORY D-312). Not in v2.1: the 2FA step, built design-independent from Design System v1.1 parts (T-108, MEMORY D-292, §7.4); its look needs a later version. Every Bengali text has line height 1.6 or more (13 px texts 13/21 px, MEMORY D-305) |
| S-04 Register | `/register` | yes | Implemented v2.2 (T-441, T-455) | `docs/design/S-04/v2.2/` | On the auth page of S-03. v2.1 (`docs/design/S-04/v2.1/`) is built in TASKS T-441 (MEMORY D-313) and replaces v1.0 (`docs/design/S-04/v1.0/`, T-431, MEMORY D-291) and v2.0 (`docs/design/S-04/v2.0/`). v2.2 replaces v2.1; its changes are built in TASKS T-455: the new text sizes of G1, `lang="de"` on "Rechtsberatung", and `role="status"` on the two account alerts (MEMORY D-316 Q1, D-319). Design team answers (answered, not open): G1, the consent labels are 13/18 px with weight 400 and the disclaimer text is 13/18 px with weight 300 (Bengali 13/21 px); G2, the reactivate link is the Design System secondary button at size `sm`, as built. `spec.md` §4 still says that the disclaimer texts show as their keys: its §2 and §7 win |
| S-05 Verification code | `/verify-code` | yes | Implemented v1.2 (T-442, T-455) | `docs/design/S-05/v1.2/` | On the auth page of S-03. v1.1 (`docs/design/S-05/v1.1/`) is built in TASKS T-442 (MEMORY D-314), with the focus rule of §5 (MEMORY D-305), and replaces v1.0 (`docs/design/S-05/v1.0/`). v1.2 replaces v1.1; built in TASKS T-455: G3 and the explicit weight of G4 (MEMORY D-319). Not in v1.2: the reactivation mode (planned). The waiting button uses `--subtle-foreground` on `--muted` (`spec.md` §2), not the `--disabled-foreground` of Design System v2.2: the page file wins (MEMORY D-305 Q9). Design team answers (answered, not open): G1, "Send code again" is the Design System secondary button (15 px), as built; G2, after "Send code again" the focus goes to the code field, as built; G3, the success alert gets `role="status"` and keeps the focus (it replaces MEMORY D-314 P6 A); G4, the code digits have weight 400, which the browser already shows, because Geist Mono is loaded at 400 and 500 only (MEMORY D-316) |
| S-06 Reset password | `/reset-password` | yes | Implemented v1.1 | `docs/design/S-06/v1.1/` | Three steps on one route, on the auth page of S-03 v2.1. v1.1 is built in TASKS T-443 (MEMORY D-315) and replaces v1.0 (`docs/design/S-06/v1.0/`). v1.2 (`docs/design/S-06/v1.2/`) is approved and needs no app change. Design team answers (answered, not open): G1, the show/hide button keeps the changing label and `aria-controls` with no `aria-pressed`, as built on S-03 and S-04; G2, the "request sent" info alert keeps `role="status"`, has `tabindex="-1"` and takes the focus; G3, the link problem alerts keep `role="alert"`, the focus stays and they have no tabindex, while the error summary keeps `tabindex="-1"` and takes the focus (MEMORY D-315) |
| S-08 Complete profile | `/complete-profile` | yes | Implemented v1.3 (T-444) | `docs/design/S-08/v1.3/` | The full content width, the head of S-13 v2.3 and the account check in one status sheet, with the postal code rule of §5; built in TASKS T-444 (MEMORY D-322). The hand QA compared S-08 by its screenshots with `design.html`, not in the running app, because the page opens only for an account without an address. It replaces v1.0, v1.1 and v1.2 (`docs/design/S-08/v1.0/`, `v1.1/`, `v1.2/`). **Known differences from `design.html`:** the street field keeps `autocomplete="address-line1"`: the app wins over `street-address` in `spec.md` (MEMORY D-316 Q9); the account error shows its reason under the title (§7.8); the header and the footer are site-header v2.2 and site-footer v1.0; the glass card keeps the Design System v2.3 hairline, as on S-03 (MEMORY D-312). The identity line comes before the intro text (approved; the field order does not change, MEMORY D-305 Q7). The message after the save shows on S-09 (T-210, MEMORY K-66, D-327) |
| S-09 Home | `/dashboard` | partly | Implemented v2.2 (T-445) | `docs/design/S-09/v2.2/` | v2.2 draws only the built part: title, profile link (as a link card) and the account check; built in TASKS T-445 (MEMORY D-322), with the hand QA (§9 steps 4–5) in the running app passed. Built as basic parts without a design (T-210, T-211, MEMORY D-327): the usage card beside the profile link, the message after the profile completion (info alert) and the read-only banner (info alert in a region); the 16 dashboard baselines show the usage card. The navigation of §7.8 stands above the page (T-458, MEMORY D-328); the page below it keeps its layout, with both cards. "My authorities" is built as a basic part below the cards and is open for the design round (T-421, MEMORY D-357); no baseline shows it, because the mocked list of cases is empty. Other cards planned: design only when the developer asks. v2.2 (on Design System v2.3) replaces v2.0 and v2.1 (`docs/design/S-09/v2.0/`, `v2.1/`). **Known differences from `design.html`:** the account error shows its reason under the title (§7.8); the header and the footer are site-header v2.2 and site-footer v1.0. v1.0 was a draft on Design System v1.1, never approved, and is not in the repository (MEMORY D-303) |
| S-13 Profile | `/profile` | partly | Implemented v2.3 (T-446, T-456) | `docs/design/S-13/v2.3/` | Built: the head, Account, Personal data and Security with the shared 2FA settings, as in §7.11 (MEMORY D-323), with the rules of §5; the navigation of §7.8 stands above the page (T-458, MEMORY D-328); section navigation, my data, delete account planned. The hand QA (§9 steps 4–5) in the running app passed; no screen reader was used. v2.3 replaces v2.0, v2.1 and v2.2 (`docs/design/S-13/v2.0/`, `v2.1/`, `v2.2/`). v2.3 does not draw loading, load error and setup of the 2FA settings: S-16 v1.3 shows them. **Known differences from `design.html`:** the disabled outline button keeps its built text colour (MEMORY D-316 Q9); the button text is 15 px, not 14 px; no `aria-pressed` on the show/hide buttons (§5); the street field keeps `autocomplete="address-line1"`; the glass card keeps the Design System v2.3 hairline, as on S-03; the setup key and the code field stand side by side only from 1024 px and when there is room, because the six digits were cut before (§7.11). `spec.md` says that the narrow user page stays for S-08: S-08 v1.3 and the full-width rule of §5 win. v1.0 was a draft, never approved, and is not in the repository (MEMORY D-303) |
| S-25 Not found | any unknown URL | partly | Implemented v2.1 (T-447) | `docs/design/S-25/v2.1/` | 404 built in TASKS T-447 (MEMORY D-324), as in §7.12, with the link target, the title rule and the motion rule of §5; the hand QA (§9 steps 4–5) in the running app passed. General error and offline banner planned. v2.1 replaces v2.0 (`docs/design/S-25/v2.0/`). **Known differences from `design.html`:** the picture moves once and comes to rest, no loops; the header and the footer are site-header v2.2 and site-footer v1.0 (MEMORY D-305 Q9, D-316). The letter rests at -8 degrees, as `design.html` draws it. v1.0 was a draft, never approved, and is not in the repository (MEMORY D-303) |
| S-01 Landing page | `/` | planned | planned: design only when the developer asks | `docs/design/S-01/` | `/` is an empty placeholder today |
| S-02 Legal pages | `/legal/impressum`, `/legal/datenschutz`, `/legal/agb` | planned | planned: design only when the developer asks | `docs/design/S-02/` | Language open (SC-O5) |
| S-07 Reactivate account | `/reactivate` | planned | planned: design only when the developer asks | `docs/design/S-07/` | |
| S-10 Upload letter | `/upload` | partly | planned: design only when the developer asks | `docs/design/S-10/` | Built as a basic page (SCREENS §2.4; T-237, T-239, MEMORY D-329; T-238, MEMORY D-350) from glass cards, alerts, icon buttons, a dialog and the progress bar: drop zone and buttons, file list with rotate, cut, replace and a drag handle, tips, sending with progress, every error, the unknown result and the success part |
| S-11 Letter history | `/letters` | partly | planned: design only when the developer asks | `docs/design/S-11/` | Built as a basic page (SCREENS §2.4; T-240, MEMORY D-350) from cards, badges and the page buttons of S-18. Planned: the link from a card to its letter (T-241) |
| S-12 Letter detail | `/letters/[id]` | planned | planned: design only when the developer asks | `docs/design/S-12/` | Tabs; S-12a header box, translation, letter chat; S-12b reply; S-12c original pages. The most complex page: the developer approves a simple sketch of the arrangement (desktop and phone) before it is built as a basic page (MEMORY D-320) |
| S-14 Reminder settings | `/notifications` | partly | planned: design only when the developer asks | `docs/design/S-14/` | Built as a basic page (T-322, MEMORY D-354): one card with a form: the email checkbox, three checkboxes for the days, the text field "Other days" and "Save". Open: the push switch and the device list (T-323). A link card "Reminders" with the look of the profile card is on S-09. For the design round: the link from S-13 Profile to this page is missing, and the page has no item in the navigation, because a sixth item gives the bottom bar a second row at 375 px in English (383 px needed, 359 px there; the bar grows from 56 to 108 px) |
| S-15 Subscription | `/subscription` | partly | planned: design only when the developer asks | `docs/design/S-15/` | Built as a basic page (SCREENS §2.4) from glass cards, badges and a progress bar: current plan, usage and the read-only part (T-210, MEMORY D-327). Planned: plan cards, payment and invoices (T-311 to T-313) |
| S-16 Admin access gate | `/admin` | partly | Implemented v1.3 (T-456, T-449) | `docs/design/S-16/v1.3/` | Built: the admin frame with the navigation rail, the check states, the 2FA gate with the shared 2FA settings, and "Log in again", as in §7.13 (TASKS T-449, MEMORY D-324); the behaviour comes from T-117 and T-118 (MEMORY D-293, D-300). The hand QA (§9 steps 4–5) in the running app passed, with a real authenticator app. Planned: the links of the later admin pages, which come with those pages. **For the design round:** the rail grows with each link. With five page links and the back link it takes about 290 px before the page title on a phone, and at the top of the page it ends 12 px under the edge of a 400 px high window; three more links are planned. **Known differences from its files:** the icon of the Authorities link is `building-2`, as `design.html` draws it, not `building` as in `spec.md`; no `aria-pressed` on the show/hide buttons (§5); the header and the footer are site-header v2.2 and site-footer v1.0. v1.3 (on Design System v2.3, only the built admin links, the full content width) replaces v1.1 (`docs/design/S-16/v1.1/`) and v1.0 (`docs/design/S-16/v1.0/`, with proposed links of S-18 to S-24, not approved); v1.2 was never approved and is not in the repository (MEMORY D-316). The disabled outline button keeps its built text colour (Q9), and the error summary title keeps the key `completeProfile.errorSummaryTitle`, as built |
| S-17 Authorities | `/admin/authorities` | yes | planned: design only when the developer asks | `docs/design/S-17/` | Built design-independent from Design System v1.1 parts (T-119, MEMORY D-301): a card list in place of the table, a form on the page in place of the Sheet, a Checkbox in place of the Switch, and one input per other name in place of the tag input; Switch, Sheet, tag input and table come with the S-17 design on Design System v2.1 |
| S-18 Knowledge sources | `/admin/sources` | yes | planned: design only when the developer asks | `docs/design/S-18/` | Built as a basic page (T-199 to T-201, MEMORY D-326, D-352): a settings card, cards in place of the table with "Index again" and "Delete" (`ConfirmDialog`), two filters, page buttons, and three forms in place of the list ("Add source", "Edit", "Replace file"). Uses the new basic form parts of §7.3 |
| S-19 Plans | `/admin/plans` | planned | planned: design only when the developer asks | `docs/design/S-19/` | |
| S-20 Usage | `/admin/usage` | planned | planned: design only when the developer asks | `docs/design/S-20/` | |
| S-21 Users | `/admin/users` | yes | planned: design only when the developer asks | `docs/design/S-21/` | Built as a basic page (T-333, MEMORY D-353): a search field with a button, and a card for each account with its labels, values and two badges |
| S-22 Billing | `/admin/billing` | yes | planned: design only when the developer asks | `docs/design/S-22/` | Built as a basic page (T-333, MEMORY D-353): a filter form (status, first and last day as text fields, "Apply filters", "Clear filters") and a card for each invoice |
| S-23 MCP access tokens | `/admin/mcp-tokens` | yes | planned: design only when the developer asks | `docs/design/S-23/` | Built as a basic page (T-299, MEMORY D-354): a form (partner, last day) on a card, a card for each token with a state badge and "Revoke", the dialog that shows the new token once, and `ConfirmDialog` |
| S-24 Audit log | `/admin/audit-log` | yes | planned: design only when the developer asks | `docs/design/S-24/` | Built as a basic page (T-334, MEMORY D-353): the filter form of S-22 with action and table, and a card for each entry with "Details" (old and new value of each field) and "Only this admin" |
| S-26 Account deleted | `/account-deleted` | planned | planned: design only when the developer asks | `docs/design/S-26/` | |

Design status values: Not started · In design · Approved vX.Y · Partly implemented vX.Y (task ids) · Implemented vX.Y. "Approved vX.Y (built: vA.B)" means that a newer version is approved and the app still shows vA.B.

Design System v2.2 is built (MEMORY D-306, D-307); the approved v2.3 changes nothing in the app (MEMORY D-308). The site header and the auth pages S-03 to S-06 are built on their v2.x and v1.x page designs (TASKS T-439 to T-443), the site header v2.2 with the home link (TASKS T-453), and S-03 v2.2, S-04 v2.2 and S-05 v1.2 (TASKS T-455). The site footer and the aurora field are built on every page (TASKS T-454, T-451; MEMORY D-321). S-08 v1.3 and the built part of S-09 v2.2 are built on the wide user page, with the account check sheet for every page after the login (TASKS T-444, T-445; MEMORY D-322). The built part of S-13 v2.3 is built on the same page, and its 2FA settings also show in their card on the admin gate (TASKS T-446, T-456; MEMORY D-323). S-16 v1.3 and the 404 page of S-25 v2.1 are built (TASKS T-449, T-447; MEMORY D-324). With them every approved page design is in the app, and the design work pauses (§1.2). S-17 keeps its basic look beside the admin rail until the final design round.

## 7. Built Screens: States, Components and Texts

Texts are given as `key`: English / Bengali. `{name}` is a value the app fills in. Error texts come from the group `errors.<code>`; the codes each page can show are named.
Example data for designs: Rahim Uddin, born 14.05.1990, rahim@example.com, customer number C-000123, Musterstraße 1, 60311 Frankfurt am Main.

### 7.1 Every page: site header

- **Components:** logo mark (32 px, hidden from screen readers; 8 px to the name, 10 px from 768 px), app name (word mark in the serif, `lang="de"`: 19 px on two lines below 768 px, 23 px on one line from 768 px, "Assistant" in italic with the `--accent-text` to `--deadline` gradient; screen readers read the full name once), Logout button (ghost with the `log-out` icon, only while logged in; `--muted-foreground` text, `--foreground` on hover; below 768 px only the icon in a square button, 32 px with a mouse and 44 px on touch, with the label as its accessible name, so the app name is never cut (TASKS T-437, T-439, MEMORY D-299, D-311)), language switch (borderless ghost button with 10 px corners (`--radius-button`), a round flag, short code and a `--subtle-foreground` chevron; below 768 px only the flag and the chevron; while saving it stays enabled, with a `--border` border, `--muted-foreground` text and a spinner in place of the chevron; a menu with flag, language name in its own language and a check mark). Built today, with the theme switch after the language switch (TASKS T-437, MEMORY D-299). Site-header v2.1 is built (TASKS T-439, MEMORY D-311): a 64 px `--glass` bar with an 18 px blur and a 1 px glowing hairline from `--accent-text` to `--deadline` under it, content 1180 px with 16 / 24 / 40 px padding; the language and theme triggers are 32 px borderless ghost buttons (the theme icon 15 px in `--muted-foreground`), Log out is a 32 px ghost button, all 44 px on touch; the menus use `--popover` and open with the focus on their checked item. The aurora field (three glows and the dot grid) lies behind the header and every page (TASKS T-451, MEMORY D-321): one window high, so a longer page does not change it, then it fades out over 20 % of the window height; decoration only, hidden from screen readers, not fixed, no motion.
- **States:** logged out (no Logout) · logged in · menu open · language saving (busy, enabled, muted look) · logout failed (`logout.errorText` in a compact error alert under the header, aligned right inside the 1180 px content; `role="alert"`, the focus does not move).
- **Texts:**
  - `layout.appName`: Behördenbrief Assistant / Behördenbrief Assistant
  - `logout.button`: Log out / লগআউট করুন
  - `logout.errorText`: Logout failed. Please try again. / লগআউট হয়নি। অনুগ্রহ করে আবার চেষ্টা করুন।
  - `languageSwitch.triggerLabel` (screen reader name): Language: {shortCode} / ভাষা: {shortCode}
  - `languageSwitch.menuLabel`: Language / ভাষা
  - `languageSwitch.englishOption`, `bengaliOption`: English, বাংলা (same in both)
  - `languageSwitch.englishShortCode`, `bengaliShortCode`: EN, বাং (same in both)
  - New, built in TASKS T-437 (Design System v2.1 `spec.md` §4, MEMORY D-294):
    - `themeSwitch.triggerLabel` (screen reader name): Theme: {name} / থিম: {name}
    - `themeSwitch.menuLabel`: Theme / থিম
    - `themeSwitch.light`: Light / লাইট
    - `themeSwitch.dark`: Dark / ডার্ক
    - `themeSwitch.system`: System / সিস্টেম
- **Home link (site-header v2.2, built in TASKS T-453, MEMORY D-317):** the logo and the app name are one link; target, name and focus order in §5. While a header menu is open, a press on another header control only closes the menu and the focus goes to its trigger; the trigger of the open menu keeps its hover look and closes its menu by its own press. `aria-current="page"` on the page it opens, the 2 px `--ring` focus outline, no hover change, pressed scale .98, at least 44 px high on touch screens. No new text: its accessible name is `layout.appName`.
- **Site footer (site-footer v1.0, built in TASKS T-454, MEMORY D-321):** one footer on every page: the still 20 px logo mark, the copyright line and the three legal links in a `nav` landmark; on a short page it sits at the bottom of the window. Texts and links in `--muted-foreground` at rest (a known difference from `design.html`, §5, §6). Texts (group `siteFooter`; `{year}` is the current year in Western digits in both languages; the app name has `lang="de"`):
  - `siteFooter.navigationLabel` (screen reader): Legal pages / আইনি পাতা
  - `siteFooter.impressum`, `datenschutz`, `agb`: Impressum, Datenschutz, AGB (German in both)
  - `siteFooter.copyrightText`: © {year} Behördenbrief Assistant. All rights reserved. / © {year} Behördenbrief Assistant. সর্বস্বত্ব সংরক্ষিত।

### 7.2 Auth frame (S-03 to S-06)

- **Layout (S-03 v2.1, built in TASKS T-440, MEMORY D-312):** no info panel. From 1024 px two columns 1.1fr / .9fr with a 56 px gap: on the left the tagline (`text-display`, the text after its last comma in the italic accent) and the three points numbered 01–03 (11 px mono numbers in `--accent-text`, 14 px texts, a line above each point), on the right the glass card (Card `glass`). Below 1024 px one centred column of at most 480 px: the tagline, the points in one wrapping row, then the card. The orbit rings (five quarter circles in `--accent-text`, decoration only, `aria-hidden`) sit behind the tagline from 768 px. Card padding 24 px, 32 px from 768 px. The legal links are in the site footer (§7.1). While the login is checked, only the centred loading text shows (MEMORY D-290). The form title is the page `h1` and the tagline a paragraph (`spec.md` §3.5; TASKS T-435, MEMORY D-306). The aurora field lies behind the page (§7.1).
- **Texts:**
  - `authLayout.tagline`: Help with official letters, in Bengali. / সরকারি চিঠি বুঝতে সাহায্য, বাংলায়।
  - `authLayout.pointBengaliHelp`: Explanation in Bengali / বাংলায় ব্যাখ্যা
  - `authLayout.pointPrivacy`: Admin never sees your letters / অ্যাডমিন কখনো আপনার চিঠি দেখে না
  - `authLayout.pointEuData`: Data stays in the EU / ডেটা ইইউ-তেই থাকে

### 7.3 Forms: shared states and texts

Every form below has these states: empty · filled · field error (red border, message under the field) · error summary at the top after a failed submit (title and one link per field, takes the focus) · submitting (button with spinner, text kept, disabled) · general error alert (error style, title and text).

Basic form parts without a design of their own (MEMORY D-326; first used on S-18): a select, a textarea, a file field and radio buttons. They are the native elements of the browser. The first three have the border, fill, focus and error look of Input, and the radio button has the colours of the Checkbox. The words inside the file field ("Choose file") come from the browser, in the language of the browser. The open list of the select is drawn by the browser. The Design System does not define these parts yet.

- `*.errorSummaryTitle`: Please fix the following: / অনুগ্রহ করে এগুলো ঠিক করুন:
- `*.errorSummaryItem`: {fieldLabel}: {errorText} (same in both)
- `fieldErrors.required`: Please fill in this field. / অনুগ্রহ করে এই ঘরটি পূরণ করুন।
- `fieldErrors.too_long`: This entry is too long. / লেখাটি খুব লম্বা।
- `fieldErrors.too_short`: The text is too short. / লেখাটি খুব ছোট।
- `fieldErrors.invalid_format`: This entry has a wrong format. / লেখার ফরম্যাট ঠিক নয়।
- `fieldErrors.invalid_date`: This date does not exist. / এই তারিখটি নেই।
- `fieldErrors.minimum_age_not_met`: You must be at least 18 years old. / আপনার বয়স কমপক্ষে ১৮ বছর হতে হবে।
- `fieldErrors.password_too_short`: The password must have at least 12 characters. / পাসওয়ার্ডে কমপক্ষে ১২টি অক্ষর থাকতে হবে।
- `fieldErrors.password_rejected`: This password is not safe. Please choose another password. / এই পাসওয়ার্ডটি নিরাপদ নয়। অনুগ্রহ করে অন্য একটি পাসওয়ার্ড বেছে নিন।
- `fieldErrors.consent_required`: Please accept this to continue. / এগিয়ে যেতে অনুগ্রহ করে এটি মেনে নিন।
- `fieldErrors.six_digits_required`: Enter the 6 digits. / ৬টি সংখ্যা লিখুন।
- `fieldErrors.passwords_do_not_match`: The two passwords are not the same. / দুটি পাসওয়ার্ড এক নয়।
- `fieldErrors.current_password_wrong`: The current password is wrong. / বর্তমান পাসওয়ার্ডটি ভুল।
- `fieldErrors.second_factor_code_wrong`: The code is wrong or has expired. Enter the newest code from your app. / কোডটি ভুল বা মেয়াদ শেষ। আপনার অ্যাপের সবচেয়ে নতুন কোডটি লিখুন।
- Often shown error codes: `errors.rate_limited`, `errors.network_error`, `errors.service_unavailable`, `errors.fallback`. The texts of every `errors.*` key are in §7.14.
- `*` is the group of the form: `registration`, `verificationCode`, `login` (also the 2FA step), `passwordReset`, and `completeProfile` (S-08, and on S-13 the personal data form, the password change and the 2FA code form).

### 7.4 S-03 Login — `/login`

- **Components:** Input (email, password with show/hide icon button), Button (primary "Log in"), Alert (error, info, success), links.
- **Fields (order):** email, password.
- **States:** checking the login (only the loading text `loggedInUserRedirect.loadingText` with a spinner, no frame) · form · shared form states (§7.3) · wrong login (one general message) · session ended (info, takes the focus) · password changed (success, takes the focus) · account deleted (info with a reactivate link, takes the focus). A wrong login moves no focus (MEMORY D-316 Q2). Built with S-03 v2.2 (TASKS T-455, MEMORY D-319): the session ended, password changed and account deleted alerts have `role="status"` and `tabindex="-1"`; the wrong login alert keeps `role="alert"`.
- **Texts:**
  - `loggedInUserRedirect.loadingText`: Checking your login … / আপনার লগইন যাচাই করা হচ্ছে …
  - `login.title`: Log in / লগইন করুন
  - `login.emailLabel`: Email / ইমেইল
  - `login.passwordLabel`: Password / পাসওয়ার্ড
  - `login.showPassword`, `hidePassword`: Show password, Hide password / পাসওয়ার্ড দেখান, পাসওয়ার্ড লুকান
  - `login.submit`: Log in / লগইন করুন
  - `login.apiErrorTitle`: Login failed / লগইন হয়নি
  - `login.invalidLoginText`: The email or the password is wrong. / ইমেইল বা পাসওয়ার্ড ভুল।
  - `login.accountDeletedTitle`: This account has been deleted / এই অ্যাকাউন্টটি মুছে ফেলা হয়েছে
  - `login.accountDeletedText`: You can reactivate it. / আপনি এটি আবার চালু করতে পারেন।
  - `login.reactivateAccountLink`: Reactivate account / অ্যাকাউন্ট আবার চালু করুন
  - `login.forgotPasswordLink`: Forgot password? / পাসওয়ার্ড ভুলে গেছেন?
  - `login.registerPrompt` + `registerLink`: No account yet? Create an account / এখনও অ্যাকাউন্ট নেই? অ্যাকাউন্ট তৈরি করুন
  - `login.verifyEmailLink`: Confirm your email with a code / কোড দিয়ে আপনার ইমেইল নিশ্চিত করুন
  - `login.sessionEndedTitle`: Please log in again / অনুগ্রহ করে আবার লগইন করুন
  - `login.sessionEndedText`: Your session has ended. Log in again to continue. / আপনার সেশন শেষ হয়ে গেছে। চালিয়ে যেতে আবার লগইন করুন।
  - `login.passwordChangedTitle`: Password changed / পাসওয়ার্ড পরিবর্তন হয়েছে
  - `login.passwordChangedText`: Log in with your new password. / আপনার নতুন পাসওয়ার্ড দিয়ে লগইন করুন।
- **2FA step (built design-independent from Design System v1.1 parts, TASKS T-108, MEMORY D-292; not in S-03 v2.1 or v2.2):** after a good password, a user with 2FA sees this step on `/login` in place of the form.
  - **Order:** the title (page `h1`), one sentence, the error summary or the error alert (when shown), the code field (label, input, error, hint), Verify, Cancel.
  - **Code field:** `type="text"`, `inputmode="numeric"`, `autocomplete="one-time-code"`, `maxlength="6"`; the hint sits under the input, after the error (§5; TASKS T-435). Checked when it loses focus and on submit: `fieldErrors.six_digits_required`; a wrong or expired code: `fieldErrors.second_factor_code_wrong` at the field and in the error summary (`login.errorSummaryTitle`, one link to the field).
  - **Buttons:** Verify is the primary button at size `lg`, full width, with the spinner after its text while the code is checked; Cancel is an outline button, full width, disabled while the code is checked; Cancel ends the waiting login in this browser (spinner while it runs) and shows the login form again.
  - **Other errors:** an error alert with `login.apiErrorTitle` and the text of `errors.<code>` (§7.14); the focus stays where it was.
  - **Focus:** when the step opens, the focus goes to the code field; after a failed submit the error summary takes the focus.
  - **Texts:**
    - `login.secondFactorTitle`: Enter your 2FA code / আপনার 2FA কোড লিখুন
    - `login.secondFactorText`: Your account uses two-factor authentication (2FA). Open your authenticator app and enter the code for this account. / আপনার অ্যাকাউন্টে টু-ফ্যাক্টর অথেনটিকেশন (2FA) চালু আছে। আপনার অথেনটিকেটর অ্যাপ খুলুন এবং এই অ্যাকাউন্টের কোডটি লিখুন।
    - `login.secondFactorCodeLabel`: Code from your authenticator app / অথেনটিকেটর অ্যাপের কোড
    - `login.secondFactorCodeHint`: 6 digits. The code changes every 30 seconds. / ৬টি সংখ্যা। কোডটি প্রতি ৩০ সেকেন্ডে বদলে যায়।
    - `login.secondFactorSubmit`: Verify / যাচাই করুন
    - `login.secondFactorCancel`: Cancel / বাতিল করুন

### 7.5 S-04 Register — `/register`

- **Components:** Input, Label, Checkbox (20 px box, 44 px click area), a native expandable block for the full disclaimer, Button, Alert, links.
- **Fields (order, checked in the code):** email; first name and last name (one row from 768 px); date of birth with hint; password with hint and show/hide; consent "disclaimer" with the expandable full text below it; consent "privacy" with a link below it (new tab). A hint sits under its input, after the error; `aria-describedby` lists the error, then the hint; the name row uses CSS subgrid (§5; TASKS T-435, MEMORY D-306).
- **States:** checking the login · form · disclaimer open or closed · shared form states (§7.3) · "you may already have an account" (info with two links, takes the focus) · "a deleted account exists" (info with a secondary button, takes the focus).
- **Texts:**
  - `registration.title`: Create an account / অ্যাকাউন্ট তৈরি করুন
  - `registration.apiErrorTitle`: Registration failed / নিবন্ধন হয়নি
  - `registration.emailLabel`: Email / ইমেইল
  - `registration.firstNameLabel`: First name / নামের প্রথম অংশ
  - `registration.lastNameLabel`: Last name / নামের শেষ অংশ (পদবি)
  - `registration.dateOfBirthLabel`: Date of birth / জন্ম তারিখ
  - `registration.dateOfBirthHint`: Format DD.MM.YYYY, for example 14.05.1990 / ফরম্যাট DD.MM.YYYY, ইংরেজি অঙ্কে, যেমন 14.05.1990
  - `registration.passwordLabel`: Password / পাসওয়ার্ড
  - `registration.passwordHint`: At least 12 characters / কমপক্ষে ১২টি অক্ষর
  - `registration.showPassword`, `hidePassword`: Show password, Hide password / পাসওয়ার্ড দেখান, পাসওয়ার্ড লুকান
  - `registration.disclaimerConsentLabel`: I accept the disclaimer / আমি দায়মুক্তি বিবৃতি মেনে নিচ্ছি
  - `registration.disclaimerToggle`: Read the disclaimer / দায়মুক্তি বিবৃতি পড়ুন
  - The five sentences of the full disclaimer (the longest texts of the page):
    - `registration.disclaimerSupportingTool`: This app is a supporting tool that helps you understand official letters and prepare replies. / এই অ্যাপ একটি সহায়ক টুল। এটি আপনাকে সরকারি চিঠি বুঝতে ও উত্তর তৈরি করতে সাহায্য করে।
    - `registration.disclaimerNotLegalAdvice`: It is not legal advice (no <german>Rechtsberatung</german>) and does not replace a lawyer or a counselling centre. / এটি আইনি পরামর্শ নয় (<german>Rechtsberatung</german> নয়), এবং এটি আইনজীবী বা পরামর্শ কেন্দ্রের বিকল্প নয়। (the `<german>` tag marks the German word with `lang="de"`; it is not visible)
    - `registration.disclaimerCheckInformation`: The AI can make mistakes. Check all information, especially deadlines, before you act. / AI ভুল করতে পারে। কিছু করার আগে সব তথ্য, বিশেষ করে সময়সীমা, যাচাই করুন।
    - `registration.disclaimerUserDecides`: You alone decide whether to send a letter, and you are responsible for its content. / চিঠি পাঠাবেন কি না, তা শুধু আপনিই ঠিক করেন, এবং চিঠির বিষয়বস্তুর দায় আপনার।
    - `registration.disclaimerContactHelp`: For complex or important matters, contact the authority directly, a counselling centre (e.g., Caritas, Diakonie) or a lawyer. / জটিল বা গুরুত্বপূর্ণ বিষয়ে সরাসরি কর্তৃপক্ষ, কোনো পরামর্শ কেন্দ্র (যেমন Caritas, Diakonie) বা আইনজীবীর সাথে যোগাযোগ করুন।
  - `registration.privacyConsentLabel`: I accept the privacy terms and agree that health and social data in my letters may be processed. / আমি গোপনীয়তা শর্ত মেনে নিচ্ছি, এবং আমার চিঠিতে থাকা স্বাস্থ্য ও সামাজিক তথ্য প্রক্রিয়া করার সম্মতি দিচ্ছি।
  - `registration.privacyTermsLink`: Read the privacy terms (opens in a new tab) / গোপনীয়তা শর্ত পড়ুন (নতুন ট্যাবে খোলে)
  - `registration.submit`: Create account / অ্যাকাউন্ট তৈরি করুন
  - `registration.loginPrompt` + `loginLink`: Already have an account? Log in / আগে থেকেই অ্যাকাউন্ট আছে? লগইন করুন
  - `registration.possibleExistingAccountTitle`: You may already have an account / আপনার হয়তো আগে থেকেই একটি অ্যাকাউন্ট আছে
  - `registration.possibleExistingAccountText`: Log in or reset your password. / লগইন করুন অথবা পাসওয়ার্ড রিসেট করুন।
  - `registration.resetPasswordLink`: Reset password / পাসওয়ার্ড রিসেট করুন
  - `registration.reactivationAvailableTitle`: A deleted account exists / একটি মুছে ফেলা অ্যাকাউন্ট আছে
  - `registration.reactivationAvailableText`: You can reactivate it. There is no new free trial. / আপনি এটি আবার চালু করতে পারেন। নতুন করে বিনামূল্যে ট্রায়াল পাওয়া যাবে না।
  - `registration.reactivateAccountButton`: Reactivate account / অ্যাকাউন্ট আবার চালু করুন
- **Built rules:** the date of birth field has no `inputmode` and no `autocomplete` (a numeric keypad often has no "." key); the privacy link keeps `rel="noopener noreferrer"`; "Reactivate account" is a link to `/reactivate`, styled as a secondary button at size sm, with the padding of that size; each checkbox is a native button that carries the field id, so an error summary link moves the focus to it; the disclaimer summary is 44 px high on touch screens; inside the two account alerts the text and the links keep the alert's own spacing (MEMORY D-291). Since v2.1 (TASKS T-441, MEMORY D-313): the open disclaimer text sits in a box with a 5 % foreground fill and a 1 px inner border; the account, privacy and login links are 44 px high and at least 44 px wide on touch screens, set on these links only; the error summary keeps its 44 px links; the submit button has the light sweep that runs once and stops with reduced motion; the show/hide button is 32 px, 44 px on touch screens, with `aria-controls` and no `aria-pressed`.
- **Built rules since v2.2 (TASKS T-455, MEMORY D-316, D-319):** the consent labels are 13/18 px with weight 400 and the open disclaimer text is 13/18 px with weight 300 (both 13/21 px in Bengali); the 20 px checkbox starts at the top of the label box, and the 1 px above the label text puts its middle on the middle of the first English line (in Bengali 1.5 px above it), as in `design.html`; "Rechtsberatung" has `lang="de"` in both languages; the two account alerts have `role="status"` and `tabindex="-1"` and take the focus.

### 7.6 S-05 Verification code — `/verify-code`

- **Components:** Input (code: numeric, 6 digits), Input (email, only when needed), Button (primary "Confirm email", secondary "Send code again"), Alert.
- **States:** email known ("We sent a code to …") · email unknown (email field above the code) · shared form states (§7.3) · success (the form goes away; only the title and the success alert with the login link stay; the alert takes the focus) · resend notice (neutral) · resend waiting (button disabled, seconds shown for 60 s).
- **Texts:**
  - `verificationCode.title`: Confirm your email / আপনার ইমেইল নিশ্চিত করুন
  - `verificationCode.sentToText`: We sent a code to <emailAddress>{email}</emailAddress>. / আমরা <emailAddress>{email}</emailAddress> ঠিকানায় একটি কোড পাঠিয়েছি। (the `<emailAddress>` tag sets the address apart; a tag named `<email>` would clash with the `{email}` argument)
  - `verificationCode.emailNeededText`: Enter your email and the code from our email. / আপনার ইমেইল ঠিকানা আর ইমেইলে পাওয়া কোডটি লিখুন।
  - `verificationCode.emailLabel`: Email / ইমেইল
  - `verificationCode.codeLabel`: Code / কোড
  - `verificationCode.codeHint`: The 6 digits from the email / ইমেইলে পাওয়া ৬টি সংখ্যা
  - `verificationCode.submit`: Confirm email / ইমেইল নিশ্চিত করুন
  - `verificationCode.resendButton`: Send code again / আবার কোড পাঠান
  - `verificationCode.resendCountdown`: Send code again ({seconds} s) / আবার কোড পাঠান ({seconds} সেকেন্ড)
  - `verificationCode.resendNoticeText`: If this email is waiting for a code, we sent a new one. / এই ইমেইল ঠিকানায় যদি কোনো কোড পাঠানোর কথা থাকে, তাহলে আমরা একটি নতুন কোড পাঠিয়েছি।
  - `verificationCode.successTitle`: Email confirmed / ইমেইল নিশ্চিত হয়েছে
  - `verificationCode.successText`: You can log in now. / এখন আপনি লগইন করতে পারেন।
  - `verificationCode.loginLink`: Log in / লগইন করুন
  - `verificationCode.apiErrorTitle`: That did not work / কাজটি হয়নি
  - Error code shown: `errors.invalid_verification_code`
- **Built rules:** since v1.1 (TASKS T-442, MEMORY D-314): the title wraps its last word in `<em>` (the title rule of §5), also on the success view; the lead text is muted and the email is set apart in `--foreground` at weight 500; the error summary, the error alerts and the resend note sit above the form, and the note has an info icon and a 5 % foreground fill with a 1 px inner border; the `role="status"` region is always in the page and the card is spaced with margins, so an empty region adds no space and the new code is announced; the code field is 200 px wide, mono 18 px with 0.4 em letter spacing and `pattern="[0-9]*"`; both buttons are in the form, full width; the submit button has the light sweep and an arrow after the text while it is not busy; the waiting countdown is mono 13 px in English; after "Send code again" the focus goes to the code field; the success login link has the accent link look and is 44 px on touch screens.
- **Built rules since v1.2 (TASKS T-455, MEMORY D-316, D-319):** the success alert has `role="status"` and `tabindex="-1"` and takes the focus; the code digits have an explicit weight 400 (no visible change).

### 7.7 S-06 Reset password — `/reset-password`

- **Components:** Input, Button, Alert, link.
- **States:** start (only the title, a moment) · request form (the `requestText` sentence, the email field, the button, then the "Back to login" link) · request sent (info, replaces the sentence and the form, takes the focus; the "Back to login" link stays below it) · checking the link (the title, then `passwordReset.checkingLinkText` with a spinner after it, as the login check; the spinner stands still with "reduce motion") · link does not work (error, then the request form) · new password form (the h1 changes to `passwordReset.newPasswordTitle`; new password with the hint `passwordReset.passwordHint`, then the repeat, each with show/hide) · time is up (then the request form) · shared form states (§7.3).
- **Texts:**
  - `passwordReset.title`: Reset password / পাসওয়ার্ড রিসেট করুন
  - `passwordReset.requestText`: Enter the email of your account. We will send you a link to set a new password. / আপনার অ্যাকাউন্টের ইমেইল ঠিকানা লিখুন। নতুন পাসওয়ার্ড সেট করার জন্য আমরা আপনাকে একটি লিংক পাঠাব।
  - `passwordReset.emailLabel`: Email / ইমেইল
  - `passwordReset.requestSubmit`: Send link / লিংক পাঠান
  - `passwordReset.requestSentTitle`: Check your email / আপনার ইমেইল দেখুন
  - `passwordReset.requestSentText`: If an account with this email exists, we sent a link to set a new password. The link is valid for 1 hour. / এই ইমেইল ঠিকানায় যদি কোনো অ্যাকাউন্ট থাকে, তাহলে আমরা নতুন পাসওয়ার্ড সেট করার একটি লিংক পাঠিয়েছি। লিংকটি ১ ঘণ্টা কার্যকর থাকবে।
  - `passwordReset.checkingLinkText`: Checking the link … / লিংকটি যাচাই করা হচ্ছে …
  - `passwordReset.invalidLinkTitle`: This link does not work / এই লিংকটি কাজ করছে না
  - `passwordReset.invalidLinkText`: The link is wrong, already used or expired. Request a new link. / লিংকটি ভুল, আগেই ব্যবহার করা হয়েছে বা মেয়াদ শেষ হয়ে গেছে। একটি নতুন লিংক চেয়ে নিন।
  - `passwordReset.linkTooOldTitle`: The time is up / সময় শেষ হয়ে গেছে
  - `passwordReset.linkTooOldText`: Set the new password within 5 minutes after you open the link. Request a new link. / লিংক খোলার পর ৫ মিনিটের মধ্যে নতুন পাসওয়ার্ড সেট করুন। একটি নতুন লিংক চেয়ে নিন।
  - `passwordReset.newPasswordTitle`: Set a new password / নতুন পাসওয়ার্ড সেট করুন
  - `passwordReset.newPasswordLabel`: New password / নতুন পাসওয়ার্ড
  - `passwordReset.passwordHint`: At least 12 characters / কমপক্ষে ১২টি অক্ষর
  - `passwordReset.passwordRepeatLabel`: Repeat new password / নতুন পাসওয়ার্ডটি আবার লিখুন
  - Screen reader names of the show/hide buttons:
    - `passwordReset.showNewPassword`: Show new password / নতুন পাসওয়ার্ড দেখান
    - `passwordReset.hideNewPassword`: Hide new password / নতুন পাসওয়ার্ড লুকান
    - `passwordReset.showRepeatedPassword`: Show repeated password / আবার লেখা পাসওয়ার্ড দেখান
    - `passwordReset.hideRepeatedPassword`: Hide repeated password / আবার লেখা পাসওয়ার্ড লুকান
  - `passwordReset.newPasswordSubmit`: Save new password / নতুন পাসওয়ার্ড সংরক্ষণ করুন
  - `passwordReset.apiErrorTitle`: That did not work / কাজটি হয়নি
  - `passwordReset.backToLoginLink`: Back to login / লগইনে ফিরে যান
- **Built rules:** since v1.1 (TASKS T-443, MEMORY D-315): each step title wraps its last word in `<em>` (the title rule of §5); the request text is muted; the blocks of each step are 20 px apart and the alerts 16 px; a link problem alert sits first in the request form's alert group, above the email field; the "request sent" info alert keeps `role="status"`, has `tabindex="-1"` and takes the focus, and "Back to login" stays 20 px below it; the link problem alerts keep `role="alert"` without a tabindex, and the focus stays; both submit buttons have the light sweep that runs once and stops with reduced motion, and an arrow after the text while they are not busy; the spinner sits after the text; the show/hide buttons are 32 px, 44 px on touch screens, with a changing label, `aria-controls` and no `aria-pressed`; "Back to login" is 44 px high and at least 44 px wide on touch screens; the element ids `password-reset-email`, `new-password` and `new-password-repeat` stay.

### 7.8 User pages: shared states

Every user page and admin page first shows the account check: loading (`userRouteGuard.loadingText`) or an error alert with a "Try again" button. A read-only account is not shown on the built pages yet (it comes with the subscription pages).

- `userRouteGuard.loadingText`: Loading your account … / আপনার অ্যাকাউন্ট লোড হচ্ছে …
- `userRouteGuard.loggingOutText`: You are being logged out … / আপনাকে লগআউট করা হচ্ছে … (in the place and the look of the loading text, after a logout until the login page loads, at most 3 seconds; TASKS T-463, MEMORY D-351)
- `userRouteGuard.errorTitle`: Your account could not be loaded / আপনার অ্যাকাউন্ট লোড করা যায়নি
- `userRouteGuard.retryButton`: Try again / আবার চেষ্টা করুন
- **Look (S-08 v1.3, built in TASKS T-444, MEMORY D-322):** one glass status sheet over the full content width, at least 280 px high, its content in the vertical middle; padding 24 px, 32 px from 768 px, 40 px from 1024 px. In it the loading text, or the error alert: title, the text of `errors.<code>` (not in `design.html`), and inside the alert "Try again" (Button `secondary`, size `sm`, with the `rotate-cw` icon).
- **"Try again" while the account loads again:** the alert and the button stay; the button is busy (spinner after its text, no icon), keeps the focus, also after a second click, and starts no second request. A status region hidden from view says `userRouteGuard.loadingText`. A second error is read out again. After success the page shows and the focus goes back to the page.
- **Wide user page (S-08, S-09, S-13, S-16):** the full content width of 1180 px; 32 / 48 / 56 px above the content (below 768 px, from 768 px, from 1024 px), 64 px below it, 32 px between the blocks.
- **Navigation of the user area (basic part without a design, TASKS T-458, MEMORY D-328):** on every user page except S-08, after the account check and above the read-only banner; not on the auth pages, S-25 and S-16. Its look comes with the final design round; the decision for a bar in place of the sidebar of SCREENS §2.1 is the developer's (2026-12-25).
  - **Links:** the look of the admin rail (§7.13): a 15 px icon hidden from screen readers and the text; the open page has `aria-current="page"`, weight 500, a light primary fill and a 2 px line. Order: Home (`house`), Letters (`mails`), New letter (`file-plus`), Subscription (`credit-card`), Profile (`user-round`), and Admin (`shield-user`) only for admins. In the focus order it comes after the site header.
  - **From 768 px:** a horizontal glass panel in the page, under the site header; not sticky; items wrap to a second line.
  - **Below 768 px:** a bar fixed at the bottom of the window on `--card`, the icon (20 px) above the text (`text-caption`), links at least 48 px high, plus the safe area of the phone. The end of the page and every focused element stay above it. While a text field has the focus it is not shown. In a window under 448 px high it stands in the page.
  - **Texts:** `userNavigation.navigationLabel` (screen reader name): Main navigation / প্রধান মেনু · `homeLink`: Home / হোম · `lettersLink` (T-240): Letters / চিঠিপত্র · `newLetterLink` (T-237): New letter / নতুন চিঠি · `subscriptionLink`: Subscription / সাবস্ক্রিপশন · `profileLink`: Profile / প্রোফাইল · `adminLink`: Admin / অ্যাডমিন
- **Document title of every page (TASKS T-458, MEMORY D-328):** the title text of the page without the app name (SCREENS §2.5).

### 7.9 S-08 Complete profile — `/complete-profile`

- **Components (S-08 v1.3, built in TASKS T-444, MEMORY D-322):** on the wide user page (§7.8) the page head, then one glass Card with Input (`lang="de"`), Label, Button (primary, size `lg`, with the light sweep and the `arrow-right` icon; full width below 768 px) and Alert.
- **Page head:** a round avatar with the initials (72 px, 104 px from 768 px; decoration, hidden from screen readers; the first visible character of each name), the title in `text-display` with its last word as the accent word, the identity line with the values in `--foreground`, then the intro text. All of it lies directly on the aurora field (§5).
- **Fields (order):** name and date of birth as read-only text in the page head; street and number; postal code (with hint, `inputmode="numeric"`, `maxlength="5"`) and city. Below 768 px one column with 16 px between the fields; from 768 px the street on its own row, then postal code and city 1 : 2; from 1024 px all three in one row, 2 : 1 : 2. The hint sits under the input and the shared row uses CSS subgrid (§5; TASKS T-435, MEMORY D-306). A 1 px line separates the button from the fields.
- **Pasted postal code:** the browser keeps the first five characters. "60311 Frankfurt" gives 60311; with a space in front one digit is lost, the format error shows and nothing is saved (accepted, MEMORY D-322).
- **States:** account check (§7.8) · form · shared form states (§7.3). After saving, the app opens Home; there is no success view.
- **Texts:**
  - `completeProfile.title`: Complete your profile / আপনার প্রোফাইল সম্পূর্ণ করুন
  - `completeProfile.introText`: Your reply letters need your address. Your free trial starts after this step. / উত্তরের চিঠিতে আপনার ঠিকানা লাগবে। এই ধাপের পরে আপনার ফ্রি ট্রায়াল শুরু হবে।
  - `completeProfile.identityText`: `Name: <identityValue>{firstName} {lastName}</identityValue> · born <identityValue>{dateOfBirth}</identityValue>` / `নাম: <identityValue>{firstName} {lastName}</identityValue> · জন্ম তারিখ: <identityValue>{dateOfBirth}</identityValue>` (the tag marks the values)
  - `completeProfile.addressLineLabel`: Street and number / `রাস্তা ও বাড়ির নম্বর (<german>Straße und Hausnummer</german>)` (the tag becomes `lang="de"`, §5)
  - `completeProfile.postalCodeLabel`: Postal code / `পোস্ট কোড (<german>Postleitzahl</german>)`
  - `completeProfile.postalCodeHint`: 5 digits, for example 60311 / ৫ সংখ্যা, যেমন 60311
  - `completeProfile.cityLabel`: City / `শহর (<german>Ort</german>)`
  - `completeProfile.submit`: Save address / ঠিকানা সংরক্ষণ করুন
  - `completeProfile.apiErrorTitle`: Address not saved / ঠিকানা সংরক্ষণ হয়নি

### 7.10 S-09 Home — `/dashboard` (partly built)

- **Built (S-09 v2.2, TASKS T-445, MEMORY D-322):** account check (§7.8); on the wide user page the title in `text-display`, as a whole the accent word (§5); and a link grid (one column, two from 768 px, three from 1024 px) with one link card to the profile.
- **Link card:** the whole card is one plain link with the name `dashboard.profileLink`: an icon tile (`user-round`), the text, and `arrow-right`, which moves 3 px on hover (not with "reduce motion"). Both icons are hidden from screen readers. The card stays beside the navigation (§7.8), because S-09 is approved with it.
- **Texts:** `dashboard.title`: Home / হোম · `dashboard.profileLink`: Profile / প্রোফাইল
- **Built as basic parts, without a design (T-210, T-211, MEMORY D-327):** the usage card (a glass card in the second cell of the grid: title, numbers, progress bar, reset date, text link to `/subscription`), the message after the profile completion (info alert under the title, in a status region) and the read-only banner (info alert above the page, in a named region). Their texts are in the message groups `subscription`, `profileCompletedMessage` and `readOnlyBanner`. The success look is not used, because these alerts lie on the aurora field (§5).
- **Built as a basic part, open for the design round (T-421, MEMORY D-357):** "My authorities" below the grid, over the full content width: one glass card with the title (`text-h2`), two selects (side by side from 768 px), a line, and the case panel with its title (`text-h3`), the values in one or two columns, and the older details behind an outline button, each with the neutral badge "Older". Its texts are in the message group `caseLookup`.
- The other cards of SCREENS S-09 are planned; design them only when the developer asks.

### 7.11 S-13 Profile — `/profile` (partly built)

- **Components (S-13 v2.3, built in TASKS T-446 and T-456, MEMORY D-323):** on the wide user page (§7.8) the page head, then one glass sheet with three sections, each with an h2 and a 1 px line from edge to edge between them: Account, Personal data, Security (with the 2FA settings, h3). Each section has 24 / 32 / 40 px padding (below 768 px, from 768 px, from 1024 px). From 1024 px the title, its sentence, the button and the status text stand in a column of at most 300 px on the left and the content on the right; below that they are stacked. Input, Label, Button (outline "Edit personal data" with the `pencil` icon and "Change password" with `key-round`; primary with the light sweep; outline "Cancel"), Alert, status text.
- **Page head:** the round avatar with the initials of §7.9, the title as a whole the accent word (§5), the name in Instrument Serif in both languages, and the email in `--muted-foreground`. A long name or email wraps; nothing is cut.
- **Status text of a section:** under its button, in a status region that is always in the page, also while a form is open. A success has the `circle-check` icon and `--success`, "Nothing was changed." the `info` icon and `--muted-foreground`; the icons are hidden from screen readers. It lies only on a card (§5).
- **Account:** customer number (mono) and email in read-only boxes with their hints; two columns from 768 px.
- **Personal data, read view:** first name, last name and date of birth (DD.MM.YYYY) in three columns from 768 px, then the address in one line (`lang="de"`).
- **Personal data, edit form (order, checked in the code):** first name; last name; date of birth with the registration hint; street and number; postal code (with hint, `maxlength="5"`, the pasted value as in §7.9) and city. One column with 16 px between the fields, two columns from 768 px, three from 1280 px; the inputs of a row stay on one line (CSS subgrid, §5). The fields start with the saved values; the address fields have `lang="de"`. Save and Cancel are stacked on phones and side by side from 768 px. When the form opens, the focus goes to first name, and "Edit personal data" is hidden, not removed.
- **States:** account check (§7.8) · read view · edit form · shared form states (§7.3; Cancel is disabled while saving) · saved (status text after the Edit button, gone after 5 s) · nothing changed (status text) · details match another account (error alert with the title `profile.apiErrorTitle` and the text `profile.possibleExistingAccountText`). After Save or Cancel the form goes away and the focus goes back to the Edit button.
- **Texts:**
  - `profile.title`: Profile / প্রোফাইল
  - `profile.accountTitle`: Account / অ্যাকাউন্ট
  - `profile.customerNumberLabel`: Customer number / গ্রাহক নম্বর
  - `profile.customerNumberHint`: Only for contact with us. It never appears on your reply letters. / শুধু আমাদের সাথে যোগাযোগের জন্য। এটি কখনো আপনার উত্তরের চিঠিতে থাকে না।
  - `profile.emailLabel`: Email / ইমেইল
  - `profile.emailHint`: The email address cannot be changed. / ইমেইল ঠিকানা পরিবর্তন করা যায় না।
  - `profile.personalDataTitle`: Personal data / ব্যক্তিগত তথ্য
  - `profile.personalDataText`: Your reply letters use these details. / আপনার উত্তরের চিঠিতে এই তথ্য ব্যবহার হয়।
  - `profile.addressLabel`: Address / ঠিকানা
  - `profile.editButton`: Edit personal data / ব্যক্তিগত তথ্য পরিবর্তন করুন
  - `profile.saveButton`: Save changes / পরিবর্তন সংরক্ষণ করুন
  - `profile.cancelButton`: Cancel / বাতিল করুন
  - `profile.savedText`: Your personal data is saved. / আপনার ব্যক্তিগত তথ্য সংরক্ষণ হয়েছে।
  - `profile.noChangesText`: Nothing was changed. / কিছুই পরিবর্তন করা হয়নি।
  - `profile.apiErrorTitle`: Changes not saved / পরিবর্তন সংরক্ষণ হয়নি
  - `profile.possibleExistingAccountText`: These details match another account, so they were not saved. Please check your name and date of birth. / এই তথ্য অন্য একটি অ্যাকাউন্টের সাথে মিলে যায়, তাই সংরক্ষণ হয়নি। অনুগ্রহ করে আপনার নাম ও জন্ম তারিখ দেখে নিন।
  - The field labels and hints come from the `registration` and `completeProfile` groups (§7.5, §7.9).
- **Security (built, PRD A-02, A-03; TASKS T-456, MEMORY D-323):** in the title column the title (h2), one sentence, the outline button "Change password" and the status text; in the content column the open password form, then the 2FA settings, with a 1 px line between them.
  - **Password change form:** it opens in the content column, at most 520 px wide; the button is hidden, not removed, and the focus goes to the current password. The form follows the 2FA state also when 2FA changes below it. If the state is not known yet, Save loads it first; if that fails, the error alert shows and nothing is sent. Fields in this order: current password; new password with the hint `profile.passwordHint`; repeat; and, only when 2FA is on, the code field of the 2FA settings (label `profile.twoFactorCodeLabel`, hint `profile.twoFactorCodeHint`, `inputmode="numeric"`, `autocomplete="one-time-code"`, `maxlength="6"`). Each password field has a show/hide button. Hints sit under the input, after the error (§5; TASKS T-435); in the 2FA setup the key hint sits under the key field. Save (primary, spinner after its text) and Cancel (outline, disabled while saving): stacked on phones, side by side from 768 px.
  - **Errors:** a wrong current password (`fieldErrors.current_password_wrong`), a refused new password (`fieldErrors.password_rejected`) and a wrong code (`fieldErrors.second_factor_code_wrong`) show at their field and in the error summary (`completeProfile.errorSummaryTitle`, takes the focus). "Log in again needed" shows an error alert with `profile.passwordErrorTitle` and `profile.recentLoginRequiredText`; any other error shows `profile.passwordErrorTitle` with the text of `errors.<code>` (§7.14).
  - **After Save or Cancel:** the form goes away and the focus goes back to "Change password"; after Save the status line shows `profile.passwordChangedText`, which clears itself after a while, as the personal data status.
- **2FA settings (behaviour of TASKS T-108, MEMORY D-292; look of S-13 v2.3 and S-16 v1.3 `spec.md` §2.4, TASKS T-456; the same part shows on the admin 2FA gate, §7.13):** a `section` labelled by its title (`h3` here), an error alert (when shown), the content, and a status text in a status region that is always in the page. A 36 px tile with `shield-check` stands before the title: `--success` when 2FA is on, else the accent colour (decoration). The text of 2FA on has a `circle-check` icon; "Turn on 2FA" has the `shield-check` icon.
  - **Layout of the setup:** the QR code on a white tile in both themes, above the fields, beside them from 768 px. The setup key and the code field stand under each other, and side by side from 1024 px when the form is at least 416 px wide, so all six digits of the code show. The submit of "Turn off 2FA" is the filled red button (`destructive-filled`); the button that opens the form is outline.
  - **States:** loading (`profile.twoFactorLoadingText` with a spinner) · load error (error alert `profile.twoFactorErrorTitle` with the text of `errors.<code>`) · 2FA off (`profile.twoFactorOffText`, outline button "Turn on 2FA", with the spinner after its text while the setup starts) · setup (`profile.twoFactorSetupText`; the QR code image of the API, 192 × 192 px, alt `profile.twoFactorQrCodeAlt`; the setup key: a read-only field, hidden like a password, `autocomplete="off"`, with a show/hide button and its hint under the field; then the code form: label, code field (`inputmode="numeric"`, `autocomplete="one-time-code"`, `maxlength="6"`), its error and hint (§5; TASKS T-435), "Confirm code" (primary) and Cancel (outline, disabled while the code is checked), stacked on phones, side by side from 768 px) · 2FA on (`profile.twoFactorOnText`, outline button "Turn off 2FA") · turn off (`profile.twoFactorTurnOffText`, then the same code form with "Turn off 2FA" as its submit button).
  - **Focus:** when the code form opens, the focus goes to the code field; after a failed submit the error summary (`completeProfile.errorSummaryTitle`, one link to the code field) takes the focus; after "Confirm code", "Turn off 2FA" or Cancel the form goes away and the focus goes back to the button "Turn on 2FA" or "Turn off 2FA".
  - **Messages:** the code is checked when it loses focus and on submit (`fieldErrors.six_digits_required`; a wrong or expired code `fieldErrors.second_factor_code_wrong`); every other error shows the error alert `profile.twoFactorErrorTitle` with the text of `errors.<code>`, and the focus stays where it was; after a change the status line shows `profile.twoFactorTurnedOnText` or `profile.twoFactorTurnedOffText` and clears itself after a while; Cancel shows no text.
- **Texts of the Security card and the 2FA settings:**
  - `profile.securityTitle`: Security / নিরাপত্তা
  - `profile.securityText`: Change the password you use to log in. / লগইনের পাসওয়ার্ড পরিবর্তন করুন।
  - `profile.changePasswordButton`: Change password / পাসওয়ার্ড পরিবর্তন করুন
  - `profile.currentPasswordLabel`: Current password / বর্তমান পাসওয়ার্ড
  - `profile.newPasswordLabel`: New password / নতুন পাসওয়ার্ড
  - `profile.passwordHint`: At least 12 characters / কমপক্ষে ১২টি অক্ষর
  - `profile.passwordRepeatLabel`: Repeat new password / নতুন পাসওয়ার্ডটি আবার লিখুন
  - `profile.showCurrentPassword`: Show current password / বর্তমান পাসওয়ার্ড দেখান
  - `profile.hideCurrentPassword`: Hide current password / বর্তমান পাসওয়ার্ড লুকান
  - `profile.showNewPassword`: Show new password / নতুন পাসওয়ার্ড দেখান
  - `profile.hideNewPassword`: Hide new password / নতুন পাসওয়ার্ড লুকান
  - `profile.showRepeatedPassword`: Show repeated password / আবার লেখা পাসওয়ার্ড দেখান
  - `profile.hideRepeatedPassword`: Hide repeated password / আবার লেখা পাসওয়ার্ড লুকান
  - `profile.savePasswordButton`: Save new password / নতুন পাসওয়ার্ড সংরক্ষণ করুন
  - `profile.passwordChangedText`: Your password is changed. Your other devices are logged out. / আপনার পাসওয়ার্ড পরিবর্তন হয়েছে। আপনার অন্য ডিভাইসগুলো থেকে লগআউট করা হয়েছে।
  - `profile.passwordErrorTitle`: Password not changed / পাসওয়ার্ড পরিবর্তন হয়নি
  - `profile.recentLoginRequiredText`: This took too long. Please enter your current password again and save. / অনেক সময় লেগেছে। অনুগ্রহ করে বর্তমান পাসওয়ার্ডটি আবার লিখে সংরক্ষণ করুন।
  - `profile.twoFactorTitle`: Two-factor authentication (2FA) / টু-ফ্যাক্টর অথেনটিকেশন (2FA)
  - `profile.twoFactorLoadingText`: Checking 2FA … / 2FA দেখা হচ্ছে …
  - `profile.twoFactorOffText`: 2FA is off. With 2FA, every login also asks for a code from an authenticator app on your phone. / 2FA বন্ধ আছে। 2FA চালু থাকলে প্রতিটি লগইনে আপনার ফোনের অথেনটিকেটর অ্যাপের একটি কোডও লাগে।
  - `profile.twoFactorOnText`: 2FA is on. Every login asks for a code from your authenticator app. / 2FA চালু আছে। প্রতিটি লগইনে আপনার অথেনটিকেটর অ্যাপের একটি কোড লাগে।
  - `profile.turnOnTwoFactorButton`: Turn on 2FA / 2FA চালু করুন
  - `profile.turnOffTwoFactorButton`: Turn off 2FA / 2FA বন্ধ করুন
  - `profile.twoFactorSetupText`: Scan the QR code with your authenticator app. Then enter the code that the app shows. / আপনার অথেনটিকেটর অ্যাপ দিয়ে QR কোডটি স্ক্যান করুন। তারপর অ্যাপে দেখানো কোডটি লিখুন।
  - `profile.twoFactorQrCodeAlt`: QR code for your authenticator app / আপনার অথেনটিকেটর অ্যাপের জন্য QR কোড
  - `profile.twoFactorSecretLabel`: Setup key / সেটআপ কী
  - `profile.twoFactorSecretHint`: If your app cannot scan the QR code, type this key into the app. / আপনার অ্যাপ QR কোড স্ক্যান করতে না পারলে এই কী-টি অ্যাপে লিখুন।
  - `profile.showTwoFactorSecret`: Show setup key / সেটআপ কী দেখান
  - `profile.hideTwoFactorSecret`: Hide setup key / সেটআপ কী লুকান
  - `profile.twoFactorCodeLabel`: Code from your authenticator app / অথেনটিকেটর অ্যাপের কোড
  - `profile.twoFactorCodeHint`: 6 digits. The code changes every 30 seconds. / ৬টি সংখ্যা। কোডটি প্রতি ৩০ সেকেন্ডে বদলে যায়।
  - `profile.confirmTwoFactorButton`: Confirm code / কোড নিশ্চিত করুন
  - `profile.twoFactorTurnOffText`: To turn off 2FA, enter the current code from your authenticator app. / 2FA বন্ধ করতে আপনার অথেনটিকেটর অ্যাপের বর্তমান কোডটি লিখুন।
  - `profile.twoFactorTurnedOnText`: 2FA is now on. / 2FA এখন চালু।
  - `profile.twoFactorTurnedOffText`: 2FA is now off. / 2FA এখন বন্ধ।
  - `profile.twoFactorErrorTitle`: 2FA not changed / 2FA পরিবর্তন হয়নি
  - The Cancel buttons use `profile.cancelButton`.

### 7.12 S-25 Not found (404)

Built in TASKS T-447 (S-25 v2.1, MEMORY D-324). It shows for every unknown URL, also below `/admin` and `/profile`, logged in or out.

- **Components:** the small label "404" (decoration), the title (`h1`, its last word is the accent word), one sentence, a link styled as the primary button (size `lg`, with the `arrow-right` icon; full width below 768 px), and the picture of a lost letter.
- **Layout:** the text above the picture, 40 px apart; from 1024 px side by side. The picture is 320 px high, 440 px from 768 px and 540 px from 1024 px. What it draws outside the page is cut, so nothing scrolls sideways.
- **Link:** to `/dashboard` when the session is known as logged in, else to `/login`, also while the session loads and while a login waits for its 2FA code.
- **Picture:** hidden from screen readers, never in the focus order. Three points turn a part of their ring and the letter floats up and back, once, for 4.8 s; then everything rests. With "reduce motion" nothing moves.
- **Size limit:** the app sends this page along with every other page, so a new picture must stay small (about 3 KB compressed at most).
- **Texts:**
  - `notFound.title`: Page not found / পাতাটি খুঁজে পাওয়া যায়নি
  - `notFound.text`: This page does not exist or was moved. Check the address, or go to the start page. / এই পাতাটি নেই বা সরিয়ে নেওয়া হয়েছে। ঠিকানাটি দেখে নিন, অথবা শুরুর পাতায় যান।
  - `notFound.startPageLink`: Go to the start page / শুরুর পাতায় যান

### 7.13 S-16 Admin access gate — `/admin` (as built)

Behaviour from TASKS T-117 and T-118 (MEMORY D-293, D-300), look of S-16 v1.3 from TASKS T-456 and T-449 (MEMORY D-323, D-324). All states use the wide user page of §7.8.

- **Routes:** `/admin` has no content of its own; it opens `/admin/authorities` (S-17). Every admin page uses this frame.
- **Checks, in order:** first the account check of §7.8 (loading text, or the error alert with "Try again"); then the admin check. While a check runs, there is no admin navigation.
- **Admin check states:**
  - loading: `adminRouteGuard.loadingText` with a spinner, in the glass status sheet of §7.8, so the sheet does not jump between the two checks;
  - not an admin, or the API answers `403 forbidden`: the app opens `/dashboard` and replaces the history entry; no layout;
  - a login that still waits for its 2FA code: the app opens `/login` with the page as `next`, where the 2FA step of §7.4 asks for the code, then comes back; no layout;
  - the session ended or the account is deleted: the login page with its own message (§7.4); no layout here;
  - the API answers `403 mfa_required`: the 2FA gate (below);
  - the API answers `403 admin_session_expired` (8 hours after the login): "Log in again" (below);
  - any other error: an error alert with `adminRouteGuard.errorTitle` and the text of `errors.<code>` (§7.14), in the same sheet, then the primary button `adminRouteGuard.retryButton` (size `lg`, with the `rotate-cw` icon after its text), which runs the check again. As in §7.8 the alert and the button stay meanwhile; the button is busy, keeps the focus and starts no second check. The next answer decides what shows, and no old error stays.
- **Admin layout (after both checks):** one column with the navigation above the admin page, 24 px between them; from 768 px the navigation is a 248 px column on the left and the page fills the rest, 32 px apart, 40 px from 1024 px. No menu button and no drawer.
- **Admin navigation (the rail):** a `nav` landmark named `adminNavigation.navigationLabel`, a glass panel (`--card-glass`) with a 2 px brand line on top. In it, in this order: the badge `adminNavigation.adminLabel` (Badge `info`); a list with one link per built admin page (today only `adminNavigation.authoritiesLink` to `/admin/authorities`, icon `building-2`); under a thin line the link `adminNavigation.userAreaLink` to `/dashboard` (icon `arrow-left`). From 768 px the rail stays in view while the page scrolls; in a window lower than the rail it scrolls inside, so every link can be reached.
- **Links of the rail:** body text beside a 15 px icon, at least 36 px high, 44 px on touch screens; a long label wraps and is never cut. The open page has `aria-current="page"`, weight 500, a light primary fill and a 2 px bar on the left. The 2 px focus ring lies inside the item.
- **2FA gate:** the page head of S-13 with the 2FA mark (`shield-check`, decoration) in place of the avatar: the page `h1` `adminRouteGuard.twoFactorSetupTitle` and the text `adminRouteGuard.twoFactorSetupText`; then the 2FA settings of §7.11 in a glass card, with their title as `h2` in `text-h2`. The card is needed because `--success` and `--subtle-foreground` texts may not lie directly on the aurora field (§5). After a good code the admin check runs again; the admin page replaces the gate, and its `h1` takes the focus (`tabindex="-1"`).
- **Log in again:** in the glass status sheet a clock mark (decoration; above the alert, beside it from 768 px), an error alert with `adminRouteGuard.sessionExpiredTitle` and `adminRouteGuard.sessionExpiredText`, then the primary button `adminRouteGuard.logInAgainButton` (size `lg`, with the `log-in` icon after its text). It logs out in this browser (spinner after its text while it runs); the login page then opens with the page as `next` and the "session ended" message of §7.4. If the logout fails, the button works again; no message. The focus does not move.
- **Texts:**
  - `adminRouteGuard.loadingText`: Checking your admin access … / আপনার অ্যাডমিন অ্যাক্সেস যাচাই করা হচ্ছে …
  - `adminRouteGuard.errorTitle`: The admin area could not be loaded / অ্যাডমিন অংশ লোড করা যায়নি
  - `adminRouteGuard.retryButton`: Try again / আবার চেষ্টা করুন
  - `adminRouteGuard.twoFactorSetupTitle`: Admin access needs 2FA / অ্যাডমিন অ্যাক্সেসের জন্য 2FA লাগে
  - `adminRouteGuard.twoFactorSetupText`: The admin area needs two-factor authentication (2FA). Turn on 2FA with your authenticator app to continue. / অ্যাডমিন অংশে টু-ফ্যাক্টর অথেনটিকেশন (2FA) লাগে। চালিয়ে যেতে আপনার অথেনটিকেটর অ্যাপ দিয়ে 2FA চালু করুন।
  - `adminRouteGuard.sessionExpiredTitle`: Admin session ended / অ্যাডমিন সেশন শেষ হয়ে গেছে
  - `adminRouteGuard.sessionExpiredText`: 8 hours have passed since your login. Please log in again. / আপনার লগইনের পর ৮ ঘণ্টা পার হয়ে গেছে। অনুগ্রহ করে আবার লগইন করুন।
  - `adminRouteGuard.logInAgainButton`: Log in again / আবার লগইন করুন
  - `adminNavigation.navigationLabel` (screen reader name): Admin navigation / অ্যাডমিন নেভিগেশন
  - `adminNavigation.adminLabel`: Admin / অ্যাডমিন
  - `adminNavigation.authoritiesLink`: Authorities / কর্তৃপক্ষসমূহ
  - `adminNavigation.userAreaLink`: Back to the user area / ব্যবহারকারী অংশে ফিরে যান
  - The 2FA settings use the texts of §7.11; the account check uses §7.8.

### 7.14 Error texts (`errors.*`)

An error alert shows the text of its error code (`errors.<code>`). Designs show these texts, not the key. Every key of the message files:

- `errors.malformed_request`: Your request could not be read. Please try again. / আপনার অনুরোধটি পড়া যায়নি। অনুগ্রহ করে আবার চেষ্টা করুন।
- `errors.authentication_required`: Please log in to continue. / চালিয়ে যেতে অনুগ্রহ করে লগইন করুন।
- `errors.invalid_token`: Your login has expired. Please log in again. / আপনার লগইনের মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে আবার লগইন করুন।
- `errors.session_expired`: Your session has expired. Please log in again. / আপনার সেশনের মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে আবার লগইন করুন।
- `errors.account_deleted`: This account has been deleted. / এই অ্যাকাউন্টটি মুছে ফেলা হয়েছে।
- `errors.profile_incomplete`: Please complete your profile first. / অনুগ্রহ করে আগে আপনার প্রোফাইল সম্পূর্ণ করুন।
- `errors.account_read_only`: Your account is read-only. Choose a plan to use this feature. / আপনার অ্যাকাউন্ট এখন শুধু দেখার জন্য। এই সুবিধা ব্যবহার করতে একটি প্ল্যান বেছে নিন।
- `errors.forbidden`: You are not allowed to do this. / আপনার এটি করার অনুমতি নেই।
- `errors.mfa_required`: Please complete two-step verification first. / অনুগ্রহ করে আগে দুই ধাপের যাচাই সম্পূর্ণ করুন।
- `errors.admin_session_expired`: Your admin session has expired. Please log in again. / আপনার অ্যাডমিন সেশনের মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে আবার লগইন করুন।
- `errors.not_found`: This item could not be found. / এটি খুঁজে পাওয়া যায়নি।
- `errors.invalid_state`: This action is not possible right now. / এই কাজটি এখন করা যাচ্ছে না।
- `errors.request_too_large`: The upload is too large. All files together may be at most 30 MB. / আপলোডটি খুব বড়। সব ফাইল মিলিয়ে সর্বোচ্চ ৩০ MB হতে পারে।
- `errors.validation_failed`: Some entries are not correct. Please check the marked fields. / কিছু তথ্য সঠিক নয়। অনুগ্রহ করে চিহ্নিত ঘরগুলো দেখুন।
- `errors.rate_limited`: Too many requests. Please wait a moment and try again. / অনেক বেশি অনুরোধ এসেছে। অনুগ্রহ করে একটু অপেক্ষা করে আবার চেষ্টা করুন।
- `errors.internal_error`: Something went wrong on our side. Please try again later. / আমাদের দিকে একটি সমস্যা হয়েছে। অনুগ্রহ করে পরে আবার চেষ্টা করুন।
- `errors.service_unavailable`: The service is not available right now. Please try again later. / সেবাটি এখন পাওয়া যাচ্ছে না। অনুগ্রহ করে পরে আবার চেষ্টা করুন।
- `errors.invalid_verification_code`: The code is not correct or has expired. Please request a new code. / কোডটি সঠিক নয় অথবা এর মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে নতুন কোড চেয়ে নিন।
- `errors.possible_existing_account`: An account with these details may already exist. Please log in or reset your password. / এই তথ্য দিয়ে হয়তো আগে থেকেই একটি অ্যাকাউন্ট আছে। অনুগ্রহ করে লগইন করুন অথবা পাসওয়ার্ড রিসেট করুন।
- `errors.reactivation_available`: A deleted account with these details exists. You can reactivate it. / এই তথ্য দিয়ে একটি মুছে ফেলা অ্যাকাউন্ট আছে। আপনি এটি আবার চালু করতে পারেন।
- `errors.password_rejected`: This password is not safe. Please choose another password. / এই পাসওয়ার্ডটি নিরাপদ নয়। অনুগ্রহ করে অন্য একটি পাসওয়ার্ড বেছে নিন।
- `errors.recent_login_required`: For your safety, please log in again to do this. / আপনার নিরাপত্তার জন্য এই কাজটি করতে অনুগ্রহ করে আবার লগইন করুন।
- `errors.authority_not_found`: This authority is not available. / এই কর্তৃপক্ষ এখন পাওয়া যাচ্ছে না।
- `errors.data_export_expired`: This data export has expired. Please create a new export. / এই ডেটা এক্সপোর্টের মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে নতুন এক্সপোর্ট তৈরি করুন।
- `errors.transaction_limit_reached`: Your monthly limit is used up. Choose a bigger plan or wait until next month. / আপনার এই মাসের সীমা শেষ হয়ে গেছে। বড় একটি প্ল্যান বেছে নিন অথবা পরের মাস পর্যন্ত অপেক্ষা করুন।
- `errors.file_too_large`: A file is too large. Each file may be at most 10 MB. / একটি ফাইল খুব বড়। প্রতিটি ফাইল সর্বোচ্চ ১০ MB হতে পারে।
- `errors.unsupported_file_type`: This file type is not supported. Please use JPEG, PNG, HEIC or PDF. / এই ধরনের ফাইল সমর্থিত নয়। অনুগ্রহ করে JPEG, PNG, HEIC অথবা PDF ব্যবহার করুন।
- `errors.too_many_pages`: A letter may have at most 10 pages. / একটি চিঠিতে সর্বোচ্চ ১০টি পাতা থাকতে পারে।
- `errors.invalid_pdf`: This PDF cannot be used. Please upload a PDF without a password, forms or attachments. / এই PDF ব্যবহার করা যাচ্ছে না। অনুগ্রহ করে পাসওয়ার্ড, ফর্ম বা সংযুক্তি ছাড়া একটি PDF আপলোড করুন।
- `errors.letter_not_retryable`: This letter cannot be tried again. / এই চিঠির জন্য আবার চেষ্টা করা যাবে না।
- `errors.authority_change_not_allowed`: The authority cannot be changed now. / এখন কর্তৃপক্ষ পরিবর্তন করা যাবে না।
- `errors.authority_unchanged`: This authority is already selected. / এই কর্তৃপক্ষ আগে থেকেই বেছে নেওয়া আছে।
- `errors.chat_message_limit_reached`: You have reached the message limit for this letter. / এই চিঠির জন্য বার্তার সীমা শেষ হয়ে গেছে।
- `errors.recipient_address_missing`: The recipient address is missing. Please add it first. / প্রাপকের ঠিকানা নেই। অনুগ্রহ করে আগে ঠিকানাটি যোগ করুন।
- `errors.download_token_invalid`: This link has expired. Please open the page again. / এই লিংকের মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে পাতাটি আবার খুলুন।
- `errors.malware_detected`: The file may be harmful, so it was not accepted. Please upload a different file. / ফাইলটি ক্ষতিকর হতে পারে, তাই নেওয়া হয়নি। অনুগ্রহ করে অন্য একটি ফাইল আপলোড করুন।
- `errors.letter_unreadable`: The letter could not be read. Please upload clearer pages as a new letter. / চিঠিটি পড়া যায়নি। অনুগ্রহ করে আরও পরিষ্কার পাতা দিয়ে নতুন করে আপলোড করুন।
- `errors.authority_not_supported`: This authority is not supported yet. If this is wrong, please choose the authority yourself. / এই কর্তৃপক্ষ এখনও সমর্থিত নয়। ভুল মনে হলে অনুগ্রহ করে নিজে কর্তৃপক্ষ বেছে নিন।
- `errors.invalid_llm_output`: The answer could not be created. Please try again. / উত্তর তৈরি করা যায়নি। অনুগ্রহ করে আবার চেষ্টা করুন।
- `errors.llm_unavailable`: The AI is not available right now. Please try again in a few minutes. / AI এখন পাওয়া যাচ্ছে না। অনুগ্রহ করে কয়েক মিনিট পরে আবার চেষ্টা করুন।
- `errors.pdf_rendering_failed`: The PDF could not be created. Please try again. / PDF তৈরি করা যায়নি। অনুগ্রহ করে আবার চেষ্টা করুন।
- `errors.subscription_already_active`: You already have an active subscription. / আপনার ইতিমধ্যে একটি চালু সাবস্ক্রিপশন আছে।
- `errors.plan_not_available`: This plan is not available right now. / এই প্ল্যানটি এখন পাওয়া যাচ্ছে না।
- `errors.no_billing_account`: You do not have a subscription yet. / আপনার এখনও কোনো সাবস্ক্রিপশন নেই।
- `errors.authority_name_exists`: An authority with this name already exists. / এই নামে একটি কর্তৃপক্ষ আগে থেকেই আছে।
- `errors.field_not_allowed_for_source_type`: This field cannot be used for this source type. / এই ধরনের উৎসের জন্য এই ঘরটি ব্যবহার করা যায় না।
- `errors.active_trial_plan_exists`: Another trial plan is already active. / আরেকটি ট্রায়াল প্ল্যান আগে থেকেই চালু আছে।
- `errors.price_not_allowed_for_trial_plan`: A trial plan cannot have a price. / ট্রায়াল প্ল্যানের কোনো দাম থাকতে পারে না।
- `errors.robots_disallowed`: The website does not allow reading this page. / ওয়েবসাইটটি এই পাতা পড়ার অনুমতি দেয় না।
- `errors.fetch_failed`: The page could not be loaded. / পাতাটি লোড করা যায়নি।
- `errors.no_text_layer`: The PDF has no text that can be read. / PDF-এ পড়ার মতো কোনো লেখা নেই।
- `errors.pdf_not_readable`: The PDF could not be read. It may be damaged, protected or too long. Please use another file. / PDF-টি পড়া যায়নি। এটি নষ্ট, সুরক্ষিত বা খুব লম্বা হতে পারে। অনুগ্রহ করে অন্য একটি ফাইল ব্যবহার করুন।
- `errors.empty_content`: The source has no content. / উৎসে কোনো লেখা নেই।
- `errors.embedding_failed`: The source could not be indexed. Please try again. / উৎসটি ইনডেক্স করা যায়নি। অনুগ্রহ করে আবার চেষ্টা করুন।
- `errors.network_error`: No connection to the server. Please check your internet and try again. / সার্ভারের সাথে সংযোগ হয়নি। অনুগ্রহ করে ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।
- `errors.unexpected_response`: Something went wrong. Please try again later. / একটি সমস্যা হয়েছে। অনুগ্রহ করে পরে আবার চেষ্টা করুন।
- `errors.fallback`: Something went wrong. Please try again. / একটি সমস্যা হয়েছে। অনুগ্রহ করে আবার চেষ্টা করুন।

## 8. Output Format for Every Approved Design

For every approved page (and for the Design System) the design team delivers these two files, ready to save in `docs/design/<page-id>/v<major>.<minor>/`:

### 8.1 `design.html`

- One self-contained HTML file that shows the whole approved design.
- Tokens as CSS variables with the exact names of §3 and of Design System v2.1 `spec.md` §5: colours as in §3.2 (for example `--primary`, `--primary-foreground`), type as in `app/globals.css` (for example `--text-h1` and `--text-h1--line-height` for `text-h1`). New tokens follow the naming of §3: kebab-case, a `-foreground` pair for every new background colour that carries text.
- The file starts with one `<style type="text/tailwindcss">` block: the Design System v2.1 tokens in `@theme`, plus a few named `@utility` rules for looks that need more than a few classes (for example `aurora`, `glass-card`, `btn-sweep`). The implementation copies this block into `app/globals.css` (MEMORY D-295).
- Layout and look with Tailwind classes (MEMORY D-295). Every shadcn/ui component has its name in an HTML comment directly before it, for example `<!-- shadcn: Button, variant default, size default -->`.
- Every state of §7 for this page, each shown and labelled.
- The layouts at **1440 px** and **1024 px** (desktop), **768 px** (tablet) and **375 px** (phone): the four test widths of UI_DESIGN §7.1, the same widths as the hand QA (§9). The page is responsive (phone < 768, tablet 768–1023, desktop 1024–1279, desktop large ≥ 1280 px), so the browser window at each width shows that layout.

### 8.2 `spec.md`

A short file next to `design.html`:

1. Title, version, Design System version and date.
2. Source: this design.html is the source of the design.
3. Focus behaviour: the focus order, and which element takes the focus after each action.
4. New text keys, each with its English and Bengali text.
5. Changed or new tokens: name, value (and the previous value of a changed token), and the contrast ratio of every colour pair that carries text (for example `6.70 on --card`). A page lists only tokens that differ from the Design System version it is built on.
6. The Tailwind browser script, if `design.html` uses one: its full URL with the exact version; and the Google Fonts stylesheet link, if `design.html` uses one: its full URL (§8.3).
7. Changes from the previous version (for v1.1 and later).

### 8.3 Rules for `design.html`

- Under **500 KB**.
- No embedded images or fonts: no image files, no data URLs and no `@font-face`; the text uses the fonts approved with Design System v2.1 (§3.4: Geist, Geist Mono, Instrument Serif, Noto Sans Bengali, Tiro Bangla). Icons are inline `<svg>` copies of the lucide icons of §3.1 and of the two flags, each with its icon name in an HTML comment.
- No external requests, except these two, each named in `spec.md` (MEMORY D-295):
  - one Tailwind browser script with the exact version of §3.1: `https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`;
  - one Google Fonts stylesheet link for the approved fonts, for the preview only, for example `https://fonts.googleapis.com/css2?family=Geist:wght@300;400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&family=Noto+Sans+Bengali:wght@300;400;500&family=Tiro+Bangla:ital@1&display=swap` (the link of Design System v2.1). The app never loads fonts from Google; it loads them with `next/font` (§3.4).
- Example data only (§5 privacy).

### 8.4 Design System

The Design System goes to `docs/design/design-system/v<major>.<minor>/` with the same two files: `design.html` (every component with all variants and states of UI_DESIGN §9.2, plus the type, colour, spacing, radius and shadow scales, at the four widths of §8.1) and `spec.md` (§8.2; its token list holds every token that is changed or new compared with §3).

Design System v2.1 is the approved exception: its `design.html` uses plain CSS classes, not Tailwind classes, with the same token names as §8.1. It stays as approved (MEMORY D-295). Page designs on v2.1 follow §8.1.

### 8.5 Optional and asset files

- `screens.html` (optional): a viewer that shows `design.html` at the four widths of §8.1, each in its own frame (`<iframe src="design.html">`); no other external requests and no images (MEMORY D-303).
- Asset files (the logo only): the SVG, PNG and ICO files that the app uses as they are, in `svg/` and `png/` next to `design.html`, each listed in `spec.md`. The rules of §8.3 apply to `design.html`, not to these files (MEMORY D-303).
- Drafts that were never approved and explorations (for example logo concepts) are not saved in the repository (MEMORY D-303).

## 9. How the Implementation Task Uses an Output

1. **Order:** the Design System first (tokens into `app/globals.css`, then the components in `components/ui/`), then the pages in the order of TASKS §1, one page per task. Two to four small tasks can share one pull request (a package, MEMORY D-320).
2. **Inputs:** the approved folder only. The task reads `design.html` and `spec.md`.
3. **Limits:** the task follows §5. Anything in the design that breaks §5 stops the task and goes back to the developer. In the final design round the page already works as a basic page: the task puts on only the look, and the functions, fields, routes and text meanings stay as they are (§1.2).
4. **Checks:** all repository checks pass (lint, type check, tests with full coverage, build), and every changed text exists in both message files.
5. **Hand QA**, once for a task or its package, at four widths: 1440, 1024, 768 and 375 px (UI_DESIGN §7.1), in English and in Bengali, in the light and the dark theme, with the keyboard, at 200 % zoom, and with "reduce motion" on. The developer compares the app with `design.html` in the browser at each of the four widths.
6. **Visual baselines:** the task runs `npm run test:visual` (RULES §10.4). Only the screenshots of the approved design change may fail; the task updates them with `npm run test:visual:update`, compares every new screenshot with `design.html`, and commits them with the code. Any other failed screenshot is a defect to fix, not a baseline to update (MEMORY D-309).
7. **Status:** after the merge, the row in §6 changes to "Implemented vX.Y".

## 10. Change Log

| Date | Version | Change |
|---|---|---|
| 2026-12-18 | 0.1 | First draft: workflow, product, tech, rules for changes, page status, built screens with states and texts, output format, implementation |
| 2026-12-18 | 0.2 | §8: the output is one self-contained `design.html` and a short `spec.md`, with rules for `design.html`; `design-tokens.json` and the PNG screenshots removed. §9: the task reads both files, and the hand QA compares the app with `design.html`. §1.1, §1.4: the design team reads the copy in the shared project docs, no upload. §3.5: pointer to §8.1, §8.2 (MEMORY D-243) |
| 2026-12-18 | 0.3 | §6: Design System v1.0 approved by the developer; status "Approved v1.0", output folder `docs/design/design-system/v1.0/` |
| 2026-12-18 | 0.4 | Header: MEMORY D-244 added to the source documents. §3.2, §3.3, §3.5: the tokens that exist today are those of Design System v1.1 (T-423, MEMORY D-244): changed and new colours, h1–h3 from 768 px, radius, shadow and motion tokens. §6: Design System v1.1 approved by the developer; status "Approved v1.1", output folder `docs/design/design-system/v1.1/`, v1.0 replaced by v1.1 (denser) |
| 2026-12-18 | 0.5 | Header: MEMORY D-245 – D-247 added to the source documents. §3.5: the components use the tokens since T-424. §5: focus rule: inputs show a 2 px `--ring` border plus the `--focus-halo` and no offset ring; every other focusable element keeps the 2 px ring with a 2 px offset (spec.md §3). §6: Design System row "Partly implemented v1.1 (T-424; T-425 open)"; new status value "Partly implemented vX.Y". §7.1: the language switch is an outline button with 10 px corners, no longer pill-shaped (T-424, MEMORY D-247) |
| 2026-12-18 | 0.6 | §6: site header v1.0 approved by the developer; status "Approved v1.0", output folder `docs/design/site-header/v1.0/`, built on Design System v1.1 |
| 2026-12-19 | 0.7 | Header: MEMORY D-248 added to the source documents. §6: Design System "Implemented v1.1" (T-425, MEMORY D-248), tokens and 14 components. §7.4: the login check shows a spinner with its text |
| 2026-12-19 | 0.8 | Header: MEMORY D-249 added to the source documents. §6: site header "Implemented v1.0" (T-426, MEMORY D-249); button order Logout → language switch kept, the next design version shows it. §7.1: app name with `lang="de"`, Logout with the `log-out` icon, the saving look of the language switch, the logout error as a compact alert under the header |
| 2026-12-19 | 0.9 | §3.5: auth card widths of S-03 v1.0 (`spec.md` §3.1). §5 Behaviour: built rules a design must keep (MEMORY D-247, D-249). §6: site header "Implemented v1.1 (same as v1.0 in code)", output folder `docs/design/site-header/v1.1/`; S-03 Login "Approved v1.0", output folder `docs/design/S-03/v1.0/`, built in TASKS T-430 |
| 2026-12-19 | 0.10 | Header: MEMORY D-290 added to the source documents. §3.5: auth card widths as built. §6: S-03 Login "Implemented v1.0" (T-430, MEMORY D-290). §7.2: the auth frame as built (floating card, MidnightPanel band or column, numbered points, legal links under the card) |
| 2026-12-19 | 0.11 | §6: S-04 Register "Approved v1.0", output folder `docs/design/S-04/v1.0/`, built in TASKS T-431. §7.5: the show/hide password keys; built rules for the date of birth field, the privacy link and the reactivate link |
| 2026-12-19 | 0.12 | Header: MEMORY D-291 added to the source documents. §6: S-04 Register "Implemented v1.0" (T-431, MEMORY D-291). §7.5: built rules for the checkbox as a native button, the 44 px disclaimer summary on touch screens, the alert spacing and the reactivate padding |
| 2026-12-19 | 0.13 | Header: MEMORY D-292 added to the source documents. §6: the S-03 2FA step is built design-independent (T-108, MEMORY D-292); its look is still to come |
| 2026-12-19 | 0.14 | Header: MEMORY D-293 added to the source documents. §6: the S-16 admin layout is built design-independent (T-117, MEMORY D-293); its look is still to come |
| 2026-12-19 | 0.15 | §3.1: versions of Next.js (16.5.1), next-intl (4.17.2) and lucide-react (1.91.0) after Dependabot PR #169 |
| 2026-12-20 | 0.16 | Header: principle of MEMORY D-294 (the look is free; this file binds the technical facts only) and D-294 added to the source documents. §1.1, §2, §3.1 – §3.5: look parts as built today, approved look Design System v2.1; next-themes and the v2.1 fonts approved. §4: the look is free. §5: binding technical facts; accessibility baseline with Bengali line height at least 1.6. §6: Design System "Approved v2.1", output folder `docs/design/design-system/v2.1/`, v2.0 the superseded draft; site header, S-03 (with the 2FA step), S-04 and S-16 need v2.1 designs. §7.1: `themeSwitch.*` keys; §7.1, §7.2, §7.5, §7.9, §7.11: marks for TASKS T-433 – T-435. §9: hand QA in the light and the dark theme |
| 2026-12-20 | 0.17 | Header source list (MEMORY D-295). §8 output format (MEMORY D-295): §8.1 page designs use Tailwind classes with one `<style type="text/tailwindcss">` block (v2.1 tokens in `@theme`, named `@utility` rules) that the implementation copies into `app/globals.css`; §8.2 item 6 also names the Google Fonts link; §8.3 the approved v2.1 fonts, external requests only the Tailwind browser script 4.3.5 and one Google Fonts link for the preview; §8.4 Design System v2.1 is the approved exception with plain CSS classes and the same token names |
| 2026-12-20 | 0.18 | No build-tool names (MEMORY D-296): header and §1 – §8 "design team", "the reviewer", "shared project docs" and "layouts"; §2 "the letter chat"; §8.2 item 2: `design.html` is the source; header source list; row 0.2 reworded. The approved `spec.md` files of the site header v1.0 and v1.1, S-03, S-04 and the Design System v1.0, v1.1, v2.0 and v2.1 changed in place (source line, link and tool words only), no new spec version |
| 2026-12-20 | 0.19 | Design System v2.1 tokens built (TASKS T-433, MEMORY D-297): §3.2 holds the light and dark values as built, the retired tokens gone; §3.5 radius, shadow per theme and ease as built; §6 row "Design System" "Partly implemented v2.1 (T-433; T-436, T-437, T-434, T-435 open)"; §7.2 the info panel is always dark navy until the S-03 design on v2.1 |
| 2026-12-20 | 0.20 | Design System v2.1 fonts and type scale built (TASKS T-436, MEMORY D-298): §3.3 the type scale in English and Bengali as built, Bengali line height at least 1.6, error summary links on a 24 px line; §3.4 the five fonts as built, Noto Sans (Latin) removed; §6 row "Design System" "Partly implemented v2.1 (T-433, T-436; T-437, T-434, T-435 open)"; header source list up to D-298; task numbers after the split (MEMORY D-297): §2 the full task order, §3.1 next-themes, §6 site header row, §7.1 theme switch and `themeSwitch.*` keys in T-437 |
| 2026-12-20 | 0.21 | Theme switch built (TASKS T-437, MEMORY D-299): §3.1 light, dark and system theme with the own script `public/theme-preference.js`, next-themes not used; §5 approved dependencies: next-themes not used; §6 row "Design System" "Partly implemented v2.1 (T-433, T-436, T-437; T-434, T-435 open)", site header row with the theme switch after the language switch; header source list up to D-299 |
| 2026-12-20 | 0.22 | §7.1 Logout button: below 640 px only the icon in a square button (36 px, 44 px on touch), the label stays the accessible name, so the app name is never cut (TASKS T-437, MEMORY D-299) |
| 2026-12-20 | 0.23 | §6 row S-16: the 2FA gate built design-independent (TASKS T-118, MEMORY D-300), and "Built in app" partly, because the `/admin` layout exists since TASKS T-117; §3.2 and the §7.1 Components item no longer name the built theme switch (TASKS T-437) as still to come |
| 2026-12-20 | 0.24 | §6 row S-17: "Built in app" yes, built design-independent from Design System v1.1 parts (TASKS T-119, MEMORY D-301); header source list up to D-301 |
| 2026-12-20 | 0.25 | Approved design batch (MEMORY D-303): §6 site header "Approved v2.0" (TASKS T-439), new row Logo "Approved v1.0" (T-438), S-03 and S-04 "Approved v2.0" (T-440, T-441), S-05, S-06 and S-08 "Approved v1.0" (T-442 – T-444), S-09 "Approved v2.0" (T-445), S-13 "Approved v2.1" (T-446; v2.0 kept, v2.1 is built), S-25 "Approved v2.0" (T-447), with notes on the open parts (S-03 2FA step, S-05 reactivation mode, S-25 title split), the Bengali 13 px texts at 13/21 px, the never-approved v1.0 drafts of S-09, S-13 and S-25, the logo font link and the missing S-05 contrast number. §8.5 optional `screens.html`, asset files, no drafts or explorations. Header source list D-303 |
| 2026-12-21 | 0.26 | Design System v2.1 component looks built (TASKS T-434, MEMORY D-304): §6 row "Design System" "Partly implemented v2.1 (T-433, T-436, T-437, T-434; T-435 open)"; §3.4 buttons use `text-button`, weight 500 in place of `font-semibold` except the German app name until T-439; §7.1 the 64 px header and the 32 px header controls (44 px on touch), Log out below 640 px a 32 px icon square, menu focus on the checked item; §7.2 Bengali tagline line heights 28 and 39 px; header source list D-304 |
| 2026-12-21 | 0.27 | Design batch of 2026-12-21 (MEMORY D-305): header: approved look Design System v2.2, source list D-305; §4 the logo is an approved image asset; §5 focus note as built after T-434 and the v2.2 invalid focus, the motion rule (reduce motion, loops stop after 5 s), the 21.12 decisions as rules to come, the logo files as approved assets; §6 Design System "Approved v2.2" with the built state, site header v2.1, S-03 v2.1, S-04 v2.1, S-05 v1.1, S-06 v1.1, S-08 v1.2 (to build), S-09 v2.1, S-13 v2.2, S-16 "Approved v1.1", S-25 v2.1, notes on which file wins, Bengali 13/18 notes removed; §7.3 the summary key groups and two field errors; §7.4 the 2FA step as built; §7.5 the five disclaimer sentences; §7.7 the checking state with a spinner and the four show/hide names; §7.11 the Security card and the 2FA settings as built; new §7.13 S-16 as built; new §7.14 every `errors.*` text |
| 2026-12-21 | 0.28 | Design System v2.1 form structure built (TASKS T-435, MEMORY D-306): header source list up to D-306; §2 approved v2.2, built v2.1; §3.5 the §5.5 sizes built in T-434 and the field spacing in T-435, badges `rounded-chip`; §5 the field structure as built (label, input, error, hint; 12 px hint and error; subgrid rows with margins; the group hint under its legend; error summary links at least 44 px on touch), the error summary line moved from the rules to come; §6 row "Design System" "Implemented v2.1 (T-433, T-436, T-437, T-434, T-435)", v2.2 changes in T-448, the open items for the design team (contrast on `--glass`, the 27 px under a field row in the design CSS); the line under the §6 table; §7.1 the site header v2.1 design in T-439; §7.2 `h1` and tagline as built; §7.4, §7.5, §7.9, §7.11 hints under the inputs |
| 2026-12-21 | 0.29 | §3.1: next-intl 4.17.3 after Dependabot PR #194 |
| 2026-12-21 | 0.30 | Design System v2.2 built in TASKS T-448 (MEMORY D-307): header, §2, §3.5 (menu close, 2 px menu items, glass card padding), §5 (invalid input with focus), §6 "Design System" row (built state v2.2; two new open items: the disabled input text colour, and a click outside a modal menu on another control) |
| 2026-12-21 | 0.31 | Design System v2.3 approved (MEMORY D-308): header and §2 approved v2.3, built v2.2, no app change; §3.2 dark `--accent` `#242B44`; §6 "Design System" row (Approved v2.3, output folder v2.3, the four v2.3 rules with the `--glass` contrast numbers, the open items removed, a note for T-441, T-444 and T-446 on the field row space of S-04 v2.1, S-08 v1.2 and S-13 v2.2); the line under the §6 table (v2.2 built, page tasks on v2.3) |
| 2026-12-21 | 0.32 | Visual regression built in TASKS T-450 (MEMORY D-309): §9 new step 6 "Visual baselines" (run the screenshot compare, update only the screenshots of the approved change, RULES §10.4); "Status" is now step 7 |
| 2026-12-21 | 0.33 | Logo v1.0 favicon and app icons built in TASKS T-438 (MEMORY D-310): §6 row "Logo" (partly, Partly implemented v1.0 (T-438; T-439 open), the app copies without the C2PA provenance block); §3.2 the brand tokens `--brand-indigo`, `--brand-sky`, `--brand-amber`; header source list D-303 – D-310 |
| 2026-12-21 | 0.34 | Site header v2.1 with the logo mark built in TASKS T-439 (MEMORY D-311): §6 rows "Site header" (Implemented v2.1 (T-439), the built rules, the aurora field in TASKS T-451) and "Logo" (yes, Implemented v1.0 (T-438, T-439), the header mark from the inline SVG of `design.html`); §7.1 logo mark, serif app name, Log out icon only below 768 px, borderless ghost triggers, flag only below 768 px, `--glass` bar with hairline, `--popover` menus, alert in the 1180 px content; §3.3 the app name in the serif; §3.5 content 1180 px with 40 px desktop padding; header source list D-303 – D-311 |
| 2026-12-21 | 0.35 | S-03 Login v2.1 built in TASKS T-440 (MEMORY D-312), §9 steps 4–5 (checks and hand QA) done, the hand QA by the developer: §6 row "S-03 Login" (Implemented v2.1, the glass hairline of Design System v2.3 until the open gap questions are answered, the aurora field in TASKS T-451); §7.2 the auth frame without the info panel (two columns from 1024 px, tagline and points above the card below, orbit rings from 768 px, glass card, legal links); §3.2 the auth pages follow the theme switch, `--accent-text` for the auth intro column; header source list D-303 – D-312 |
| 2026-12-21 | 0.36 | S-04 Register v2.1 built in TASKS T-441 (MEMORY D-313), §9 steps 4–5 (checks and hand QA) done, the hand QA by the developer: §6 row "S-04 Register" (Implemented v2.1, open questions G1 and G2 for the design team); §7.5 the v2.1 built rules; §3.5 the auth card widths of S-03 v2.1 (at most 480 px below 1024 px, the .9fr column from 1024 px); header source list D-303 – D-313 |
| 2026-12-22 | 0.37 | S-05 Verification code v1.1 built in TASKS T-442 (MEMORY D-314), §9 steps 4–5 (checks and hand QA) done, the hand QA by the developer: §6 row "S-05 Verification code" (Implemented v1.1, open questions G1 – G4 for the design team); §7.6 the `sentToText` texts with the `<emailAddress>` tag and the v1.1 built rules; §5 "Rules to come": the S-05 rule built; header source list D-303 – D-314 |
| 2026-12-22 | 0.38 | S-06 Reset password v1.1 built in TASKS T-443 (MEMORY D-315), §9 steps 4–5 (checks and hand QA) done, the hand QA by the developer: §6 row "S-06 Reset password" (Implemented v1.1; v1.2 approved, no app change; design team answers G1 – G3 recorded as answered); §7.7 the v1.1 built rules; header source list D-303 – D-315 |
| 2026-12-22 | 0.39 | Design batch of 2026-12-22 (MEMORY D-316): §5 the full content width on every page after the login, the show/hide rule without `aria-pressed`, the home link and the site footer, `lang="de"` also in the S-04 disclaimer; §6 "Approved vX.Y (built: vA.B)" as a new status form, site header "Approved v2.2 (built: v2.1)", new row Site footer "Approved v1.0", S-03 and S-04 "Approved v2.2 (built: v2.1)", S-05 "Approved v1.2 (built: v1.1)", S-08 "Approved v1.3", S-09 "Approved v2.2", S-13 "Approved v2.3", S-16 "Approved v1.3", the S-25 note, which side wins where a page file and the app differ, S-04 G1 – G2 and S-05 G1 – G4 answered, S-03 G1 – G3 still open, the build order under the table; §7.1 the home link and the footer with its copyright text, §7.2 the move of the legal links, §7.4 – §7.6, §7.8, §7.11 and §7.13 what comes with the new versions; §3.5 the 640 px cards are only the state of today; header source list D-303 – D-316 |
| 2026-12-22 | 0.40 | Site header v2.2 home link built in TASKS T-453 (MEMORY D-317), §9 steps 4–5 (checks and hand QA) done, the hand QA by the developer: §5 the site header rule (built, and a press on another header control while a menu is open only closes the menu); §6 row "Site header" (Implemented v2.2) and the line under the table; §7.1 the home link; header source list D-303 – D-317; the line under the §6 table puts T-452 (stable screenshots) before T-455 (MEMORY D-317 P14) |
| 2026-12-22 | 0.41 | S-03 v2.2, S-04 v2.2 and S-05 v1.2 built in TASKS T-455 (MEMORY D-319), §9 steps 4–5 (checks and hand QA) done, the hand QA of S-04 by the developer: §5 the German word rule built for S-04; §6 rows S-03 and S-04 (Implemented v2.2), S-05 (Implemented v1.2) and the line under the table (next: T-454, then the page tasks); §7.4 – §7.6 the "To come" lines are built rules, §7.5 the consent label and disclaimer sizes corrected and the `<german>` tag in the disclaimer text; header source list D-303 – D-317, D-319; the S-03 gap questions G1 – G3 stay open |
| 2026-12-22 | 0.42 | Leaner workflow (MEMORY D-320): §1.2 the design work pauses after the approved pages, basic pages for every page without an approved design, one final design round when the whole app works, what that design does not add; §6 what "planned" means now, the S-03 questions G1 – G3 wait for the final round, the S-12 sketch, the four packages under the table; §9 packages, one hand QA per task or package, only the look in the final round; header source list D-320 |
| 2026-12-22 | 0.43 | Site footer v1.0 and the aurora field built in TASKS T-454 and T-451 (MEMORY D-321), hand QA done: §3.2 and §5 text colours directly on the field; §6 row Site footer (Implemented v1.0, the footer text colour as a known difference from `design.html`), rows Site header and S-03, three packages left; §7.1 the footer with its texts and the field; §7.2 without the legal links and their keys; header source list D-321 |
| 2026-12-22 | 0.44 | S-08 v1.3 and S-09 v2.2 built in TASKS T-444 and T-445 (MEMORY D-322), hand QA done (S-09 in the running app, S-08 by its screenshots): §3.5 only the profile cards keep 640 px; §5 three address fields in one row, the S-08 rule, the full width, the one-word title and the German words in the Bengali address labels are built; §6 rows S-08 (Implemented v1.3) and S-09 (Implemented v2.2) with the known differences from `design.html`, two packages left; §7.8, §7.9 and §7.10 as built, with the message tags; header source list D-322 |
| 2026-12-22 | 0.45 | S-13 v2.3 built in TASKS T-446 and T-456 (MEMORY D-323), hand QA of `/profile` in the running app done: §3.5 no 640 px column any more; §5 the full width, the show/hide rule, the S-13 rule and the one-word title are built, new line on the focus after a press on a submit button; §6 row Design System (the variant `destructive-filled`), rows S-13 (Implemented v2.3, with the known differences from `design.html`) and S-16 (the 2FA settings already in their card), one package left; §7.8, §7.11 and §7.13 as built, `profile.nameLabel` removed; header source list D-323 |
| 2026-12-23 | 0.46 | S-16 v1.3 and S-25 v2.1 built in TASKS T-449 and T-447 (MEMORY D-324), hand QA in the running app done: §1.2 all approved page designs are built; §5 the picture of S-25 moves once and has no loop, the full width, the S-16 and the S-25 rule are built, room for Bengali vowel signs in the accent word; §6 row Design System (the admin navigation link), rows S-16 (Implemented v1.3) and S-25 (Implemented v2.1) with the known differences, no package left; §7.8 the wide page also for S-16; §7.12 and §7.13 as built; header source list D-324 |
| 2026-12-23 | 0.47 | §3.1: versions of Next.js (16.5.2) and lucide-react (1.93.0) after Dependabot PR #226 |
| 2026-12-24 | 0.48 | §6 row S-18: built as a basic page (TASKS T-199, T-200, MEMORY D-326); §7.3: the basic form parts select, textarea, file field and radio button; header source list D-326 |
| 2026-12-25 | 0.49 | §6 rows S-08, S-09 and S-15 and §7.10: usage card, message after the profile completion, read-only banner, and the basic page `/subscription` (TASKS T-210, T-211, MEMORY D-327) |
| 2026-12-25 | 0.50 | §7.8: the navigation of the user area and the document titles; §6 rows site header, S-09 and S-13, and §7.10: the navigation stands above the pages (TASKS T-458, MEMORY D-328) |
| 2026-12-25 | 0.51 | §3.4: the font files are in the repository; §6 row S-10: built as a basic page; §7.8: menu item "New letter" (TASKS T-460, T-237, T-239, MEMORY D-329) |
| 2026-12-26 | 0.52 | §6 rows S-10 (rotate, cut, replace, dragging) and S-11 (built as a basic page); §7.8: menu item "Letters" and the icons of both letter items (TASKS T-238, T-240, MEMORY D-350) |
| 2026-12-26 | 0.53 | §7.8: the text while a logout ends (TASKS T-463, MEMORY D-351) |
| 2026-12-26 | 0.54 | §7: the text of the error `pdf_not_readable` for S-18 (TASKS T-184, MEMORY D-330) |
| 2026-12-26 | 0.55 | §6 row S-18: completely built as a basic page, with the shared `ConfirmDialog` (TASKS T-201, MEMORY D-352) |
| 2026-12-28 | 0.56 | §3.1: versions of Next.js (16.5.3), next-intl (4.17.4), Base UI (1.10.0) and lucide-react (1.94.0) (MEMORY D-162) |
| 2026-12-28 | 0.57 | §6 rows S-21, S-22 and S-24: built as basic pages; row S-16: the height of the rail for the design round (TASKS T-333, T-334, MEMORY D-353) |
| 2026-12-29 | 0.58 | §6 rows S-14 (partly) and S-23: built as basic pages (TASKS T-299, T-322, MEMORY D-354) |
| 2026-12-29 | 0.59 | §6 row S-14: the missing link from S-13 and the measured bottom bar for the design round (MEMORY D-354) |
| 2026-12-31 | 0.60 | §6 row S-09 and §7.10: "My authorities" built as a basic part, open for the design round (TASKS T-421, MEMORY D-357) |
| 2027-01-01 | 0.61 | §1.2: one Bengali word for "read-only" is an open question for the final design round |
