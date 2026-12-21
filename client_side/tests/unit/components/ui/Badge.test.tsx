/**
 * Component tests for the shared Badge.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Badge, type BadgeVariant } from "@/components/ui/Badge";

// Each variant with its text colour and its mark: every status shows its
// icon, the neutral badge (no status) a dot (Design System v2.2 spec.md
// §3.4, §3.6 item 7).
const badgeVariantCases: {
  variant: BadgeVariant;
  textClassName: string;
  iconClassName: string | null;
}[] = [
  {
    variant: "deadline",
    textClassName: "text-deadline",
    iconClassName: "lucide-clock",
  },
  {
    variant: "success",
    textClassName: "text-success",
    iconClassName: "lucide-circle-check",
  },
  {
    variant: "info",
    textClassName: "text-info",
    iconClassName: "lucide-info",
  },
  {
    variant: "inProgress",
    textClassName: "text-accent-text",
    iconClassName: "lucide-loader-circle",
  },
  {
    variant: "destructive",
    textClassName: "text-destructive",
    iconClassName: "lucide-circle-alert",
  },
  {
    variant: "neutral",
    textClassName: "text-muted-foreground",
    iconClassName: null,
  },
];

// The variants with an icon; the neutral badge has its own dot test.
const iconBadgeCases = badgeVariantCases.filter(
  (badgeVariantCase) => badgeVariantCase.iconClassName !== null,
);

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
    "test_render_badge_uses_text_colour_without_fill_of_variant_$variant",
    ({ variant, textClassName }) => {
      // Act
      render(<Badge variant={variant}>Status</Badge>);

      // Assert: design.html `.chip`, the status colour on the text and no
      // fill of its own.
      const badgeClassNames = Array.from(getBadge("Status").classList);
      expect(badgeClassNames).toContain(textClassName);
      expect(
        badgeClassNames.filter((badgeClassName) => badgeClassName.startsWith("bg-")),
      ).toEqual([]);
    },
  );

  it.each(iconBadgeCases)(
    "test_render_badge_shows_hidden_icon_of_variant_$variant",
    ({ variant, iconClassName }) => {
      // Act
      render(<Badge variant={variant}>Status</Badge>);

      // Assert: a 12px icon; it is decoration, the text says the status.
      const iconElement = getBadge("Status").querySelector("svg");
      const iconClassNames = (iconElement?.getAttribute("class") ?? "").split(" ");
      expect(iconClassNames).toEqual(
        expect.arrayContaining([String(iconClassName), "size-3"]),
      );
      expect(iconElement?.getAttribute("aria-hidden")).toBe("true");
    },
  );

  it("test_render_badge_shows_dot_without_glow_when_neutral", () => {
    // Act
    render(<Badge variant="neutral">Status</Badge>);

    // Assert: design.html v2.2, the neutral chip has a 6px dot in the text
    // colour without a glow, and no icon; the text carries the meaning.
    const badgeElement = getBadge("Status");
    expect(badgeElement.querySelector("svg")).toBeNull();
    const dotElement = badgeElement.querySelector("[data-slot='badge-dot']");
    expect(dotElement?.getAttribute("aria-hidden")).toBe("true");
    const dotClassNames = Array.from(dotElement?.classList ?? []);
    expect(dotClassNames).toEqual(
      expect.arrayContaining(["size-1.5", "rounded-full", "bg-current"]),
    );
    expect(dotClassNames).not.toContain("shadow-[0_0_10px_currentColor]");
  });

  it("test_render_badge_turns_progress_icon_5_times_not_with_reduce_motion", () => {
    // Act
    render(<Badge variant="inProgress">Status</Badge>);

    // Assert: the icon turns, but stops by itself after 5 turns of 1s
    // (DESIGN_HANDOFF §5, WCAG 2.2.2), and stands still with "reduce
    // motion" (MEMORY D-305 Q4).
    const iconElement = getBadge("Status").querySelector("svg");
    const iconClassNames = (iconElement?.getAttribute("class") ?? "").split(" ");
    expect(iconClassNames).toEqual(
      expect.arrayContaining([
        "animate-spin",
        "[animation-iteration-count:5]",
        "motion-reduce:animate-none",
      ]),
    );
  });

  it("test_render_badge_uses_chip_shape_ring_and_caption_text", () => {
    // Act
    render(<Badge variant="deadline">12 days left · 03.12.2026</Badge>);

    // Assert: design.html `.chip`, at least 24px high (it grows with
    // wrapped text), 8px corners, a 1px inner --border-strong ring and
    // 12px text at weight 400; text-caption gives Bengali its 20px line.
    const badgeClassNames = Array.from(
      getBadge("12 days left · 03.12.2026").classList,
    );
    expect(badgeClassNames).toEqual(
      expect.arrayContaining([
        "min-h-6",
        "rounded-chip",
        "shadow-[inset_0_0_0_1px_var(--border-strong)]",
        "text-caption",
        "font-normal",
      ]),
    );
    expect(badgeClassNames).not.toContain("rounded-pill");
  });
});
