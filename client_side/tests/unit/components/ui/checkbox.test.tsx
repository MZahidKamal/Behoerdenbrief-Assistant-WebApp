/**
 * Component tests for the shared Checkbox. Base UI draws the box as a
 * `span` with role "checkbox"; its real input is hidden.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Checkbox } from "@/components/ui/checkbox";

describe("Checkbox", () => {
  it("test_click_checkbox_marks_it_checked_when_it_was_unchecked", () => {
    // Arrange
    render(
      <>
        <span id="consent-label">I agree</span>
        <Checkbox aria-labelledby="consent-label" />
      </>,
    );
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });

    // Act
    fireEvent.click(checkboxElement);

    // Assert
    expect(checkboxElement.getAttribute("aria-checked")).toBe("true");
  });

  it("test_render_checkbox_marks_error_when_aria_invalid_is_true", () => {
    // Act
    render(<Checkbox aria-label="I agree" aria-invalid={true} />);

    // Assert
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    expect(checkboxElement.getAttribute("aria-invalid")).toBe("true");
    expect(checkboxElement.className).toContain("aria-invalid:border-destructive");
  });
});
