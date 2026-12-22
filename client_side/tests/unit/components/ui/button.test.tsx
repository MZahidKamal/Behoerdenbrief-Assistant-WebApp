/**
 * Component tests for the shared Button.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Button, linkClassName } from "@/components/ui/button";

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

    // Assert: an outline look with the destructive text and a 40 % border
    // (Design System v2.1 spec.md §3.4).
    const buttonElement = screen.getByRole("button", { name: "Delete" });
    const buttonClassNames = Array.from(buttonElement.classList);
    expect(buttonClassNames).toContain("text-destructive");
    expect(buttonClassNames).toContain("border-destructive/40");
    expect(buttonClassNames).not.toContain("bg-destructive");
  });

  it("test_render_button_uses_pressed_colour_when_variant_is_filled", () => {
    // Act
    render(
      <>
        <Button>Save</Button>
        <Button variant="secondary">Send</Button>
      </>,
    );

    // Assert: the primary button turns flat --primary, the secondary
    // button --secondary-pressed (spec.md §3.4, §5.6).
    const saveButton = screen.getByRole("button", { name: "Save" });
    const sendButton = screen.getByRole("button", { name: "Send" });
    expect(Array.from(saveButton.classList)).toEqual(
      expect.arrayContaining(["active:bg-none", "active:bg-primary"]),
    );
    expect(Array.from(sendButton.classList)).toContain(
      "active:bg-secondary-pressed",
    );
  });

  it("test_render_button_uses_shared_focus_ring_when_variant_is_destructive", () => {
    // Act
    render(<Button variant="destructive">Delete</Button>);

    // Assert: every button gets the 2px --ring outline (spec.md §3.2).
    const buttonElement = screen.getByRole("button", { name: "Delete" });
    expect(Array.from(buttonElement.classList)).not.toContain(
      "focus-visible:outline-destructive",
    );
  });

  it("test_render_button_is_filled_red_when_variant_is_destructive_filled", () => {
    // Act
    render(<Button variant="destructive-filled">Turn off</Button>);

    // Assert: the red fill with the page colour as text (S-13 v2.3
    // design.html `btn-destructive`).
    const buttonElement = screen.getByRole("button", { name: "Turn off" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining([
        "bg-destructive",
        "text-background",
        "hover:bg-destructive-hover",
        "active:bg-destructive-pressed",
      ]),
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

    // Assert: only the text turns grey; the border stays (design.html).
    const buttonElement = screen.getByRole("button", { name: "Cancel" });
    const buttonClassNames = Array.from(buttonElement.classList);
    expect(buttonClassNames).not.toContain("data-disabled:not-aria-busy:bg-muted");
    expect(buttonClassNames).toContain(
      "data-disabled:not-aria-busy:text-subtle-foreground",
    );
    expect(buttonClassNames).toContain("border-border-strong");
  });

  it("test_render_button_greys_out_with_subtle_text_when_primary_is_disabled", () => {
    // Act
    render(<Button disabled>Save</Button>);

    // Assert: --muted with --subtle-foreground, no gradient (spec.md §3.4).
    const buttonElement = screen.getByRole("button", { name: "Save" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining([
        "data-disabled:not-aria-busy:bg-none",
        "data-disabled:not-aria-busy:bg-muted",
        "data-disabled:not-aria-busy:text-subtle-foreground",
      ]),
    );
  });

  it("test_render_button_shows_gradient_when_variant_is_default", () => {
    // Act
    render(<Button>Save</Button>);

    // Assert: a gradient from --primary-highlight to --primary
    // (spec.md §3.4); the browser test checks the colours.
    const buttonElement = screen.getByRole("button", { name: "Save" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining([
        "bg-linear-to-b/srgb",
        "from-primary-highlight",
        "to-primary",
      ]),
    );
  });

  it("test_render_button_uses_v2_1_radius_height_and_text_when_default", () => {
    // Act
    render(<Button>Save</Button>);

    // Assert: 36px, 44px on touch, 10px corners and the button text token
    // (spec.md §3.5, §5.3); the text may wrap (no nowrap).
    const buttonElement = screen.getByRole("button", { name: "Save" });
    const buttonClassNames = Array.from(buttonElement.classList);
    expect(buttonClassNames).toContain("rounded-button");
    expect(buttonClassNames).toContain("min-h-9");
    expect(buttonClassNames).toContain("pointer-coarse:min-h-11");
    expect(buttonClassNames).toContain("text-button");
    expect(buttonClassNames).not.toContain("whitespace-nowrap");
  });

  it("test_render_button_is_32px_with_13px_text_when_size_is_sm", () => {
    // Act
    render(<Button size="sm">Send</Button>);

    // Assert: 32px, 44px on touch, 13px text; a Bengali line is 21px, so
    // the line height stays at 1.6 or more (DESIGN_HANDOFF §5).
    const buttonElement = screen.getByRole("button", { name: "Send" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining([
        "min-h-8",
        "pointer-coarse:min-h-11",
        "text-[13px]",
        "[&:lang(bn)]:leading-[21px]",
      ]),
    );
  });

  it("test_render_button_is_36px_square_when_size_is_icon", () => {
    // Act
    render(
      <Button size="icon" aria-label="Show password">
        <span aria-hidden="true">x</span>
      </Button>,
    );

    // Assert: 36 × 36px, 44px on touch (spec.md §3.4 "Sizes").
    const buttonElement = screen.getByRole("button", { name: "Show password" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining(["size-9", "pointer-coarse:size-11"]),
    );
  });

  it("test_render_button_is_44px_high_when_size_is_lg", () => {
    // Act
    render(<Button size="lg">Log in</Button>);

    // Assert: the size lg of the full-width main button on auth pages
    // (spec.md §3.5), also 44px on touch.
    const buttonElement = screen.getByRole("button", { name: "Log in" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining(["min-h-11", "px-5"]),
    );
  });

  it("test_render_button_underlines_link_when_variant_is_link", () => {
    // Act
    render(<Button variant="link">Forgot password?</Button>);

    // Assert: --accent-text, always underlined at 40 % with a 3px offset
    // (spec.md §3.4).
    const buttonElement = screen.getByRole("button", { name: "Forgot password?" });
    expect(Array.from(buttonElement.classList)).toEqual(
      expect.arrayContaining([
        "text-accent-text",
        "underline",
        "decoration-accent-text/40",
        "underline-offset-3",
      ]),
    );
  });

  it("test_link_class_name_uses_accent_text_with_3px_underline_offset", () => {
    // Assert: the plain text link of spec.md §3.4 "Link": --accent-text,
    // underlined at 40 % with a 3px offset, --primary-highlight when pressed.
    expect(linkClassName.split(" ")).toEqual(
      expect.arrayContaining([
        "text-accent-text",
        "underline",
        "decoration-accent-text/40",
        "underline-offset-3",
        "active:text-primary-highlight",
      ]),
    );
  });

  it("test_render_button_uses_foreground_at_10_percent_when_ghost_is_pressed", () => {
    // Act
    render(<Button variant="ghost">Show</Button>);

    // Assert: Design System v2.2 spec.md §3.6 item 3, ghost pressed is
    // --foreground at 10 % (the shared scale .98 stays).
    const buttonClassNames = Array.from(
      screen.getByRole("button", { name: "Show" }).classList,
    );
    expect(buttonClassNames).toEqual(
      expect.arrayContaining(["active:bg-foreground/10", "active:scale-[0.98]"]),
    );
    expect(buttonClassNames).not.toContain("active:bg-secondary-strong");
  });

  it("test_render_button_uses_disabled_text_when_ghost_is_disabled", () => {
    // Act
    render(
      <Button variant="ghost" disabled>
        Show
      </Button>,
    );

    // Assert: spec.md §3.6 item 3, a disabled ghost button has
    // --disabled-foreground text and no fill.
    const buttonClassNames = Array.from(
      screen.getByRole("button", { name: "Show" }).classList,
    );
    expect(buttonClassNames).toContain(
      "data-disabled:not-aria-busy:text-disabled-foreground",
    );
    expect(buttonClassNames).not.toContain(
      "data-disabled:not-aria-busy:text-subtle-foreground",
    );
    expect(buttonClassNames).not.toContain("data-disabled:not-aria-busy:bg-muted");
  });

  it("test_render_button_uses_disabled_text_when_secondary_is_disabled", () => {
    // Act
    render(
      <Button variant="secondary" disabled>
        Send
      </Button>,
    );

    // Assert: spec.md §3.4 (v2.2), a disabled secondary button is --muted
    // with --disabled-foreground text.
    const buttonClassNames = Array.from(
      screen.getByRole("button", { name: "Send" }).classList,
    );
    expect(buttonClassNames).toEqual(
      expect.arrayContaining([
        "data-disabled:not-aria-busy:bg-muted",
        "data-disabled:not-aria-busy:text-disabled-foreground",
      ]),
    );
    expect(buttonClassNames).not.toContain(
      "data-disabled:not-aria-busy:text-subtle-foreground",
    );
  });

  it("test_link_class_name_shows_full_underline_on_hover", () => {
    // Assert: spec.md §3.6 item 4, a hovered link shows the full underline
    // in its own colour; the colour does not change.
    const linkClassNames = linkClassName.split(" ");
    expect(linkClassNames).toContain("hover:decoration-current");
    expect(linkClassNames).not.toContain("hover:text-primary-hover");
  });
});
