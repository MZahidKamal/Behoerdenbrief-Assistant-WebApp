/**
 * Unit tests for ExpiredSessionHandler (SECURITY §4.2; SCREENS §1.1,
 * §2.3; MEMORY D-234, D-237). The Supabase auth client, the full page
 * load and the login status are fakes; the query client is real, so failed queries
 * and mutations reach the handler as in the app.
 */
import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";
import type { AuthSessionStatus, SessionEndPage } from "@/lib/AuthSessionProvider";
import { endBrowserSession, rememberSessionRemoval } from "@/lib/browser-logout";
import { registerDeviceLeaveTask } from "@/lib/device-leave";
import { ExpiredSessionHandler } from "@/lib/ExpiredSessionHandler";
import { createQueryClient } from "@/lib/query-client";
import { noChangeMeta, trackUpload } from "@/lib/running-changes";
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";
import {
  rememberAccountDeletedLogout,
  rememberDeliberateLogout,
  rememberPasswordChangedLogout,
  rememberUnconfirmedChange,
  takeAccountDeletedLogout,
  takeDeliberateLogout,
  takePasswordChangedLogout,
  takeUnconfirmedChange,
} from "@/lib/session-end";
import { runSessionUpgrade } from "@/lib/session-upgrade";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeLoginState, fakeBrowserNavigation, signOutMock, getSessionMock } =
  vi.hoisted(() => ({
    fakeLoginState: {
      status: "loading" as AuthSessionStatus,
      sessionEndCount: 0,
      sessionEndPage: null as SessionEndPage | null,
      hasLogoutFailed: false,
    },
    fakeBrowserNavigation: { replaceLocation: vi.fn() },
    signOutMock: vi.fn(),
    getSessionMock: vi.fn(),
  }));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    signOut: signOutMock,
    getSession: getSessionMock,
  }),
}));

// Without a stored session the handler asks the fake Supabase client.
const { readStoredSessionMock } = vi.hoisted(() => ({
  readStoredSessionMock: vi.fn(),
}));

vi.mock("@/lib/session-storage", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/session-storage")>()),
  readStoredSession: readStoredSessionMock,
}));

// jsdom cannot load a new page, so the full page load is a fake.
vi.mock("@/lib/browser-navigation", () => ({
  replaceLocation: fakeBrowserNavigation.replaceLocation,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    ...fakeLoginState,
    user: null,
    getAccessToken: async () => undefined,
  }),
}));

/**
 * Build an ApiError with the given status and code.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param instance - The path of the failed request.
 * @returns The error.
 */
function buildApiError(
  status: number,
  code: string,
  instance = "/api/v1/letters",
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance,
    fieldErrors: [],
  });
}

/**
 * Let the browser hold a session with this level. The parts of the token
 * are invented; only the `aal` claim matters.
 *
 * @param assuranceLevel - The `aal` claim.
 * @param factorStatus - The status of the known factor, or null for none.
 */
function storeSession(
  assuranceLevel: "aal1" | "aal2",
  factorStatus: "verified" | null,
) {
  const factors = factorStatus === null ? [] : [{ status: factorStatus }];
  getSessionMock.mockResolvedValue({
    data: {
      session: {
        access_token: `invented.${btoa(JSON.stringify({ aal: assuranceLevel }))}.invented`,
        user: { factors },
      },
    },
    error: null,
  });
}

/** Let every waiting promise of the handler finish. */
async function finishHandlerWork() {
  await new Promise((resolve) => setTimeout(resolve, 0));
}

/**
 * Render the handler with a new query client and the given first status.
 *
 * @param firstStatus - The login status of the first render.
 * @returns The query client, and functions to change the status and to
 *   unmount.
 */
