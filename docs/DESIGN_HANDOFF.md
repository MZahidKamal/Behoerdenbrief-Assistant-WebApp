# DESIGN_HANDOFF

**Product:** Behördenbrief Assistant (Web App)
**Document Version:** 0.26
**Status:** Draft
**Last updated:** 2026-12-21

> This document is the only source the **design team** reads. It says what the design may change, what it must keep, which pages exist, and which files the design team must deliver.
> The design team cannot see the code or the other documents. Everything it needs is in this file.
> **Principle (MEMORY D-294):** the look of the app is decided by the developer and the design team. The approved look is Design System v2.1 (`docs/design/design-system/v2.1/`). This file is the single source for the technical facts only: §5 says what stays binding; the look parts of §2 to §4 describe the current state of the app.
> Source documents in the repository (for the developer and the implementation task): UI_DESIGN.md (look and rules as built today), SCREENS.md (content of every page), MEMORY D-130 – D-132, D-135, D-239, D-241, D-243 – D-249, D-290 – D-301, D-303, D-304.

---

## 1. Purpose and Workflow

### 1.1 Who does what

| Role | Does |
|---|---|
| Developer | Owns every decision. Reviews and approves each design. Saves the output files under `docs/design/<page-id>/v<major>.<minor>/` and tells the repository side; a docs change in the repository then updates §6 and the version and change log of this file. After every merged change of this file, the reviewer updates the copy in the shared project docs (§1.4) |
| Design team | Makes the Design System (tokens and components) and the page designs as layouts at desktop, tablet and phone size. Decides the look with the developer (§4, MEMORY D-294) and keeps the binding technical facts of §5. Delivers the files of §8 for every approved page |
| Implementation task (in the repository, later) | Builds an approved design into the web app, with all tests passing (§9) |

### 1.2 Gates

1. **Design System first.** No page design is approved before the Design System has an approved version.
2. **One page at a time.** The developer names the page (screen id from §6). The design team designs it for desktop, tablet and phone and shows every state of §7.
3. **Approval.** Only the developer approves. The approval names the version, for example "S-13 v1.0 approved".
4. **Output.** After approval the design team delivers the files of §8. The developer saves them under `docs/design/<page-id>/v<major>.<minor>/` (for example `docs/design/S-13/v1.0/`) and tells the repository side. A docs change in the repository (not the developer by hand) then updates the status in §6, and the version and change log of this file.
5. **Implementation.** A separate task builds the design into the app (§9). Until then the app keeps its plain UI (MEMORY D-239).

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
- **Look (current state, MEMORY D-294):** decided by the developer and the design team. Approved: Design System v2.1 (bold compact, glass cards on an aurora field, serif titles, light and dark theme). Built today: Design System v1.1 (minimal and clean, light only) until TASKS T-433, T-436, T-437, T-434 and T-435.

## 3. The Tech the Design Must Fit

### 3.1 Stack

- **Next.js 16.5.1** (App Router) with **React 19.3.1** and **Tailwind CSS 4.3.5** (theme tokens as CSS variables in `app/globals.css`, linked to Tailwind with `@theme inline`).
- **next-intl 4.17.2** for the English and Bengali texts (`messages/en.json`, `messages/bn.json`).
- **shadcn/ui** components in the style **`base-nova`**, built on **Base UI** (`@base-ui/react` 1.9.0) primitives (not Radix), copied into the repository; shadcn/ui itself is not an installed package. Variants use `class-variance-authority` 0.7.1. Icons: **lucide** (`lucide-react` 1.91.0, outline, stroke 2). The only own icons are the two round flags of the language switch.
- Tailwind breakpoints stay at their defaults: `sm` 640, `md` 768, `lg` 1024, `xl` 1280, `2xl` 1536 px. Layout changes happen only at `md`, `lg` and `xl`.
- **Theme:** built today: light, dark and system theme (default System), with a theme switch in the site header after the language switch (TASKS T-437; MEMORY D-294, D-299). A static file `public/theme-preference.js`, loaded by a blocking `<script src>` in the first HTML of every page, sets the theme class on `<html>` before the first paint; it uses no inline script and no `dangerouslySetInnerHTML` (SECURITY §12). next-themes is not used: it failed the development check of TASKS T-437 (MEMORY D-299). The choice is stored per browser (key `theme`), with no API change; storing it per account is still open (MEMORY D-294).

