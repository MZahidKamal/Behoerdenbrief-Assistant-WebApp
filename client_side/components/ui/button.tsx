import { Button as ButtonPrimitive } from "@base-ui/react/button";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/class-name-merge";
import { LoaderCircle } from "lucide-react";

// The grey look of a disabled button that is not loading. A loading
// button keeps its colour (aria-busy), so it does not flash grey.
const greyLookWhenDisabledClasses = [
  "data-disabled:not-aria-busy:bg-muted",
  "data-disabled:not-aria-busy:text-disabled-foreground",
];

/**
 * Tailwind classes for each button variant and size (UI_DESIGN §9.2,
 * Design System v1.1). Also used to style a link (`<a>`) like a button.
 */
const buttonVariants = cva(
  [
    // Shared look. There is no "outline-none", so the global focus ring
    // from app/globals.css stays visible (UI_DESIGN §12). The text may
    // wrap, so a long Bengali label is never cut (DESIGN_HANDOFF §3.6).
    // A pressed button scales to 0.98, never with "reduce motion"
    // (UI_DESIGN §13).
    "group/button inline-flex max-w-full shrink-0 items-center",
    "justify-center gap-2 rounded-button border border-transparent",
    "bg-clip-padding text-center text-sm font-medium select-none",
    "transition-[color,background-color,transform]",
    "duration-(--duration-fast) ease-enter active:scale-[0.98]",
    "motion-reduce:transition-none motion-reduce:active:scale-100",
    "data-disabled:pointer-events-none [&_svg]:pointer-events-none",
    "[&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-[18px]",
  ],
  {
    variants: {
      // Colours come only from our tokens (UI_DESIGN §3.2). Each variant
      // has a hover and a pressed colour (Design System v1.1).
      // At most one "default" (primary) button per view (UI_DESIGN §3.3).
      variant: {
        default: [
          "bg-primary text-primary-foreground hover:bg-primary-hover",
          "active:bg-primary-pressed",
          ...greyLookWhenDisabledClasses,
        ],
        secondary: [
          "bg-secondary text-secondary-foreground hover:bg-secondary-strong",
          "active:bg-secondary-pressed",
          ...greyLookWhenDisabledClasses,
        ],
        // Outline and ghost buttons keep their background when disabled;
        // only the text (and the outline border) turns grey.
        outline: [
          "border-input bg-card text-foreground hover:bg-accent",
          "active:bg-secondary-strong aria-expanded:bg-accent",
          "data-disabled:not-aria-busy:border-border",
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
        ghost: [
          "text-foreground hover:bg-accent hover:text-accent-foreground",
          "active:bg-secondary-strong active:text-accent-foreground",
          "aria-expanded:bg-accent",
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
        // The destructive focus ring uses its own colour (spec.md §3).
        destructive: [
          "bg-destructive text-primary-foreground hover:bg-destructive-hover",
          "active:bg-destructive-pressed focus-visible:outline-destructive",
          ...greyLookWhenDisabledClasses,
        ],
        // A link is always underlined and does not scale when pressed.
        link: [
          "text-primary underline underline-offset-2 hover:text-primary-hover",
          "hover:decoration-2 active:scale-100 active:text-primary-pressed",
          "focus-visible:rounded-[4px]",
          "data-disabled:not-aria-busy:text-disabled-foreground",
        ],
      },
      // 40px with a mouse, 44px on touch screens (spec.md §5.7,
      // UI_DESIGN §12). The height is a minimum, so wrapped text fits.
      size: {
        default: [
          "min-h-10 px-4 py-2 pointer-coarse:min-h-11",
          "has-data-[icon=inline-end]:pr-3 has-data-[icon=inline-start]:pl-3",
        ],
        sm: [
          "min-h-9 px-3 py-1.5 pointer-coarse:min-h-11",
          "[&_svg:not([class*='size-'])]:size-4",
        ],
        icon: "size-10 pointer-coarse:size-11",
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
 * Tailwind classes of a plain text link (S-03 and S-04 design.html): the
 * primary colour, underlined with a 2px offset, darker on hover and when
 * pressed. Without them a link only inherits the text colour (Tailwind
 * preflight). The global focus ring of app/globals.css stays.
 */
const linkClassName = [
  "text-primary underline underline-offset-2 hover:text-primary-hover",
  "hover:decoration-2 active:text-primary-pressed",
].join(" ");

export { Button, buttonVariants, linkClassName };
