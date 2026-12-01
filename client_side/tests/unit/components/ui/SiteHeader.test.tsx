/**
 * Component tests for the site header.
 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SiteHeader } from "@/components/ui/SiteHeader";

describe("SiteHeader", () => {
  it("test_render_site_header_shows_app_name_in_banner_when_rendered", () => {
    // Act
    render(<SiteHeader />);

    // Assert
    const bannerElement = screen.getByRole("banner");
    expect(within(bannerElement).getByText("Behördenbrief Assistant")).toBeDefined();
  });
});
