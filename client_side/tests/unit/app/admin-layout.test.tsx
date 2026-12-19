/**
 * Component tests for the layout of the admin pages (SCREENS S-16, MEMORY
 * D-293). Both guards and the navigation are fakes that mark where they
 * are; their own behaviour is tested in their own test files.
 */
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import AdminLayout from "@/app/admin/layout";

vi.mock("@/features/users/components/UserRouteGuard", () => ({
  UserRouteGuard: ({ children }: { children: ReactNode }) => (
    <div data-testid="user-route-guard">{children}</div>
  ),
}));

vi.mock("@/features/admin/components/AdminRouteGuard", () => ({
  AdminRouteGuard: ({ children }: { children: ReactNode }) => (
    <div data-testid="admin-route-guard">{children}</div>
  ),
}));

vi.mock("@/features/admin/components/AdminNavigation", () => ({
  AdminNavigation: () => <nav data-testid="admin-navigation" />,
}));

describe("AdminLayout", () => {
  it("test_render_admin_layout_wraps_page_in_both_guards", () => {
    // Act
    render(
      <AdminLayout>
        <p>Admin page</p>
      </AdminLayout>,
    );

    // Assert: the user guard is outside, the admin guard inside it, and the
    // navigation and the page are inside the admin guard.
    const userRouteGuard = screen.getByTestId("user-route-guard");
    const adminRouteGuard = screen.getByTestId("admin-route-guard");
    expect(userRouteGuard.contains(adminRouteGuard)).toBe(true);
    expect(
      adminRouteGuard.contains(screen.getByTestId("admin-navigation")),
    ).toBe(true);
    expect(adminRouteGuard.contains(screen.getByText("Admin page"))).toBe(true);
  });
});
