/**
 * Unit tests for AuthSessionProvider and useAuthSession in the browser.
 * The Supabase auth client is a fake: the test keeps the listener that
 * the provider registers and fires auth events by hand, so no network
 * call is made. Each test gets a new query client with one cached letter,
 * so cached data never leaks from one test to the next. The server
 * render is tested in AuthSessionProvider-server.test.tsx.
 */
import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  AuthSessionProvider,
  useAuthSession,
} from "@/lib/AuthSessionProvider";
import { authRequestLimitInMilliseconds } from "@/lib/auth-request";
import { endBrowserSession } from "@/lib/browser-logout";
import { createQueryClient } from "@/lib/query-client";
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";
import { takeUnconfirmedChange } from "@/lib/session-end";
import type { AuthChangeEvent, Session, User } from "@/lib/supabase";
import {
  buildAccessTokenWithAssuranceLevel,
  buildTotpFactor,
  testTotpFactorId,
} from "@/tests/support/second-factor";

// The listener type of onAuthStateChange, as the provider passes it.
type AuthStateChangeListener = (
  authChangeEvent: AuthChangeEvent,
  session: Session | null,
) => void;

// The mocks are created before vi.mock runs, so the factory can use them.
const {
  getSupabaseAuthClientMock,
  onAuthStateChangeMock,
  getSessionMock,
  unsubscribeMock,
} = vi.hoisted(() => ({
  getSupabaseAuthClientMock: vi.fn(),
  onAuthStateChangeMock: vi.fn(),
  getSessionMock: vi.fn(),
  unsubscribeMock: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: getSupabaseAuthClientMock,
}));

// The Sentry user is a fake, so the tests can see when it is removed.
const { clearSentryUserMock } = vi.hoisted(() => ({
  clearSentryUserMock: vi.fn(),
}));

vi.mock("@/lib/sentry/sentry-user", () => ({
  clearSentryUser: clearSentryUserMock,
}));

// A cached query that stands for personal data, such as letter text.
const sampleQueryKey = ["sample-letter"];
const sampleLetterText = "Sample letter text";

// The listener the provider registered; set when its effect runs.
let registeredAuthStateChangeListener: AuthStateChangeListener | undefined;

beforeEach(() => {
  registeredAuthStateChangeListener = undefined;

  // The fake auth client keeps the listener and gives a subscription
  // whose unsubscribe the tests can check.
  onAuthStateChangeMock.mockReset();
  onAuthStateChangeMock.mockImplementation(
    (authStateChangeListener: AuthStateChangeListener) => {
      registeredAuthStateChangeListener = authStateChangeListener;
      return { data: { subscription: { unsubscribe: unsubscribeMock } } };
    },
  );
  getSessionMock.mockReset();
  unsubscribeMock.mockReset();
  clearSentryUserMock.mockReset();
  getSupabaseAuthClientMock.mockReset();
  getSupabaseAuthClientMock.mockReturnValue({
    onAuthStateChange: onAuthStateChangeMock,
    getSession: getSessionMock,
  });
});

// A fake user with only the required fields; it holds no token.
function createFakeUser(userId: string): User {
  return {
    id: userId,
    app_metadata: {},
    user_metadata: {},
    aud: "authenticated",
    created_at: "2026-12-01T00:00:00Z",
  };
}

// A fake session of one user with the given access token.
function createFakeSession(userId: string, accessToken: string): Session {
  return {
    access_token: accessToken,
    refresh_token: `refresh-token-of-${userId}`,
    expires_in: 3600,
    token_type: "bearer",
    user: createFakeUser(userId),
  };
}

// A session of a user with a verified TOTP factor (MEMORY D-292).
function createSecondFactorSession(accessToken: string): Session {
  const session = createFakeSession("user-a", accessToken);
  return {
    ...session,
    user: {
      ...session.user,
      factors: [buildTotpFactor(testTotpFactorId, "verified")],
    },
  };
}

