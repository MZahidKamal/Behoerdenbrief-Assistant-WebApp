/**
 * Component tests for a reload of the authority list while an admin page is
 * open (SCREENS S-16, S-17, S-18; MEMORY K-105, D-327). The list is also the
 * admin access check, and it loads again each time the window gets the
 * focus. The real guard stands around the real pages; the API client, the
 * App Router and the login status are fakes.
 */
import {
  focusManager,
  notifyManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { recheckAdminAccessAfterRefusal } from "@/features/admin/admin-authority-list-refresh";
import { AdminAuthoritiesView } from "@/features/admin/components/AdminAuthoritiesView";
import { AdminKnowledgeSourcesView } from "@/features/admin/components/AdminKnowledgeSourcesView";
import { AdminRouteGuard } from "@/features/admin/components/AdminRouteGuard";
import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
import type { OwnAccount } from "@/features/users/login-redirect";
import englishMessages from "@/messages/en.json";
import { buildAdminAuthority } from "@/tests/support/admin-authority";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeNavigation, fakeAuthSession, fakeSetupText } =
  vi.hoisted(() => ({
    fakeApiClient: { requestApi: vi.fn() },
    fakeNavigation: { router: { replace: vi.fn(), push: vi.fn() } },
    fakeAuthSession: { status: "authenticated" },
    fakeSetupText: "Fake 2FA settings: turn on",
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
    getAccessToken: async () => "invented-access-token",
  }),
}));

// The 2FA settings have their own tests.
vi.mock("@/features/profile/components/TwoFactorSettings", () => ({
  TwoFactorSettings: () => <p>{fakeSetupText}</p>,
}));

const authorityTexts = englishMessages.adminAuthorities;
const sourceTexts = englishMessages.adminKnowledgeSources;

// An admin account with a complete profile.
const adminAccount: OwnAccount = { ...buildOwnAccount(), role: "admin" };

// What the fake API answers now; a test changes it before a reload.
let ownAccountAnswer: OwnAccount = adminAccount;
let authorityListError: Error | null = null;

// The two admin pages with a form: its button and its first text field.
const adminPages: {
  pageName: string;
  adminPage: ReactNode;
  title: string;
  openFormButton: string;
  fieldLabel: string;
}[] = [
  {
    pageName: "authorities",
    adminPage: <AdminAuthoritiesView />,
    title: authorityTexts.title,
    openFormButton: authorityTexts.newButton,
    fieldLabel: authorityTexts.displayNameLabel,
  },
  {
    pageName: "sources",
    adminPage: <AdminKnowledgeSourcesView />,
    title: sourceTexts.title,
    openFormButton: sourceTexts.newButton,
    fieldLabel: sourceTexts.titleLabel,
  },
];
const [authoritiesPage] = adminPages;

/** Let the fake API answer each path with the values of now. */
function answerApiCalls(): void {
  fakeApiClient.requestApi.mockImplementation(async (path: string) => {
    if (path === "/api/v1/me") {
      return ownAccountAnswer;
    }
    if (path === "/api/v1/admin/authorities") {
      if (authorityListError !== null) {
        throw authorityListError;
      }
      return { items: [buildAdminAuthority()] };
    }
    return { items: [], page: 1, page_size: 20, total_items: 0, total_pages: 0 };
  });
}

/**
 * Open an admin page as an admin with access and wait for its title.
 *
 * @param adminPage - The page inside the guard.
 * @param title - The title of the page.
 * @returns The query client, and a function that renders the page again.
 */
async function openAdminPage(adminPage: ReactNode, title: string) {
  // No retries, so a failed request shows its error at once.
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const buildPage = () => (
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <AdminRouteGuard>{adminPage}</AdminRouteGuard>
      </QueryClientProvider>
    </NextIntlClientProvider>
  );
  const { rerender } = render(buildPage());
  await screen.findByRole("heading", { level: 1, name: title });
  return {
    queryClient,
    renderAgain: () => {
      rerender(buildPage());
    },
  };
}

/**
 * Give the window the focus again and wait until the new answers show.
 *
 * @param queryClient - The query client of the page.
 */
async function returnToWindow(queryClient: QueryClient): Promise<void> {
  await act(async () => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
  await waitFor(() => {
    expect(queryClient.isFetching()).toBe(0);
  });
  await act(
    () => new Promise<void>((resolve) => notifyManager.schedule(resolve)),
  );
}

/**
 * Let the next loads of the authority list fail, and come back to the window.
 *
 * @param queryClient - The query client of the page.
 * @param error - The error of the list request.
 */
async function failReload(
  queryClient: QueryClient,
  error: Error,
): Promise<void> {
  authorityListError = error;
  await returnToWindow(queryClient);
  expect(queryClient.getQueryState(adminAuthorityListQueryKey)?.error).toBe(
    error,
  );
}

/** Give the title of the open admin page, or null when it is closed. */
function queryPageTitle(title: string): HTMLElement | null {
  return screen.queryByRole("heading", { level: 1, name: title });
}

beforeEach(() => {
  ownAccountAnswer = adminAccount;
  authorityListError = null;
  fakeAuthSession.status = "authenticated";
  fakeNavigation.router.replace.mockReset();
  fakeApiClient.requestApi.mockReset();
  answerApiCalls();
  // The source list reads its poll interval from the environment.
  vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "3000");
});

