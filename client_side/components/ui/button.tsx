import { Button as ButtonPrimitive } from "@base-ui/react/button";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "cn";
import { LoaderCircle } from "lucide-react";

/**
 * Tailwind classes for each button variant and size (UI_DESIGN §9.2).
 * Also used to style a link (`<a>`) like a button.
 */
const buttonVariants = cva(
  // Shared look. There is no "outline-none", so the global focus ring
  // from app/globals.css stays visible (UI_DESIGN §12). Disabled buttons
  // turn grey; a loading button keeps its colour (aria-busy).
  "group/button inline-flex shrink-0 items-center justify-center gap-2 rounded-lg border border-transparent bg-clip-padding text-body font-medium whitespace-nowrap transition-colors select-none active:translate-y-px data-disabled:pointer-events-none data-disabled:not-aria-busy:bg-muted data-disabled:not-aria-busy:text-disabled-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-5",
  {
    variants: {
      // Colours come only from our tokens (UI_DESIGN §3.2).
      // At most one "default" (primary) button per view (UI_DESIGN §3.3).
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary-hover",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-secondary-strong",
        outline:
          "border-input bg-card text-foreground hover:bg-accent hover:text-accent-foreground aria-expanded:bg-accent",
        ghost:
          "text-foreground hover:bg-accent hover:text-accent-foreground aria-expanded:bg-accent",
        destructive:
          "bg-destructive text-primary-foreground hover:bg-destructive-hover",
        link: "text-primary underline-offset-4 hover:underline",
      },
      // Mouse: at least 24px. Touch screens: 44px (UI_DESIGN §12).
      size: {
        default:
          "h-10 px-4 pointer-coarse:h-11 has-data-[icon=inline-end]:pr-3 has-data-[icon=inline-start]:pl-3",
        sm: "h-9 px-3 text-small pointer-coarse:h-11 [&_svg:not([class*='size-'])]:size-4",
        lg: "h-12 px-6",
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
      {/* The spinner is only decoration; the button text stays readable. */}
      {isLoading && (
        <LoaderCircle aria-hidden="true" className="animate-spin" />
      )}
      {children}
    </ButtonPrimitive>
  );
}

export { Button, buttonVariants };
