/**
 * Component tests for the shared LoadingText.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LoadingText } from "@/components/ui/LoadingText";

/**
 * Give the loading text; it fails on its own assert.
 *
 * @returns The element with the status role.
 */
function getLoadingText(): HTMLElement {
  const loadingTextElement = screen.queryByRole("status");
  expect(loadingTextElement).not.toBeNull();
  return loadingTextElement as HTMLElement;
}

describe("LoadingText", () => {
  it("test_render_loading_text_shows_text_with_status_role", () => {
    // Act
    render(<LoadingText text="Checking your login …" />);

    // Assert: the spinner adds no text for screen readers.
    expect(getLoadingText().textContent).toBe("Checking your login …");
  });

  it("test_render_loading_text_hides_spinner_from_screen_readers", () => {
    // Act
    render(<LoadingText text="Loading your account …" />);

    // Assert
    const spinnerElement = getLoadingText().querySelector("svg");
    expect(spinnerElement?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_render_loading_text_stops_spinner_when_motion_is_reduced", () => {
    // Act
    render(<LoadingText text="Checking the link …" />);

    // Assert: spec.md §5.6, spinners stand still with reduce motion.
    const spinnerElement = getLoadingText().querySelector("svg");
    const spinnerClassNames = (spinnerElement?.getAttribute("class") ?? "").split(
      " ",
    );
    expect(spinnerClassNames).toContain("animate-spin");
    expect(spinnerClassNames).toContain("motion-reduce:animate-none");
  });

  it("test_render_loading_text_uses_muted_foreground_colour", () => {
    // Act
    render(<LoadingText text="Checking your login …" />);

    // Assert: design.html, loading text.
    const loadingTextClassNames = Array.from(getLoadingText().classList);
    expect(loadingTextClassNames).toContain("text-muted-foreground");
    expect(loadingTextClassNames).not.toContain("text-foreground");
  });

  it("test_render_loading_text_shows_text_first_then_16px_accent_spinner", () => {
    // Act
    render(<LoadingText text="Checking your login …" />);

    // Assert: design.html, loading text: the text, then a 16px spinner in
    // --accent-text, 10px apart.
    const loadingTextElement = getLoadingText();
    expect(loadingTextElement.firstChild?.nodeType).toBe(Node.TEXT_NODE);
    const spinnerElement = loadingTextElement.lastElementChild;
    expect(spinnerElement?.tagName.toLowerCase()).toBe("svg");
    const spinnerClassNames = (spinnerElement?.getAttribute("class") ?? "").split(
      " ",
    );
    expect(spinnerClassNames).toEqual(
      expect.arrayContaining(["size-4", "text-accent-text"]),
    );
    expect(spinnerClassNames).not.toContain("text-primary");
    expect(Array.from(loadingTextElement.classList)).toContain("gap-2.5");
  });
});
