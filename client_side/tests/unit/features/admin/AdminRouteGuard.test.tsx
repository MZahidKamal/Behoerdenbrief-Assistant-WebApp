/**
 * Component tests for the admin route guard (SCREENS S-16, MEMORY D-293).
 * The guard reads its texts with next-intl and its data with TanStack
 * Query, so each test renders it inside both providers with the real
 * English messages. The API client, the App Router and the login status
 * are fakes, so no network call is made.
 */
import {
  notifyManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminRouteGuard } from "@/features/admin/components/AdminRouteGuard";
import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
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
 * @returns The query client, for a test that starts a query again.
 */
function renderAdminRouteGuard(
  adminPage: ReactNode = <p>{guardedPageText}</p>,
): QueryClient {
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
  return queryClient;
}

/**
 * Let each access check of an admin answer only when the test says so.
 *
 * @returns The number of access checks so far, and functions that let the
 *   newest one succeed or fail.
 */
function controlAccessChecks() {
  const openAnswers: PromiseWithResolvers<unknown>[] = [];
  fakeApiAnswers(adminAccount, () => {
    const openAnswer = Promise.withResolvers<unknown>();
    openAnswers.push(openAnswer);
    return openAnswer.promise;
  });
  return {
    getAccessCheckCount: () => openAnswers.length,
    allowAccess: () =>
      act(async () => openAnswers.at(-1)?.resolve({ items: [] })),
    refuseAccess: (error: Error) =>
      act(async () => openAnswers.at(-1)?.reject(error)),
  };
}

/**
 * Fail the first access check with a server error and press "Try again",
 * so the second check is open.
 *
 * @returns The controls of the checks, the button and the query client.
 */
