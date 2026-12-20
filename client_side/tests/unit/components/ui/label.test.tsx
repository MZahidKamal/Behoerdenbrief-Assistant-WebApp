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

  it("test_render_label_uses_v2_1_small_muted_text_when_rendered", () => {
    // Act
    render(<Label>City</Label>);

    // Assert: design.html `.lab`, 13px text at weight 400 in
    // --muted-foreground; the line height comes from the text-small token
    // (18px, 21px in Bengali), so there is no leading-5.
    const labelClassNames = Array.from(screen.getByText("City").classList);
    expect(labelClassNames).toEqual(
      expect.arrayContaining([
        "text-small",
        "font-normal",
        "text-muted-foreground",
      ]),
    );
    expect(labelClassNames).not.toContain("leading-5");
    expect(labelClassNames).not.toContain("font-medium");
    expect(labelClassNames).not.toContain("text-foreground");
    expect(labelClassNames).not.toContain("text-sm");
  });
});
