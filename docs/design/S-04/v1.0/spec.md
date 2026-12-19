# S-04 Register — spec

## 1. Version

| Item | Value |
|---|---|
| Title | Behördenbrief Assistant · S-04 Register (`/register`) |
| Version | S-04 v1.0 |
| Design System version | design-system v1.1 |
| Site header | site-header v1.1 (logged out: language switch only) |
| Auth frame | the auth frame of S-03 v1.0 (`docs/design/S-03/v1.0/spec.md` §3.1), unchanged |
| Based on | DESIGN_HANDOFF.md 0.9, §5, §7.2, §7.3, §7.5 |
| Date | 19.12.2026 (approved by the developer) |

## 2. Source artifact

- Canvas: "Behördenbrief Assistant – Visual directions", https://claude.ai/artifact/RhUSxnLaaJ8JKq2ibJXcfg
- Page "S-04 Register": artboards *S-04 Register · 1440 px*, *1024 px*, *768 px*, *375 px* and *S-04 Register · all states*.

## 3. Layout and focus behaviour

### 3.1 Auth frame

As S-03 v1.0 §3.1 (card widths, info panel as a column from 1024 px and as a band below, legal links under the card). The card height follows the form, so on desktop the info panel grows with the longer register form.

### 3.2 Register form

- Order (handoff §7.5): `registration.title` (h1, `text-h1`) → alert or error summary (when shown) → email → first name and last name (one row from 768 px, two equal columns, 16 px gap; own rows on phones) → date of birth with hint → password with hint and show/hide → disclaimer checkbox with the "Read the disclaimer" block under it → privacy checkbox with the privacy link under it → "Create account" button (full width, `arrow-right`) → "Already have an account? Log in".
- 16 px between blocks; label → hint → field 6 px; the two checkboxes 8 px apart.
- **Hint:** between label and input, 14 / 20 px, `--muted-foreground`; the input names it with `aria-describedby` (with the error id after it when there is an error).
- **Inputs:** Design System v1.1 (40 px mouse, 44 px touch). Email `autocomplete="email"`, names `given-name` / `family-name`, date of birth `bday` and `inputmode="numeric"`, password `new-password`.
- **Checkbox** (shadcn Checkbox on Base UI): 20 px box, `--radius-checkbox`, 1.5 px `--input` border; checked: `--primary` fill with a white `check` (14 px); error: 2 px `--destructive` border. Click area 44 × 44 px (a transparent area of 12 px around the box) and the label is clickable. Label 14 / 22 px, 12 px right of the box. The field error sits under the label, indented 32 px.
- **Disclaimer block:** native `<details>`/`<summary>`, indented 32 px. Summary: `chevron-right` 16 px (turns 90° when open, 200 ms, none with reduce motion) and `registration.disclaimerToggle`, 14 px, 500, `--primary`. Open: a `--muted` box (`--radius-alert`, 12 × 14 px padding), the five `registration.disclaimer*` sentences as paragraphs, 14 / 22 px, `--foreground`. `design.html` shows the sentences by their keys; the real texts come from the message files.
- **Privacy link:** under the label, indented 32 px, `target="_blank" rel="noopener"`, with `external-link` (14 px) after the text.
- **Submitting:** button disabled, `aria-busy="true"`, text kept, `loader-circle` **after** the text (handoff §5 built rule).
- **Checking the login:** only the text `loggedInUserRedirect.loadingText` and a spinner, without the card. The design puts the spinner after the text; this element is shared with S-03 — if the built element already differs, keep the built one.
- **Possible existing account:** info alert, title, text, then two links "Log in" and "Reset password" (14 px, 500, `--info`, underlined, 16 px apart, wrapping).
- **Deleted account exists:** info alert, title, text, then a secondary button size sm (36 px mouse, 44 px touch) "Reactivate account".
- **General error:** error alert with `registration.apiErrorTitle` and the text of `errors.<code>` (§7.3 codes: `rate_limited`, `network_error`, `service_unavailable`, `fallback`).

### 3.3 Focus

- Page order: site header (language switch) → form fields in reading order (email, first name, last name, date of birth, password, show/hide, disclaimer checkbox, disclaimer summary, privacy checkbox, privacy link, submit, log-in link) → legal links.
- After a failed submit the error summary takes the focus; each of its links moves the focus to its field (or checkbox).
- "You may already have an account" and "A deleted account exists": the alert takes the focus.
- General error: as today; this design does not change which element takes the focus.
- Opening the disclaimer keeps the focus on the summary.
- Focus look as Design System v1.1 (inputs: 2 px `--ring` border and `--focus-halo`; checkboxes, links, buttons, summary: 2 px `--ring` ring with 2 px offset).

## 4. New text keys

None. The page uses only the keys of handoff §7.2, §7.3 and §7.5.

## 5. Changed or new tokens

None compared with Design System v1.1.

## 6. Tailwind browser script

`https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.3.5`. It is the only external request in `design.html`. Fonts are not loaded: install Noto Sans and Noto Sans Bengali to compare with the app.

## 7. Changes from the previous version

None: this is the first version.