function renderExpiredSessionHandler(firstStatus: AuthSessionStatus) {
  fakeLoginState.status = firstStatus;
  const queryClient: QueryClient = createQueryClient();
  // A new element for every render: React skips a render of the same
  // element, so the handler would never read the changed status.
  function buildHandlerElement() {
    return (
      <QueryClientProvider client={queryClient}>
        <ExpiredSessionHandler />
      </QueryClientProvider>
    );
  }
  const { rerender, unmount } = render(buildHandlerElement());

  // AuthSessionProvider counts the ends of the sessions in the same way, and
  // decides at each end whether a page load follows.
  function changeStatus(nextStatus: AuthSessionStatus) {
    if (fakeLoginState.status !== "loading" && nextStatus === "unauthenticated") {
      const { pathname, search, hash } = window.location;
      fakeLoginState.sessionEndCount += 1;
      if (pathname !== "/login") {
        fakeLoginState.sessionEndPage = { pathname, search, hash };
      }
    }
    fakeLoginState.status = nextStatus;
    rerender(buildHandlerElement());
  }

  return { queryClient, changeStatus, unmount };
}

/**
 * Let one query fail with the given error.
 *
 * @param queryClient - The query client of the test.
 * @param error - The error of the query.
 */
async function failQuery(queryClient: QueryClient, error: Error) {
  await queryClient
    .fetchQuery({
      queryKey: ["letters"],
      queryFn: () => Promise.reject(error),
      retry: false,
    })
    .catch(() => undefined);
}

/**
 * Let one mutation fail with the given error.
 *
 * @param queryClient - The query client of the test.
 * @param error - The error of the mutation.
 */
async function failMutation(queryClient: QueryClient, error: Error) {
  await startMutation(queryClient, Promise.reject(error));
}

/** Let one mutation fail that changes nothing on the server. */
async function failDownload(queryClient: QueryClient, error: Error) {
  await startMutation(queryClient, Promise.reject(error), noChangeMeta);
}

/** Start a mutation that ends together with the promise. */
async function startMutation(
  queryClient: QueryClient,
  end: Promise<unknown>,
  meta?: Record<string, unknown>,
) {
  await queryClient
    .getMutationCache()
    .build(queryClient, { mutationFn: () => end, meta })
    .execute(undefined)
    .catch(() => undefined);
}

// The login page for a 2FA code, without and with the info for the user.
const plainLoginPath = "/login?next=%2Fletters%2Fabc%3Fpage%3D2%23top";
const changeUnconfirmedPath = `${plainLoginPath}&reason=change_unconfirmed`;

beforeEach(() => {
  signOutMock.mockReset();
  signOutMock.mockResolvedValue({ error: null });
  getSessionMock.mockReset();
  readStoredSessionMock.mockReset();
  readStoredSessionMock.mockReturnValue(null);
  fakeBrowserNavigation.replaceLocation.mockReset();
  fakeLoginState.hasLogoutFailed = false;
  fakeLoginState.sessionEndPage = null;
  takeDeliberateLogout();
  takePasswordChangedLogout();
  takeAccountDeletedLogout();
  takeUnconfirmedChange();
  window.history.replaceState(null, "", "/letters/abc?page=2#top");
});

describe("ExpiredSessionHandler: API 401", () => {
  it("test_handler_signs_out_locally_when_query_fails_with_session_expired", async () => {
    // Arrange
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failQuery(queryClient, buildApiError(401, "session_expired"));

    // Assert
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
  });

  it("test_handler_signs_out_locally_when_mutation_fails_with_401", async () => {
    // Arrange
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failMutation(queryClient, buildApiError(401, "invalid_token"));

    // Assert
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
  });

  it("test_handler_keeps_session_when_query_fails_with_403", async () => {
    // Arrange
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failQuery(queryClient, buildApiError(403, "forbidden"));

    // Assert
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_handler_does_not_sign_out_when_401_comes_on_login_page", async () => {
    // Arrange: the login form handles its own errors (useLogIn).
    window.history.replaceState(null, "", "/login");
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failMutation(queryClient, buildApiError(401, "session_expired"));

    // Assert
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_handler_stops_listening_to_caches_when_unmounted", async () => {
    // Arrange
    const { queryClient, unmount } =
      renderExpiredSessionHandler("authenticated");
    unmount();

    // Act
    await failQuery(queryClient, buildApiError(401, "session_expired"));
    await failMutation(queryClient, buildApiError(401, "session_expired"));

    // Assert
    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_handler_signs_out_locally_when_query_fails_with_account_deleted", async () => {
    // Arrange
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failQuery(queryClient, buildApiError(403, "account_deleted"));

    // Assert: this browser signs out, and the mark is set for the redirect.
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
    expect(takeAccountDeletedLogout()).toBe(true);
  });

  it.each([
    [403, "account_deleted", 1],
    [401, "session_expired", 0],
  ])(
    "test_%i_%s_runs_the_device_leave_tasks_%i_times",
    async (status, code, count) => {
      const leaveTask = vi.fn();
      const removeTask = registerDeviceLeaveTask(leaveTask);
      const { queryClient } = renderExpiredSessionHandler("authenticated");
      await failQuery(queryClient, buildApiError(status, code));
      expect(signOutMock).toHaveBeenCalledTimes(1);
      expect(leaveTask).toHaveBeenCalledTimes(count);
      removeTask();
      takeAccountDeletedLogout();
    },
  );

  it("test_handler_keeps_session_on_account_deleted_on_login_page", async () => {
    // Arrange: the login form handles its own errors (useLogIn).
    window.history.replaceState(null, "", "/login");
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failMutation(queryClient, buildApiError(403, "account_deleted"));

    // Assert
    expect(signOutMock).not.toHaveBeenCalled();
    expect(takeAccountDeletedLogout()).toBe(false);
  });
});

