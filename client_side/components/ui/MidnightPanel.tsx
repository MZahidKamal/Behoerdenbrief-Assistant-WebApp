import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** Props of {@link MidnightPanel}: all `div` props. */
export type MidnightPanelProps = React.ComponentProps<"div">;

/**
 * A dark panel in `--midnight` with orbit rings in the lower right corner
 * (Design System v1.1, design.html "Midnight panel"), for example the
 * auth info panel. Its content sits above the rings.
 *
 * @param props - See {@link MidnightPanelProps}.
 * @returns The panel element.
 */
export function MidnightPanel({
  className,
  children,
  ...props
}: MidnightPanelProps) {
  return (
    <div
      data-slot="midnight-panel"
      className={cn(
        "relative flex min-h-[150px] flex-col gap-2.5 overflow-hidden",
        "rounded-card bg-midnight p-6 text-midnight-foreground",
        className,
      )}
      {...props}
    >
      {/* The orbit rings are decoration only; screen readers skip them. */}
      <svg
        aria-hidden="true"
        data-slot="midnight-panel-orbits"
        className="pointer-events-none absolute right-0 bottom-0"
        width="200"
        height="160"
      >
        <circle
          cx="200"
          cy="160"
          r="60"
          fill="none"
          stroke="var(--glow)"
          strokeOpacity="0.5"
        />
        <circle
          cx="200"
          cy="160"
          r="110"
          fill="none"
          stroke="var(--glow)"
          strokeOpacity="0.3"
        />
        <circle
          cx="200"
          cy="160"
          r="160"
          fill="none"
          stroke="var(--glow)"
          strokeOpacity="0.15"
        />
      </svg>
      {/* The content sits above the rings. */}
      <div className="relative flex flex-col gap-2.5">{children}</div>
    </div>
  );
}
