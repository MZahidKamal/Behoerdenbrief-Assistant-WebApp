/**
 * Component tests for the shared ErrorSummary.
 */
import { render, screen } from "@testing-library/react";
import { createRef } from "react";
import { describe, expect, it } from "vitest";

import { ErrorSummary } from "@/components/ui/ErrorSummary";

// Two errors in the order of a form.
const errorSummaryItems = [
  { targetId: "login-email", text: "Email: Please fill in this field." },
  { targetId: "login-password", text: "Password: Please fill in this field." },
];

/**
 * Give the error summary; it fails on its own assert.
 *
 * @returns The element with the alert role.
 */
function getErrorSummary(): HTMLElement {
  const errorSummaryElement = screen.queryByRole("alert");
  expect(errorSummaryElement).not.toBeNull();
  return errorSummaryElement as HTMLElement;
}

describe("ErrorSummary", () => {
  it("test_render_error_summary_can_take_focus_only_by_script", () => {
    // Act
    render(
      <ErrorSummary title="Please fix the following:" items={errorSummaryItems} />,
    );

    // Assert: tabIndex -1 keeps it out of the Tab order (spec.md §3).
    expect(getErrorSummary().getAttribute("tabindex")).toBe("-1");
  });

  it("test_render_error_summary_shows_title_and_hides_icon", () => {
    // Act
    render(
      <ErrorSummary title="Please fix the following:" items={errorSummaryItems} />,
    );

    // Assert
    const errorSummaryElement = getErrorSummary();
    expect(screen.queryByText("Please fix the following:")).not.toBeNull();
    const iconElement = errorSummaryElement.querySelector("svg");
    expect(iconElement?.getAttribute("aria-hidden")).toBe("true");
  });

  it("test_render_error_summary_links_each_item_to_its_field_in_order", () => {
    // Act
    render(
      <ErrorSummary title="Please fix the following:" items={errorSummaryItems} />,
    );

    // Assert
    const linkElements = screen.queryAllByRole("link");
    expect(linkElements.map((linkElement) => linkElement.textContent)).toEqual([
      "Email: Please fill in this field.",
      "Password: Please fill in this field.",
    ]);
    expect(
      linkElements.map((linkElement) => linkElement.getAttribute("href")),
    ).toEqual(["#login-email", "#login-password"]);
  });

  it("test_render_error_summary_takes_focus_through_ref", () => {
    // Arrange
    const errorSummaryRef = createRef<HTMLDivElement>();
    render(
      <ErrorSummary
        ref={errorSummaryRef}
        title="Please fix the following:"
        items={errorSummaryItems}
      />,
    );

    // Act: the form moves the focus after a failed submit.
    errorSummaryRef.current?.focus();

    // Assert
    expect(document.activeElement).toBe(getErrorSummary());
  });

  it("test_render_error_summary_uses_v1_1_border_and_focus_ring", () => {
    // Act
    render(
      <ErrorSummary title="Please fix the following:" items={errorSummaryItems} />,
    );

    // Assert: design.html, error summary; the ring shows also after a
    // focus by script (UI_DESIGN §12).
    const errorSummaryClassNames = Array.from(getErrorSummary().classList);
    expect(errorSummaryClassNames).toContain("border-2");
    expect(errorSummaryClassNames).toContain("border-destructive");
    expect(errorSummaryClassNames).toContain("bg-danger-background");
    expect(errorSummaryClassNames).toContain("rounded-alert");
    expect(errorSummaryClassNames).toContain("focus:outline-ring");
  });

  it("test_render_error_summary_links_are_24px_high_blocks", () => {
    // Act
    render(
      <ErrorSummary title="Please fix the following:" items={errorSummaryItems} />,
    );

    // Assert: every link is an inline block on a 24px line, the target
    // size of WCAG 2.2 AA (MEMORY D-298).
    for (const linkElement of screen.queryAllByRole("link")) {
      const linkClassNames = Array.from(linkElement.classList);
      expect(linkClassNames).toContain("inline-block");
      expect(linkClassNames).toContain("leading-6");
    }
    expect(screen.queryAllByRole("link")).toHaveLength(2);
  });
});
