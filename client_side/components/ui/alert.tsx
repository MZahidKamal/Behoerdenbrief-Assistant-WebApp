import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/class-name-merge";
import {
  CalendarClock,
  CircleAlert,
  CircleCheck,
  Info,
  type LucideIcon,
} from "lucide-react";

/**
 * Tailwind classes for each alert variant (UI_DESIGN §9.2,
 * Design System v1.1).
 */
const alertVariants = cva(
  [
    // Shared look (design.html `.alert`): the 16px icon sits in its own
    // column on the left, the title and the text on the right, 3px apart.
    // No border: the status colour at 10 % as fill and at 28 % as a 1px
    // inner ring. An alert that takes the focus by script shows the ring
    // also after a mouse click, where :focus-visible does not match
    // (UI_DESIGN §12).
    "group/alert relative grid w-full grid-cols-[auto_1fr] gap-x-2.5 gap-y-[3px]",
    "rounded-alert px-3.5 py-3 text-left text-small",
    "has-data-[slot=alert-action]:pr-18 *:[svg]:row-span-2 *:[svg]:mt-px",
    "*:[svg]:size-4 *:[svg]:text-current",
    "focus:outline-2 focus:outline-offset-2 focus:outline-ring",
  ],
  {
    variants: {
      // Status colours only for a real status (UI_DESIGN §3.1, §3.3).
      variant: {
        info: [
          "bg-info/10 text-info [--alert-status:var(--info)]",
          "shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--info)_28%,transparent)]",
        ],
        success: [
          "bg-success/10 text-success [--alert-status:var(--success)]",
          "shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--success)_28%,transparent)]",
        ],
        deadline: [
          "bg-deadline/10 text-deadline [--alert-status:var(--deadline)]",
          "shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--deadline)_28%,transparent)]",
        ],
        error: [
          "bg-destructive/10 text-destructive [--alert-status:var(--destructive)]",
          "shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--destructive)_28%,transparent)]",
        ],
      },
    },
    defaultVariants: {
      variant: "info",
    },
  },
);

// The fixed icon of each variant (UI_DESIGN §8); a deadline shows the
// calendar clock (design.html).
const alertIcons: Record<
  NonNullable<VariantProps<typeof alertVariants>["variant"]>,
  LucideIcon
> = {
  info: Info,
  success: CircleCheck,
  deadline: CalendarClock,
  error: CircleAlert,
};

/**
 * Props of {@link Alert}: all `div` props and the variant.
 */
export type AlertProps = React.ComponentProps<"div"> &
  VariantProps<typeof alertVariants>;

/**
 * A message box for info, success, deadline or error (UI_DESIGN §9.2).
 *
 * It always shows the icon of its variant. Always put an AlertTitle and
 * an AlertDescription inside, so the status is never shown by colour
 * alone (UI_DESIGN §2, §3.3). Texts come from the message files.
 *
 * @param props - See {@link AlertProps}.
 * @returns The alert element.
 */
function Alert({ className, variant, children, ...props }: AlertProps) {
  // Only errors are read out at once by screen readers (UI_DESIGN §12).
  // A caller can still pass its own role, for example "status".
  const alertVariant = variant ?? "info";
  const AlertIcon = alertIcons[alertVariant];

  return (
    <div
      data-slot="alert"
      data-variant={alertVariant}
      role={alertVariant === "error" ? "alert" : undefined}
      className={cn(alertVariants({ variant: alertVariant }), className)}
      {...props}
    >
      {/* The icon is decoration; the title says the status in words. */}
      <AlertIcon aria-hidden="true" />
      {children}
    </div>
  );
}

/**
 * The short title of an alert, in the colour of its variant.
 *
 * @param props - All `div` props.
 * @returns The title element.
 */
function AlertTitle({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="alert-title"
      className={cn(
        "col-start-2 text-small font-medium",
        "[&_a]:underline [&_a]:underline-offset-3 [&_a]:hover:text-foreground",
        className,
      )}
      {...props}
    />
  );
}

/**
 * The text of an alert: what happened and what to do next.
 *
 * @param props - All `div` props.
 * @returns The description element.
 */
function AlertDescription({
  className,
  ...props
}: React.ComponentProps<"div">) {
  // The text is --muted-foreground (design.html `.alert`); a link without
  // a look of its own takes the status colour of its alert, which each
  // variant sets as --alert-status.
  return (
    <div
      data-slot="alert-description"
      className={cn(
        "col-start-2 text-pretty text-muted-foreground",
        "[&_a]:underline [&_a]:underline-offset-3",
        "[&_a:not([class])]:text-(--alert-status)",
        "[&_a]:hover:text-primary [&_p:not(:last-child)]:mb-4",
        className,
      )}
      {...props}
    />
  );
}

/**
 * A place for one action (for example a close button) at the top right.
 *
 * @param props - All `div` props.
 * @returns The action element.
 */
function AlertAction({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="alert-action"
      className={cn("absolute top-3 right-3", className)}
      {...props}
    />
  );
}

export { Alert, AlertTitle, AlertDescription, AlertAction };
