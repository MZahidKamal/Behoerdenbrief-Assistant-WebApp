import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** Props of {@link RadioButton}: all `input` props except `type`, and the text. */
export type RadioButtonProps = Omit<
  React.ComponentProps<"input">,
  "type" | "children"
> & {
  /** The text beside the circle, from the message files. */
  children: React.ReactNode;
};

/**
 * One choice of a group where exactly one is chosen: the native radio
 * button with its text, in the colours of Checkbox (basic form part, MEMORY
 * D-326). The buttons of a group have the same `name` and stand in a
 * `fieldset` with a `legend`; the browser gives the arrow keys.
 *
 * @param props - See {@link RadioButtonProps}.
 * @returns The label with the radio button inside.
 */
export function RadioButton({
  className,
  children,
  ...props
}: RadioButtonProps) {
  // A chosen button is a thick --primary ring around a light middle, so it
  // is not only a colour that tells the choice. The label is 44px high on
  // touch screens (UI_DESIGN §12); the global focus ring stays.
  return (
    <label
      className={cn(
        "flex w-fit cursor-pointer items-center gap-3 text-small",
        "text-foreground has-disabled:cursor-not-allowed",
        "has-disabled:text-disabled-foreground pointer-coarse:min-h-11",
        className,
      )}
    >
      <input
        type="radio"
        data-slot="radio-button"
        className={cn(
          "size-5 shrink-0 cursor-pointer appearance-none rounded-full",
          "border-[1.5px] border-input bg-input-background",
          "checked:border-[6px] checked:border-primary checked:bg-primary-foreground",
          "disabled:cursor-not-allowed disabled:border-border-strong",
          "disabled:bg-muted",
        )}
        {...props}
      />
      {children}
    </label>
  );
}
