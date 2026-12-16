/**
 * Component tests for the redirect of a logged-in user from the start,
 * login and register pages (SCREENS §1.1, MEMORY D-237). The App Router
 * and the login status are fakes.
 */
import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeLoginState, fakeRouter } = vi.hoisted(() => ({
  fakeLoginState: { status: "loading" as AuthSessionStatus },
  fakeRouter: { replace: vi.fn(), push: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => fakeRouter,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: fakeLoginState.status,
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

/**
 * Render the redirect with the given first status.
 *
 * @param firstStatus - The login status of the first render.
 * @returns A function that changes the status and renders again.
 */
function renderLoggedInUserRedirect(firstStatus: AuthSessionStatus) {
  fakeLoginState.status = firstStatus;
  const { rerender } = render(<LoggedInUserRedirect />);

  function changeStatus(nextStatus: AuthSessionStatus) {
    fakeLoginState.status = nextStatus;
    // A new element, so React renders again with the changed status.
    rerender(<LoggedInUserRedirect />);
  }

  return { changeStatus };
}

beforeEach(() => {
  fakeRouter.replace.mockReset();
  fakeRouter.push.mockReset();
});

describe("LoggedInUserRedirect", () => {
  it("test_logged_in_user_redirect_replaces_with_dashboard_when_logged_in", () => {
    // Act: the page opens while a user is logged in.
    renderLoggedInUserRedirect("authenticated");

    // Assert
    expect(fakeRouter.replace).toHaveBeenCalledTimes(1);
    expect(fakeRouter.replace).toHaveBeenCalledWith("/dashboard");
  });

  it("test_logged_in_user_redirect_stays_when_first_status_is_logged_out", () => {
    // Act
    renderLoggedInUserRedirect("unauthenticated");

    // Assert
    expect(fakeRouter.replace).not.toHaveBeenCalled();
  });

  it("test_logged_in_user_redirect_stays_when_user_logs_in_on_the_page", () => {
    // Arrange: a visitor opens the login page.
    const { changeStatus } = renderLoggedInUserRedirect("unauthenticated");

    // Act: the login on the page succeeds; LoginForm picks the next page.
    changeStatus("authenticated");

    // Assert
    expect(fakeRouter.replace).not.toHaveBeenCalled();
  });

  it("test_logged_in_user_redirect_waits_while_status_is_loading", () => {
    // Arrange: the stored session is not known yet.
    const { changeStatus } = renderLoggedInUserRedirect("loading");
    expect(fakeRouter.replace).not.toHaveBeenCalled();

    // Act: Supabase reports the stored session.
    changeStatus("authenticated");

    // Assert
    expect(fakeRouter.replace).toHaveBeenCalledTimes(1);
    expect(fakeRouter.replace).toHaveBeenCalledWith("/dashboard");
  });
});
