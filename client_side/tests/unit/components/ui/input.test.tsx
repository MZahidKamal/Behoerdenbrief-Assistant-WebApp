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

  it("test_render_input_shows_border_and_halo_when_focused", () => {
    // Act
    render(<Input aria-label="City" />);

    // Assert: spec.md §3, a 2px ring border plus a 4px halo, no outline.
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toContain("outline-none");
    expect(inputClassNames).toContain("focus-visible:border-2");
    expect(inputClassNames).toContain("focus-visible:border-ring");
    expect(inputClassNames).toContain(
      "focus-visible:shadow-[0_0_0_4px_var(--focus-halo)]",
    );
  });

  it("test_render_input_keeps_red_border_when_invalid_field_is_focused", () => {
    // Act
    render(<Input aria-label="City" aria-invalid="true" />);

    // Assert: spec.md §3, the 2px red border stays while focused.
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toContain("aria-invalid:border-2");
    expect(inputClassNames).toContain(
      "aria-invalid:focus-visible:border-destructive",
    );
  });

  it("test_render_input_uses_v1_1_radius_and_text_size_when_rendered", () => {
    // Act
    render(<Input aria-label="City" />);

    // Assert: spec.md §5.4 and §5.7 (16px on phones, 15px from 768px).
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toContain("rounded-input");
    expect(inputClassNames).toContain("text-base");
    expect(inputClassNames).toContain("md:text-[15px]");
  });
});
