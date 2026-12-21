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

  it("test_render_card_uses_glass_fill_blur_and_hairline_when_glass", () => {
    // Act
    const { container } = render(<Card variant="glass">Content</Card>);

    // Assert: spec.md §5.2, glass card: --glass fill, blur 18px with
    // saturate 140 %, the gradient hairline in place of the border.
    const cardElement = container.querySelector("[data-slot='card']");
    expect(cardElement?.getAttribute("data-variant")).toBe("glass");
    expect(Array.from(cardElement?.classList ?? [])).toEqual(
      expect.arrayContaining([
        "data-[variant=glass]:border-0",
        "data-[variant=glass]:bg-glass",
        "data-[variant=glass]:backdrop-blur-[18px]",
        "data-[variant=glass]:backdrop-saturate-140",
        "data-[variant=glass]:glass-hairline",
      ]),
    );
  });

  it("test_render_card_glass_has_24px_padding_and_32px_from_768px", () => {
    // Act
    const { container } = render(<Card variant="glass">Content</Card>);

    // Assert: Design System v2.2 spec.md §3.6 item 5, padding 24px and
    // 32px from 768px, with the --shadow-float of the theme.
    const cardElement = container.querySelector("[data-slot='card']");
    expect(Array.from(cardElement?.classList ?? [])).toEqual(
      expect.arrayContaining([
        "data-[variant=glass]:[--card-spacing:--spacing(6)]",
        "md:data-[variant=glass]:[--card-spacing:--spacing(8)]",
        "data-[variant=glass]:shadow-float",
      ]),
    );
  });

  it("test_render_card_title_uses_medium_weight_when_size_is_sm", () => {
    // Act
    render(
      <Card size="sm">
        <CardHeader>
          <CardTitle>Title</CardTitle>
        </CardHeader>
      </Card>,
    );

    // Assert: the developer's decision, weight 500 in place of 600, so
    // Bengali text keeps its shapes.
    const titleClassNames = Array.from(screen.getByText("Title").classList);
    expect(titleClassNames).toContain("group-data-[size=sm]/card:font-medium");
    expect(titleClassNames).not.toContain("group-data-[size=sm]/card:font-semibold");
  });
});
