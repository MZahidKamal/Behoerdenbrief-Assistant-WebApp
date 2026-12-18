/**
 * Component tests for the shared Label.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

describe("Label", () => {
  it("test_render_label_names_its_field_when_html_for_is_set", () => {
    // Act
    render(
      <>
        <Label htmlFor="city">City</Label>
        <Input id="city" />
      </>,
    );

    // Assert
    const inputElement = screen.getByLabelText("City");
    expect(inputElement.getAttribute("id")).toBe("city");
  });

  it("test_render_label_uses_v1_1_text_size_when_rendered", () => {
    // Act
    render(<Label>City</Label>);

    // Assert: spec.md §5.7, the 14px text token with a 20px line height;
    // cn keeps the token next to the text colour.
    const labelClassNames = Array.from(screen.getByText("City").classList);
    expect(labelClassNames).toContain("text-small");
    expect(labelClassNames).toContain("leading-5");
    expect(labelClassNames).toContain("text-foreground");
    expect(labelClassNames).not.toContain("text-sm");
  });
});
