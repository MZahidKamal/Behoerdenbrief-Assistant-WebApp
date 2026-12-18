/**
 * Component tests for the shared Badge.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Badge, type BadgeVariant } from "@/components/ui/Badge";

// Each variant with its colours and its fixed icon (design.html, Badge).
const badgeVariantCases: {
  variant: BadgeVariant;
  backgroundClassName: string;
  textClassName: string;
  iconClassName: string;
}[] = [
  {
    variant: "deadline",
    backgroundClassName: "bg-deadline-background",
    textClassName: "text-deadline",
    iconClassName: "lucide-calendar-clock",
  },
  {
    variant: "success",
    backgroundClassName: "bg-success-background",
    textClassName: "text-success",
    iconClassName: "lucide-circle-check",
  },
  {
    variant: "info",
    backgroundClassName: "bg-info-background",
    textClassName: "text-info",
    iconClassName: "lucide-loader",
  },
  {
    variant: "destructive",
    backgroundClassName: "bg-danger-background",
    textClassName: "text-destructive",
    iconClassName: "lucide-circle-alert",
  },
];

/**
 * Give the badge that shows the text; it fails on its own assert.
 *
 * @param badgeText - The visible text of the badge.
 * @returns The badge element.
 */
function getBadge(badgeText: string): HTMLElement {
  const badgeElement = screen.queryByText(badgeText);
  expect(badgeElement).not.toBeNull();
  return badgeElement as HTMLElement;
}

describe("Badge", () => {
  it.each(badgeVariantCases)(
    "test_render_badge_uses_colours_of_variant_$variant",
    ({ variant, backgroundClassName, textClassName }) => {
      // Act
      render(<Badge variant={variant}>Status</Badge>);

      // Assert
      const badgeClassNames = Array.from(getBadge("Status").classList);
      expect(badgeClassNames).toContain(backgroundClassName);
      expect(badgeClassNames).toContain(textClassName);
    },
  );

  it.each(badgeVariantCases)(
    "test_render_badge_shows_hidden_icon_of_variant_$variant",
    ({ variant, iconClassName }) => {
      // Act
      render(<Badge variant={variant}>Status</Badge>);

      // Assert: the icon is decoration; the text says the status.
      const iconElement = getBadge("Status").querySelector("svg");
      expect(iconElement?.getAttribute("class")).toContain(iconClassName);
      expect(iconElement?.getAttribute("aria-hidden")).toBe("true");
    },
  );

  it("test_render_badge_uses_pill_shape_and_small_text", () => {
    // Act
    render(<Badge variant="deadline">12 days left · 03.12.2026</Badge>);

    // Assert: spec.md §5.7, pill with 14 px text.
    const badgeClassNames = Array.from(
      getBadge("12 days left · 03.12.2026").classList,
    );
    expect(badgeClassNames).toContain("rounded-pill");
    expect(badgeClassNames).toContain("text-small");
  });
});
