/**
 * Component tests for the shared DisabledLink. The tests use a neutral
 * example text; real UI text always comes from the message files.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DisabledLink } from "@/components/ui/DisabledLink";

/**
 * Give the element that shows the text; it fails on its own assert.
 *
 * @param linkText - The visible text of the disabled link.
 * @returns The disabled link element.
 */
function getDisabledLink(linkText: string): HTMLElement {
  const linkElement = screen.queryByText(linkText);
  expect(linkElement).not.toBeNull();
  return linkElement as HTMLElement;
}

describe("DisabledLink", () => {
  it("test_render_disabled_link_is_aria_disabled_text_without_href", () => {
    // Act
    render(<DisabledLink>Download</DisabledLink>);

    // Assert: Design System v2.2 spec.md §3.6 item 4, a link that cannot be
    // used is text, not `<a href>`, with aria-disabled="true".
    const linkElement = getDisabledLink("Download");
    expect(linkElement.tagName).toBe("SPAN");
    expect(linkElement.getAttribute("href")).toBeNull();
    expect(linkElement.getAttribute("aria-disabled")).toBe("true");
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("test_render_disabled_link_is_skipped_by_tab", () => {
    // Act
    render(<DisabledLink>Download</DisabledLink>);
    const linkElement = getDisabledLink("Download");
    linkElement.focus();

    // Assert: spec.md §3.6 item 4, it is not focusable.
    expect(linkElement.getAttribute("tabindex")).toBeNull();
    expect(document.activeElement).not.toBe(linkElement);
  });

  it("test_render_disabled_link_has_dotted_underline_in_disabled_colour", () => {
    // Act
    render(<DisabledLink>Download</DisabledLink>);

    // Assert: design.html `.link.dis`, --disabled-foreground with a dotted
    // underline in the same colour, and the not-allowed cursor.
    expect(Array.from(getDisabledLink("Download").classList)).toEqual(
      expect.arrayContaining([
        "text-disabled-foreground",
        "underline",
        "decoration-dotted",
        "decoration-current",
        "underline-offset-3",
        "cursor-not-allowed",
      ]),
    );
  });
});
