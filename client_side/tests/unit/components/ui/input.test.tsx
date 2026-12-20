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

  it("test_render_input_shows_accent_border_and_halo_when_focused", () => {
    // Act
    render(<Input aria-label="City" />);

    // Assert: design.html `.inp.focus`, a 1px --accent-text border plus
    // the 4px --focus-halo, no outline.
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toContain("outline-none");
    expect(inputClassNames).toContain("focus-visible:border-accent-text");
    expect(inputClassNames).toContain(
      "focus-visible:shadow-[0_0_0_4px_var(--focus-halo)]",
    );
    expect(inputClassNames).not.toContain("focus-visible:border-2");
  });

  it("test_render_input_shows_red_border_and_halo_when_invalid", () => {
    // Arrange
    const destructiveHalo =
      "shadow-[0_0_0_4px_color-mix(in_srgb,var(--destructive)_14%,transparent)]";

    // Act
    render(<Input aria-label="City" aria-invalid="true" />);

    // Assert: design.html `.inp.err`, a 1px red border with a 14 % red
    // halo, the same while focused (the developer's look decision).
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toEqual(
      expect.arrayContaining([
        "aria-invalid:border-destructive",
        `aria-invalid:${destructiveHalo}`,
        "aria-invalid:focus-visible:border-destructive",
        `aria-invalid:focus-visible:${destructiveHalo}`,
        "data-invalid:border-destructive",
        `data-invalid:${destructiveHalo}`,
      ]),
    );
    expect(inputClassNames).not.toContain("aria-invalid:border-2");
  });

  it("test_render_input_uses_v2_1_text_size_and_weight_when_rendered", () => {
    // Act
    render(<Input aria-label="City" />);

    // Assert: design.html `.inp`, 14px light text with tabular numbers and
    // 14px side padding; 16px below 768px, so phones do not zoom in.
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toEqual(
      expect.arrayContaining([
        "rounded-input",
        "px-3.5",
        "text-base",
        "md:text-sm",
        "font-light",
        "tabular-nums",
      ]),
    );
    expect(inputClassNames).not.toContain("md:text-[15px]");
  });

  it("test_render_input_uses_input_background_and_hover_border", () => {
    // Act
    render(<Input aria-label="City" />);

    // Assert: design.html `.inp` and `.inp.hover`.
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toEqual(
      expect.arrayContaining([
        "bg-input-background",
        "border-input",
        "hover:border-muted-foreground",
      ]),
    );
    expect(inputClassNames).not.toContain("bg-card");
  });

  it("test_render_input_greys_out_with_strong_border_when_disabled", () => {
    // Act
    render(<Input aria-label="City" disabled />);

    // Assert: the disabled field of design.html: --muted fill,
    // --subtle-foreground text, --border-strong border.
    const inputClassNames = Array.from(screen.getByLabelText("City").classList);
    expect(inputClassNames).toEqual(
      expect.arrayContaining([
        "disabled:bg-muted",
        "disabled:border-border-strong",
        "disabled:text-subtle-foreground",
      ]),
    );
  });
});
