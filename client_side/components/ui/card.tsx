import * as React from "react";
import { cn } from "cn";

/**
 * Props of {@link Card}: all `div` props and the size.
 */
export type CardProps = React.ComponentProps<"div"> & {
  /** "sm" uses less inner space, for example in dense lists. */
  size?: "default" | "sm";
};

/**
 * A white box with a border for one block of content (UI_DESIGN §5).
 *
 * Build it from CardHeader, CardTitle, CardDescription, CardAction,
 * CardContent and CardFooter.
 *
 * @param props - See {@link CardProps}.
 * @returns The card element.
 */
function Card({ className, size = "default", ...props }: CardProps) {
  // Normal cards use the border colour, not a shadow; radius 12px.
  // Inner space: 16px on phones, 24px from the tablet width (UI_DESIGN §5).
  return (
    <div
      data-slot="card"
      data-size={size}
      className={cn(
        "group/card flex flex-col gap-(--card-spacing) overflow-hidden rounded-xl border border-border bg-card py-(--card-spacing) text-body text-card-foreground [--card-spacing:--spacing(4)] md:[--card-spacing:--spacing(6)] has-data-[slot=card-footer]:pb-0 has-[>img:first-child]:pt-0 data-[size=sm]:[--card-spacing:--spacing(3)] data-[size=sm]:has-data-[slot=card-footer]:pb-0 *:[img:first-child]:rounded-t-xl *:[img:last-child]:rounded-b-xl",
        className,
      )}
      {...props}
    />
  );
}

/**
 * The top part of a card: title, description and an optional action.
 *
 * @param props - All `div` props.
 * @returns The header element.
 */
function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  // With a CardAction, the header gets a second column on the right.
  return (
    <div
      data-slot="card-header"
      className={cn(
        "group/card-header @container/card-header grid auto-rows-min items-start gap-1 rounded-t-xl px-(--card-spacing) has-data-[slot=card-action]:grid-cols-[1fr_auto] has-data-[slot=card-description]:grid-rows-[auto_auto] [.border-b]:pb-(--card-spacing)",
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
  // Small cards use the body size, so the title fits the smaller space.
  return (
    <div
      data-slot="card-title"
      className={cn("text-h3 group-data-[size=sm]/card:text-body group-data-[size=sm]/card:font-semibold", className)}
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
 * A place for one action (for example a button) at the top right.
 *
 * @param props - All `div` props.
 * @returns The action element.
 */
function CardAction({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="card-action"
      className={cn(
        "col-start-2 row-span-2 row-start-1 self-start justify-self-end",
        className,
      )}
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
        "flex items-center gap-2 rounded-b-xl border-t border-border p-(--card-spacing)",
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
  CardAction,
  CardDescription,
  CardContent,
};
