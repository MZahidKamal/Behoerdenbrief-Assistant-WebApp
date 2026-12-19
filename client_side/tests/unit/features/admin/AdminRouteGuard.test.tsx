/**
 * Component tests for the admin route guard (SCREENS S-16, MEMORY D-293).
 * The guard reads its texts with next-intl and its data with TanStack
 * Query, so each test renders it inside both providers with the real
 * English messages. The API client, the App Router and the login status
 * are fakes, so no network call is made.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminRouteGuard } from "@/features/admin/components/AdminRouteGuard";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeNavigation } = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeNavigation: { router: { replace: vi.fn(), push: vi.fn() } },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => fakeNavigation.router,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => testAccessToken,
  }),
}));

// An invented access token.
const testAccessToken = "invented-access-token";

// The path of the admin access check.
const adminAccessCheckPath = "/api/v1/admin/authorities";

// The text of the guarded admin page in these tests.
const guardedPageText = "Guarded admin page";

// Short names for the English texts the tests look for.
const adminRouteGuardTexts = englishMessages.adminRouteGuard;
const errorTexts = englishMessages.errors;

// An admin account with a complete profile.
const adminAccount: OwnAccount = { ...buildOwnAccount(), role: "admin" };

/**
 * Let the fake API answer `GET /me` with the account and the access check
 * with the given function.
 *
 * @param ownAccount - The account `GET /me` gives.
 * @param answerAccessCheck - Gives the answer of the access check.
 */
function fakeApiAnswers(
  ownAccount: OwnAccount,
  answerAccessCheck: () => Promise<unknown>,
): void {
  fakeApiClient.requestApi.mockImplementation(async (path: string) =>
    path === adminAccessCheckPath ? answerAccessCheck() : ownAccount,
  );
}

/**
 * Give the paths of all API requests made so far.
 *
 * @returns The request paths.
 */
function getRequestedPaths(): string[] {
  return fakeApiClient.requestApi.mock.calls.map(
    (requestCall) => requestCall[0] as string,
  );
}

/** Render the guard around a small admin page. */
function renderAdminRouteGuard(): void {
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <AdminRouteGuard>
          <p>{guardedPageText}</p>
        </AdminRouteGuard>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeNavigation.router.replace.mockReset();
});

describe("AdminRouteGuard", () => {
  it("test_render_admin_route_guard_shows_page_for_admin_with_access", async () => {
    // Arrange
    fakeApiAnswers(adminAccount, async () => ({ items: [] }));

    // Act
    renderAdminRouteGuard();

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
  });

  it("test_render_admin_route_guard_sends_token_with_admin_request", async () => {
    // Arrange
    fakeApiAnswers(adminAccount, async () => ({ items: [] }));

    // Act
    renderAdminRouteGuard();

    // Assert
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledWith(
        adminAccessCheckPath,
        {
          method: "GET",
          accessToken: testAccessToken,
          signal: expect.any(AbortSignal),
        },
      );
    });
  });

  it("test_render_admin_route_guard_redirects_user_to_dashboard", async () => {
    // Arrange
    fakeApiAnswers(buildOwnAccount(), async () => ({ items: [] }));

    // Act
    renderAdminRouteGuard();

    // Assert
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalledWith("/dashboard");
    });
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

  it("test_render_admin_route_guard_sends_no_admin_request_for_user", async () => {
    // Arrange
    fakeApiAnswers(buildOwnAccount(), async () => ({ items: [] }));

    // Act
    renderAdminRouteGuard();

    // Assert: `GET /me` ran, the access check never did.
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalled();
    });
    expect(getRequestedPaths()).toEqual(["/api/v1/me"]);
  });

  it("test_render_admin_route_guard_shows_loading_text_while_checking", async () => {
    // Arrange: the access check never answers.
    fakeApiAnswers(adminAccount, () => new Promise(() => {}));

    // Act
    renderAdminRouteGuard();

    // Assert
    await waitFor(() => {
      expect(getRequestedPaths()).toContain(adminAccessCheckPath);
    });
    expect(screen.queryByText(adminRouteGuardTexts.loadingText)).not.toBeNull();
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

  it.each(["mfa_required", "admin_session_expired"] as const)(
    "test_render_admin_route_guard_shows_refused_alert [%s]",
    async (errorCode) => {
      // Arrange
      fakeApiAnswers(adminAccount, async () => {
        throw buildApiError(403, errorCode);
      });

      // Act
      renderAdminRouteGuard();

      // Assert: the alert has the code's text and no retry button.
      await waitFor(() => {
        expect(
          screen.queryByText(adminRouteGuardTexts.refusedTitle),
        ).not.toBeNull();
      });
      expect(screen.queryByText(errorTexts[errorCode])).not.toBeNull();
      expect(screen.queryByRole("button")).toBeNull();
      expect(screen.queryByText(guardedPageText)).toBeNull();
    },
  );

  it("test_render_admin_route_guard_retries_access_check_after_error", async () => {
    // Arrange: the first check fails, the second succeeds.
    let accessCheckCount = 0;
    fakeApiAnswers(adminAccount, async () => {
      accessCheckCount += 1;
      if (accessCheckCount === 1) {
        throw buildApiError(500, "internal_error");
      }
      return { items: [] };
    });
    renderAdminRouteGuard();
    await waitFor(() => {
      expect(screen.queryByText(adminRouteGuardTexts.errorTitle)).not.toBeNull();
    });
    expect(screen.queryByText(guardedPageText)).toBeNull();

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: adminRouteGuardTexts.retryButton }),
    );

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(accessCheckCount).toBe(2);
  });
});
