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
});
