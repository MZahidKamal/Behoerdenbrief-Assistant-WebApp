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
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminRouteGuard } from "@/features/admin/components/AdminRouteGuard";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const {
  fakeApiClient,
  fakeNavigation,
  fakeAuthSession,
  fakeAdminSessionEnd,
  fakeTwoFactorSettingsText,
} = vi.hoisted(() => ({
  fakeApiClient: { requestApi: vi.fn() },
  fakeNavigation: { router: { replace: vi.fn(), push: vi.fn() } },
  fakeAuthSession: { status: "authenticated" },
  fakeAdminSessionEnd: { signOutForNewAdminLogin: vi.fn() },
  fakeTwoFactorSettingsText: "Fake 2FA settings: turn on",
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
    status: fakeAuthSession.status,
    user: null,
    getAccessToken: async () => testAccessToken,
  }),
}));

vi.mock("@/features/admin/admin-session-end", () => fakeAdminSessionEnd);

// The 2FA settings have their own tests; here a button stands in for a
// good setup code, and the heading level is shown as an attribute.
vi.mock("@/features/profile/components/TwoFactorSettings", () => ({
  TwoFactorSettings: ({
    titleLevel,
    onTurnedOn,
  }: {
    titleLevel?: string;
    onTurnedOn?: () => void;
  }) => (
    <button type="button" data-title-level={titleLevel} onClick={onTurnedOn}>
      {fakeTwoFactorSettingsText}
    </button>
  ),
}));

// An invented access token.
const testAccessToken = "invented-access-token";

// The path of the admin access check.
const adminAccessCheckPath = "/api/v1/admin/authorities";

// The text of the guarded admin page in these tests.
const guardedPageText = "Guarded admin page";

// Short names for the English texts the tests look for.
const adminRouteGuardTexts = englishMessages.adminRouteGuard;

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

/**
 * Render the guard around a small admin page.
 *
 * @param adminPage - The guarded page; a text paragraph if not given.
 */
function renderAdminRouteGuard(
  adminPage: ReactNode = <p>{guardedPageText}</p>,
): void {
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <AdminRouteGuard>{adminPage}</AdminRouteGuard>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
}

/**
 * Let the first access check answer `403 mfa_required` and every later
 * one succeed, as after a 2FA setup.
 *
 * @returns The number of access checks so far.
 */
function fakeAccessAfterTwoFactorSetup(): () => number {
  let accessCheckCount = 0;
  fakeApiAnswers(adminAccount, async () => {
    accessCheckCount += 1;
    if (accessCheckCount === 1) {
      throw buildApiError(403, "mfa_required");
    }
    return { items: [] };
  });
  return () => accessCheckCount;
}

beforeEach(() => {
  fakeApiClient.requestApi.mockReset();
  fakeNavigation.router.replace.mockReset();
  fakeAuthSession.status = "authenticated";
  fakeAdminSessionEnd.signOutForNewAdminLogin.mockReset();
  fakeAdminSessionEnd.signOutForNewAdminLogin.mockResolvedValue(undefined);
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

  it("test_render_admin_route_guard_shows_two_factor_setup_page", async () => {
    // Arrange
    fakeApiAnswers(adminAccount, async () => {
      throw buildApiError(403, "mfa_required");
    });

    // Act
    renderAdminRouteGuard();

    // Assert: the page title, the text and the 2FA settings with an h2.
    const setupTitle = await screen.findByRole("heading", {
      level: 1,
      name: adminRouteGuardTexts.twoFactorSetupTitle,
    });
    expect(setupTitle.textContent).toBe(adminRouteGuardTexts.twoFactorSetupTitle);
    expect(
      screen.queryByText(adminRouteGuardTexts.twoFactorSetupText),
    ).not.toBeNull();
    expect(
      screen
        .getByRole("button", { name: fakeTwoFactorSettingsText })
        .getAttribute("data-title-level"),
    ).toBe("h2");
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

  it("test_render_admin_route_guard_shows_page_after_two_factor_setup", async () => {
    // Arrange
    const getAccessCheckCount = fakeAccessAfterTwoFactorSetup();
    renderAdminRouteGuard();

    // Act: the 2FA settings report a good setup code.
    fireEvent.click(
      await screen.findByRole("button", { name: fakeTwoFactorSettingsText }),
    );

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(getAccessCheckCount()).toBe(2);
  });

  it("test_render_admin_route_guard_focuses_page_title_after_setup", async () => {
    // Arrange
    const pageTitleText = "Guarded admin title";
    fakeAccessAfterTwoFactorSetup();
    renderAdminRouteGuard(<h1>{pageTitleText}</h1>);

    // Act
    fireEvent.click(
      await screen.findByRole("button", { name: fakeTwoFactorSettingsText }),
    );

    // Assert: the focus moves once the page shows.
    await waitFor(() => {
      // The tag first: the body alone also has the title as its text.
      expect(document.activeElement?.tagName).toBe("H1");
      expect(document.activeElement?.textContent).toBe(pageTitleText);
    });
    expect(document.activeElement?.getAttribute("tabindex")).toBe("-1");
  });

  it("test_render_admin_route_guard_keeps_focus_without_page_title", async () => {
    // Arrange: the page has no h1.
    fakeAccessAfterTwoFactorSetup();
    renderAdminRouteGuard();

    // Act
    fireEvent.click(
      await screen.findByRole("button", { name: fakeTwoFactorSettingsText }),
    );

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(document.activeElement).toBe(document.body);
  });

  it("test_render_admin_route_guard_shows_log_in_again_alert", async () => {
    // Arrange
    fakeApiAnswers(adminAccount, async () => {
      throw buildApiError(403, "admin_session_expired");
    });
    renderAdminRouteGuard();
    const logInAgainButton = await screen.findByRole("button", {
      name: adminRouteGuardTexts.logInAgainButton,
    });
    expect(
      screen.queryByText(adminRouteGuardTexts.sessionExpiredTitle),
    ).not.toBeNull();
    expect(
      screen.queryByText(adminRouteGuardTexts.sessionExpiredText),
    ).not.toBeNull();

    // Act
    fireEvent.click(logInAgainButton);

    // Assert: only the sign-out; ExpiredSessionHandler leads away.
    await waitFor(() => {
      expect(
        fakeAdminSessionEnd.signOutForNewAdminLogin,
      ).toHaveBeenCalledExactlyOnceWith();
    });
    expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

  it("test_render_admin_route_guard_sends_code_session_to_login", async () => {
    // Arrange: the session waits for its 2FA code on an open admin page.
    fakeAuthSession.status = "second_factor_required";
    fakeApiAnswers(adminAccount, async () => ({ items: [] }));
    window.history.replaceState(null, "", "/admin/authorities");

    // Act
    renderAdminRouteGuard();

    // Assert: the login page asks for the code and comes back here.
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalledWith(
        "/login?next=%2Fadmin%2Fauthorities",
      );
    });
    expect(getRequestedPaths()).not.toContain(adminAccessCheckPath);
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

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
