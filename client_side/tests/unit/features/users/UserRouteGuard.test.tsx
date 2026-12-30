/**
 * Component tests for the user route guard (SCREENS §1.1, MEMORY D-237).
 * The guard reads its texts with next-intl and `GET /me` with TanStack
 * Query, so each test renders it inside both providers with the real
 * English messages. The API client, the App Router and the login status
 * are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { UserRouteGuard } from "@/features/users/components/UserRouteGuard";
import { ApiError } from "@/lib/api/client";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeLoginState, fakeNavigation } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeLoginState: {
    status: "loading" as AuthSessionStatus,
    retrySession: vi.fn(),
  },
  fakeNavigation: {
    pathname: "/dashboard",
    router: { replace: vi.fn(), push: vi.fn() },
  },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("next/navigation", () => ({
  usePathname: () => fakeNavigation.pathname,
  useRouter: () => fakeNavigation.router,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: fakeLoginState.status,
    user: null,
    getAccessToken: async () => testAccessToken,
    retrySession: fakeLoginState.retrySession,
  }),
}));

// An invented access token.
const testAccessToken = "invented-access-token";

// The text of the guarded page in these tests.
const guardedPageText = "Guarded page";

// Short names for the English texts the tests look for.
const userRouteGuardTexts = englishMessages.userRouteGuard;
const errorTexts = englishMessages.errors;

/**
 * Render the guard around a small page with the given first state.
 *
 * @param firstStatus - The login status of the first render.
 * @param firstPathname - The path of the first render.
 * @returns A function that changes the status or the path and renders
 *   again.
 */
function renderUserRouteGuard(
  firstStatus: AuthSessionStatus,
  firstPathname: string,
) {
  fakeLoginState.status = firstStatus;
  fakeNavigation.pathname = firstPathname;
  // No retries, so a failed `GET /me` shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  // A new element for every render: React skips a render of the same
  // element, so the guard would never read the changed status or path.
  function buildGuardElement() {
    return (
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <UserRouteGuard>
            <p>{guardedPageText}</p>
          </UserRouteGuard>
        </QueryClientProvider>
      </NextIntlClientProvider>
    );
  }
  const { rerender } = render(buildGuardElement());

  function changeState(nextState: {
    status?: AuthSessionStatus;
    pathname?: string;
  }) {
    fakeLoginState.status = nextState.status ?? fakeLoginState.status;
    fakeNavigation.pathname = nextState.pathname ?? fakeNavigation.pathname;
    rerender(buildGuardElement());
  }

  return { changeState };
}

/**
 * Build an ApiError with the given status and code.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @returns The error.
 */
function buildApiError(status: number, code: string): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: "/api/v1/me",
    fieldErrors: [],
  });
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeNavigation.router.replace.mockReset();
  fakeNavigation.router.push.mockReset();
  window.history.replaceState(null, "", "/letters/abc?page=2#top");
});

