import { cva } from "class-variance-authority";
import {
  CircleAlert,
  CircleCheck,
  Clock,
  Info,
  LoaderCircle,
  type LucideIcon,
} from "lucide-react";
import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** The status kinds of a badge (UI_DESIGN §9.2, design.html "Badge"). */
export type BadgeVariant =
  | "deadline"
  | "success"
  | "info"
  | "inProgress"
  | "destructive"
  | "neutral";

/** Tailwind classes for each badge variant (design.html `.chip`). */
const badgeVariants = cva(
  // Shared look: no fill, a 1px inner --border-strong ring, 8px corners
  // and 12px text at 400. At least 24px high; the text may wrap, so there
  // is no fixed width. text-caption gives Bengali its 20px line.
  [
    "inline-flex min-h-6 items-center gap-1.5 rounded-chip px-2.5 py-1",
    "text-caption font-normal shadow-[inset_0_0_0_1px_var(--border-strong)]",
  ],
  {
    variants: {
      // The text is in the status colour. A deadline is always amber,
      // never red (UI_DESIGN §3.3).
      variant: {
        deadline: "text-deadline",
        success: "text-success",
        info: "text-info",
        inProgress: "text-accent-text",
        destructive: "text-destructive",
        neutral: "text-muted-foreground",
      },
    },
  },
);

// The fixed 12px icon of each status (Design System v2.2 spec.md §3.4,
// §3.6 item 7); the neutral badge has no status, so it shows a dot.
const badgeIcons: Partial<Record<BadgeVariant, LucideIcon>> = {
  deadline: Clock,
  success: CircleCheck,
  info: Info,
  inProgress: LoaderCircle,
  destructive: CircleAlert,
};

// The "in progress" icon turns 5 times in 1s each and then stands still,
// as a loop never runs longer than 5s (DESIGN_HANDOFF §5, WCAG 2.2.2); with
// "reduce motion" it does not turn (MEMORY D-305 Q4).
const turningIconClassName =
  "animate-spin [animation-iteration-count:5] motion-reduce:animate-none";

/** Props of {@link Badge}: all `span` props, the variant and the text. */
export type BadgeProps = Omit<React.ComponentProps<"span">, "children"> & {
  /** The status kind; it picks the colour and the icon. */
  variant: BadgeVariant;
  /** The text from the message files; always shown. */
  children: React.ReactNode;
};

/**
 * A small status mark with a dot or an icon, and text (UI_DESIGN §9.2,
 * §9.3).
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
      {/* The dot or the icon is decoration; the text says the status in
          words, so the status is never colour alone. The neutral dot has
          no glow (design.html v2.2). */}
      {BadgeIcon === undefined ? (
        <span
          data-slot="badge-dot"
          aria-hidden="true"
          className="size-1.5 shrink-0 rounded-full bg-current"
        />
      ) : (
        <BadgeIcon
          aria-hidden="true"
          className={cn(
            "size-3 shrink-0",
            variant === "inProgress" && turningIconClassName,
          )}
        />
      )}
      {children}
    </span>
  );
}