describe("ExpiredSessionHandler: 403 mfa_required", () => {
  it("test_handler_signs_out_when_session_does_not_know_the_factor", async () => {
    // Arrange: 2FA was turned on in another browser.
    storeSession("aal1", null);
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failQuery(queryClient, buildApiError(403, "mfa_required"));
    await finishHandlerWork();

    // Assert: the end of the session then leads to the login page.
    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(signOutMock).toHaveBeenCalledWith({ scope: "local" });
  });

  it.each([
    ["query", failQuery, plainLoginPath],
    ["change", failMutation, changeUnconfirmedPath],
    ["download", failDownload, plainLoginPath],
  ])(
    "test_handler_opens_code_step_when_session_knows_the_factor_after_%s",
    async (_name, failRequest, expectedPath) => {
      // Arrange: a wrong code in the password form left an `aal1` session.
      storeSession("aal1", "verified");
      const { queryClient } = renderExpiredSessionHandler("authenticated");

      // Act
      await failRequest(queryClient, buildApiError(403, "mfa_required"));
      await finishHandlerWork();

      // Assert: no logout; the login page asks this session for the code.
      expect(
        fakeBrowserNavigation.replaceLocation,
      ).toHaveBeenCalledExactlyOnceWith(expectedPath);
      expect(signOutMock).not.toHaveBeenCalled();
    },
  );

  it("test_handler_ignores_mfa_required_of_an_admin_endpoint", async () => {
    // Arrange: an admin without 2FA; the admin gate offers the setup.
    storeSession("aal1", null);
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failQuery(
      queryClient,
      buildApiError(403, "mfa_required", "/api/v1/admin/authorities"),
    );
    await finishHandlerWork();

    // Assert
    expect(signOutMock).not.toHaveBeenCalled();
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
  });

  it("test_handler_loads_query_again_when_session_is_aal2_now", async () => {
    // Arrange: the request left with the old token, and the code came since.
    storeSession("aal2", "verified");
    const { queryClient } = renderExpiredSessionHandler("authenticated");
    const loadLetters = vi
      .fn()
      .mockRejectedValueOnce(buildApiError(403, "mfa_required"))
      .mockResolvedValue("the letters");

    // Act
    await queryClient
      .fetchQuery({ queryKey: ["letters"], queryFn: loadLetters, retry: false })
      .catch(() => undefined);
    await finishHandlerWork();

    // Assert
    expect(queryClient.getQueryData(["letters"])).toBe("the letters");
    expect(signOutMock).not.toHaveBeenCalled();
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
  });

  it("test_handler_waits_for_running_code_check_before_it_decides", async () => {
    // Arrange: the server knows the factor, but the answer of the code check
    // is still on its way, so the browser holds the old session.
    storeSession("aal1", null);
    const { queryClient } = renderExpiredSessionHandler("authenticated");
    let finishCodeCheck: () => void = () => undefined;
    const codeCheck = runSessionUpgrade(
      () =>
        new Promise<void>((resolve) => {
          finishCodeCheck = resolve;
        }),
    );

    // Act
    await failMutation(queryClient, buildApiError(403, "mfa_required"));
    await finishHandlerWork();
    storeSession("aal2", "verified");
    finishCodeCheck();
    await codeCheck;
    await finishHandlerWork();

    // Assert: the session was read only after the check, and it stays.
    expect(getSessionMock).toHaveBeenCalledTimes(1);
    expect(signOutMock).not.toHaveBeenCalled();
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
  });

  it.each([
    ["mfa_required", 403, "unauthenticated"],
    ["mfa_required", 403, "logging_out"],
    ["session_expired", 401, "unauthenticated"],
    ["account_deleted", 403, "unauthenticated"],
  ] as const)(
    "test_handler_ignores_%s_%i_when_status_is_%s",
    async (code, httpStatus, status) => {
      // Arrange: the answer belongs to a session that has ended already.
      storeSession("aal1", "verified");
      const { queryClient } = renderExpiredSessionHandler(status);

      // Act
      await failQuery(queryClient, buildApiError(httpStatus, code));
      await finishHandlerWork();

      // Assert
      expect(getSessionMock).not.toHaveBeenCalled();
      expect(signOutMock).not.toHaveBeenCalled();
      expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
    },
  );

  it.each([
    ["null", () => Promise.resolve({ data: { session: null }, error: null })],
    ["an_error", () => Promise.reject(new Error("Storage failed"))],
  ])(
    "test_handler_ends_the_session_when_reading_it_gives_%s",
    async (_name, readSession) => {
      // Arrange: without this, the page would wait for ever.
      getSessionMock.mockImplementation(readSession);
      const { queryClient } = renderExpiredSessionHandler("authenticated");

      // Act
      await failQuery(queryClient, buildApiError(403, "mfa_required"));
      await finishHandlerWork();

      // Assert
      expect(signOutMock).toHaveBeenCalledTimes(1);
    },
  );

  it("test_handler_ignores_mfa_required_on_login_page", async () => {
    // Arrange: the login form shows its own errors.
    window.history.replaceState(null, "", "/login");
    storeSession("aal1", "verified");
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    // Act
    await failMutation(queryClient, buildApiError(403, "mfa_required"));
    await finishHandlerWork();

    // Assert
    expect(signOutMock).not.toHaveBeenCalled();
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
  });
});

