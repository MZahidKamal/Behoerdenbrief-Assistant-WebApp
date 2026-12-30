/**
 * Component tests for the redirect of a logged-in user from the start,
 * login and register pages (SCREENS §1.1, MEMORY D-237). The App Router
 * and the login status are fakes.
 */
import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LoggedInUserRedirect } from "@/features/users/components/LoggedInUserRedirect";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import englishMessages from "@/messages/en.json";

// Invented page content inside the redirect.
const pageText = "Login form";
const loadingText = englishMessages.loggedInUserRedirect.loadingText;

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
  const buildElement = () => (
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <LoggedInUserRedirect>
        <p>{pageText}</p>
      </LoggedInUserRedirect>
    </NextIntlClientProvider>
  );
  const { rerender } = render(buildElement());

  function changeStatus(nextStatus: AuthSessionStatus) {
    fakeLoginState.status = nextStatus;
    // A new element, so React renders again with the changed status.
    rerender(buildElement());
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

  it("test_logged_in_user_redirect_shows_page_when_2fa_code_is_missing", () => {
    // Act: a reload during the 2FA code step (MEMORY D-292).
    renderLoggedInUserRedirect("second_factor_required");

    // Assert: the login page asks for the code.
    expect(fakeRouter.replace).not.toHaveBeenCalled();
    expect(screen.queryByText(pageText)).not.toBeNull();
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

  it("test_logged_in_user_redirect_shows_loading_text_while_loading", () => {
    // Act: the stored session is not known yet.
    renderLoggedInUserRedirect("loading");

    // Assert: the form is hidden, the loading text shows.
    const loadingElement = screen.queryByRole("status");
    expect(loadingElement).not.toBeNull();
    expect((loadingElement as HTMLElement).textContent).toBe(loadingText);
    expect(screen.queryByText(pageText)).toBeNull();
  });

  it("test_logged_in_user_redirect_centres_loading_text", () => {
    // Act
    renderLoggedInUserRedirect("loading");

    // Assert: spinner and text sit centred (S-03 spec.md §3.2).
    const loadingElement = screen.queryByRole("status");
    expect(loadingElement).not.toBeNull();
    const wrapperClassNames = Array.from(
      (loadingElement as HTMLElement).parentElement?.classList ?? [],
    );
    expect(wrapperClassNames).toEqual(
      expect.arrayContaining(["flex", "justify-center", "py-12"]),
    );
  });

  it("test_logged_in_user_redirect_shows_children_when_logged_out", () => {
    // Act
    renderLoggedInUserRedirect("unauthenticated");

    // Assert
    expect(screen.queryByText(pageText)).not.toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("test_logged_in_user_redirect_hides_children_when_logged_in", () => {
    // Act: the page opens while a user is logged in.
    renderLoggedInUserRedirect("authenticated");

    // Assert: until /dashboard opens, only the loading text shows.
    expect(screen.queryByText(pageText)).toBeNull();
    expect(screen.queryByRole("status")).not.toBeNull();
  });

  it("test_logged_in_user_redirect_keeps_children_after_login_on_the_page", () => {
    // Arrange: a visitor opens the login page.
    const { changeStatus } = renderLoggedInUserRedirect("unauthenticated");

    // Act: the login on the page succeeds.
    changeStatus("authenticated");

    // Assert: the form stays until its own redirect.
    expect(screen.queryByText(pageText)).not.toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("test_logged_in_user_redirect_without_children_shows_nothing_while_loading", () => {
    // Arrange: the home page uses the redirect without children.
    fakeLoginState.status = "loading";

    // Act
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <LoggedInUserRedirect />
      </NextIntlClientProvider>,
    );

    // Assert: no loading text; the page's own content stays alone.
    expect(screen.queryByRole("status")).toBeNull();
    expect(container.innerHTML).toBe("");
  });

  // The stored session could not be refreshed at first (T-467).
  it("test_logged_in_user_redirect_never_leaves_a_form_for_a_late_session", () => {
    // Arrange
    const { changeStatus } = renderLoggedInUserRedirect("loading");
    changeStatus("session_unavailable");
    expect(screen.queryByText(pageText)).not.toBeNull();

    // Act
    changeStatus("authenticated");

    // Assert
    expect(screen.queryByText(pageText)).not.toBeNull();
    expect(fakeRouter.replace).not.toHaveBeenCalled();
  });

  it("test_logged_in_user_redirect_leaves_the_start_page_for_a_late_session", () => {
    // Arrange
    const buildElement = () => (
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <LoggedInUserRedirect />
      </NextIntlClientProvider>
    );
    fakeLoginState.status = "session_unavailable";
    const { rerender } = render(buildElement());
    expect(fakeRouter.replace).not.toHaveBeenCalled();

    // Act
    fakeLoginState.status = "authenticated";
    rerender(buildElement());

    // Assert
    expect(fakeRouter.replace).toHaveBeenCalledExactlyOnceWith("/dashboard");
  });

  it("test_logged_in_user_redirect_without_children_still_goes_to_dashboard", () => {
    // Arrange
    fakeLoginState.status = "authenticated";

    // Act
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <LoggedInUserRedirect />
      </NextIntlClientProvider>,
    );

    // Assert
    expect(fakeRouter.replace).toHaveBeenCalledTimes(1);
    expect(fakeRouter.replace).toHaveBeenCalledWith("/dashboard");
  });
});
