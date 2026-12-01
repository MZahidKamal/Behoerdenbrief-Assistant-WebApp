/**
 * Component tests for the start page placeholder.
 * The root layout owns the main element, so the page must not add one.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import HomePage from "@/app/page";

describe("HomePage", () => {
  it("test_render_home_page_shows_section_without_main_when_page_opens", () => {
    // Act
    const { container } = render(<HomePage />);

    // Assert
    expect(container.querySelector("section")).not.toBeNull();
    expect(screen.queryByRole("main")).toBeNull();
  });
});