// Render useAuthSession inside a query client and the provider. The cache
// holds one sample letter before the first auth event.
function renderAuthSessionHook() {
  const queryClient: QueryClient = createQueryClient();
  queryClient.setQueryData(sampleQueryKey, sampleLetterText);

  function AuthSessionTestWrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <AuthSessionProvider>{children}</AuthSessionProvider>
      </QueryClientProvider>
    );
  }

  const renderedHook = renderHook(() => useAuthSession(), {
    wrapper: AuthSessionTestWrapper,
  });
  return { ...renderedHook, queryClient };
}

// Fire one auth event through the listener the provider registered.
function fireAuthEvent(
  authChangeEvent: AuthChangeEvent,
  session: Session | null,
): void {
  const authStateChangeListener = registeredAuthStateChangeListener;
  if (!authStateChangeListener) {
    throw new Error("The provider has not registered a listener.");
  }
  act(() => {
    authStateChangeListener(authChangeEvent, session);
  });
}

describe("the end of a session (T-464)", () => {
  const authenticated = createFakeSession("user-a", "access-token-a");
  const waitingForCode = createSecondFactorSession(
    buildAccessTokenWithAssuranceLevel("aal1"),
  );

  afterEach(() => {
    window.history.replaceState(null, "", "/");
  });

  // The login page and the password reset end a waiting login by themselves.
  it.each([
    ["/profile", "logged_in", [authenticated], 1],
    ["/profile", "password_change_with_2fa", [authenticated, waitingForCode], 1],
    ["/profile", "code_never_given", [waitingForCode], 0],
    ["/login", "cancel", [waitingForCode], 0],
    ["/login", "deleted_account", [authenticated], 1],
    ["/reset-password", "cancel", [authenticated, waitingForCode], 0],
    ["/reset-password", "new_password", [authenticated], 1],
    ["/profile", "nobody", [], 0],
  ])(
    "test_end_on_%s_after_%s_counts_for_the_handler",
    (pathname, _name, sessions, expectedCount) => {
      window.history.replaceState(null, "", pathname);
      const { result, queryClient } = renderAuthSessionHook();
      sessions.forEach((session) => fireAuthEvent("SIGNED_IN", session));

      fireAuthEvent("SIGNED_OUT", null);

      expect(result.current.sessionEndCount).toBe(expectedCount);
      // The login page never loads itself again.
      expect(result.current.sessionEndPage).toEqual(
        expectedCount === 1 && pathname !== "/login"
          ? { pathname, search: "", hash: "" }
          : null,
      );
      expect(result.current.status).toBe("unauthenticated");
      expect(queryClient.getQueryData(sampleQueryKey)).toBeUndefined();
    },
  );

  // Only a page load lifts the ban on a new session, so the page that has to
  // load after the first end must not be forgotten.
  it("test_second_end_on_the_login_page_keeps_the_page_of_the_first", () => {
    window.history.replaceState(null, "", "/profile?part=1");
    const { result } = renderAuthSessionHook();
    fireAuthEvent("SIGNED_IN", authenticated);
    fireAuthEvent("SIGNED_OUT", null);

    window.history.replaceState(null, "", "/login");
    fireAuthEvent("SIGNED_IN", authenticated);
    fireAuthEvent("SIGNED_OUT", null);

    expect(result.current.sessionEndCount).toBe(2);
    expect(result.current.sessionEndPage).toEqual({
      pathname: "/profile",
      search: "?part=1",
      hash: "",
    });
  });

  it.each([
    ["/profile", authenticated, "logging_out"],
    ["/profile", waitingForCode, "logging_out"],
    ["/reset-password", authenticated, "authenticated"],
    ["/login", waitingForCode, "second_factor_required"],
  ] as const)(
    "test_running_and_failed_logout_on_%s",
    async (pathname, session, statusDuringLogout) => {
      // Arrange
      const logoutAnswer = Promise.withResolvers<never>();
      getSupabaseAuthClientMock.mockReturnValue({
        onAuthStateChange: onAuthStateChangeMock,
        getSession: getSessionMock,
        signOut: () => logoutAnswer.promise,
      });
      window.history.replaceState(null, "", pathname);
      const { result, queryClient } = renderAuthSessionHook();
      fireAuthEvent("SIGNED_IN", session);
      const statusBefore = result.current.status;
      queryClient.setQueryData(sampleQueryKey, sampleLetterText);
      const isUserPage = statusDuringLogout === "logging_out";

      // Act: the logout starts, and Supabase refreshes the token first.
      let logout = Promise.resolve();
      act(() => {
        logout = endBrowserSession().catch(() => undefined);
      });
      fireAuthEvent("TOKEN_REFRESHED", session);

      // Assert
      expect(result.current.status).toBe(statusDuringLogout);
      expect(result.current.user === null).toBe(isUserPage);
      expect(queryClient.getQueryData(sampleQueryKey)).toBe(
        isUserPage ? undefined : sampleLetterText,
      );

      // Act: the browser refuses to remove the session.
      await act(async () => {
        logoutAnswer.reject(new Error("Storage failed"));
        await logout;
      });

      // Assert: the pages with their own steps show their own error.
      expect(result.current.status).toBe(statusBefore);
      expect(result.current.user?.id).toBe("user-a");
      expect(result.current.hasLogoutFailed).toBe(isUserPage);
      expect(result.current.sessionEndCount).toBe(0);
    },
  );

  it("test_change_that_runs_at_the_start_of_a_logout_is_remembered", async () => {
    // For example a 401 while a save runs: the cleanup forgets the save.
    window.history.replaceState(null, "", "/profile");
    takeUnconfirmedChange();
    const logoutAnswer = Promise.withResolvers<{ error: null }>();
    getSupabaseAuthClientMock.mockReturnValue({
      onAuthStateChange: onAuthStateChangeMock,
      signOut: () => logoutAnswer.promise,
    });
    const { queryClient } = renderAuthSessionHook();
    fireAuthEvent("SIGNED_IN", authenticated);
    void queryClient
      .getMutationCache()
      .build(queryClient, { mutationFn: () => new Promise(() => undefined) })
      .execute(undefined);

    let logout = Promise.resolve();
    act(() => {
      logout = endBrowserSession();
    });
    fireAuthEvent("SIGNED_OUT", null);
    logoutAnswer.resolve({ error: null });
    await logout;

    expect(takeUnconfirmedChange()).toBe(true);
  });

  it.each([
    ["running", true],
    ["finished", false],
  ])(
    "test_change_that_is_%s_at_the_end_is_remembered",
    async (state, isRemembered) => {
      window.history.replaceState(null, "", "/profile");
      takeUnconfirmedChange();
      const { queryClient } = renderAuthSessionHook();
      fireAuthEvent("SIGNED_IN", authenticated);
      const change = Promise.withResolvers<void>();
      const execution = queryClient
        .getMutationCache()
        .build(queryClient, { mutationFn: () => change.promise })
        .execute(undefined);
      if (state === "finished") {
        change.resolve();
        await execution;
      }

      fireAuthEvent("SIGNED_OUT", null);

      expect(takeUnconfirmedChange()).toBe(isRemembered);
    },
  );
});

