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
  // Text is 16px below 768px, so phones do not zoom in on focus, and 14px
  // light from 768px, with tabular numbers (design.html `.inp`). Height is
  // 40px, and 44px on touch screens. Focus: "outline-none" removes the
  // global ring only here. Instead the field shows a 1px --accent-text
  // border and the 4px --focus-halo (design.html `.inp.focus`). Errors: a
  // red border with a 14 % red halo, with aria-invalid now, or
  // data-invalid from a Base UI Field later (design.html `.inp.err`). With
  // focus, a 1px inner red ring makes the red border 2px and the halo is
  // the normal focus halo: the colour says "error", the halo "focus"
  // (Design System v2.2 spec.md §3.6 item 6). Disabled: --muted with
  // --disabled-foreground text (spec.md §3.4, design.html `.inp.dis`).
  return (
    <InputPrimitive
      type={type}
      data-slot="input"
      className={cn(
        "h-10 w-full min-w-0 rounded-input border border-input",
        "bg-input-background px-3.5 text-base font-light text-foreground",
        "tabular-nums outline-none pointer-coarse:h-11 md:text-sm",
        "transition-[border-color,box-shadow] duration-(--duration-fast)",
        "ease-enter motion-reduce:transition-none",
        "hover:border-muted-foreground",
        "focus-visible:border-accent-text",
        "focus-visible:shadow-[0_0_0_4px_var(--focus-halo)]",
        "aria-invalid:border-destructive",
        "aria-invalid:shadow-[0_0_0_4px_color-mix(in_srgb,var(--destructive)_14%,transparent)]",
        "aria-invalid:focus-visible:border-destructive",
        "aria-invalid:focus-visible:shadow-[inset_0_0_0_1px_var(--destructive),0_0_0_4px_var(--focus-halo)]",
        "data-invalid:border-destructive",
        "data-invalid:shadow-[0_0_0_4px_color-mix(in_srgb,var(--destructive)_14%,transparent)]",
        "data-invalid:focus-visible:border-destructive",
        "data-invalid:focus-visible:shadow-[inset_0_0_0_1px_var(--destructive),0_0_0_4px_var(--focus-halo)]",
        "file:inline-flex file:h-7 file:border-0 file:bg-transparent",
        "file:text-small file:font-medium file:text-foreground",
        "placeholder:text-muted-foreground disabled:cursor-not-allowed",
        "disabled:border-border-strong disabled:bg-muted",
        "disabled:text-disabled-foreground",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
