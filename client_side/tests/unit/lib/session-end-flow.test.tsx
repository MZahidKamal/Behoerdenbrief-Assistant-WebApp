/**
 * Unit tests for the end of a session on a user page, from the click or the
 * event to the login page (T-464; SECURITY §4.2; SCREENS §1.1, §2.3). The
 * provider, the guard, the handler, the Logout button and the Supabase client
 * are the real ones, so an update of auth-js that breaks the end of a session
 * fails here. Only the network, the clock and the page load are fakes.
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";
import {
  buildAccessTokenWithAssuranceLevel,
  buildTotpFactor,
  testTotpFactorId,
} from "@/tests/support/second-factor";

const { requestApiMock, replaceLocationMock, routerMock } = vi.hoisted(() => ({
  requestApiMock: vi.fn(),
  replaceLocationMock: vi.fn(),
  routerMock: { replace: vi.fn() },
}));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: requestApiMock,
}));
vi.mock("@/lib/browser-navigation", () => ({
  replaceLocation: replaceLocationMock,
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/profile",
  useRouter: () => routerMock,
}));

const storageKey = "sb-127-auth-token";
const pageText = "Invented content of the user";
const sessionEndedPath = "/login?next=%2Fprofile&reason=session_ended";

type AuthRequest = "refresh" | "password" | "logout";

// The answer of the invented auth server to each kind of request.
let authAnswers: Record<AuthRequest, () => Promise<Response>>;
// The access token of each logout request, and the count of the others.
let logoutTokens: (string | null)[];
let arrivedRequests: AuthRequest[];

/** Build a session as the auth server returns it. */
function buildSession(
  name: string,
  {
    secondsLeft = 3600,
    needsSecondFactor = false,
  }: { secondsLeft?: number; needsSecondFactor?: boolean } = {},
) {
  return {
    access_token: `${buildAccessTokenWithAssuranceLevel("aal1")}${name}`,
    refresh_token: `invented-refresh-${name}`,
    token_type: "bearer",
    expires_in: secondsLeft,
    expires_at: Math.floor(Date.now() / 1000) + secondsLeft,
    user: {
      id: "user-a",
      aud: "authenticated",
      app_metadata: {},
      user_metadata: {},
      created_at: "2026-12-01T00:00:00Z",
      factors: needsSecondFactor
        ? [buildTotpFactor(testTotpFactorId, "verified")]
        : [],
    },
  };
}

function buildJsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

/** Let requests of this kind wait until the test answers them. */
function holdAnswer(kind: AuthRequest) {
  const answer = Promise.withResolvers<Response>();
  authAnswers[kind] = () => answer.promise;
  return answer;
}

/** Let the clock run, and React show every change. */
async function passTime(milliseconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds);
  });
}

function getStoredSession(): string | null {
  return window.localStorage.getItem(storageKey);
}

/** Let the stored access token run out while the page is open. */
function expireStoredToken() {
  const session = JSON.parse(getStoredSession() ?? "{}");
  session.expires_at = Math.floor(Date.now() / 1000) - 60;
  window.localStorage.setItem(storageKey, JSON.stringify(session));
}

/** Let the browser storage refuse to remove the session. */
function refuseSessionRemoval() {
  const originalRemoveItem = Storage.prototype.removeItem;
  return vi
    .spyOn(Storage.prototype, "removeItem")
    .mockImplementation(function removeOrRefuse(this: Storage, key: string) {
      if (key === storageKey) {
        throw new DOMException("Invented storage failure.");
      }
      originalRemoveItem.call(this, key);
    });
}

/** Open the user page of a logged-in user, with fresh modules of the app. */
async function openUserPage() {
  vi.resetModules();
  const [
    { AuthSessionProvider },
    { ExpiredSessionHandler },
    { LogoutArea },
    { LogoutButton },
    { UserRouteGuard },
    { createQueryClient },
    { getSupabaseAuthClient },
    { registerSessionDataCleanup },
  ] = await Promise.all([
    import("@/lib/AuthSessionProvider"),
    import("@/lib/ExpiredSessionHandler"),
    import("@/features/users/components/LogoutArea"),
    import("@/features/users/components/LogoutButton"),
    import("@/features/users/components/UserRouteGuard"),
    import("@/lib/query-client"),
    import("@/lib/supabase"),
    import("@/lib/session-data-cleanup"),
  ]);
  const removeUserData = vi.fn();
  registerSessionDataCleanup(removeUserData);
  const queryClient = createQueryClient();
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <AuthSessionProvider>
          <ExpiredSessionHandler />
          <LogoutArea>
            <LogoutButton />
          </LogoutArea>
          <UserRouteGuard>
            <p>{pageText}</p>
          </UserRouteGuard>
        </AuthSessionProvider>
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  // TanStack Query tells React about an answer one timer step later.
  await passTime(10);
  expect(screen.queryByText(pageText)).not.toBeNull();
  queryClient.setQueryData(["letters"], "Invented letter");
  return { queryClient, removeUserData, authClient: getSupabaseAuthClient() };
}