async function startSecondAccessCheck() {
  const accessChecks = controlAccessChecks();
  const queryClient = renderAdminRouteGuard();
  await waitFor(() => {
    expect(accessChecks.getAccessCheckCount()).toBe(1);
  });
  await accessChecks.refuseAccess(buildApiError(503, "service_unavailable"));
  const retryButton = await screen.findByRole("button", {
    name: adminRouteGuardTexts.retryButton,
  });
  retryButton.focus();
  fireEvent.click(retryButton);
  await waitFor(() => {
    expect(accessChecks.getAccessCheckCount()).toBe(2);
  });
  return { accessChecks, retryButton, queryClient };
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

  it("test_admin_route_guard_keeps_retry_button_while_checking_again", async () => {
    // Act: "Try again" twice, the second time while the check runs.
    const { accessChecks, retryButton } = await startSecondAccessCheck();
    await waitFor(() => {
      expect(retryButton.getAttribute("aria-busy")).toBe("true");
    });
    fireEvent.click(retryButton);

    // Assert: the same button is in the page, focused and busy; a screen
    // reader hears that the check runs; no third check and no page.
    expect(document.activeElement).toBe(retryButton);
    expect(screen.queryByText(adminRouteGuardTexts.errorTitle)).not.toBeNull();
    expect(screen.queryByRole("status")?.textContent).toBe(
      adminRouteGuardTexts.loadingText,
    );
    expect(accessChecks.getAccessCheckCount()).toBe(2);
    expect(screen.queryByText(guardedPageText)).toBeNull();

    // Act: the second check fails in another way.
    await accessChecks.refuseAccess(buildApiError(429, "rate_limited"));

    // Assert: only the new error shows; the button is ready and focused.
    await waitFor(() => {
      expect(retryButton.getAttribute("aria-busy")).toBeNull();
    });
    expect(document.activeElement).toBe(retryButton);
    expect(
      screen.queryByText(englishMessages.errors.rate_limited),
    ).not.toBeNull();
    expect(
      screen.queryByText(englishMessages.errors.service_unavailable),
    ).toBeNull();
    expect(screen.queryByRole("status")?.textContent).toBe("");
  });

  it("test_admin_route_guard_adds_error_text_again_after_same_error", async () => {
    // Arrange
    const { accessChecks } = await startSecondAccessCheck();
    const firstErrorText = screen.queryByText(
      englishMessages.errors.service_unavailable,
    );
    expect(firstErrorText).not.toBeNull();

    // Act: the same error a second time.
    await accessChecks.refuseAccess(buildApiError(503, "service_unavailable"));

    // Assert: a new element in the alert, so a screen reader reads it again.
    await waitFor(() => {
      expect(firstErrorText?.isConnected).toBe(false);
    });
    expect(
      screen.queryByText(englishMessages.errors.service_unavailable),
    ).not.toBeNull();
  });

  it("test_admin_route_guard_shows_2fa_setup_after_repeated_check", async () => {
    // Arrange
    const { accessChecks } = await startSecondAccessCheck();

    // Act
    await accessChecks.refuseAccess(buildApiError(403, "mfa_required"));

    // Assert: the 2FA setup in place of the old error, and no page.
    await waitFor(() => {
      expect(
        screen.queryByRole("button", { name: fakeTwoFactorSettingsText }),
      ).not.toBeNull();
    });
    expect(screen.queryByText(adminRouteGuardTexts.errorTitle)).toBeNull();
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });

  it("test_admin_route_guard_drops_old_error_after_good_repeat", async () => {
    // Arrange: an error, then a good second check.
    const { accessChecks, queryClient } = await startSecondAccessCheck();
    await accessChecks.allowAccess();
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(screen.queryByText(adminRouteGuardTexts.errorTitle)).toBeNull();

    // Act: the check starts from nothing again.
    act(() => {
      void queryClient.resetQueries({ queryKey: ["admin", "authorities"] });
    });
    await waitFor(() => {
      expect(accessChecks.getAccessCheckCount()).toBe(3);
    });

    // Assert: the loading text, not the error of the first check.
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).toBeNull();
    });
    expect(screen.queryByText(adminRouteGuardTexts.errorTitle)).toBeNull();
    expect(screen.queryByText(adminRouteGuardTexts.loadingText)).not.toBeNull();
  });

  it("test_admin_route_guard_shows_loading_text_after_good_code", async () => {
    // Arrange: the first check asks for 2FA.
    const accessChecks = controlAccessChecks();
    renderAdminRouteGuard();
    await waitFor(() => {
      expect(accessChecks.getAccessCheckCount()).toBe(1);
    });
    await accessChecks.refuseAccess(buildApiError(403, "mfa_required"));

    // Act: a good code; the second check answers slowly.
    fireEvent.click(
      await screen.findByRole("button", { name: fakeTwoFactorSettingsText }),
    );
    await waitFor(() => {
      expect(accessChecks.getAccessCheckCount()).toBe(2);
    });

    // Assert: neither the old 2FA setup nor the page while the check runs.
    await waitFor(() => {
      expect(
        screen.queryByText(adminRouteGuardTexts.loadingText),
      ).not.toBeNull();
    });
    expect(
      screen.queryByRole("button", { name: fakeTwoFactorSettingsText }),
    ).toBeNull();
    expect(screen.queryByText(guardedPageText)).toBeNull();
  });
});

