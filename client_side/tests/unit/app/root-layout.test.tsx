/**
 * Component tests for the root layout.
 * The layout returns the <html> element, which cannot be rendered inside a
 * test container, so it is rendered to an HTML string instead.
 * next/font only works inside the Next.js build, so the tests use a fake.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import RootLayout from "@/app/layout";

// Each fake font gives only the CSS variable class that the layout uses.
vi.mock("next/font/google", () => ({
  Noto_Sans: () => ({ variable: "noto-sans-variable" }),
  Noto_Sans_Bengali: () => ({ variable: "noto-sans-bengali-variable" }),
}));

/**
 * Render the root layout around a child and parse it into a document.
 *
 * @returns The parsed document.
 */
function renderRootLayoutToDocument(): Document {
  const htmlMarkup = renderToStaticMarkup(
    <RootLayout params={Promise.resolve({})}>
      <p>Child content</p>
    </RootLayout>,
  );
  return new DOMParser().parseFromString(htmlMarkup, "text/html");
}

describe("RootLayout", () => {
  it("test_render_root_layout_puts_children_inside_main_when_rendered", () => {
    // Act
    const renderedDocument = renderRootLayoutToDocument();

    // Assert
    const mainElements = renderedDocument.querySelectorAll("main");
    expect(mainElements).toHaveLength(1);
    expect(mainElements[0].id).toBe("main-content");
    expect(mainElements[0].innerHTML).toBe("<p>Child content</p>");
  });

  it("test_render_root_layout_shows_header_before_main_when_rendered", () => {
    // Act
    const renderedDocument = renderRootLayoutToDocument();

    // Assert
    const bodyChildNames = Array.from(renderedDocument.body.children).map(
      (childElement) => childElement.tagName,
    );
    expect(bodyChildNames).toEqual(["HEADER", "MAIN"]);
  });

  it("test_render_root_layout_adds_language_and_font_variables_when_rendered", () => {
    // Act
    const renderedDocument = renderRootLayoutToDocument();

    // Assert
    const htmlElement = renderedDocument.documentElement;
    expect(htmlElement.lang).toBe("en");
    expect(htmlElement.classList).toContain("noto-sans-variable");
    expect(htmlElement.classList).toContain("noto-sans-bengali-variable");
  });
});
