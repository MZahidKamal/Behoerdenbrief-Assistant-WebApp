import * as React from "react";
import { Input as InputPrimitive } from "@base-ui/react/input";
import { cn } from "cn";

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
  // Text is always 16px: easy to read, and phones do not zoom in on focus.
  // There is no "outline-none", so the global focus ring stays visible
  // (UI_DESIGN §12). Height is 40px, and 44px on touch screens.
  // Errors: red border with aria-invalid now, or data-invalid from a
  // Base UI Field later.
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        "h-10 w-full min-w-0 rounded-lg border border-input bg-card px-3 py-2 text-body text-foreground transition-colors pointer-coarse:h-11 file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-small file:font-medium file:text-foreground placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:bg-muted disabled:text-disabled-foreground aria-invalid:border-destructive data-invalid:border-destructive",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