// The page counts its own renders, so a page that shows only for a moment
// is found too.
describe("AdminRouteGuard without access", () => {
  const countPageRender = vi.fn();

  /** The guarded page of these tests. */
  function CountedAdminPage() {
    countPageRender();
    return <p>{guardedPageText}</p>;
  }

  const allowAccess = async () => ({ items: [] });
  const refuseWith = (status: number, errorCode: string) => async () => {
    throw buildApiError(status, errorCode);
  };

  /**
   * Wait until React has shown every query result so far. TanStack Query
   * tells its results in order, so this callback runs after all of them.
   */
  async function showAllQueryResults(): Promise<void> {
    await act(
      () => new Promise<void>((resolve) => notifyManager.schedule(resolve)),
    );
  }

  /** Give a wait for a redirect to a path that starts with the text. */
  const waitForRedirect = (pathStart: string) => async () => {
    await waitFor(() => {
      expect(fakeNavigation.router.replace).toHaveBeenCalledWith(
        expect.stringMatching(new RegExp(`^${pathStart}`)),
      );
    });
  };

  /** Give a wait for a text on the screen. */
  const waitForText = (text: string) => async () => {
    await screen.findByText(text);
  };

  /** A logged-out browser asks nothing, so only the loading text shows. */
  async function waitForLoadingTextWithoutRequest(): Promise<void> {
    await screen.findByText(adminRouteGuardTexts.loadingText);
    await showAllQueryResults();
    expect(getRequestedPaths()).toEqual([]);
  }

  /** This check never answers, so the wait ends when it was called. */
  async function waitForCalledAccessCheck(): Promise<void> {
    await waitFor(() => {
      expect(getRequestedPaths()).toContain(adminAccessCheckPath);
    });
    await showAllQueryResults();
  }

  /** These errors keep the loading text, so wait for the answer itself. */
  async function waitForRefusedAccessCheck(
    queryClient: QueryClient,
  ): Promise<void> {
    await waitFor(() => {
      expect(queryClient.getQueryState(adminAuthorityListQueryKey)?.status).toBe(
        "error",
      );
    });
    await showAllQueryResults();
  }

  beforeEach(() => {
    countPageRender.mockReset();
  });

  it("test_admin_route_guard_renders_counted_page_with_access", async () => {
    // Arrange: proves that the counter sees a shown page.
    fakeApiAnswers(adminAccount, allowAccess);

    // Act
    renderAdminRouteGuard(<CountedAdminPage />);

    // Assert
    await waitFor(() => {
      expect(screen.queryByText(guardedPageText)).not.toBeNull();
    });
    expect(countPageRender).toHaveBeenCalled();
  });

  it.each([
    {
      caseName: "user",
      ownAccount: buildOwnAccount(),
      waitForEndState: waitForRedirect("/dashboard"),
    },
    {
      caseName: "code session",
      sessionStatus: "second_factor_required",
      waitForEndState: waitForRedirect("/login"),
    },
    {
      caseName: "logged out",
      sessionStatus: "unauthenticated",
      waitForEndState: waitForLoadingTextWithoutRequest,
    },
    {
      caseName: "open check",
      answerAccessCheck: () => new Promise(() => {}),
      waitForEndState: waitForCalledAccessCheck,
    },
    {
      caseName: "ended",
      answerAccessCheck: refuseWith(401, "session_expired"),
      waitForEndState: waitForRefusedAccessCheck,
    },
    {
      caseName: "deleted",
      answerAccessCheck: refuseWith(403, "account_deleted"),
      waitForEndState: waitForRefusedAccessCheck,
    },
    {
      caseName: "forbidden",
      answerAccessCheck: refuseWith(403, "forbidden"),
      waitForEndState: waitForRedirect("/dashboard"),
    },
    {
      caseName: "no 2FA",
      answerAccessCheck: refuseWith(403, "mfa_required"),
      waitForEndState: waitForText(fakeTwoFactorSettingsText),
    },
    {
      caseName: "8 hours",
      answerAccessCheck: refuseWith(403, "admin_session_expired"),
      waitForEndState: waitForText(adminRouteGuardTexts.sessionExpiredTitle),
    },
    {
      caseName: "error",
      answerAccessCheck: refuseWith(500, "internal_error"),
      waitForEndState: waitForText(adminRouteGuardTexts.errorTitle),
    },
  ])(
    "test_admin_route_guard_never_renders_page_without_access [$caseName]",
    async ({
      sessionStatus = "authenticated",
      ownAccount = adminAccount,
      answerAccessCheck = allowAccess,
      waitForEndState,
    }) => {
      // Arrange
      fakeAuthSession.status = sessionStatus;
      fakeApiAnswers(ownAccount, answerAccessCheck);

      // Act
      const queryClient = renderAdminRouteGuard(<CountedAdminPage />);
      await waitForEndState(queryClient);

      // Assert
      expect(countPageRender).not.toHaveBeenCalled();
    },
  );
});