describe("ExpiredSessionHandler: running changes", () => {
  const removeUserData = vi.fn();
  let forgetCleanup: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    removeUserData.mockReset();
    forgetCleanup = registerSessionDataCleanup(removeUserData);
    storeSession("aal1", "verified");
  });

  afterEach(() => {
    forgetCleanup();
    vi.useRealTimers();
  });

  /** Let a page with this change get `403 mfa_required`. */
  async function getMfaRequired(queryClient: QueryClient) {
    await failQuery(queryClient, buildApiError(403, "mfa_required"));
    await vi.advanceTimersByTimeAsync(0);
  }

  it("test_running_change_ends_before_the_login_page_loads", async () => {
    const { queryClient } = renderExpiredSessionHandler("authenticated");
    const change = Promise.withResolvers<void>();
    void startMutation(queryClient, change.promise);

    await getMfaRequired(queryClient);
    await vi.advanceTimersByTimeAsync(9000);
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
    change.resolve();
    await vi.advanceTimersByTimeAsync(0);

    // The change is saved, so there is nothing to tell.
    expect(
      fakeBrowserNavigation.replaceLocation,
    ).toHaveBeenCalledExactlyOnceWith(plainLoginPath);
  });

  it("test_change_without_an_end_is_left_after_ten_seconds", async () => {
    const { queryClient } = renderExpiredSessionHandler("authenticated");
    void startMutation(queryClient, new Promise(() => undefined));

    await getMfaRequired(queryClient);
    await vi.advanceTimersByTimeAsync(9999);
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);

    expect(
      fakeBrowserNavigation.replaceLocation,
    ).toHaveBeenCalledExactlyOnceWith(changeUnconfirmedPath);
  });

  it.each([
    [true, plainLoginPath],
    [false, changeUnconfirmedPath],
  ])(
    "test_upload_may_take_longer_and_ends_with_arrived_%s",
    async (hasArrived, expectedPath) => {
      const { queryClient } = renderExpiredSessionHandler("authenticated");
      const upload = Promise.withResolvers<boolean>();
      void trackUpload(upload.promise);

      await getMfaRequired(queryClient);
      await vi.advanceTimersByTimeAsync(120_000);
      expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
      expect(removeUserData).not.toHaveBeenCalled();
      upload.resolve(hasArrived);
      await vi.advanceTimersByTimeAsync(0);

      expect(
        fakeBrowserNavigation.replaceLocation,
      ).toHaveBeenCalledExactlyOnceWith(expectedPath);
      // The files go first, or the browser would ask the user.
      expect(removeUserData).toHaveBeenCalledTimes(1);
      expect(removeUserData.mock.invocationCallOrder[0]).toBeLessThan(
        fakeBrowserNavigation.replaceLocation.mock.invocationCallOrder[0],
      );
    },
  );

  it("test_several_mfa_required_load_one_page", async () => {
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    await getMfaRequired(queryClient);
    await failMutation(queryClient, buildApiError(403, "mfa_required"));
    await getMfaRequired(queryClient);

    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
  });

  it("test_session_that_cannot_be_read_ends_after_three_seconds", async () => {
    getSessionMock.mockReturnValue(new Promise(() => undefined));
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    await getMfaRequired(queryClient);
    await vi.advanceTimersByTimeAsync(2999);
    expect(signOutMock).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);

    expect(signOutMock).toHaveBeenCalledTimes(1);
  });

  it("test_logout_while_waiting_loads_only_its_own_page", async () => {
    const { queryClient, changeStatus } =
      renderExpiredSessionHandler("authenticated");
    const change = Promise.withResolvers<void>();
    void startMutation(queryClient, change.promise);
    await getMfaRequired(queryClient);

    rememberDeliberateLogout();
    changeStatus("unauthenticated");
    change.resolve();
    await vi.advanceTimersByTimeAsync(20_000);

    expect(
      fakeBrowserNavigation.replaceLocation,
    ).toHaveBeenCalledExactlyOnceWith("/login");
  });

  it("test_real_end_of_the_session_waits_for_no_change", async () => {
    const { queryClient } = renderExpiredSessionHandler("authenticated");
    void startMutation(queryClient, new Promise(() => undefined));
    const upload = Promise.withResolvers<boolean>();
    void trackUpload(upload.promise);

    await failQuery(queryClient, buildApiError(401, "session_expired"));

    expect(signOutMock).toHaveBeenCalledTimes(1);
    upload.resolve(false);
  });

  it("test_401_after_a_failed_logout_starts_no_new_logout", async () => {
    fakeLoginState.hasLogoutFailed = true;
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    await failQuery(queryClient, buildApiError(401, "session_expired"));

    expect(signOutMock).not.toHaveBeenCalled();
  });

  it("test_unconfirmed_change_shows_only_for_an_unexpected_end", async () => {
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    rememberUnconfirmedChange();

    changeStatus("unauthenticated");

    expect(
      fakeBrowserNavigation.replaceLocation,
    ).toHaveBeenCalledExactlyOnceWith(changeUnconfirmedPath);
    expect(takeUnconfirmedChange()).toBe(false);
  });

  // The address can change between the end and the work of the handler.
  it("test_unconfirmed_change_leads_back_to_the_page_of_the_end", async () => {
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    rememberUnconfirmedChange();
    const { pathname, search, hash } = window.location;
    fakeLoginState.sessionEndPage = { pathname, search, hash };
    window.history.replaceState(null, "", "/login");

    changeStatus("unauthenticated");

    expect(
      fakeBrowserNavigation.replaceLocation,
    ).toHaveBeenCalledExactlyOnceWith(changeUnconfirmedPath);
  });

  // A silent server cannot end a session that the browser still holds (T-467).
  it("test_stored_session_is_enough_to_ask_for_the_code", async () => {
    getSessionMock.mockReturnValue(new Promise(() => undefined));
    readStoredSessionMock.mockReturnValue({
      access_token: `invented.${btoa(JSON.stringify({ aal: "aal1" }))}.invented`,
      user: { factors: [{ status: "verified" }] },
    });
    const { queryClient } = renderExpiredSessionHandler("authenticated");

    await getMfaRequired(queryClient);
    await vi.advanceTimersByTimeAsync(20_000);

    expect(
      fakeBrowserNavigation.replaceLocation,
    ).toHaveBeenCalledExactlyOnceWith(plainLoginPath);
    expect(signOutMock).not.toHaveBeenCalled();
  });
});

