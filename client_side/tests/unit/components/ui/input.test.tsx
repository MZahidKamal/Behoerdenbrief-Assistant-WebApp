/**
 * Component tests for the shared Input.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Input } from "@/components/ui/input";

describe("Input", () => {
  it("test_type_in_input_changes_value_when_enabled", () => {
    // Arrange
    render(
      <>
        <label htmlFor="city">City</label>
        <Input id="city" />
      </>,
    );
    const inputElement = screen.getByLabelText("City") as HTMLInputElement;

    // Act
    fireEvent.change(inputElement, { target: { value: "Berlin" } });

    // Assert
    expect(inputElement.value).toBe("Berlin");
  });

  it("test_render_input_marks_error_when_aria_invalid_is_true", () => {
    // Act
    render(<Input aria-label="City" aria-invalid="true" />);

    // Assert
    const inputElement = screen.getByLabelText("City");
    expect(inputElement.getAttribute("aria-invalid")).toBe("true");
    expect(inputElement.className).toContain("aria-invalid:border-destructive");
  });

  it("test_render_input_is_disabled_when_disabled_is_set", () => {
    // Act
    render(<Input aria-label="City" disabled />);

    // Assert
    expect((screen.getByLabelText("City") as HTMLInputElement).disabled).toBe(true);
  });
});