describe("UserRouteGuard", () => {
  it("test_user_route_guard_shows_loading_text_while_status_is_loading", async () => {
    // Act
    renderUserRouteGuard("loading", "/dashboard");
    // Let a started query reach its API call, if there is one.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    // Assert: no page, no API call and no redirect yet.
    const loadingText = screen.queryByRole("status");
    expect(loadingText).not.toBeNull();
    expect((loadingText as HTMLElement).textContent).toBe(
      userRouteGuardTexts.loadingText,
    );
    expect(screen.queryByText(guardedPageText)).toBeNull();
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
    expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
  });

  it("test_user_route_guard_replaces_with_login_and_next_when_logged_out", () => {
    // Act: the page opens while nobody is logged in.
    renderUserRouteGuard("unauthenticated", "/letters/abc");

    // Assert: the login page with the whole current page as `next`.
    expect(fakeNavigation.router.replace).toHaveBeenCalledTimes(1);
    expect(fakeNavigation.router.replace).toHaveBeenCalledWith(
      "/login?next=%2Fletters%2Fabc%3Fpage%3D2%23top",
    );
    expect(screen.queryByText(guardedPageText)).toBeNull();
    // Nobody is being logged out here.
    expect(screen.queryByRole("status")?.textContent).toBe(
      userRouteGuardTexts.loadingText,
    );
  });

  it("test_user_route_guard_does_not_redirect_when_session_ends_later", async () => {
    // Arrange: the stored session loads, then a logged-in user sees the page.
    fakeApiClient.requestApi.mockResolvedValue(buildOwnAccount("active", true));
    const { changeState } = renderUserRouteGuard("loading", "/dashboard");
    changeState({ status: "authenticated" });
    expect(await screen.findByText(guardedPageText)).not.toBeNull();

    // Act: the session ends; ExpiredSessionHandler leads (MEMORY D-234).
    changeState({ status: "unauthenticated" });

    // Assert: the page is gone at once, and the text says what happens.
    expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
    expect(screen.queryByText(guardedPageText)).toBeNull();
    expect(screen.queryByRole("status")?.textContent).toBe(
      "You are being logged out …",
    );
  });

  it("test_user_route_guard_sends_get_me_with_access_token", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(buildOwnAccount("active", true));

    // Act
    renderUserRouteGuard("authenticated", "/dashboard");

    // Assert
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
    });
    expect(fakeApiClient.requestApi).toHaveBeenCalledWith("/api/v1/me", {
      method: "GET",
      accessToken: testAccessToken,
      signal: expect.any(AbortSignal),
    });
  });

  it("test_user_route_guard_replaces_with_complete_profile_for_verified", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(
      buildOwnAccount("verified", false),
    );

    // Act
    renderUserRouteGuard("authenticated", "/dashboard");

    // Assert
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalledTimes(1);
    });
    expect(fakeNavigation.router.replace).toHaveBeenCalledWith(
      "/complete-profile",
    );
  });

  it("test_user_route_guard_shows_children_for_active_account", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(buildOwnAccount("active", true));

    // Act
    renderUserRouteGuard("authenticated", "/dashboard");

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(screen.queryByRole("status")).toBeNull();
    expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
  });

  it("test_user_route_guard_shows_no_error_when_second_factor_is_missing", async () => {
    // Arrange: 2FA was turned on elsewhere; ExpiredSessionHandler leads.
    fakeApiClient.requestApi.mockRejectedValue(buildApiError(403, "mfa_required"));

    // Act
    renderUserRouteGuard("authenticated", "/dashboard");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    // Assert: the answer came, and the loading text stays.
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(userRouteGuardTexts.errorTitle)).toBeNull();
    expect(screen.queryByText(userRouteGuardTexts.loadingText)).not.toBeNull();
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

  it("test_user_route_guard_shows_error_and_retries_when_get_me_fails", async () => {
    // Arrange: the first `GET /me` fails, the second works.
    fakeApiClient.requestApi
      .mockRejectedValueOnce(buildApiError(503, "service_unavailable"))
      .mockResolvedValueOnce(buildOwnAccount("active", true));
    renderUserRouteGuard("authenticated", "/dashboard");
    const errorTitle = await screen.findByText(userRouteGuardTexts.errorTitle);
    const errorAlert = errorTitle.closest<HTMLElement>('[data-slot="alert"]');
    expect(errorAlert).not.toBeNull();
    expect((errorAlert as HTMLElement).textContent).toContain(
      errorTexts.service_unavailable,
    );
    expect(screen.queryByText(guardedPageText)).toBeNull();

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: userRouteGuardTexts.retryButton }),
    );

    // Assert: the second `GET /me` runs, then the page shows.
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
  });

  it("test_user_route_guard_keeps_retry_button_while_loading_again", async () => {
    // Arrange: the first `GET /me` fails, the second answers slowly.
    let refuseSlowAnswer: (error: ApiError) => void = () => {};
    fakeApiClient.requestApi
      .mockRejectedValueOnce(buildApiError(503, "service_unavailable"))
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            refuseSlowAnswer = reject;
          }),
      );
    renderUserRouteGuard("authenticated", "/dashboard");
    const retryButton = await screen.findByRole("button", {
      name: userRouteGuardTexts.retryButton,
    });
    retryButton.focus();

    // Act: two clicks, the second while the account loads.
    fireEvent.click(retryButton);
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(retryButton.getAttribute("aria-busy")).toBe("true");
    });
    fireEvent.click(retryButton);

    // Assert: the same button is in the page, focused and busy; a screen
    // reader hears that the account loads; no third request.
    expect(document.activeElement).toBe(retryButton);
    expect(screen.queryByText(userRouteGuardTexts.errorTitle)).not.toBeNull();
    expect(screen.queryByRole("status")?.textContent).toBe(
      userRouteGuardTexts.loadingText,
    );
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(2);

    // Act: the second answer is another error.
    await act(async () => {
      refuseSlowAnswer(buildApiError(429, "rate_limited"));
    });

    // Assert: the new error shows, and the button is ready and focused.
    await waitFor(() => {
      expect(retryButton.getAttribute("aria-busy")).toBeNull();
    });
    expect(document.activeElement).toBe(retryButton);
    expect(screen.queryByText(errorTexts.rate_limited)).not.toBeNull();
    expect(screen.queryByText(errorTexts.service_unavailable)).toBeNull();
    expect(screen.queryByRole("status")?.textContent).toBe("");
  });

  // The session is stored, but could not be refreshed yet (T-467).
  it("test_user_route_guard_shows_error_for_an_unavailable_session", () => {
    // Act
    renderUserRouteGuard("session_unavailable", "/dashboard");

    // Assert: the user stays on the page, and no request goes out.
    expect(screen.queryByText(userRouteGuardTexts.errorTitle)).not.toBeNull();
    expect(screen.queryByText(errorTexts.network_error)).not.toBeNull();
    expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
    expect(fakeApiClient.requestApi).not.toHaveBeenCalled();
  });

  it("test_two_clicks_before_the_next_render_start_one_try", () => {
    fakeLoginState.retrySession.mockReset();
    fakeLoginState.retrySession.mockReturnValue(new Promise(() => undefined));
    renderUserRouteGuard("session_unavailable", "/dashboard");
    const retryButton = screen.getByRole("button", {
      name: userRouteGuardTexts.retryButton,
    });
    // The button is not drawn as loading yet, so it does not block the second.
    act(() => {
      fireEvent.click(retryButton);
      fireEvent.click(retryButton);
    });
    expect(fakeLoginState.retrySession).toHaveBeenCalledTimes(1);
  });

  it("test_user_route_guard_retries_an_unavailable_session_once", async () => {
    // Arrange: the try does not end yet.
    let endTry = (): void => undefined;
    fakeLoginState.retrySession.mockReset();
    fakeLoginState.retrySession.mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          endTry = resolve;
        }),
    );
    renderUserRouteGuard("session_unavailable", "/dashboard");
    const retryButton = screen.getByRole("button", {
      name: userRouteGuardTexts.retryButton,
    });
    const firstErrorText = screen.getByText(errorTexts.network_error);

    // Act: two clicks, the second while the try runs.
    fireEvent.click(retryButton);
    fireEvent.click(retryButton);

    // Assert
    expect(fakeLoginState.retrySession).toHaveBeenCalledTimes(1);
    expect(retryButton.getAttribute("aria-busy")).toBe("true");
    expect(screen.queryByRole("status")?.textContent).toBe(
      userRouteGuardTexts.loadingText,
    );

    // Act: the try fails. A new element, so a screen reader reads it again.
    await act(async () => endTry());

    // Assert
    expect(retryButton.getAttribute("aria-busy")).toBeNull();
    expect(firstErrorText.isConnected).toBe(false);
    expect(screen.queryByText(errorTexts.network_error)).not.toBeNull();
  });

  it("test_user_route_guard_goes_on_when_the_session_is_back", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(buildOwnAccount());
    const { changeState } = renderUserRouteGuard(
      "session_unavailable",
      "/dashboard",
    );

    // Act
    changeState({ status: "authenticated" });

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
  });

  it("test_user_route_guard_adds_error_text_again_after_same_error", async () => {
    // Arrange: `GET /me` fails twice in the same way.
    fakeApiClient.requestApi.mockRejectedValue(
      buildApiError(503, "service_unavailable"),
    );
    renderUserRouteGuard("authenticated", "/dashboard");
    const firstErrorText = await screen.findByText(
      errorTexts.service_unavailable,
    );

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: userRouteGuardTexts.retryButton }),
    );

    // Assert: a new element in the alert, so a screen reader reads it again.
    await waitFor(() => {
      expect(firstErrorText.isConnected).toBe(false);
    });
    expect(screen.queryByText(errorTexts.service_unavailable)).not.toBeNull();
  });

  it("test_user_route_guard_redirects_again_after_navigation", async () => {
    // Arrange: a verified account was already sent on once.
    fakeApiClient.requestApi.mockResolvedValue(
      buildOwnAccount("verified", false),
    );
    const { changeState } = renderUserRouteGuard("authenticated", "/dashboard");
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalledTimes(1);
    });

    // Act: the user opens another user page.
    changeState({ pathname: "/letters" });

    // Assert: the new page is checked again.
    expect(fakeNavigation.router.replace).toHaveBeenCalledTimes(2);
    expect(fakeNavigation.router.replace).toHaveBeenLastCalledWith(
      "/complete-profile",
    );
  });

  it("test_user_route_guard_hides_children_while_redirect_is_pending", async () => {
    // Arrange
    fakeApiClient.requestApi.mockResolvedValue(
      buildOwnAccount("verified", false),
    );

    // Act
    renderUserRouteGuard("authenticated", "/dashboard");
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalledTimes(1);
    });

    // Assert: until the next page opens, only the loading text shows.
    expect(screen.queryByText(guardedPageText)).toBeNull();
    expect(screen.queryByRole("status")).not.toBeNull();
  });
});
