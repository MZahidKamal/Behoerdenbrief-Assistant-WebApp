/**
 * Component tests for the shared Button.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Button } from "@/components/ui/button";

describe("Button", () => {
  it("test_click_button_calls_handler_when_enabled", () => {
    // Arrange
    const handleClick = vi.fn();
    render(<Button onClick={handleClick}>Save</Button>);

    // Act
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    // Assert
    expect(handleClick).toHaveBeenCalledTimes(1);
  });

  it("test_click_button_does_not_call_handler_when_disabled", () => {
    // Arrange
    const handleClick = vi.fn();
    render(
      <Button disabled onClick={handleClick}>
        Save
      </Button>,
    );

    // Act
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    // Assert
    expect(handleClick).not.toHaveBeenCalled();
  });

  it("test_render_button_keeps_text_and_marks_busy_when_loading", () => {
    // Arrange
    const handleClick = vi.fn();
    render(
      <Button isLoading onClick={handleClick}>
        Save
      </Button>,
    );
    const buttonElement = screen.getByRole("button", { name: "Save" });

    // Act
    fireEvent.click(buttonElement);

    // Assert
    expect(buttonElement.getAttribute("aria-busy")).toBe("true");
    expect(buttonElement.getAttribute("aria-disabled")).toBe("true");
    expect(buttonElement.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
    expect(handleClick).not.toHaveBeenCalled();
  });

  it("test_render_button_stays_focusable_when_loading", () => {
    // Arrange
    render(<Button isLoading>Save</Button>);
    const buttonElement = screen.getByRole("button", { name: "Save" });

    // Act
    buttonElement.focus();

    // Assert
    expect(document.activeElement).toBe(buttonElement);
  });

  it("test_render_button_uses_destructive_colour_when_variant_is_destructive", () => {
    // Act
    render(<Button variant="destructive">Delete</Button>);

    // Assert
    const buttonElement = screen.getByRole("button", { name: "Delete" });
    expect(buttonElement.className).toContain("bg-destructive");
  });

  it("test_render_button_uses_pressed_colour_when_variant_is_filled", () => {
    // Act
    render(
      <>
        <Button>Save</Button>
        <Button variant="secondary">Send</Button>
        <Button variant="destructive">Delete</Button>
      </>,
    );

    // Assert: each filled variant has its own pressed colour (spec.md §5.2).
    const saveButton = screen.getByRole("button", { name: "Save" });
    const sendButton = screen.getByRole("button", { name: "Send" });
    const deleteButton = screen.getByRole("button", { name: "Delete" });
    expect(Array.from(saveButton.classList)).toContain("active:bg-primary-pressed");
    expect(Array.from(sendButton.classList)).toContain(
      "active:bg-secondary-pressed",
    );
    expect(Array.from(deleteButton.classList)).toContain(
      "active:bg-destructive-pressed",
    );
  });

  it("test_render_button_uses_own_focus_ring_when_variant_is_destructive", () => {
    // Act
    render(<Button variant="destructive">Delete</Button>);

    // Assert: spec.md §3, the destructive outline uses its own colour.
    const buttonElement = screen.getByRole("button", { name: "Delete" });
    expect(Array.from(buttonElement.classList)).toContain(
      "focus-visible:outline-destructive",
    );
  });

  it("test_render_button_shows_spinner_after_text_when_loading", () => {
    // Act
    render(<Button isLoading>Save</Button>);

    // Assert: the text comes first; the spinner stands still with
    // "reduce motion" (UI_DESIGN §13).
    const buttonElement = screen.getByRole("button", { name: "Save" });
    expect(buttonElement.firstChild?.textContent).toBe("Save");
    const spinnerElement = buttonElement.lastElementChild;
    expect(spinnerElement?.tagName.toLowerCase()).toBe("svg");
    expect(Array.from(spinnerElement?.classList ?? [])).toContain(
      "motion-reduce:animate-none",
    );
  });

  it("test_render_button_keeps_background_when_outline_is_disabled", () => {
    // Act
    render(
      <Button variant="outline" disabled>
        Cancel
      </Button>,
    );

    // Assert: only the border and the text turn grey (design.html).
    const buttonElement = screen.getByRole("button", { name: "Cancel" });
    const buttonClassNames = Array.from(buttonElement.classList);
    expect(buttonClassNames).not.toContain("data-disabled:not-aria-busy:bg-muted");
    expect(buttonClassNames).toContain("data-disabled:not-aria-busy:border-border");
  });

  it("test_render_button_uses_v1_1_radius_and_height_when_default", () => {
    // Act
    render(<Button>Save</Button>);

    // Assert: spec.md §5.4 and §5.7; the text may wrap (no nowrap).
    const buttonElement = screen.getByRole("button", { name: "Save" });
    const buttonClassNames = Array.from(buttonElement.classList);
    expect(buttonClassNames).toContain("rounded-button");
    expect(buttonClassNames).toContain("min-h-10");
    expect(buttonClassNames).toContain("pointer-coarse:min-h-11");
    expect(buttonClassNames).not.toContain("whitespace-nowrap");
  });

  it("test_render_button_underlines_link_when_variant_is_link", () => {
    // Act
    render(<Button variant="link">Forgot password?</Button>);

    // Assert: a link is always underlined (spec.md §5.7).
    const buttonElement = screen.getByRole("button", { name: "Forgot password?" });
    expect(Array.from(buttonElement.classList)).toContain("underline");
  });
});
