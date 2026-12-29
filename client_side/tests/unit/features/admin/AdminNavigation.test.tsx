/**
 * Component tests for the admin navigation (UI_DESIGN §7.3, MEMORY D-293).
 * The navigation reads its texts with next-intl, so each test renders it
 * inside NextIntlClientProvider with the real English messages. The path
 * of the open page comes from a fake App Router.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import { AdminNavigation } from "@/features/admin/components/AdminNavigation";
import englishMessages from "@/messages/en.json";

// The mock is created before vi.mock runs, so the factory can use it.
const { fakeNavigation } = vi.hoisted(() => ({
  fakeNavigation: { pathname: "/admin/authorities" },
}));

vi.mock("next/navigation", () => ({
  usePathname: () => fakeNavigation.pathname,
}));

// Short name for the English texts the tests look for.
const adminNavigationTexts = englishMessages.adminNavigation;

/**
 * Render the navigation on the given page.
 *
 * @param pathname - The path of the open page.
 */
function renderAdminNavigation(pathname: string): void {
  fakeNavigation.pathname = pathname;
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <AdminNavigation />
    </NextIntlClientProvider>,
  );
}

/**
 * Find a link by its text.
 *
 * @param linkText - The visible text of the link.
 * @returns The link element.
 */
function getLink(linkText: string): HTMLElement {
  return screen.getByRole("link", { name: linkText });
}

describe("AdminNavigation", () => {
  it("test_render_admin_navigation_has_accessible_name", () => {
    // Act
    renderAdminNavigation("/admin/authorities");

    // Assert
    const navigation = screen.queryByRole("navigation", {
      name: adminNavigationTexts.navigationLabel,
    });
    expect(navigation).not.toBeNull();
  });

  it("test_render_admin_navigation_shows_admin_label", () => {
    // Act
    renderAdminNavigation("/admin/authorities");

    // Assert
    const adminLabel = screen.queryByText(adminNavigationTexts.adminLabel);
    expect(adminLabel).not.toBeNull();
    expect((adminLabel as HTMLElement).closest("nav")).not.toBeNull();
  });

  it("test_render_admin_navigation_links_to_authorities_page", () => {
    // Act
    renderAdminNavigation("/admin/authorities");

    // Assert: the six page links and the back link, nothing else.
    expect(getLink(adminNavigationTexts.authoritiesLink).getAttribute("href")).toBe(
      "/admin/authorities",
    );
    expect(screen.getAllByRole("link")).toHaveLength(7);
  });

  it.each([
    ["/admin/users", adminNavigationTexts.usersLink],
    ["/admin/billing", adminNavigationTexts.billingLink],
    ["/admin/mcp-tokens", adminNavigationTexts.mcpTokensLink],
    ["/admin/audit-log", adminNavigationTexts.auditLogLink],
  ])(
    "test_render_admin_navigation_links_to_%s_and_marks_it",
    (path, linkText) => {
      // Act
      renderAdminNavigation(path);

      // Assert
      const link = getLink(linkText);
      expect(link.getAttribute("href")).toBe(path);
      expect(link.getAttribute("aria-current")).toBe("page");
    },
  );

  it("test_render_admin_navigation_links_to_sources_page_and_marks_it", () => {
    // Act
    renderAdminNavigation("/admin/sources");

    // Assert
    const sourcesLink = getLink(adminNavigationTexts.knowledgeSourcesLink);
    expect(sourcesLink.getAttribute("href")).toBe("/admin/sources");
    expect(sourcesLink.getAttribute("aria-current")).toBe("page");
  });

  it("test_render_admin_navigation_marks_open_page_as_current", () => {
    // Act
    renderAdminNavigation("/admin/authorities");

    // Assert
    expect(
      getLink(adminNavigationTexts.authoritiesLink).getAttribute("aria-current"),
    ).toBe("page");
    expect(
      getLink(adminNavigationTexts.userAreaLink).getAttribute("aria-current"),
    ).toBeNull();
  });

  it("test_render_admin_navigation_marks_no_link_on_other_page", () => {
    // Act
    renderAdminNavigation("/admin/sources");

    // Assert
    expect(
      getLink(adminNavigationTexts.authoritiesLink).getAttribute("aria-current"),
    ).toBeNull();
  });

  it("test_render_admin_navigation_links_back_to_user_area", () => {
    // Act
    renderAdminNavigation("/admin/authorities");

    // Assert
    expect(getLink(adminNavigationTexts.userAreaLink).getAttribute("href")).toBe(
      "/dashboard",
    );
  });

  it("test_render_admin_navigation_open_page_link_is_medium_weight", () => {
    // Act
    renderAdminNavigation("/admin/authorities");

    // Assert: weight 500, not 600, so Bengali keeps its shapes (the
    // developer's decision).
    const openPageLinkClassNames = Array.from(
      getLink(adminNavigationTexts.authoritiesLink).classList,
    );
    expect(openPageLinkClassNames).toContain("font-medium");
    expect(openPageLinkClassNames).not.toContain("font-semibold");
  });
});
