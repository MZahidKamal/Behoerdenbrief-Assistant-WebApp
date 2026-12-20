import { createCn } from "cn/config";

/**
 * Join class names and resolve Tailwind conflicts: a later class of the
 * same group replaces an earlier one (for example "rounded-full" after
 * "rounded-button").
 *
 * The `cn` package only knows the Tailwind default scales. Without this
 * config it keeps two radius classes side by side, and it drops our own
 * font sizes ("text-small") next to a text colour, because it reads them
 * as colours. So it learns the own Design System v2.1 tokens of
 * app/globals.css (spec.md §5.3 to §5.6). Every component imports `cn`
 * from here, never from the package (ESLint no-restricted-imports).
 */
export const cn = createCn({
  extend: {
    theme: {
      // rounded-checkbox, rounded-button, … (spec.md §5.4).
      radius: [
        "checkbox",
        "button",
        "input",
        "menu-item",
        "chip",
        "alert",
        "card",
        "pill",
      ],
      // shadow-menu, shadow-float (spec.md §5.6).
      shadow: ["menu", "float"],
      // text-display, …, text-eyebrow: font sizes (spec.md §5.3).
      text: [
        "display",
        "h1",
        "h2",
        "h3",
        "lead",
        "body",
        "small",
        "caption",
        "button",
        "eyebrow",
      ],
    },
  },
});
