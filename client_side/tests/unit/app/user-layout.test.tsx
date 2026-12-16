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

describe("UserLayout", () => {
  it("test_render_user_layout_wraps_page_in_user_route_guard", () => {
    // Act
    render(
      <UserLayout>
        <p>User page</p>
      </UserLayout>,
    );

    // Assert: the page is inside the guard.
    const userRouteGuard = screen.queryByTestId("user-route-guard");
    expect(userRouteGuard).not.toBeNull();
    expect((userRouteGuard as HTMLElement).textContent).toBe("User page");
  });
});