describe("AuthSessionProvider and useAuthSession", () => {
  it("test_use_auth_session_returns_loading_and_no_user_when_no_auth_event_has_come", () => {
    // Act
    const { result } = renderAuthSessionHook();

    // Assert
    expect(result.current.status).toBe("loading");
    expect(result.current.user).toBeNull();
    expect(onAuthStateChangeMock).toHaveBeenCalledTimes(1);
  });

  it("test_use_auth_session_returns_authenticated_user_when_initial_session_has_user", () => {
    // Arrange
    const { result } = renderAuthSessionHook();

    // Act
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));

    // Assert
    expect(result.current.status).toBe("authenticated");
    expect(result.current.user?.id).toBe("user-a");
  });

  it("test_use_auth_session_returns_second_factor_required_for_aal1_login", () => {
    // Arrange: a user with 2FA after the password, before the code.
    const { result } = renderAuthSessionHook();

    // Act
    fireAuthEvent(
      "SIGNED_IN",
      createSecondFactorSession(buildAccessTokenWithAssuranceLevel("aal1")),
    );

    // Assert
    expect(result.current.status).toBe("second_factor_required");
  });

  it("test_use_auth_session_returns_authenticated_after_2fa_code", () => {
    // Arrange
    const { result } = renderAuthSessionHook();
    fireAuthEvent(
      "SIGNED_IN",
      createSecondFactorSession(buildAccessTokenWithAssuranceLevel("aal1")),
    );

    // Act: Supabase fires this event after a good code.
    fireAuthEvent(
      "MFA_CHALLENGE_VERIFIED",
      createSecondFactorSession(buildAccessTokenWithAssuranceLevel("aal2")),
    );

    // Assert
    expect(result.current.status).toBe("authenticated");
  });

  it("test_use_auth_session_gives_no_session_or_token_when_user_is_logged_in", () => {
    // Arrange
    const { result } = renderAuthSessionHook();

    // Act
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));

    // Assert: only these values reach components, and none is a token.
    expect(Object.keys(result.current).sort()).toEqual([
      "getAccessToken",
      "hasLogoutFailed",
      "retrySession",
      "sessionEndCount",
      "sessionEndPage",
      "status",
      "user",
    ]);
    expect(JSON.stringify(result.current)).not.toContain("access-token-a");
    expect(JSON.stringify(result.current)).not.toContain("refresh-token-of-user-a");
  });

  it("test_use_auth_session_returns_unauthenticated_when_initial_session_is_empty", () => {
    // Arrange
    const { result } = renderAuthSessionHook();

    // Act
    fireAuthEvent("INITIAL_SESSION", null);

    // Assert
    expect(result.current.status).toBe("unauthenticated");
    expect(result.current.user).toBeNull();
  });

  it("test_auth_session_provider_keeps_query_cache_when_first_event_is_initial_session", () => {
    // Arrange
    const { queryClient } = renderAuthSessionHook();

    // Act
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));

    // Assert
    expect(queryClient.getQueryData(sampleQueryKey)).toBe(sampleLetterText);
  });

  it("test_auth_session_provider_keeps_query_cache_when_token_refreshes_for_same_user", () => {
    // Arrange
    const { result, queryClient } = renderAuthSessionHook();
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));

    // Act
    fireAuthEvent("TOKEN_REFRESHED", createFakeSession("user-a", "access-token-a-new"));

    // Assert
    expect(queryClient.getQueryData(sampleQueryKey)).toBe(sampleLetterText);
    expect(clearSentryUserMock).not.toHaveBeenCalled();
    expect(result.current.status).toBe("authenticated");
    expect(result.current.user?.id).toBe("user-a");
  });

  it("test_auth_session_provider_clears_query_cache_when_user_signs_out", () => {
    // Arrange
    const { result, queryClient } = renderAuthSessionHook();
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));

    // Act
    fireAuthEvent("SIGNED_OUT", null);

    // Assert
    expect(queryClient.getQueryData(sampleQueryKey)).toBeUndefined();
    expect(clearSentryUserMock).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe("unauthenticated");
    expect(result.current.user).toBeNull();
  });

  it("test_auth_session_provider_clears_query_cache_when_user_logs_in_after_no_user", () => {
    // Arrange: nobody logged in first (none to A).
    const { result, queryClient } = renderAuthSessionHook();
    fireAuthEvent("INITIAL_SESSION", null);

    // Act
    fireAuthEvent("SIGNED_IN", createFakeSession("user-a", "access-token-a"));

    // Assert
    expect(queryClient.getQueryData(sampleQueryKey)).toBeUndefined();
    expect(result.current.status).toBe("authenticated");
    expect(result.current.user?.id).toBe("user-a");
  });

  it("test_auth_session_provider_clears_query_cache_when_user_changes_to_another_user", () => {
    // Arrange: user A first (A to B).
    const { result, queryClient } = renderAuthSessionHook();
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));

    // Act
    fireAuthEvent("SIGNED_IN", createFakeSession("user-b", "access-token-b"));

    // Assert
    expect(queryClient.getQueryData(sampleQueryKey)).toBeUndefined();
    expect(clearSentryUserMock).toHaveBeenCalledTimes(1);
    expect(result.current.user?.id).toBe("user-b");
  });

  it("test_auth_session_provider_clears_query_cache_when_first_event_is_signed_out", () => {
    // Arrange
    const { queryClient } = renderAuthSessionHook();

    // Act
    fireAuthEvent("SIGNED_OUT", null);

    // Assert
    expect(queryClient.getQueryData(sampleQueryKey)).toBeUndefined();
  });

  it("test_data_outside_the_cache_is_removed_on_user_change_and_logout_only", () => {
    // Arrange: a feature keeps chosen files outside the query cache.
    const statusesAtCleanUp: string[] = [];
    const { result } = renderAuthSessionHook();
    const stopCleanUp = registerSessionDataCleanup(() => {
      statusesAtCleanUp.push(result.current.user?.id ?? "nobody");
    });

    // Act and Assert: the same user keeps the data.
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));
    fireAuthEvent("TOKEN_REFRESHED", createFakeSession("user-a", "access-token-b"));
    expect(statusesAtCleanUp).toEqual([]);

    // The data is gone before a component shows the next user.
    fireAuthEvent("SIGNED_IN", createFakeSession("user-b", "access-token-c"));
    expect(statusesAtCleanUp).toEqual(["user-a"]);
    fireAuthEvent("SIGNED_OUT", null);
    expect(statusesAtCleanUp).toEqual(["user-a", "user-b"]);

    stopCleanUp();
    fireAuthEvent("SIGNED_OUT", null);
    expect(statusesAtCleanUp).toHaveLength(2);
  });

  it("test_get_access_token_returns_token_of_current_session_when_called", async () => {
    // Arrange: Supabase holds a newer token than the first event had.
    const { result } = renderAuthSessionHook();
    fireAuthEvent("INITIAL_SESSION", createFakeSession("user-a", "access-token-a"));
    getSessionMock.mockResolvedValue({
      data: { session: createFakeSession("user-a", "access-token-a-new") },
      error: null,
    });

    // Act
    const accessToken = await result.current.getAccessToken();

    // Assert
    expect(accessToken).toBe("access-token-a-new");
    expect(getSessionMock).toHaveBeenCalledTimes(1);
  });

  it("test_get_access_token_throws_a_401_when_no_user_is_logged_in", async () => {
    // Arrange
    const { result } = renderAuthSessionHook();
    fireAuthEvent("INITIAL_SESSION", null);
    getSessionMock.mockResolvedValue({ data: { session: null }, error: null });

    // Act and Assert: so no request goes out without a token.
    await expect(result.current.getAccessToken()).rejects.toMatchObject({
      name: "ApiError",
      status: 401,
      code: "authentication_required",
    });
  });

  it("test_auth_session_provider_stops_listening_when_unmounted", () => {
    // Arrange
    const { unmount } = renderAuthSessionHook();
    expect(unsubscribeMock).not.toHaveBeenCalled();

    // Act
    unmount();

    // Assert
    expect(unsubscribeMock).toHaveBeenCalledTimes(1);
  });

  it("test_auth_session_provider_leaves_no_timer_when_unmounted", () => {
    // Arrange: find the time limit of the first load among all timers.
    const setTimeoutSpy = vi.spyOn(globalThis, "setTimeout");
    const clearTimeoutSpy = vi.spyOn(globalThis, "clearTimeout");
    const { unmount } = renderAuthSessionHook();
    const limitTimers = setTimeoutSpy.mock.results
      .filter(
        (_result, index) =>
          setTimeoutSpy.mock.calls[index][1] === authRequestLimitInMilliseconds,
      )
      .map(({ value }) => value as unknown);

    // Act
    unmount();
    const clearedTimers = clearTimeoutSpy.mock.calls.map(([timer]) => timer);
    setTimeoutSpy.mockRestore();
    clearTimeoutSpy.mockRestore();

    // Assert
    expect(limitTimers).toHaveLength(1);
    expect(clearedTimers).toContain(limitTimers[0]);
  });

  it("test_use_auth_session_throws_when_used_outside_provider", () => {
    // Arrange: React reports the render error; keep the test output clean.
    const consoleErrorSpy = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);

    // Act and Assert
    expect(() => renderHook(() => useAuthSession())).toThrow(
      "useAuthSession must be used inside AuthSessionProvider.",
    );
    consoleErrorSpy.mockRestore();
  });
});
