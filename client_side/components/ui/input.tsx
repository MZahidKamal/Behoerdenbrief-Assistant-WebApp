import * as React from "react";
import { Input as InputPrimitive } from "@base-ui/react/input";
import {
  fieldLookClassName,
  oneLineFieldHeightClassName,
} from "@/components/ui/field-look";
import { cn } from "@/lib/class-name-merge";

/**
 * A one-line text field with our colours and sizes (UI_DESIGN §9.2, §11).
 *
 * It has no label of its own. Always give it a visible label above it
 * (for example with `<label htmlFor>`), with text from the message files.
 * Mark an error with `aria-invalid="true"` and show the message below it.
 *
 * @param props - All `input` props.
 * @returns The input element.
 */
function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  // The look is shared with the other field kinds (field-look.ts).
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        oneLineFieldHeightClassName,
        fieldLookClassName,
        "file:inline-flex file:h-7 file:border-0 file:bg-transparent",
        "file:text-small file:font-medium file:text-foreground",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