function clickLogOut() {
  fireEvent.click(
    screen.getByRole("button", { name: englishMessages.logout.button }),
  );
}

/** Check that only the logout text is left of the user page. */
function expectNoContent() {
  expect(screen.queryByText(pageText)).toBeNull();
  expect(
    screen.queryByText(englishMessages.userRouteGuard.loggingOutText),
  ).not.toBeNull();
}

beforeEach(() => {
  vi.useFakeTimers();
  // An old client of an earlier test must not hear the next one.
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "http://127.0.0.1:54321");
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_invented");
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  window.history.replaceState(null, "", "/profile");
  window.localStorage.clear();
  window.localStorage.setItem(storageKey, JSON.stringify(buildSession("first")));
  replaceLocationMock.mockReset();
  routerMock.replace.mockReset();
  requestApiMock.mockReset();
  requestApiMock.mockImplementation(async () => buildOwnAccount());

  logoutTokens = [];
  arrivedRequests = [];
  authAnswers = {
    refresh: async () => buildJsonResponse(buildSession("refreshed")),
    password: async () =>
      buildJsonResponse(buildSession("password", { needsSecondFactor: true })),
    logout: async () => new Response(null, { status: 204 }),
  };
  vi.stubGlobal("fetch", async (url: string | URL, options?: RequestInit) => {
    const { pathname, searchParams } = new URL(url);
    if (pathname.endsWith("/logout")) {
      arrivedRequests.push("logout");
      logoutTokens.push(new Headers(options?.headers).get("Authorization"));
      return authAnswers.logout();
    }
    const kind =
      searchParams.get("grant_type") === "password" ? "password" : "refresh";
    arrivedRequests.push(kind);
    return authAnswers[kind]();
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

describe("a click on Log out", () => {
  it("test_good_token_sends_one_request_and_loads_one_login_page", async () => {
    const logoutAnswer = holdAnswer("logout");
    const { queryClient, removeUserData } = await openUserPage();

    clickLogOut();
    await passTime(0);

    expectNoContent();
    expect(getStoredSession()).toBeNull();
    expect(queryClient.getQueryData(["letters"])).toBeUndefined();
    expect(removeUserData).toHaveBeenCalled();
    expect(replaceLocationMock).not.toHaveBeenCalled();
    logoutAnswer.resolve(new Response(null, { status: 204 }));
    await passTime(0);
    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith("/login");
    expect(logoutTokens).toEqual([`Bearer ${buildSession("first").access_token}`]);
  });

  it("test_content_is_gone_while_the_refresh_hangs", async () => {
    holdAnswer("refresh");
    const { queryClient, removeUserData } = await openUserPage();
    expireStoredToken();

    clickLogOut();
    await passTime(0);

    expect(arrivedRequests).toEqual(["refresh"]);
    expectNoContent();
    expect(queryClient.getQueryData(["letters"])).toBeUndefined();
    expect(removeUserData).toHaveBeenCalled();
    await passTime(2999);
    expect(replaceLocationMock).not.toHaveBeenCalled();
    await passTime(1);
    expect(getStoredSession()).toBeNull();
    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith("/login");
    expect(logoutTokens).toEqual([]);
  });

  it("test_late_refresh_answer_changes_nothing", async () => {
    const refreshAnswer = holdAnswer("refresh");
    const { authClient } = await openUserPage();
    expireStoredToken();
    clickLogOut();
    await passTime(3000);
    const setItemSpy = vi.spyOn(Storage.prototype, "setItem");

    refreshAnswer.resolve(buildJsonResponse(buildSession("late")));
    await passTime(5000);

    // Not even for a moment: another tab could read it.
    expect(setItemSpy).not.toHaveBeenCalled();
    expect(getStoredSession()).toBeNull();
    expect((await authClient.getSession()).data.session).toBeNull();
    expectNoContent();
    expect(replaceLocationMock).toHaveBeenCalledTimes(1);
    expect(logoutTokens).toEqual([]);
  });

  it("test_expired_token_without_a_network_ends_after_three_seconds", async () => {
    await openUserPage();
    authAnswers.refresh = async () => {
      throw new TypeError("Failed to fetch");
    };
    expireStoredToken();

    clickLogOut();
    await passTime(0);
    expectNoContent();
    await passTime(3000);

    expect(getStoredSession()).toBeNull();
    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith("/login");
    // The refresh of auth-js goes on for a while, and still changes nothing.
    await passTime(40_000);
    expect(replaceLocationMock).toHaveBeenCalledTimes(1);
    expect(logoutTokens).toEqual([]);
  });

  it("test_slow_refresh_and_slow_request_share_three_seconds", async () => {
    const refreshAnswer = holdAnswer("refresh");
    holdAnswer("logout");
    await openUserPage();
    expireStoredToken();
    clickLogOut();
    await passTime(2000);
    refreshAnswer.resolve(buildJsonResponse(buildSession("refreshed")));

    await passTime(999);
    // The request goes out with the new token, once.
    expect(logoutTokens).toEqual([
      `Bearer ${buildSession("refreshed").access_token}`,
    ]);
    expect(getStoredSession()).toBeNull();
    expectNoContent();
    expect(replaceLocationMock).not.toHaveBeenCalled();
    await passTime(1);

    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith("/login");
  });

  it("test_late_password_login_does_not_bring_a_session_back", async () => {
    const passwordAnswer = holdAnswer("password");
    holdAnswer("logout");
    const { authClient } = await openUserPage();
    const passwordLogin = authClient
      .signInWithPassword({ email: "a@example.test", password: "invented" })
      .catch(() => undefined);
    await passTime(0);
    clickLogOut();
    await passTime(100);
    expect(getStoredSession()).toBeNull();
    const setItemSpy = vi.spyOn(Storage.prototype, "setItem");

    passwordAnswer.resolve(buildJsonResponse(buildSession("late")));
    await passwordLogin;
    await passTime(3000);

    expect(setItemSpy).not.toHaveBeenCalled();
    expect(getStoredSession()).toBeNull();
    expectNoContent();
    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith("/login");
  });

  it.each(["good", "expired"] as const)(
    "test_refused_removal_with_%s_token_shows_the_error_and_the_page",
    async (tokenState) => {
      const errorText = englishMessages.logout.errorText;
      const refreshAnswer = holdAnswer("refresh");
      await openUserPage();
      const removal = refuseSessionRemoval();
      if (tokenState === "expired") {
        expireStoredToken();
      }

      clickLogOut();
      await passTime(3000);

      expect(screen.queryByText(errorText)).not.toBeNull();
      // The page needs the account again, and for this a good token.
      refreshAnswer.resolve(buildJsonResponse(buildSession("refreshed")));
      await passTime(10);
      expect(screen.queryByText(pageText)).not.toBeNull();
      expect(screen.queryByText(errorText)).not.toBeNull();
      expect(getStoredSession()).not.toBeNull();
      expect(replaceLocationMock).not.toHaveBeenCalled();

      // The storage works again, and so does the button.
      removal.mockRestore();
      clickLogOut();
      await passTime(0);
      expectNoContent();
      expect(screen.queryByText(errorText)).toBeNull();
      await passTime(3000);
      expect(getStoredSession()).toBeNull();
      expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith("/login");
    },
  );
});

describe("other ends of the session", () => {
  it("test_end_during_a_password_change_with_2fa_loads_the_login_page", async () => {
    const { authClient } = await openUserPage();
    await act(async () => {
      await authClient.signInWithPassword({
        email: "a@example.test",
        password: "invented",
      });
    });
    expect(screen.queryByText(pageText)).not.toBeNull();

    await act(async () => {
      await authClient.signOut({ scope: "local" });
    });
    await passTime(0);

    expectNoContent();
    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith(
      sessionEndedPath,
    );
  });

  it.each([
    [
      "storage_event",
      () => window.dispatchEvent(new StorageEvent("storage", { key: storageKey })),
    ],
    [
      "page_from_the_history",
      () =>
        window.dispatchEvent(
          new PageTransitionEvent("pageshow", { persisted: true }),
        ),
    ],
  ])("test_removal_in_another_tab_is_noticed_by_%s", async (_name, tell) => {
    await openUserPage();
    // The session is still there: nothing happens.
    act(() => void tell());
    expect(screen.queryByText(pageText)).not.toBeNull();

    window.localStorage.removeItem(storageKey);
    act(() => void tell());

    expectNoContent();
    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith(
      sessionEndedPath,
    );
    expect(arrivedRequests).toEqual([]);
  });

  it("test_new_login_right_after_the_end_does_not_hide_the_end", async () => {
    // The channel through which auth-js hears the other tabs.
    const channel = Object.assign(new EventTarget(), {
      postMessage: vi.fn(),
      close: vi.fn(),
    });
    vi.stubGlobal(
      "BroadcastChannel",
      vi.fn(function openChannel() {
        return channel;
      }),
    );
    const { authClient } = await openUserPage();

    // React shows both changes together, so the status never seems to change.
    await act(async () => {
      await authClient.signOut({ scope: "local" });
      const session = buildSession("second");
      window.localStorage.setItem(storageKey, JSON.stringify(session));
      channel.dispatchEvent(
        new MessageEvent("message", { data: { event: "SIGNED_IN", session } }),
      );
    });
    await passTime(0);

    expect(replaceLocationMock).toHaveBeenCalledTimes(1);
  });

  it("test_401_with_a_refused_removal_does_not_start_an_endless_loop", async () => {
    const { queryClient } = await openUserPage();
    // The class of the same fresh modules that the page uses.
    const { ApiError } = await import("@/lib/api/client");
    refuseSessionRemoval();
    requestApiMock.mockImplementation(async () => {
      throw new ApiError({
        status: 401,
        code: "session_expired",
        title: "Request failed",
        detail: null,
        instance: "/api/v1/me",
        fieldErrors: [],
      });
    });
    requestApiMock.mockClear();

    await act(async () => {
      await queryClient.refetchQueries({ queryKey: ["users", "me"] });
    });
    await passTime(60_000);

    // The first one, and the one after the failed logout.
    expect(requestApiMock.mock.calls.length).toBeLessThanOrEqual(2);
    expect(
      screen.queryByText(englishMessages.logout.errorText),
    ).not.toBeNull();
    expect(
      screen.queryByText(englishMessages.userRouteGuard.errorTitle),
    ).not.toBeNull();
    expect(replaceLocationMock).not.toHaveBeenCalled();
  });
});

// A page refuses a new session only when a page load follows; nothing else
// lifts this ban. So on a page that stays open, a login must work again.
describe("a new login on the same page", () => {
  type AuthClient = Awaited<ReturnType<typeof openUserPage>>["authClient"];

  /** Log in with the password; true when the browser keeps the session. */
  async function logInAgain(authClient: AuthClient): Promise<boolean> {
    authAnswers.password = async () => buildJsonResponse(buildSession("again"));
    await act(async () => {
      await authClient
        .signInWithPassword({ email: "a@example.test", password: "invented" })
        .catch(() => undefined);
    });
    await passTime(10);
    return (getStoredSession() ?? "").includes("invented-refresh-again");
  }

  /** End the session with the function that every logout of the app uses. */
  async function endSessionOfPage() {
    const { endBrowserSession } = await import("@/lib/browser-logout");
    await act(async () => {
      await endBrowserSession();
    });
    await passTime(10);
    expect(getStoredSession()).toBeNull();
  }

  it.each(["good", "expired"] as const)(
    "test_login_works_after_a_refused_removal_with_%s_token",
    async (tokenState) => {
      const refreshAnswer = holdAnswer("refresh");
      const { authClient } = await openUserPage();
      const removal = refuseSessionRemoval();
      if (tokenState === "expired") {
        expireStoredToken();
      }
      clickLogOut();
      await passTime(3000);
      refreshAnswer.resolve(buildJsonResponse(buildSession("refreshed")));
      await passTime(10);
      removal.mockRestore();

      expect(await logInAgain(authClient)).toBe(true);
      expect(screen.queryByText(pageText)).not.toBeNull();
      expect(replaceLocationMock).not.toHaveBeenCalled();
    },
  );

  it.each([
    ["login_page", "/login", false],
    ["login_page_code_step", "/login", true],
    ["password_reset_code_step", "/reset-password", true],
  ])(
    "test_login_works_after_an_end_on_the_%s",
    async (_name, pathname, isWaitingForCode) => {
      const { authClient } = await openUserPage();
      window.history.replaceState(null, "", pathname);
      if (isWaitingForCode) {
        await act(async () => {
          await authClient.signInWithPassword({
            email: "a@example.test",
            password: "invented",
          });
        });
      }
      await endSessionOfPage();

      expect(await logInAgain(authClient)).toBe(true);
      expect(replaceLocationMock).not.toHaveBeenCalled();
    },
  );

  it("test_end_after_a_new_password_refuses_a_login_and_loads_a_page", async () => {
    const { authClient } = await openUserPage();
    window.history.replaceState(null, "", "/reset-password");
    await endSessionOfPage();

    expect(replaceLocationMock).toHaveBeenCalledTimes(1);
    expect(await logInAgain(authClient)).toBe(false);
  });

  it("test_page_still_loads_when_the_address_becomes_login_after_the_end", async () => {
    const { authClient } = await openUserPage();

    // The effect of the handler runs only after this block.
    await act(async () => {
      await authClient.signOut({ scope: "local" });
      window.history.replaceState(null, "", "/login");
    });
    await passTime(10);

    expect(replaceLocationMock).toHaveBeenCalledExactlyOnceWith(
      sessionEndedPath,
    );
  });
});
