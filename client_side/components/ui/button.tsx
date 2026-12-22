import { Button as ButtonPrimitive } from "@base-ui/react/button";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/class-name-merge";
import { LoaderCircle } from "lucide-react";

// The grey fill of a disabled filled button that is not loading: --muted,
// no gradient and no glow (Design System v2.2 spec.md §3.4). Each variant
// adds its text colour. A loading button keeps its colour (aria-busy), so
// it does not flash grey.
const greyLookWhenDisabledClasses = [
  "data-disabled:not-aria-busy:bg-none",
  "data-disabled:not-aria-busy:bg-muted",
  "data-disabled:not-aria-busy:shadow-none",
];

/**
 * Tailwind classes for each button variant and size (UI_DESIGN §9.2,
 * Design System v2.1 spec.md §3.4, §3.5). Also used to style a link
 * (`<a>`) like a button.
 */
const buttonVariants = cva(
  [
    // Shared look. There is no "outline-none", so the global focus ring
    // from app/globals.css stays visible (UI_DESIGN §12). The text may
    // wrap, so a long Bengali label is never cut (DESIGN_HANDOFF §3.6).
    // The text is the button token, 15px with weight 400 (spec.md §5.3).
    // A pressed button scales to 0.98, never with "reduce motion"
    // (UI_DESIGN §13).
    "group/button inline-flex max-w-full shrink-0 items-center",
    "justify-center gap-2 rounded-button border border-transparent",
    "bg-clip-padding text-center text-button select-none",
    "transition-[color,background-color,box-shadow,translate,scale]",
    "duration-(--duration-fast) ease-enter active:scale-[0.98]",
    "motion-reduce:transition-none motion-reduce:active:scale-100",
    "data-disabled:pointer-events-none [&_svg]:pointer-events-none",
    "[&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-[15px]",
  ],
  {
    variants: {
      // Colours come only from our tokens (UI_DESIGN §3.2).
      // At most one "default" (primary) button per view (UI_DESIGN §3.3).
      variant: {
        // A gradient from --primary-highlight to --primary with a glow;
        // hover lifts it 1px (not with "reduce motion"), pressed it turns
        // flat --primary; loading dims it to 85 % (spec.md §3.4,
        // design.html).
        default: [
          "bg-primary bg-linear-to-b/srgb from-primary-highlight to-primary",
          "text-primary-foreground",
          "shadow-[inset_0_1px_0_rgb(255_255_255/0.35),0_6px_20px_-6px_color-mix(in_srgb,var(--primary)_70%,transparent)]",
          "hover:-translate-y-px",
          "hover:shadow-[inset_0_1px_0_rgb(255_255_255/0.35),0_10px_28px_-8px_color-mix(in_srgb,var(--primary)_90%,transparent)]",
          "active:translate-y-0 active:bg-none active:bg-primary",
          "motion-reduce:hover:translate-y-0 aria-busy:opacity-85",
          ...greyLookWhenDisabledClasses,
          // spec.md §3.4: the disabled primary text is --subtle-foreground.
          "data-disabled:not-aria-busy:text-subtle-foreground",
        ],
        // --primary at 14 %, hover 22 %, pressed 30 % (scale .98 from the
        // shared classes); disabled --muted with --disabled-foreground
        // (Design System v2.2 spec.md §3.4, §3.6).
        secondary: [
          "bg-secondary text-secondary-foreground hover:bg-secondary-strong",
          "active:bg-secondary-pressed",
          ...greyLookWhenDisabledClasses,
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
        // Outline, ghost and destructive buttons keep their background and
        // border when disabled; only the text turns grey (design.html).
        outline: [
          "border-border-strong bg-transparent text-foreground",
          "hover:bg-card-glass active:bg-foreground/10 aria-expanded:bg-accent",
          "data-disabled:not-aria-busy:text-subtle-foreground",
        ],
        // spec.md §3.6 item 3: hover --accent, pressed --foreground at 10 %
        // (scale .98 from the shared classes), disabled
        // --disabled-foreground without a fill.
        ghost: [
          "text-foreground hover:bg-accent hover:text-accent-foreground",
          "active:bg-foreground/10 active:text-accent-foreground",
          "aria-expanded:bg-accent",
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
        // The outline look in the destructive colour with a 40 % border;
        // hover and pressed as the outline button, whose class design.html
        // uses for it. The focus ring is the shared --ring (spec.md §3.2).
        destructive: [
          "border-destructive/40 bg-transparent text-destructive",
          "hover:bg-card-glass active:bg-foreground/10",
          "data-disabled:not-aria-busy:text-subtle-foreground",
        ],
        // The last step of an action that removes something: filled in the
        // destructive colour with the page colour as text; the button that
        // opens such a step stays "outline" (S-13 v2.3 design.html
        // `btn-destructive`). While loading it keeps its colour.
        "destructive-filled": [
          "bg-destructive text-background hover:bg-destructive-hover",
          "active:bg-destructive-pressed",
          ...greyLookWhenDisabledClasses,
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
        // A link is always underlined and does not scale when pressed; on
        // hover the underline turns full in the link colour (spec.md §3.6
        // item 4).
        link: [
          "text-accent-text underline decoration-accent-text/40",
          "underline-offset-3 hover:decoration-current active:scale-100",
          "active:text-primary-highlight focus-visible:rounded-[4px]",
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
      },
      // spec.md §3.5: default 36px, sm 32px, icon 36 × 36px, lg 44px (the
      // full-width main button on auth pages); all 44px on touch screens
      // (UI_DESIGN §12). The height is a minimum, so wrapped text fits; the
      // 4px block padding keeps a Bengali line (24px, at sm 21px) inside.
      size: {
        default: [
          "min-h-9 px-4 py-1 pointer-coarse:min-h-11",
          "has-data-[icon=inline-end]:pr-3 has-data-[icon=inline-start]:pl-3",
        ],
        // 13px text; a Bengali line of 21px keeps the line height at 1.6
        // or more (DESIGN_HANDOFF §5).
        sm: [
          "min-h-8 px-3 py-1 text-[13px] leading-5 font-normal",
          "[&:lang(bn)]:leading-[21px] pointer-coarse:min-h-11",
          "[&_svg:not([class*='size-'])]:size-3.5",
        ],
        icon: [
          "size-9 pointer-coarse:size-11",
          "[&_svg:not([class*='size-'])]:size-4",
        ],
        lg: "min-h-11 px-5 py-2",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

/**
 * Props of {@link Button}: all Base UI button props, the variant and size,
 * and `isLoading`.
 */
export type ButtonProps = ButtonPrimitive.Props &
  VariantProps<typeof buttonVariants> & {
    /** Shows a spinner, keeps the text and blocks more clicks. */
    isLoading?: boolean;
  };

/**
 * A button with our colours, sizes and a loading state.
 *
 * The text comes from the caller (message files, RULES §5).
 * An icon-only button (size "icon") has no visible text, so it must get
 * an `aria-label` from the message files (UI_DESIGN §8).
 *
 * @param props - See {@link ButtonProps}.
 * @returns The button element.
 */
function Button({
  className,
  variant = "default",
  size = "default",
  isLoading = false,
  disabled = false,
  children,
  ...props
}: ButtonProps) {
  // While loading, the button is disabled, so a form cannot be sent twice
  // (UI_DESIGN §11). It stays focusable, so keyboard focus is not lost.
  return (
    <ButtonPrimitive
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      disabled={disabled || isLoading}
      focusableWhenDisabled={isLoading}
      aria-busy={isLoading || undefined}
      {...props}
    >
      {children}
      {/* The spinner sits after the text, which stays readable. It is
          only decoration and stands still with "reduce motion". */}
      {isLoading && (
        <LoaderCircle
          aria-hidden="true"
          className="animate-spin motion-reduce:animate-none"
        />
      )}
    </ButtonPrimitive>
  );
}

/**
 * Tailwind classes of a plain text link (Design System v2.2 spec.md §3.4,
 * §3.6 item 4 "Link"): --accent-text, underlined at 40 % with a 3px
 * offset, the full underline in the link colour on hover and
 * --primary-highlight when pressed. Without them a link only inherits the
 * text colour (Tailwind preflight). The global focus ring of
 * app/globals.css stays.
 */
const linkClassName = [
  "text-accent-text underline decoration-accent-text/40 underline-offset-3",
  "hover:decoration-current active:text-primary-highlight",
].join(" ");

export { Button, buttonVariants, linkClassName };
