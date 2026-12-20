/**
 * Component tests for the shared MidnightPanel.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MidnightPanel } from "@/components/ui/MidnightPanel";

/**
 * Give the panel; it fails on its own assert.
 *
 * @param container - The render container.
 * @returns The panel element.
 */
function getMidnightPanel(container: HTMLElement): HTMLElement {
  const panelElement = container.querySelector("[data-slot='midnight-panel']");
  expect(panelElement).not.toBeNull();
  return panelElement as HTMLElement;
}

describe("MidnightPanel", () => {
  it("test_render_midnight_panel_hides_orbit_rings_from_screen_readers", () => {
    // Act
    const { container } = render(<MidnightPanel>Explanation</MidnightPanel>);

    // Assert: the rings are decoration only (design.html).
    const orbitsElement = container.querySelector(
      "[data-slot='midnight-panel-orbits']",
    );
    expect(orbitsElement?.getAttribute("aria-hidden")).toBe("true");
    expect(orbitsElement?.querySelectorAll("circle").length).toBe(3);
  });

  it("test_render_midnight_panel_shows_content", () => {
    // Act
    render(<MidnightPanel>Explanation in Bengali</MidnightPanel>);

    // Assert
    expect(screen.queryByText("Explanation in Bengali")).not.toBeNull();
  });

  it("test_render_midnight_panel_uses_dark_tokens_and_card_radius", () => {
    // Act
    const { container } = render(<MidnightPanel>Explanation</MidnightPanel>);

    // Assert: the class "dark" gives the panel the dark tokens of v2.1
    // spec.md §5.1 in both themes (TASKS T-433).
    const panelClassNames = Array.from(getMidnightPanel(container).classList);
    expect(panelClassNames).toEqual(
      expect.arrayContaining(["dark", "bg-background", "text-foreground", "rounded-card"]),
    );
    const ringStrokes = Array.from(container.querySelectorAll("circle")).map(
      (circleElement) => circleElement.getAttribute("stroke"),
    );
    expect(ringStrokes).toEqual(Array(3).fill("var(--accent-text)"));
  });
});
