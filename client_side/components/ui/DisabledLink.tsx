import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** Props of {@link DisabledLink}: all `span` props and the text. */
export type DisabledLinkProps = Omit<React.ComponentProps<"span">, "children"> & {
  /** The link text from the message files; always shown. */
  children: React.ReactNode;
};

/**
 * A link that cannot be used right now (Design System v2.2 spec.md §3.6
 * item 4). It is text, not `<a href>`: a `span` with
 * `aria-disabled="true"`, in --disabled-foreground with a dotted underline
 * in the same colour, and it is not focusable. Better: hide the link, or
 * say why it is not available.
 *
 * @param props - See {@link DisabledLinkProps}.
 * @returns The disabled link element.
 */
export function DisabledLink({ className, children, ...props }: DisabledLinkProps) {
  return (
    <span
      data-slot="disabled-link"
      aria-disabled="true"
      className={cn(
        "cursor-not-allowed text-disabled-foreground underline",
        "decoration-current decoration-dotted underline-offset-3",
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}
