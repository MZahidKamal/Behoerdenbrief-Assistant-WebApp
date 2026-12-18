import type * as React from "react";

import { cn } from "@/lib/class-name-merge";

/** Props of {@link Skeleton}: all `div` props; size it with `className`. */
export type SkeletonProps = React.ComponentProps<"div">;

/**
 * A grey placeholder while content loads (UI_DESIGN §9.2; design.html
 * "Skeleton"). It is hidden from screen readers; the page tells them about
 * the loading with a LoadingText. It pulses, and stands still with reduce
 * motion (spec.md §5.6).
 *
 * @param props - See {@link SkeletonProps}.
 * @returns The placeholder element.
 */
export function Skeleton({ className, ...props }: SkeletonProps) {
  return (
    <div
      data-slot="skeleton"
      aria-hidden="true"
      className={cn(
        "animate-pulse rounded-[8px] bg-muted motion-reduce:animate-none",
        className,
      )}
      {...props}
    />
  );
}