### 3.2 Colour tokens that exist today

Names follow shadcn/ui; "own" marks a project token. Built today: the light and dark values of Design System v2.1 (`spec.md` §5.1, §5.6; TASKS T-433; MEMORY D-294, D-297). The light values sit on `:root, .light`, the dark values on `.dark`. The theme switch (TASKS T-437, MEMORY D-299) sets the light or the dark theme on every page; the auth info panel always uses the dark values (§7.2). The retired tokens `--midnight`, `--midnight-foreground`, `--midnight-muted` and `--glow` are gone. All text pairs of `spec.md` §5.1 and §5.6 pass WCAG 2.2 AA in both themes.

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
| `--subtle-foreground` (own) | `#5B6478` | `#8A93AD` | Meta, eyebrows, legal links |
| `--accent` | `#E7E8ED` | `#1B223C` | Hover of ghost buttons, menu items, nav links |
| `--accent-foreground` | `#0B1220` | `#ECEEF6` | Text on accent |
| `--accent-text` (own) | `#4338CA` | `#A5B4FC` | Links, italic accent, input focus; step numbers and orbit rings of the auth info panel |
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

Built rule: a link in the error summary is one 24 px line (`inline-block leading-6`), so its target is 24 px high although `text-small` has an 18 px line; the 24 px target size of §5 wins (MEMORY D-298). Buttons use `text-button` (TASKS T-434). The components use weight 500 in place of `font-semibold`; only the German app name in the site header keeps `font-semibold` until TASKS T-439 (MEMORY D-304).

### 3.4 Fonts

- Built today (TASKS T-436; MEMORY D-294, D-298): **Geist** (300, 400, 500, 600; subsets `latin`, `latin-ext`), **Geist Mono** (400, 500; `latin`, `latin-ext`), **Instrument Serif** (400, normal and italic; `latin`, `latin-ext`), **Noto Sans Bengali** (300, 400, 500; `bengali`) and **Tiro Bangla** (400 italic; `bengali`). They load with `next/font/google`, no npm package, `display: swap`, served from our own domain. Geist Mono and Tiro Bangla are not preloaded, because few texts use them. Noto Sans (Latin) is removed.
- Font stacks: text Geist, Noto Sans Bengali, `system-ui`, `sans-serif`; English titles Instrument Serif, Noto Sans Bengali, `serif`; Bengali titles use the text stack; mono (`font-mono`) Geist Mono, `ui-monospace`, `monospace`.
- In a Bengali title (`text-display`, `text-h1`, `text-h2`), the accent word in `<em>` uses Tiro Bangla Italic (`spec.md` §5.3).
- Any other new font family is a new dependency (§5).

### 3.5 Spacing, radius, shadow and motion today

Built today. Radius, shadow and motion are the values of Design System v2.1 `spec.md` §5.4 and §5.6, built in TASKS T-433 (MEMORY D-294, D-297); spacing and the sizes of `spec.md` §5.5 are still those of Design System v1.1 and change in TASKS T-434; spacing uses the Tailwind defaults. The components in `components/ui/` use the tokens since TASKS T-424 (MEMORY D-247); the new components of TASKS T-425 follow.

- Spacing: 4 px base (4, 8, 12, 16, 24, 32, 48, 64). Page padding 16 px phone, 24 px tablet, 32 px desktop. Content at most 1280 px; reading text at most 720 px; the auth card 400 px wide below 1024 px, 760 px from 1024 px and 800 px from 1280 px (S-03 v1.0, MEMORY D-290); profile and form cards at most 640 px.
- Radius: `--radius-checkbox` 6 px, `--radius-button` 10 px (buttons and the language switch), `--radius-input` 10 px (inputs, menus, toast), `--radius-menu-item` 8 px (items inside menus), `--radius-chip` 8 px (status chips), `--radius-alert` 10 px (alerts, error summary), `--radius-card` 14 px (cards, auth card, panels), `--radius-pill` 9999 px (avatars and status dots); utilities `rounded-checkbox`, `rounded-button`, `rounded-input`, `rounded-menu-item`, `rounded-chip`, `rounded-alert`, `rounded-card`, `rounded-pill`. Badges still use `rounded-pill` until TASKS T-434.
- Shadow, per theme: the theme blocks hold `--theme-shadow-menu` (light `0 16px 40px -16px rgb(11 18 32 / 0.25)`, dark `0 16px 40px -16px rgb(0 0 0 / 0.55)`; menus, popovers, toasts) and `--theme-shadow-float` (light `0 30px 80px -30px rgb(11 18 32 / 0.35)`, dark `0 30px 80px -30px rgb(0 0 0 / 0.55)`; floating auth card, glass card, dialogs); `--shadow-menu` and `--shadow-float` read them, so the utilities `shadow-menu` and `shadow-float` follow the theme (MEMORY D-297). Normal cards have a 1 px border and no shadow.
- Motion: `--duration-fast` 150 ms, `--duration-base` 200 ms, `--duration-slow` 300 ms (Tailwind has no duration theme namespace, so classes read them, for example `duration-(--duration-fast)`); `--ease-enter` `cubic-bezier(0.2, 0.7, 0.2, 1)` and `--ease-exit` `cubic-bezier(0.4, 0, 1, 1)` (utilities `ease-enter`, `ease-exit`); `--motion-distance` 8 px.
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
- **The app name in the header:** its type and placement. The logo itself is still open (UI_DESIGN §19 UI-O2).