describe("ExpiredSessionHandler: end of the session", () => {
  it("test_handler_redirects_to_login_with_next_when_session_ends", () => {
    // Arrange
    const { changeStatus } = renderExpiredSessionHandler("authenticated");

    // Act
    changeStatus("unauthenticated");

    // Assert
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledWith(
      "/login?next=%2Fletters%2Fabc%3Fpage%3D2%23top&reason=session_ended",
    );
  });

  it("test_handler_redirects_to_login_without_next_after_deliberate_logout", () => {
    // Arrange
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    rememberDeliberateLogout();

    // Act
    changeStatus("unauthenticated");

    // Assert
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledWith("/login");
    expect(takeDeliberateLogout()).toBe(false);
  });

  it("test_handler_goes_to_password_changed_login_path_after_password_change", () => {
    // Arrange: a new password from a reset link, then the logout.
    window.history.replaceState(null, "", "/reset-password");
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    rememberPasswordChangedLogout();

    // Act
    changeStatus("unauthenticated");

    // Assert: the login page with the reason and no `next` path; the mark
    // is used up.
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledWith(
      "/login?reason=password_changed",
    );
    expect(takePasswordChangedLogout()).toBe(false);
  });

  it("test_handler_does_not_redirect_when_first_status_is_unauthenticated", () => {
    // Arrange: a visitor who was never logged in, for example on /register.
    const { changeStatus } = renderExpiredSessionHandler("loading");

    // Act
    changeStatus("unauthenticated");

    // Assert
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
  });

  it("test_handler_does_not_redirect_when_session_ends_on_login_page", () => {
    // Arrange
    window.history.replaceState(null, "", "/login");
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    rememberDeliberateLogout();

    // Act
    changeStatus("unauthenticated");

    // Assert: no redirect, and the mark does not stay for later.
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
    expect(takeDeliberateLogout()).toBe(false);
  });

  it("test_handler_goes_to_account_deleted_login_path_after_account_deleted", async () => {
    // Arrange: a user page got `403 account_deleted`.
    const { queryClient, changeStatus } =
      renderExpiredSessionHandler("authenticated");
    await failQuery(queryClient, buildApiError(403, "account_deleted"));

    // Act: the SIGNED_OUT event ends the session.
    changeStatus("unauthenticated");
    await finishHandlerWork();

    // Assert: the login page with the reason and no `next` path; the mark
    // is used up.
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledWith(
      "/login?reason=account_deleted",
    );
    expect(takeAccountDeletedLogout()).toBe(false);
  });
});

