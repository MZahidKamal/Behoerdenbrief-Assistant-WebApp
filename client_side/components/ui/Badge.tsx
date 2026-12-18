import { cva } from "class-variance-authority";
import {
  CalendarClock,
  CircleAlert,
  CircleCheck,
  Loader,
  type LucideIcon,
} from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** The status kinds of a badge (UI_DESIGN §9.2, design.html "Badge"). */
export type BadgeVariant = "deadline" | "success" | "info" | "destructive";

/** Tailwind classes for each badge variant (Design System v1.1). */
const badgeVariants = cva(
  // Shared look: a pill with icon and text; the text may wrap, so there
  // is no fixed width (design.html).
  "inline-flex items-center gap-1.5 rounded-pill px-3 py-1 text-small font-medium",
  {
    variants: {
      // Each text colour passes WCAG 2.2 AA on its background (spec.md §5).
      // A deadline is always amber, never red (UI_DESIGN §3.3).
      variant: {
        deadline: "bg-deadline-background text-deadline",
        success: "bg-success-background text-success",
        info: "bg-info-background text-info",
        destructive: "bg-danger-background text-destructive",
      },
    },
  },
);

// The fixed icon of each variant, so the status is never colour alone.
const badgeIcons: Record<BadgeVariant, LucideIcon> = {
  deadline: CalendarClock,
  success: CircleCheck,
  info: Loader,
  destructive: CircleAlert,
};

/** Props of {@link Badge}: all `span` props, the variant and the text. */
export type BadgeProps = Omit<React.ComponentProps<"span">, "children"> & {
  /** The status kind; it picks the colour and the icon. */
  variant: BadgeVariant;
  /** The text from the message files; always shown. */
  children: React.ReactNode;
};

/**
 * A small status mark with icon and text (UI_DESIGN §9.2, §9.3).
 *
 * @param props - See {@link BadgeProps}.
 * @returns The badge element.
 */
export function Badge({ variant, className, children, ...props }: BadgeProps) {
  const BadgeIcon = badgeIcons[variant];

  return (
    <span
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    >
      {/* The icon is decoration; the text says the status in words. */}
      <BadgeIcon aria-hidden="true" className="size-4 shrink-0" />
      {children}
    </span>
  );
}