afterEach(() => {
  // Back to the real focus state of the window.
  focusManager.setFocused(undefined);
  vi.unstubAllEnvs();
});

describe("an open admin page after a failed reload", () => {
  it.each(adminPages)(
    "test_admin_form_keeps_values_after_failed_reload [$pageName]",
    async ({ adminPage, title, openFormButton, fieldLabel }) => {
      // Arrange: an open form with a typed value.
      const { queryClient } = await openAdminPage(adminPage, title);
      fireEvent.click(screen.getByRole("button", { name: openFormButton }));
      const field = screen.getByLabelText<HTMLInputElement>(fieldLabel);
      fireEvent.change(field, { target: { value: "Typed before" } });
      field.focus();

      // Act
      await failReload(queryClient, buildApiError(503, "service_unavailable"));

      // Assert: the same field with its value and its focus.
      expect(field.isConnected).toBe(true);
      expect(field.value).toBe("Typed before");
      expect(document.activeElement).toBe(field);
    },
  );

  it.each([
    ["network", new TypeError("Failed to fetch")],
    ["429", buildApiError(429, "rate_limited")],
    ["500", buildApiError(500, "internal_error")],
  ])(
    "test_admin_page_stays_open_after_failed_reload [%s]",
    async (_errorName, error) => {
      // Arrange
      const { queryClient } = await openAdminPage(
        authoritiesPage.adminPage,
        authoritiesPage.title,
      );

      // Act
      await failReload(queryClient, error);

      // Assert
      expect(queryPageTitle(authoritiesPage.title)).not.toBeNull();
      expect(fakeNavigation.router.replace).not.toHaveBeenCalled();
    },
  );

  it.each([
    [401, "session_expired"],
    [403, "account_deleted"],
    [403, "forbidden"],
    [403, "mfa_required"],
    [403, "admin_session_expired"],
    [403, "profile_incomplete"],
  ])(
    "test_admin_page_closes_after_refused_reload [%i %s]",
    async (status, errorCode) => {
      // Arrange
      const { queryClient } = await openAdminPage(
        authoritiesPage.adminPage,
        authoritiesPage.title,
      );

      // Act
      await failReload(queryClient, buildApiError(status, errorCode));

      // Assert
      expect(queryPageTitle(authoritiesPage.title)).toBeNull();
    },
  );

  it.each([
    [401, "session_expired"],
    [403, "mfa_required"],
    [403, "admin_session_expired"],
    [403, "profile_incomplete"],
  ])(
    "test_admin_page_stays_closed_when_error_follows_refusal [%i %s]",
    async (status, errorCode) => {
      // Arrange: a good answer, then a refusal.
      const { queryClient } = await openAdminPage(
        authoritiesPage.adminPage,
        authoritiesPage.title,
      );
      await failReload(queryClient, buildApiError(status, errorCode));

      // Act: the next check does not reach the server.
      await failReload(queryClient, buildApiError(503, "service_unavailable"));

      // Assert: the answer from before the refusal counts no more.
      expect(queryPageTitle(authoritiesPage.title)).toBeNull();
      expect(
        screen.queryByText(englishMessages.adminRouteGuard.errorTitle),
      ).not.toBeNull();
    },
  );
});

describe("an open admin page after a refused save", () => {
  it("test_admin_page_closes_when_check_fails_after_refused_save", async () => {
    // Arrange: the API refuses a save, and the new check gets a 503.
    const { queryClient } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );
    authorityListError = buildApiError(503, "service_unavailable");

    // Act
    act(() => {
      recheckAdminAccessAfterRefusal(
        queryClient,
        buildApiError(403, "mfa_required"),
      );
    });

    // Assert: the answer from before the refusal counts no more.
    await waitFor(() => {
      expect(queryPageTitle(authoritiesPage.title)).toBeNull();
    });
    expect(
      screen.queryByText(englishMessages.adminRouteGuard.errorTitle),
    ).not.toBeNull();
  });

  it("test_admin_page_stays_open_when_check_passes_after_refused_save", async () => {
    // Arrange
    const { queryClient } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );
    fakeApiClient.requestApi.mockClear();

    // Act
    act(() => {
      recheckAdminAccessAfterRefusal(
        queryClient,
        buildApiError(403, "forbidden"),
      );
    });

    // Assert: the list was asked for again, and the page is still there.
    await waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(1);
      expect(queryClient.isFetching()).toBe(0);
    });
    expect(queryPageTitle(authoritiesPage.title)).not.toBeNull();
  });
});

