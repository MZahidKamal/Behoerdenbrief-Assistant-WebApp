/**
 * Component tests for the home link of the site header (site-header v2.2
 * spec.md §3): its target for every login status, the mark of the open
 * page, and that the logo inside is not mounted again.
 */
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SiteHeaderHomeLink } from "@/components/ui/SiteHeaderHomeLink";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";

// The login status and the open page of each test.
const fakeApp = vi.hoisted(() => ({
  status: "loading" as AuthSessionStatus,
  pathname: "/login",
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({ status: fakeApp.status }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => fakeApp.pathname,
}));

beforeEach(() => {
  fakeApp.status = "loading";
  fakeApp.pathname = "/login";
});

/**
 * Build the home link around a stand-in for the logo. A new element for
 * each render, because React skips a render of the same element.
 *
 * @returns The home link element.
 */
function buildHomeLink() {
  return (
    <SiteHeaderHomeLink>
      <svg data-testid="logo" aria-hidden="true" />
      App name
    </SiteHeaderHomeLink>
  );
}

describe("SiteHeaderHomeLink", () => {
  it.each<[string, AuthSessionStatus, string]>([
    ["start_page", "loading", "/"],
    ["dashboard", "authenticated", "/dashboard"],
    ["start_page", "second_factor_required", "/"],
    ["start_page", "unauthenticated", "/"],
  ])(
    "test_home_link_target_is_%s_when_status_is_%s",
    (_targetName, status, expectedTarget) => {
      // Arrange
      fakeApp.status = status;

      // Act
      render(buildHomeLink());

      // Assert
      const homeLinkElement = screen.getByRole("link");
      expect(homeLinkElement.getAttribute("href")).toBe(expectedTarget);
    },
  );

  it.each<[AuthSessionStatus, string, string | null]>([
    ["authenticated", "/dashboard", "page"],
    ["authenticated", "/profile", null],
    ["unauthenticated", "/", "page"],
    ["unauthenticated", "/login", null],
    ["loading", "/dashboard", null],
  ])(
    "test_home_link_marks_open_page_only_on_its_own_target_%s_%s",
    (status, pathname, expectedAriaCurrent) => {
      // Arrange
      fakeApp.status = status;
      fakeApp.pathname = pathname;

      // Act
      render(buildHomeLink());

      // Assert
      const homeLinkElement = screen.getByRole("link");
      expect(homeLinkElement.getAttribute("aria-current")).toBe(
        expectedAriaCurrent,
      );
    },
  );

  it("test_home_link_keeps_its_elements_when_login_state_changes", () => {
    // Arrange
    const { rerender } = render(buildHomeLink());
    const linkElementBefore = screen.getByRole("link");
    const logoElementBefore = screen.getByTestId("logo");
    fakeApp.status = "authenticated";

    // Act
    rerender(buildHomeLink());

    // Assert: a new target, but the same elements, so the logo does not
    // play its motion again and the link keeps the focus.
    expect(screen.getByRole("link").getAttribute("href")).toBe("/dashboard");
    expect(screen.getByRole("link")).toBe(linkElementBefore);
    expect(screen.getByTestId("logo")).toBe(logoElementBefore);
  });
});
