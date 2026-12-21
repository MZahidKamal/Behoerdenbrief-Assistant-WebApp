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

  it("test_render_checkbox_shows_grey_box_when_disabled", () => {
    // Act
    render(<Checkbox aria-label="I agree" disabled />);

    // Assert: design.html, a grey box with a light border, no transparency.
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    expect(checkboxElement.hasAttribute("data-disabled")).toBe(true);
    const checkboxClassNames = Array.from(checkboxElement.classList);
    expect(checkboxClassNames).toContain("data-disabled:bg-muted");
    expect(checkboxClassNames).toContain("data-disabled:border-border-strong");
    expect(checkboxClassNames).not.toContain("disabled:opacity-50");
  });

  it("test_render_checkbox_uses_v1_1_radius_when_rendered", () => {
    // Act
    render(<Checkbox aria-label="I agree" />);

    // Assert: spec.md §5.4, 6px corners.
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    expect(Array.from(checkboxElement.classList)).toContain("rounded-checkbox");
  });

  it("test_render_checkbox_uses_input_background_when_unchecked", () => {
    // Act
    render(<Checkbox aria-label="I agree" />);

    // Assert: design.html `.cb`, the --input-background fill.
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    const checkboxClassNames = Array.from(checkboxElement.classList);
    expect(checkboxClassNames).toContain("bg-input-background");
    expect(checkboxClassNames).not.toContain("bg-card");
  });

  it("test_render_checkbox_shows_gradient_when_checked", () => {
    // Act
    render(<Checkbox aria-label="I agree" defaultChecked />);

    // Assert: design.html `.cb.on`, the primary gradient with a --primary
    // border.
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    expect(checkboxElement.hasAttribute("data-checked")).toBe(true);
    expect(Array.from(checkboxElement.classList)).toEqual(
      expect.arrayContaining([
        "data-checked:bg-linear-to-b/srgb",
        "data-checked:from-primary-highlight",
        "data-checked:to-primary",
        "data-checked:border-primary",
      ]),
    );
  });

  it("test_render_checkbox_uses_muted_look_when_checked_and_disabled", () => {
    // Act
    render(<Checkbox aria-label="I agree" defaultChecked disabled />);

    // Assert: Design System v2.2 spec.md §3.6 item 2 (MEMORY K-77): a
    // --muted fill without the gradient, a --border-strong border and the
    // check mark in --disabled-foreground.
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    expect(checkboxElement.hasAttribute("data-checked")).toBe(true);
    expect(checkboxElement.hasAttribute("data-disabled")).toBe(true);
    expect(Array.from(checkboxElement.classList)).toEqual(
      expect.arrayContaining([
        "data-checked:data-disabled:bg-none",
        "data-checked:data-disabled:bg-muted",
        "data-checked:data-disabled:border-border-strong",
        "data-checked:data-disabled:text-disabled-foreground",
      ]),
    );
  });

  it("test_render_checkbox_is_skipped_by_tab_when_disabled", () => {
    // Act: the native button form that the app uses (AuthorityForm).
    render(
      <Checkbox
        aria-label="I agree"
        nativeButton
        render={<button type="button" />}
        defaultChecked
        disabled
      />,
    );
    const checkboxElement = screen.getByRole("checkbox", { name: "I agree" });
    checkboxElement.focus();

    // Assert: spec.md §3.6 item 2, `disabled` on the native button, so the
    // box is not focusable.
    expect(checkboxElement.hasAttribute("disabled")).toBe(true);
    expect(document.activeElement).not.toBe(checkboxElement);
  });
});
