import * as React from "react";
import { cn } from "@/lib/class-name-merge";

/**
 * Props of {@link Card}: all `div` props and the size.
 */
export type CardProps = React.ComponentProps<"div"> & {
  /** "sm" uses less inner space, for example in dense lists. */
  size?: "default" | "sm";
  /**
   * "floating" adds a shadow and more inner space, for the auth form
   * card and dialogs (Design System v1.1). "glass" is the see-through
   * card of spec.md §5.2: --glass fill, blur and a gradient hairline.
   */
  variant?: "default" | "floating" | "glass";
};

/**
 * A white box with a border for one block of content (UI_DESIGN §5).
 *
 * Build it from CardHeader, CardTitle, CardDescription, CardContent and
 * CardFooter.
 *
 * @param props - See {@link CardProps}.
 * @returns The card element.
 */
function Card({
  className,
  size = "default",
  variant = "default",
  ...props
}: CardProps) {
  // Normal cards use the border colour, not a shadow; radius 16px
  // (spec.md §5.4, §5.5). Inner space 20px, 24px for a floating card,
  // and 12px between the parts (design.html).
  return (
    <div
      data-slot="card"
      data-size={size}
      data-variant={variant}
      className={cn(
        "group/card flex flex-col gap-3 overflow-hidden rounded-card border",
        "border-border bg-card py-(--card-spacing) text-body",
        "text-card-foreground [--card-spacing:--spacing(5)]",
        "has-data-[slot=card-footer]:pb-0 has-[>img:first-child]:pt-0",
        "data-[size=sm]:[--card-spacing:--spacing(3)]",
        "data-[size=sm]:has-data-[slot=card-footer]:pb-0",
        "data-[variant=floating]:[--card-spacing:--spacing(6)]",
        "data-[variant=floating]:shadow-float",
        // A glass card (spec.md §5.2, design.html `.ghair`): the hairline
        // takes the place of the border; the shadow is shadow-float of the
        // theme; padding 24px, 32px from 768px (Design System v2.2 spec.md
        // §3.6 item 5).
        "data-[variant=glass]:border-0 data-[variant=glass]:bg-glass",
        "data-[variant=glass]:backdrop-blur-[18px]",
        "data-[variant=glass]:backdrop-saturate-140",
        "data-[variant=glass]:shadow-float data-[variant=glass]:glass-hairline",
        "data-[variant=glass]:[--card-spacing:--spacing(6)]",
        "md:data-[variant=glass]:[--card-spacing:--spacing(8)]",
        "*:[img:first-child]:rounded-t-card *:[img:last-child]:rounded-b-card",
        className,
      )}
      {...props}
    />
  );
}

/**
 * The top part of a card: title and description.
 *
 * @param props - All `div` props.
 * @returns The header element.
 */
function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-header"
      className={cn(
        "group/card-header @container/card-header grid auto-rows-min",
        "items-start gap-1 rounded-t-card px-(--card-spacing)",
        "has-data-[slot=card-description]:grid-rows-[auto_auto]",
        "[.border-b]:pb-(--card-spacing)",
        className,
      )}
      {...props}
    />
  );
}

/**
 * The card title in the card-title type size (UI_DESIGN §4).
 *
 * It is a `div`. When the title names a page section, put a heading
 * (`h2` or `h3`) inside it, so screen readers find it (UI_DESIGN §12).
 *
 * @param props - All `div` props.
 * @returns The title element.
 */
function CardTitle({ className, ...props }: React.ComponentProps<"div">) {
  // Small cards use the body size, so the title fits the smaller space;
  // weight 500, not 600, so Bengali keeps its shapes (the developer's
  // decision).
  return (
    <div
      data-slot="card-title"
      className={cn(
        "text-h3 group-data-[size=sm]/card:text-body",
        "group-data-[size=sm]/card:font-medium",
        className,
      )}
      {...props}
    />
  );
}

/**
 * A short line of extra information under the card title.
 *
 * @param props - All `div` props.
 * @returns The description element.
 */
function CardDescription({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-description"
      className={cn("text-small text-muted-foreground", className)}
      {...props}
    />
  );
}

/**
 * The main content of a card.
 *
 * @param props - All `div` props.
 * @returns The content element.
 */
function CardContent({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-content"
      className={cn("px-(--card-spacing)", className)}
      {...props}
    />
  );
}

/**
 * The bottom part of a card, for example for buttons.
 *
 * @param props - All `div` props.
 * @returns The footer element.
 */
function CardFooter({ className, ...props }: React.ComponentProps<"div">) {
  // A border line separates the footer; no grey background (UI_DESIGN §3.1).
  return (
    <div
      data-slot="card-footer"
      className={cn(
        "flex items-center gap-2 rounded-b-card border-t border-border",
        "p-(--card-spacing)",
        className,
      )}
      {...props}
    />
  );
}

export {
  Card,
  CardHeader,
  CardFooter,
  CardTitle,
  CardDescription,
  CardContent,
};
