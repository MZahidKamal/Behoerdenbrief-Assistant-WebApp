/**
 * Component tests for the layout of the user pages (SCREENS §1.1, MEMORY
 * D-237). The route guard is a fake that marks where it wraps the page;
 * its own behaviour is tested in UserRouteGuard.test.tsx.
 */
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import UserLayout from "@/app/(user)/layout";

vi.mock("@/features/users/components/UserRouteGuard", () => ({
  UserRouteGuard: ({ children }: { children: ReactNode }) => (
    <div data-testid="user-route-guard">{children}</div>
  ),
}));

// The banner has its own tests (ReadOnlyBanner.test.tsx).
vi.mock("@/features/billing/components/ReadOnlyBanner", () => ({
  ReadOnlyBanner: () => <p>Banner</p>,
}));

// The navigation has its own tests (UserNavigation.test.tsx).
vi.mock("@/features/users/components/UserNavigation", () => ({
  UserNavigation: () => <p>Navigation</p>,
}));

describe("UserLayout", () => {
  it("test_render_user_layout_puts_navigation_and_banner_above_page", () => {
    // Act
    render(
      <UserLayout>
        <p>User page</p>
      </UserLayout>,
    );

    // Assert: all are inside the guard, the navigation first.
    const userRouteGuard = screen.queryByTestId("user-route-guard");
    expect(userRouteGuard).not.toBeNull();
    expect((userRouteGuard as HTMLElement).textContent).toBe(
      "NavigationBannerUser page",
    );
  });
});