## 5. What the Design Must Not Change

These technical facts are binding (MEMORY D-294): the stack and versions of §3.1 (a new library needs the developer's approval), §6 page status, §8 output format, §9 flow, and the points below. Look details marked "built today" describe the current app; they are not binding.

- **Routes:** every page keeps its route (§6). No new page, no merged pages, no route in another language.
- **Form fields:** the same fields, the same required and optional fields, and the same **order of meaning** (for example email before password, street before postal code before city). Two short fields may share a row from 768 px (today: first name and last name, postal code and city); on phones every field has its own row.
- **Validation rules:** limits and formats stay (date `DD.MM.YYYY`, postal code 5 digits, password at least 12 characters, code 6 digits). The design shows the rules; it never changes them.
- **Texts:** the meaning of every text and its key stay. A design may shorten the wording only with the developer's approval. **Every new text needs both English and Bengali**, with a proposed key (for example `profile.newHintText`).
- **Data shown:** the same data in each state; nothing added that the API does not give, nothing left out. The customer number shows only on the profile page.
- **Accessibility (WCAG 2.2 AA):**
  - contrast at least 4.5:1 for text and 3:1 for large text and UI parts (input borders, focus ring, icons that carry meaning);
  - a visible focus indicator on every focusable element, never removed or hidden under a sticky bar (built today: inputs show a 2 px `--ring` border plus the 4 px `--focus-halo` and no offset ring; every other focusable element shows a 2 px `--ring` ring with a 2 px offset; Design System v2.1 `spec.md` §3.2 changes it in TASKS T-434);
  - a visible label above every field, no placeholder-only labels;
  - field errors under the field they belong to, plus the error summary at the top of the form after a failed submit;
  - everything usable by keyboard, in a logical order; dialogs and menus keep the focus inside;
  - touch targets at least 44 × 44 px on touch screens, 24 × 24 px with a mouse;
  - status never by colour alone (colour, icon and text);
  - works at 200 % zoom and at 320 px width without horizontal scrolling;
  - Bengali text never below line height 1.6 (§3.6); this wins over a design value (MEMORY D-294);
  - no shaking, bouncing or flashing, and no motion at all with "reduce motion" (built today: motion 150–300 ms).
- **Behaviour:** what a button does, where a link leads, which element takes the focus after an action (for example an alert after a failed login), and when a message shows or hides.
  - Built rules a design must keep: the language switch trigger stays enabled while saving; a button's loading spinner sits after its text; the language menu is at least 220 px wide (MEMORY D-247, D-249).
- **Dependencies:** no new font, icon set, component library, animation library or image without the developer's approval. Approved: the fonts of Design System v2.1 (§3.4; MEMORY D-294). next-themes was approved too but is not used; the theme switch has its own script and adds no dependency (§3.1; MEMORY D-299).
- **Privacy:** no real letters, real names or real personal data in the designs; use the example data of §7.

## 6. Page Status

"Built in app": yes = the route exists in the app today; partly = the route exists but only some sections; planned = not built yet. Planned pages are designed **only when the developer asks**.

| Screen | Route | Built in app | Design status | Output folder | Notes |
|---|---|---|---|---|---|
| Design System | — | yes (tokens and 14 components) | Partly implemented v2.1 (T-433, T-436, T-437, T-434; T-435 open) | `docs/design/design-system/v2.1/` | First gate (§1.2). v1.1 (`docs/design/design-system/v1.1/`, TASKS T-423 – T-425; v1.0 replaced by v1.1) was built before; TASKS T-434 replaced its component looks. v2.0 (`docs/design/design-system/v2.0/`) is the earlier draft that v2.1 supersedes. v2.1 goes into the app in this order: TASKS T-433 (tokens, done), T-436 (fonts and type scale, done), T-437 (theme switch, done), T-434 (component looks, done) and T-435 (form structure) (MEMORY D-294, D-297, D-298, D-299, D-304) |
| Site header | every page | yes | Approved v2.0 | `docs/design/site-header/v2.0/` | App name, Logout (logged in), language switch, theme switch; button order Logout → language switch (MEMORY D-249) → theme switch (TASKS T-437, MEMORY D-299). Built today: v1.1 (same as v1.0 in code, `docs/design/site-header/v1.1/`, on Design System v1.1); where it differs from the code, the built rules of §5 apply. The theme switch is built (TASKS T-437, outline sm until T-434); T-434 builds the 64 px height and the header controls; the v2.0 design with the logo mark comes in TASKS T-439 (MEMORY D-303). The sidebar app shell of SCREENS §2.1 is planned |
| Logo | every page, app icons | planned | Approved v1.0 | `docs/design/logo/v1.0/` | Mark, app icons and favicon, with the `svg/` and `png/` files of `spec.md` §6 (§8.5). Favicon and app icons in TASKS T-438, the mark in the header in T-439; the app uses generated placeholder icons until then. Its `design.html` uses a smaller Google Fonts link (Geist, Geist Mono, Instrument Serif), named in its `spec.md` §7. `docs/design/logo/concepts/` (explorations) is not in the repository (MEMORY D-303) |
| S-03 Login | `/login` | yes | Approved v2.0 | `docs/design/S-03/v2.0/` | With the auth page shared by S-04 to S-06. Built today: v1.0 (`docs/design/S-03/v1.0/`, TASKS T-430, MEMORY D-290) on Design System v1.1 and site header v1.1. v2.0 in TASKS T-440. Not in v2.0: the 2FA step, built design-independent from Design System v1.1 parts (T-108, MEMORY D-292); its look needs a later version. Bengali 13 px texts stay at 13/21 px in the app, not 13/18 px as in `design.html` (§5, MEMORY D-303) |
| S-04 Register | `/register` | yes | Approved v2.0 | `docs/design/S-04/v2.0/` | On the auth page of S-03 v2.0. Built today: v1.0 (`docs/design/S-04/v1.0/`, TASKS T-431, MEMORY D-291) on Design System v1.1 and site header v1.1. v2.0 in TASKS T-441. Bengali 13 px texts stay at 13/21 px (§5, MEMORY D-303) |
| S-05 Verification code | `/verify-code` | yes | Approved v1.0 | `docs/design/S-05/v1.0/` | On the auth page of S-03 v2.0; in TASKS T-442. Not in v1.0: the reactivation mode (planned). Bengali 13 px texts stay at 13/21 px (§5). `spec.md` §5 gives no contrast number for `--muted-foreground` on the neutral note (MEMORY D-303) |
| S-06 Reset password | `/reset-password` | yes | Approved v1.0 | `docs/design/S-06/v1.0/` | Three steps on one route, on the auth page of S-03 v2.0; in TASKS T-443. Bengali 13 px texts stay at 13/21 px (§5, MEMORY D-303) |
| S-08 Complete profile | `/complete-profile` | yes | Approved v1.0 | `docs/design/S-08/v1.0/` | In TASKS T-444. Trial message planned (K-66) |
| S-09 Home | `/dashboard` | partly | Approved v2.0 | `docs/design/S-09/v2.0/` | Only the built part: title, profile link (as a link card) and the account check; cards planned, incl. "My authorities": design only when the developer asks. In TASKS T-445. v1.0 was a draft on Design System v1.1, never approved, and is not in the repository (MEMORY D-303) |
| S-13 Profile | `/profile` | partly | Approved v2.1 | `docs/design/S-13/v2.1/` | Account and personal data built; section navigation, security, my data, delete account planned. v2.1 (a fix of v2.0, `docs/design/S-13/v2.0/`) is the version to build, in TASKS T-446. v1.0 was a draft, never approved, and is not in the repository; its `spec.md` (Design System v1.1, Tailwind script only) and its `design.html` (v2.1 Google Fonts link, with `screens.html`) do not match (MEMORY D-303) |
| S-25 Not found | any unknown URL | partly | Approved v2.0 | `docs/design/S-25/v2.0/` | 404 built; general error and offline banner planned. In TASKS T-447; that task proposes how `notFound.title` is split for the accent word (`spec.md` §4). v1.0 was a draft, never approved, and is not in the repository (MEMORY D-303) |
| S-01 Landing page | `/` | planned | planned: design only when the developer asks | `docs/design/S-01/` | `/` is an empty placeholder today |
| S-02 Legal pages | `/legal/impressum`, `/legal/datenschutz`, `/legal/agb` | planned | planned: design only when the developer asks | `docs/design/S-02/` | Language open (SC-O5) |
| S-07 Reactivate account | `/reactivate` | planned | planned: design only when the developer asks | `docs/design/S-07/` | |
| S-10 Upload letter | `/upload` | planned | planned: design only when the developer asks | `docs/design/S-10/` | Phone camera |
| S-11 Letter history | `/letters` | planned | planned: design only when the developer asks | `docs/design/S-11/` | |
| S-12 Letter detail | `/letters/[id]` | planned | planned: design only when the developer asks | `docs/design/S-12/` | Tabs; S-12a header box, translation, letter chat; S-12b reply; S-12c original pages |
| S-14 Reminder settings | `/notifications` | planned | planned: design only when the developer asks | `docs/design/S-14/` | |
| S-15 Subscription | `/subscription` | planned | planned: design only when the developer asks | `docs/design/S-15/` | |
| S-16 Admin access gate | `/admin` | partly | planned: design only when the developer asks | `docs/design/S-16/` | Admin layout, access check and admin navigation built design-independent from Design System v1.1 parts (T-117, MEMORY D-293); the 2FA gate (2FA setup page with the S-13 2FA settings, "Log in again" after 8 hours) built the same way (T-118, MEMORY D-300); its look is still to come and needs a design on Design System v2.1 |
| S-17 Authorities | `/admin/authorities` | yes | planned: design only when the developer asks | `docs/design/S-17/` | Built design-independent from Design System v1.1 parts (T-119, MEMORY D-301): a card list in place of the table, a form on the page in place of the Sheet, a Checkbox in place of the Switch, and one input per other name in place of the tag input; Switch, Sheet, tag input and table come with the S-17 design on Design System v2.1 |
| S-18 Knowledge sources | `/admin/sources` | planned | planned: design only when the developer asks | `docs/design/S-18/` | |
| S-19 Plans | `/admin/plans` | planned | planned: design only when the developer asks | `docs/design/S-19/` | |
| S-20 Usage | `/admin/usage` | planned | planned: design only when the developer asks | `docs/design/S-20/` | |
| S-21 Users | `/admin/users` | planned | planned: design only when the developer asks | `docs/design/S-21/` | |
| S-22 Billing | `/admin/billing` | planned | planned: design only when the developer asks | `docs/design/S-22/` | |
| S-23 MCP access tokens | `/admin/mcp-tokens` | planned | planned: design only when the developer asks | `docs/design/S-23/` | |
| S-24 Audit log | `/admin/audit-log` | planned | planned: design only when the developer asks | `docs/design/S-24/` | |
| S-26 Account deleted | `/account-deleted` | planned | planned: design only when the developer asks | `docs/design/S-26/` | |

Design status values: Not started · In design · Approved vX.Y · Partly implemented vX.Y (task ids) · Implemented vX.Y.

All page designs of v1.x need a new version on Design System v2.1 (`spec.md` §7, MEMORY D-294). Until then, the built pages keep their v1.x look.

## 7. Built Screens: States, Components and Texts

Texts are given as `key`: English / Bengali. `{name}` is a value the app fills in. Error texts come from the group `errors.<code>`; the codes each page can show are named.
Example data for designs: Rahim Uddin, born 14.05.1990, rahim@example.com, customer number C-000123, Musterstraße 1, 60311 Frankfurt am Main.

### 7.1 Every page: site header

- **Components:** app name (word mark, `lang="de"`), Logout button (ghost with the `log-out` icon, only while logged in; below 640 px only the icon in a square button, 32 px with a mouse and 44 px on touch, with the label as its accessible name, so the app name is never cut (TASKS T-437, MEMORY D-299)), language switch (outline button with 10 px corners (`--radius-button`), a round flag, short code and chevron; while saving it stays enabled, with a `--border` border, `--muted-foreground` text and a spinner in place of the chevron; a menu with flag, language name in its own language and a check mark). Built today, with the theme switch after the language switch (TASKS T-437, MEMORY D-299). The 64 px header and the v2.1 header controls are built (TASKS T-434, MEMORY D-304): the language and theme triggers are 32 px with a 1 px `--border-strong` border, Log out is a 32 px ghost button, all 44 px on touch, and a menu opens with the focus on its checked item. The site header v2.0 design comes in TASKS T-439.
- **States:** logged out (no Logout) · logged in · menu open · language saving (busy, enabled, muted look) · logout failed (`logout.errorText` in a compact error alert under the header, aligned right inside the 1280 px content; `role="alert"`, the focus does not move).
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

### 7.2 Auth frame (S-03 to S-06)

- **Layout:** one floating card (`--shadow-float`), the legal links centred under it. Below 1024 px the card is at most 400 px wide, with the MidnightPanel info panel as a band above the form (tagline 17 / 26 px, Bengali 17 / 28 px, the three points numbered 01–03 in one wrapping row, 14 px). From 1024 px the card is 760 px wide (800 px from 1280 px), with the panel as a 320 px (360 px) column on the left (tagline 24 / 36 px, Bengali 24 / 39 px, points 16 px with 20 px numbers). Form padding 24 / 32 / 40 px. While the login is checked, only the centred loading text shows (MEMORY D-290). Built today; Design System v2.1 changes it in TASKS T-435: the form title becomes the page `h1` and the tagline a paragraph (`spec.md` §3.5). The v2.1 auth layout without the info panel (`spec.md` §3.3, §5.6) comes with the S-03 design on v2.1. Until then the info panel is always dark navy, in both themes: it uses the v2.1 dark tokens (`--background` `#0E1530`, text in `--foreground` and `--muted-foreground`, numbers and orbit rings in `--accent-text`) in place of the retired `--midnight` and `--glow` (TASKS T-433, MEMORY D-297).
- **Texts:**
  - `authLayout.tagline`: Help with official letters, in Bengali. / সরকারি চিঠি বুঝতে সাহায্য, বাংলায়।
  - `authLayout.pointBengaliHelp`: Explanation in Bengali / বাংলায় ব্যাখ্যা
  - `authLayout.pointPrivacy`: Admin never sees your letters / অ্যাডমিন কখনো আপনার চিঠি দেখে না
  - `authLayout.pointEuData`: Data stays in the EU / ডেটা ইইউ-তেই থাকে
  - `authLayout.footerNavigationLabel` (screen reader): Legal pages / আইনি পাতা
  - `authLayout.footerImpressum`, `footerDatenschutz`, `footerAgb`: Impressum, Datenschutz, AGB (German in both)

### 7.3 Forms: shared states and texts

Every form below has these states: empty · filled · field error (red border, message under the field) · error summary at the top after a failed submit (title and one link per field, takes the focus) · submitting (button with spinner, text kept, disabled) · general error alert (error style, title and text).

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
- Often shown error codes: `errors.rate_limited`, `errors.network_error`, `errors.service_unavailable`, `errors.fallback`.

### 7.4 S-03 Login — `/login`

- **Components:** Input (email, password with show/hide icon button), Button (primary "Log in"), Alert (error, info, success), links.
- **Fields (order):** email, password.
- **States:** checking the login (only the loading text `loggedInUserRedirect.loadingText` with a spinner, no frame) · form · shared form states (§7.3) · wrong login (one general message) · session ended (info, takes the focus) · password changed (success, takes the focus) · account deleted (info with a reactivate link, takes the focus).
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

### 7.5 S-04 Register — `/register`

- **Components:** Input, Label, Checkbox (20 px box, 44 px click area), a native expandable block for the full disclaimer, Button, Alert, links.
- **Fields (order, checked in the code):** email; first name and last name (one row from 768 px); date of birth with hint; password with hint and show/hide; consent "disclaimer" with the expandable full text below it; consent "privacy" with a link below it (new tab). A hint sits between the label and the input (built today; Design System v2.1 changes it in TASKS T-435: the hint moves under the input, `aria-describedby` stays, and the shared row uses CSS subgrid).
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
  - `registration.disclaimerSupportingTool`, `disclaimerNotLegalAdvice`, `disclaimerCheckInformation`, `disclaimerUserDecides`, `disclaimerContactHelp`: five sentences of the full disclaimer (the longest texts of the page; see the message files)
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
- **Built rules:** the date of birth field has no `inputmode` and no `autocomplete` (a numeric keypad often has no "." key); the privacy link keeps `rel="noopener noreferrer"`; "Reactivate account" is a link to `/reactivate`, styled as a secondary button at size sm, with the padding of that size; each checkbox is a native button that carries the field id, so an error summary link moves the focus to it; the disclaimer summary is 44 px high on touch screens; inside the two account alerts the text and the links keep the alert's own spacing (MEMORY D-291).

### 7.6 S-05 Verification code — `/verify-code`

- **Components:** Input (code: numeric, 6 digits), Input (email, only when needed), Button (primary "Confirm email", secondary "Send code again"), Alert.
- **States:** email known ("We sent a code to …") · email unknown (email field above the code) · shared form states (§7.3) · success (the form goes away; only the title and the success alert with the login link stay; the alert takes the focus) · resend notice (neutral) · resend waiting (button disabled, seconds shown for 60 s).
- **Texts:**
  - `verificationCode.title`: Confirm your email / আপনার ইমেইল নিশ্চিত করুন
  - `verificationCode.sentToText`: We sent a code to {email}. / আমরা {email} ঠিকানায় একটি কোড পাঠিয়েছি।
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

### 7.7 S-06 Reset password — `/reset-password`

- **Components:** Input, Button, Alert, link.
- **States:** start (only the title, a moment) · request form (the `requestText` sentence, the email field, the button, then the "Back to login" link) · request sent (info, replaces the sentence and the form, takes the focus; the "Back to login" link stays below it) · checking the link (text only) · link does not work (error, then the request form) · new password form (the h1 changes to `passwordReset.newPasswordTitle`; new password with the hint `passwordReset.passwordHint`, then the repeat, each with show/hide) · time is up (then the request form) · shared form states (§7.3).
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
  - `passwordReset.showNewPassword`, `hideNewPassword`, `showRepeatedPassword`, `hideRepeatedPassword`: screen reader names of the show/hide buttons
  - `passwordReset.newPasswordSubmit`: Save new password / নতুন পাসওয়ার্ড সংরক্ষণ করুন
  - `passwordReset.apiErrorTitle`: That did not work / কাজটি হয়নি
  - `passwordReset.backToLoginLink`: Back to login / লগইনে ফিরে যান

### 7.8 User pages: shared states

Every user page first shows the account check: loading (`userRouteGuard.loadingText`) or an error alert with a "Try again" button. A read-only account is not shown on the built pages yet (it comes with the subscription pages).

- `userRouteGuard.loadingText`: Loading your account … / আপনার অ্যাকাউন্ট লোড হচ্ছে …
- `userRouteGuard.errorTitle`: Your account could not be loaded / আপনার অ্যাকাউন্ট লোড করা যায়নি
- `userRouteGuard.retryButton`: Try again / আবার চেষ্টা করুন

### 7.9 S-08 Complete profile — `/complete-profile`

- **Components:** Card (max 640 px), Input (`lang="de"`), Label, Button, Alert.
- **Fields (order):** name and date of birth as read-only text; street and number; postal code (with hint) and city (one row from 768 px, widths 1 : 2). Built today; Design System v2.1 changes it in TASKS T-435: the hint moves under the input and the shared row uses CSS subgrid.
- **States:** account check (§7.8) · form · shared form states (§7.3). After saving, the app opens Home; there is no success view.
- **Texts:**
  - `completeProfile.title`: Complete your profile / আপনার প্রোফাইল সম্পূর্ণ করুন
  - `completeProfile.introText`: Your reply letters need your address. Your free trial starts after this step. / উত্তরের চিঠিতে আপনার ঠিকানা লাগবে। এই ধাপের পরে আপনার ফ্রি ট্রায়াল শুরু হবে।
  - `completeProfile.identityText`: Name: {firstName} {lastName} · born {dateOfBirth} / নাম: {firstName} {lastName} · জন্ম তারিখ: {dateOfBirth}
  - `completeProfile.addressLineLabel`: Street and number / রাস্তা ও বাড়ির নম্বর (Straße und Hausnummer)
  - `completeProfile.postalCodeLabel`: Postal code / পোস্ট কোড (Postleitzahl)
  - `completeProfile.postalCodeHint`: 5 digits, for example 60311 / ৫ সংখ্যা, যেমন 60311
  - `completeProfile.cityLabel`: City / শহর (Ort)
  - `completeProfile.submit`: Save address / ঠিকানা সংরক্ষণ করুন
  - `completeProfile.apiErrorTitle`: Address not saved / ঠিকানা সংরক্ষণ হয়নি

### 7.10 S-09 Home — `/dashboard` (partly built)

- **Today:** account check (§7.8), the title, and a plain link to the profile (until the navigation exists).
- **Texts:** `dashboard.title`: Home / হোম · `dashboard.profileLink`: Profile / প্রোফাইল
- The cards of SCREENS S-09 are planned; design them only when the developer asks.

### 7.11 S-13 Profile — `/profile` (partly built)

- **Components:** two Cards in one column (max 640 px), each with an h2; Input, Label, Button (outline "Edit personal data", primary "Save changes", outline "Cancel"), Alert, status text.
- **Account card:** a list of label and value: customer number with hint; email (read-only) with hint.
- **Personal data card, read view:** the title and one sentence, then a list of label and value: name, date of birth (DD.MM.YYYY), address in one line (`lang="de"`); button "Edit personal data".
- **Personal data card, edit form (order, checked in the code):** first name; last name; date of birth with the registration hint; street and number; postal code (with hint) and city (one row from 768 px, widths 1 : 2; built today, Design System v2.1 changes the hints and the shared row in TASKS T-435). The fields start with the saved values; the address fields have `lang="de"`. Save and Cancel are stacked on phones and side by side from 768 px. When the form opens, the focus goes to first name.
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
  - `profile.nameLabel`: Name / নাম
  - `profile.addressLabel`: Address / ঠিকানা
  - `profile.editButton`: Edit personal data / ব্যক্তিগত তথ্য পরিবর্তন করুন
  - `profile.saveButton`: Save changes / পরিবর্তন সংরক্ষণ করুন
  - `profile.cancelButton`: Cancel / বাতিল করুন
  - `profile.savedText`: Your personal data is saved. / আপনার ব্যক্তিগত তথ্য সংরক্ষণ হয়েছে।
  - `profile.noChangesText`: Nothing was changed. / কিছুই পরিবর্তন করা হয়নি।
  - `profile.apiErrorTitle`: Changes not saved / পরিবর্তন সংরক্ষণ হয়নি
  - `profile.possibleExistingAccountText`: These details match another account, so they were not saved. Please check your name and date of birth. / এই তথ্য অন্য একটি অ্যাকাউন্টের সাথে মিলে যায়, তাই সংরক্ষণ হয়নি। অনুগ্রহ করে আপনার নাম ও জন্ম তারিখ দেখে নিন।
  - The field labels and hints come from the `registration` and `completeProfile` groups (§7.5, §7.9).

### 7.12 S-25 Not found (404)

- **Components:** heading, one sentence, a link styled as the primary button.
- **Texts:**
  - `notFound.title`: Page not found / পাতাটি খুঁজে পাওয়া যায়নি
  - `notFound.text`: This page does not exist or was moved. Check the address, or go to the start page. / এই পাতাটি নেই বা সরিয়ে নেওয়া হয়েছে। ঠিকানাটি দেখে নিন, অথবা শুরুর পাতায় যান।
  - `notFound.startPageLink`: Go to the start page / শুরুর পাতায় যান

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

1. **Order:** the Design System first (tokens into `app/globals.css`, then the components in `components/ui/`), then the pages in the order of §6, one page per task.
2. **Inputs:** the approved folder only. The task reads `design.html` and `spec.md`.
3. **Limits:** the task follows §5. Anything in the design that breaks §5 stops the task and goes back to the developer.
4. **Checks:** all repository checks pass (lint, type check, tests with full coverage, build), and every changed text exists in both message files.
5. **Hand QA** at four widths: 1440, 1024, 768 and 375 px (UI_DESIGN §7.1), in English and in Bengali, in the light and the dark theme, with the keyboard, at 200 % zoom, and with "reduce motion" on. The developer compares the app with `design.html` in the browser at each of the four widths.
6. **Status:** after the merge, the row in §6 changes to "Implemented vX.Y".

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
