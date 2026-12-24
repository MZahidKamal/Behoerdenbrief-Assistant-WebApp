import type * as React from "react";

import {
  fieldLookClassName,
  oneLineFieldHeightClassName,
} from "@/components/ui/field-look";
import { cn } from "@/lib/class-name-merge";

/**
 * A field to choose a file: the native `input type="file"` with the look of
 * Input (basic form part, MEMORY D-326). The words inside it ("Choose
 * file") come from the browser and are in the language of the browser.
 *
 * It has no label of its own. Always give it a visible label above it, with
 * text from the message files. Mark an error with `aria-invalid="true"` and
 * show the message below it.
 *
 * @param props - All `input` props except `type`.
 * @returns The input element.
 */
export function FileInput({
  className,
  ...props
}: Omit<React.ComponentProps<"input">, "type">) {
  return (
    <input
      type="file"
      data-slot="file-input"
      className={cn(
        oneLineFieldHeightClassName,
        fieldLookClassName,
        "cursor-pointer py-1.5 pl-1.5 pointer-coarse:py-2",
        "file:mr-3 file:h-full file:cursor-pointer file:rounded-chip",
        "file:border-0 file:bg-secondary file:px-3 file:text-small",
        "file:font-medium file:text-secondary-foreground",
        className,
      )}
      {...props}
    />
  );
}
