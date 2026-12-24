import { ChevronDown } from "lucide-react";
import type * as React from "react";

import {
  fieldLookClassName,
  oneLineFieldHeightClassName,
} from "@/components/ui/field-look";
import { cn } from "@/lib/class-name-merge";

/**
 * A field to choose one value from a list: the native `select` with the
 * look of Input (basic form part, MEMORY D-326). The browser gives the open
 * list, the keyboard and the phone picker.
 *
 * It has no label of its own. Always give it a visible label above it, with
 * text from the message files. Mark an error with `aria-invalid="true"` and
 * show the message below it.
 *
 * @param props - All `select` props; the children are `option` elements.
 * @returns The select element with its arrow.
 */
export function NativeSelect({
  className,
  ...props
}: React.ComponentProps<"select">) {
  // The browser draws the open list with the colours of the options, so
  // they get the menu surface, or a dark theme shows light text on white.
  // A long value is cut with "…" in the closed field; the list shows it
  // whole.
  return (
    <div data-slot="native-select-frame" className="relative min-w-0">
      <select
        data-slot="native-select"
        className={cn(
          oneLineFieldHeightClassName,
          fieldLookClassName,
          "cursor-pointer appearance-none truncate pr-10",
          "[&_option]:bg-popover [&_option]:text-popover-foreground",
          className,
        )}
        {...props}
      />
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-3.5 size-4 -translate-y-1/2 text-muted-foreground"
      />
    </div>
  );
}
