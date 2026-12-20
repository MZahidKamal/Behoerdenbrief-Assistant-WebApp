/**
 * Component tests for the shared Skeleton.
 */
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Skeleton } from "@/components/ui/Skeleton";

/**
 * Give the placeholder; it fails on its own assert.
 *
 * @param container - The render container.
 * @returns The placeholder element.
 */
function getSkeleton(container: HTMLElement): HTMLElement {
  const skeletonElement = container.querySelector("[data-slot='skeleton']");
  expect(skeletonElement).not.toBeNull();
  return skeletonElement as HTMLElement;
}

describe("Skeleton", () => {
  it("test_render_skeleton_shimmers_and_stops_with_reduced_motion", () => {
    // Act
    const { container } = render(<Skeleton />);

    // Assert: design.html `.skel`, a light band moves over --muted; it
    // stands still with reduce motion (animation none).
    const skeletonClassNames = Array.from(getSkeleton(container).classList);
    expect(skeletonClassNames).toEqual(
      expect.arrayContaining([
        "animate-shimmer",
        "motion-reduce:animate-none",
        "bg-[linear-gradient(90deg,var(--muted)_0%,color-mix(in_srgb,var(--foreground)_8%,var(--muted))_50%,var(--muted)_100%)]",
        "bg-size-[200%_100%]",
      ]),
    );
    expect(skeletonClassNames).not.toContain("animate-pulse");
  });

  it("test_render_skeleton_is_hidden_from_screen_readers", () => {
    // Act
    const { container } = render(<Skeleton />);

    // Assert
    expect(getSkeleton(container).getAttribute("aria-hidden")).toBe("true");
  });

  it("test_render_skeleton_keeps_caller_size_classes", () => {
    // Act
    const { container } = render(<Skeleton className="h-5 w-3/5" />);

    // Assert
    const skeletonClassNames = Array.from(getSkeleton(container).classList);
    expect(skeletonClassNames).toContain("h-5");
    expect(skeletonClassNames).toContain("w-3/5");
    expect(skeletonClassNames).toContain("bg-muted");
  });
});
