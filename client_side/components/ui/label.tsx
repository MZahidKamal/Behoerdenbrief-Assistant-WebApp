import * as React from "react";
import { cn } from "@/lib/class-name-merge";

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
  // design.html `.lab`: 13px at weight 400 in --muted-foreground. The
  // text-small token sets the line height (18px, 21px in Bengali, so at
  // least 1.6, DESIGN_HANDOFF §5). There is no "leading-none", so Bengali
  // letters keep room and are not cut off. A label next to a disabled
  // field looks disabled too.
  return (
    <label
      data-slot="label"
      className={cn(
        "flex items-center gap-2 text-small font-normal",
        "text-muted-foreground",
        "select-none group-data-[disabled=true]:pointer-events-none",
        "group-data-[disabled=true]:opacity-50 peer-disabled:cursor-not-allowed",
        "peer-disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}

export { Label };
