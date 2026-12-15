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
});
