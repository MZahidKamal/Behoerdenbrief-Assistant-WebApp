import * as React from "react";
import { Input as InputPrimitive } from "@base-ui/react/input";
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
  // Text is 16px on phones, so they do not zoom in on focus, and 15px
  // from 768px (spec.md §5.7). Height is 40px, and 44px on touch screens.
  // Focus: "outline-none" removes the global ring only here. Instead the
  // field shows a 2px ring-coloured border and a 4px --focus-halo, so it
  // keeps its shape inside forms (spec.md §3). Errors: a 2px red border
  // with aria-invalid now, or data-invalid from a Base UI Field later;
  // it stays red while the field is focused.
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        "h-10 w-full min-w-0 rounded-input border border-input bg-card px-3",
        "text-base text-foreground outline-none pointer-coarse:h-11",
        "md:text-[15px] transition-[border-color,box-shadow]",
        "duration-(--duration-fast) ease-enter motion-reduce:transition-none",
        "focus-visible:border-2 focus-visible:border-ring",
        "focus-visible:shadow-[0_0_0_4px_var(--focus-halo)]",
        "aria-invalid:border-2 aria-invalid:border-destructive",
        "aria-invalid:focus-visible:border-destructive",
        "data-invalid:border-2 data-invalid:border-destructive",
        "data-invalid:focus-visible:border-destructive",
        "file:inline-flex file:h-7 file:border-0 file:bg-transparent",
        "file:text-small file:font-medium file:text-foreground",
        "placeholder:text-muted-foreground disabled:cursor-not-allowed",
        "disabled:border-border disabled:bg-muted",
        "disabled:text-disabled-foreground",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
