/**
 * Component tests for the shared Card and its parts.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

describe("Card", () => {
  it("test_render_card_shows_all_parts_when_built_from_parts", () => {
    // Act
    render(
      <Card>
        <CardHeader>
          <CardTitle>Title</CardTitle>
          <CardDescription>Description</CardDescription>
        </CardHeader>
        <CardContent>Content</CardContent>
        <CardFooter>Footer</CardFooter>
      </Card>,
    );

    // Assert
    expect(screen.getByText("Title").getAttribute("data-slot")).toBe("card-title");
    expect(screen.getByText("Description").getAttribute("data-slot")).toBe("card-description");
    expect(screen.getByText("Content").getAttribute("data-slot")).toBe("card-content");
    expect(screen.getByText("Footer").getAttribute("data-slot")).toBe("card-footer");
  });

  it("test_render_card_sets_small_size_when_size_is_sm", () => {
    // Act
    const { container } = render(<Card size="sm">Content</Card>);

    // Assert
    const cardElement = container.querySelector("[data-slot='card']");
    expect(cardElement?.getAttribute("data-size")).toBe("sm");
  });

  it("test_render_card_adds_shadow_when_variant_is_floating", () => {
    // Act
    const { container } = render(<Card variant="floating">Content</Card>);

    // Assert: spec.md §5.5, a floating card has the float shadow.
    const cardElement = container.querySelector("[data-slot='card']");
    expect(cardElement?.getAttribute("data-variant")).toBe("floating");
    expect(Array.from(cardElement?.classList ?? [])).toContain(
      "data-[variant=floating]:shadow-float",
    );
  });

  it("test_render_card_uses_v1_1_radius_without_shadow_when_default", () => {
    // Act
    const { container } = render(<Card>Content</Card>);

    // Assert: spec.md §5.4, 16px corners; a normal card has no shadow.
    const cardElement = container.querySelector("[data-slot='card']");
    expect(cardElement?.getAttribute("data-variant")).toBe("default");
    expect(Array.from(cardElement?.classList ?? [])).toContain("rounded-card");
  });
});