describe("ExpiredSessionHandler: waiting for the logout request", () => {
  // The logout requests of a test, ended after it, so none stays running.
  let openRequests: PromiseWithResolvers<{ error: null }>[] = [];

  beforeEach(() => {
    vi.useFakeTimers();
    openRequests = [];
    signOutMock.mockImplementation(() => {
      const request = Promise.withResolvers<{ error: null }>();
      openRequests.push(request);
      return request.promise;
    });
  });

  afterEach(async () => {
    openRequests.forEach((request) => request.resolve({ error: null }));
    await vi.advanceTimersByTimeAsync(0);
    vi.useRealTimers();
  });

  /** Log out like the app: the session leaves the browser at once. */
  function logOut(changeStatus: (status: AuthSessionStatus) => void) {
    endBrowserSession().catch(() => undefined);
    rememberSessionRemoval();
    changeStatus("unauthenticated");
  }

  it.each(["resolve", "reject"] as const)(
    "test_login_page_loads_when_the_request_ends_with_%s",
    async (end) => {
      const { changeStatus } = renderExpiredSessionHandler("authenticated");
      logOut(changeStatus);
      await vi.advanceTimersByTimeAsync(100);
      expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();

      if (end === "resolve") {
        openRequests[0].resolve({ error: null });
      } else {
        openRequests[0].reject(new Error("Storage failed"));
      }
      await vi.advanceTimersByTimeAsync(0);

      expect(
        fakeBrowserNavigation.replaceLocation,
      ).toHaveBeenCalledExactlyOnceWith(
        "/login?next=%2Fletters%2Fabc%3Fpage%3D2%23top&reason=session_ended",
      );
    },
  );

  it("test_login_page_loads_after_three_seconds_without_an_answer", async () => {
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    logOut(changeStatus);

    await vi.advanceTimersByTimeAsync(2999);
    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);

    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["deliberate", rememberDeliberateLogout, "/login"],
    [
      "password_changed",
      rememberPasswordChangedLogout,
      "/login?reason=password_changed",
    ],
    [
      "account_deleted",
      rememberAccountDeletedLogout,
      "/login?reason=account_deleted",
    ],
  ])(
    "test_%s_mark_is_read_at_the_logout_and_not_after_the_waiting",
    async (_name, rememberLogout, loginPath) => {
      const { changeStatus } = renderExpiredSessionHandler("authenticated");
      rememberLogout();
      logOut(changeStatus);

      // A second event leaves its marks while the page waits.
      const marksAtTheLogout = [
        takeDeliberateLogout(),
        takePasswordChangedLogout(),
        takeAccountDeletedLogout(),
      ];
      rememberDeliberateLogout();
      rememberPasswordChangedLogout();
      window.history.replaceState(null, "", "/profile");
      openRequests[0].resolve({ error: null });
      await vi.advanceTimersByTimeAsync(0);

      expect(
        fakeBrowserNavigation.replaceLocation,
      ).toHaveBeenCalledExactlyOnceWith(loginPath);
      expect(marksAtTheLogout).toEqual([false, false, false]);
      expect(takeDeliberateLogout()).toBe(true);
      expect(takePasswordChangedLogout()).toBe(true);
    },
  );

  it("test_two_401_at_once_send_one_request_and_load_one_page", async () => {
    const { queryClient, changeStatus } =
      renderExpiredSessionHandler("authenticated");
    await Promise.all([
      failQuery(queryClient, buildApiError(401, "session_expired")),
      failMutation(queryClient, buildApiError(401, "session_expired")),
    ]);
    rememberSessionRemoval();
    changeStatus("unauthenticated");

    openRequests.forEach((request) => request.resolve({ error: null }));
    await vi.advanceTimersByTimeAsync(0);

    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(fakeBrowserNavigation.replaceLocation).toHaveBeenCalledTimes(1);
  });

  it.each(["authenticated", "second_factor_required"] as const)(
    "test_new_session_%s_while_waiting_goes_to_the_home_page",
    async (newStatus) => {
      const { changeStatus } = renderExpiredSessionHandler("authenticated");
      logOut(changeStatus);

      // Another tab logs in.
      changeStatus(newStatus);
      await vi.advanceTimersByTimeAsync(100);
      expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
      openRequests[0].resolve({ error: null });
      await vi.advanceTimersByTimeAsync(0);

      expect(
        fakeBrowserNavigation.replaceLocation,
      ).toHaveBeenCalledExactlyOnceWith("/dashboard");
    },
  );

  // The order decides which waiting wakes up first. The page of the last end
  // must load in both: here "/login" without the way back of the first one.
  it.each([
    ["first", 0, 1],
    ["second", 1, 0],
  ])(
    "test_second_logout_while_waiting_loads_its_page_when_the_%s_request_ends_first",
    async (_name, earlyRequest, lateRequest) => {
      const { changeStatus } = renderExpiredSessionHandler("authenticated");
      logOut(changeStatus);
      changeStatus("authenticated");
      rememberDeliberateLogout();
      logOut(changeStatus);

      openRequests[earlyRequest].resolve({ error: null });
      await vi.advanceTimersByTimeAsync(0);
      expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
      openRequests[lateRequest].resolve({ error: null });
      await vi.advanceTimersByTimeAsync(0);

      expect(
        fakeBrowserNavigation.replaceLocation,
      ).toHaveBeenCalledExactlyOnceWith("/login");
    },
  );

  it("test_failed_login_on_the_login_page_loads_no_page", async () => {
    window.history.replaceState(null, "", "/login");
    const { changeStatus } = renderExpiredSessionHandler("authenticated");
    logOut(changeStatus);

    openRequests[0].resolve({ error: null });
    await vi.advanceTimersByTimeAsync(5000);

    expect(fakeBrowserNavigation.replaceLocation).not.toHaveBeenCalled();
  });
});
