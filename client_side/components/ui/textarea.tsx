import type * as React from "react";

import { fieldLookClassName } from "@/components/ui/field-look";
import { cn } from "@/lib/class-name-merge";

/**
 * A text field with several lines: the native `textarea` with the look of
 * Input (basic form part, MEMORY D-326).
 *
 * It has no label of its own. Always give it a visible label above it, with
 * text from the message files. Mark an error with `aria-invalid="true"` and
 * show the message below it.
 *
 * @param props - All `textarea` props; `rows` gives the first height, and
 *   the user can make the field higher.
 * @returns The textarea element.
 */
export function Textarea({
  className,
  ...props
}: React.ComponentProps<"textarea">) {
  // The line height keeps Bengali text at 1.6 or more (DESIGN_HANDOFF §5).
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        fieldLookClassName,
        "block min-h-24 resize-y py-2 leading-[1.625]",
        className,
      )}
      {...props}
    />
  );
}