describe("an admin page with a known list and no access any more", () => {
  it("test_admin_page_closes_when_account_is_no_admin_any_more", async () => {
    // Arrange: the list is known, and its reload fails.
    const { queryClient } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );
    await failReload(queryClient, buildApiError(503, "service_unavailable"));

    // Act
    ownAccountAnswer = buildOwnAccount();
    await returnToWindow(queryClient);

    // Assert
    expect(queryPageTitle(authoritiesPage.title)).toBeNull();
    expect(fakeNavigation.router.replace).toHaveBeenCalledWith("/dashboard");
  });

  it.each(["second_factor_required", "unauthenticated"])(
    "test_admin_page_closes_when_session_changes [%s]",
    async (nextStatus) => {
      // Arrange
      const { queryClient, renderAgain } = await openAdminPage(
        authoritiesPage.adminPage,
        authoritiesPage.title,
      );
      await failReload(queryClient, buildApiError(503, "service_unavailable"));

      // Act: the list is still in the cache.
      fakeAuthSession.status = nextStatus;
      renderAgain();

      // Assert
      expect(
        queryClient.getQueryData(adminAuthorityListQueryKey),
      ).toBeDefined();
      expect(queryPageTitle(authoritiesPage.title)).toBeNull();
    },
  );

  it("test_admin_page_closes_when_another_user_logs_in", async () => {
    // Arrange
    const { queryClient, renderAgain } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );
    await failReload(queryClient, buildApiError(503, "service_unavailable"));

    // Act: AuthSessionProvider empties the cache for the new user.
    ownAccountAnswer = buildOwnAccount();
    act(() => {
      queryClient.clear();
      renderAgain();
    });

    // Assert
    expect(queryPageTitle(authoritiesPage.title)).toBeNull();
  });
});

describe("the alert of the authorities page after a failed reload", () => {
  /** Give the "Try again" button of the alert, or null. */
  const queryRetryButton = () =>
    screen.queryByRole("button", { name: authorityTexts.retryButton });

  it("test_authorities_page_shows_no_alert_with_a_good_list", async () => {
    // Act
    await openAdminPage(authoritiesPage.adminPage, authoritiesPage.title);

    // Assert
    expect(screen.queryByRole("alert")).toBeNull();
    expect(queryRetryButton()).toBeNull();
  });

  it("test_authorities_page_shows_alert_above_the_old_list", async () => {
    // Arrange
    const { queryClient } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );

    // Act
    await failReload(queryClient, buildApiError(503, "service_unavailable"));

    // Assert: the alert with its reason, and the list from before.
    const alertText = screen.queryByRole("alert")?.textContent;
    expect(alertText).toContain(authorityTexts.listErrorTitle);
    expect(alertText).toContain(englishMessages.errors.service_unavailable);
    expect(
      screen.queryByRole("heading", {
        level: 2,
        name: buildAdminAuthority().display_name,
      }),
    ).not.toBeNull();
  });

  it("test_authorities_retry_keeps_button_busy_then_focuses_title", async () => {
    // Arrange
    const { queryClient } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );
    await failReload(queryClient, buildApiError(503, "service_unavailable"));
    const openAnswer = Promise.withResolvers<unknown>();
    fakeApiClient.requestApi.mockImplementation(() => openAnswer.promise);
    const retryButton = queryRetryButton();
    retryButton?.focus();

    // Act: the button stays while the request runs.
    fireEvent.click(retryButton as HTMLElement);
    await waitFor(() => {
      expect(retryButton?.getAttribute("aria-busy")).toBe("true");
    });
    expect(document.activeElement).toBe(retryButton);
    await act(async () => openAnswer.resolve({ items: [] }));

    // Assert: a good list removes the alert, and the title takes the focus.
    await waitFor(() => {
      expect(queryRetryButton()).toBeNull();
      expect(document.activeElement).toBe(
        queryPageTitle(authoritiesPage.title),
      );
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("test_authorities_retry_keeps_the_open_form_and_its_value", async () => {
    // Arrange: an open form with a typed value, and the alert.
    const { queryClient } = await openAdminPage(
      authoritiesPage.adminPage,
      authoritiesPage.title,
    );
    fireEvent.click(
      screen.getByRole("button", { name: authoritiesPage.openFormButton }),
    );
    const field = screen.getByLabelText<HTMLInputElement>(
      authoritiesPage.fieldLabel,
    );
    fireEvent.change(field, { target: { value: "Typed before" } });
    await failReload(queryClient, buildApiError(503, "service_unavailable"));

    // Act
    authorityListError = null;
    fireEvent.click(queryRetryButton() as HTMLElement);

    // Assert
    await waitFor(() => {
      expect(queryRetryButton()).toBeNull();
    });
    expect(field.isConnected).toBe(true);
    expect(field.value).toBe("Typed before");
  });
});
