import * as React from "react";
import { cn } from "cn";

/**
 * A visible label for a form field (UI_DESIGN §9.2, §11).
 *
 * Link it to its field with `htmlFor`, or give its `id` to the field's
 * `aria-labelledby`. The text comes from the message files (RULES §5).
 *
 * @param props - All `label` props.
 * @returns The label element.
 */
function Label({ className, ...props }: React.ComponentProps<"label">) {
  // Small text with medium weight. There is no "leading-none", so
  // Bengali letters keep a normal line height and are not cut off.
  // A label next to a disabled field looks disabled too.
  return (
    <label
      data-slot="label"
      className={cn(
        "flex items-center gap-2 text-small font-medium text-foreground select-none group-data-[disabled=true]:pointer-events-none group-data-[disabled=true]:opacity-50 peer-disabled:cursor-not-allowed peer-disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}

export { Label };
