/**
 * Unit tests for the logout of this browser (SECURITY §4.2, MEMORY D-351):
 * how long it waits for the logout request, what calls at the same moment
 * share, and that every logout of the app uses it. The Supabase auth client
 * and the clock are fakes.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const signOutMock = vi.hoisted(() => vi.fn());

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({ signOut: signOutMock }),
}));

// Each test gets a fresh module, because it remembers the running logouts.
let browserLogout: typeof import("@/lib/browser-logout");
let appSessionStorage: typeof import("@/lib/session-storage");

const storageKey = "invented-session-key";

/** Let the logout request wait until the test ends it. */
function holdLogoutRequest() {
  const request = Promise.withResolvers<{ error: unknown }>();
  signOutMock.mockReturnValueOnce(request.promise);
  return request;
}

/** Tell whether a promise has resolved, thrown or still waits. */
function watchPromise(promise: Promise<void>) {
  const watched = { state: "waiting" };
  promise.then(
    () => {
      watched.state = "resolved";
    },
    () => {
      watched.state = "thrown";
    },
  );
  return watched;
}

beforeEach(async () => {
  vi.useFakeTimers();
  vi.resetModules();
  signOutMock.mockReset();
  signOutMock.mockResolvedValue({ error: null });
  browserLogout = await import("@/lib/browser-logout");
  appSessionStorage = await import("@/lib/session-storage");
});

afterEach(() => {
  window.localStorage.clear();
  vi.useRealTimers();
});

describe("endBrowserSession", () => {
  it.each([null, { message: "Failed to fetch" }])(
    "test_logout_ends_with_its_request_when_the_error_is_%j",
    async (error) => {
      const request = holdLogoutRequest();
      const logout = watchPromise(browserLogout.endBrowserSession());
      await vi.advanceTimersByTimeAsync(100);
      expect(logout.state).toBe("waiting");

      request.resolve({ error });
      await vi.advanceTimersByTimeAsync(0);

      expect(logout.state).toBe("resolved");
      expect(signOutMock).toHaveBeenCalledExactlyOnceWith({ scope: "local" });
      expect(vi.getTimerCount()).toBe(0);
    },
  );

  it("test_logout_without_an_answer_stops_waiting_after_three_seconds", async () => {
    holdLogoutRequest();
    const logout = watchPromise(browserLogout.endBrowserSession());

    await vi.advanceTimersByTimeAsync(2999);
    expect(logout.state).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1);

    expect(logout.state).toBe("resolved");
    // The request itself goes on, but nothing waits for it any more.
    expect(browserLogout.isLogoutRunning()).toBe(false);
  });

  it.each([true, false])(
    "test_app_removes_the_session_only_when_it_is_there_after_the_limit_%s",
    async (isSessionThere) => {
      // Arrange: Supabase waits for the refresh of an old token.
      const storage = appSessionStorage.createSessionStorage(storageKey);
      window.localStorage.setItem(storageKey, "invented-session");
      const watcher = {
        onStart: vi.fn(),
        onSessionRemoved: vi.fn(),
        onFailure: vi.fn(),
      };
      browserLogout.watchBrowserLogout(watcher);
      const request = holdLogoutRequest();

      // Act
      watchPromise(browserLogout.endBrowserSession());
      expect(watcher.onStart).toHaveBeenCalledTimes(1);
      if (!isSessionThere) {
        storage?.removeItem(storageKey);
        browserLogout.rememberSessionRemoval();
      }
      await vi.advanceTimersByTimeAsync(3000);

      // Assert: the old logout of Supabase could end the next session.
      expect(window.localStorage.getItem(storageKey)).toBeNull();
      expect(watcher.onSessionRemoved).toHaveBeenCalledTimes(
        isSessionThere ? 1 : 0,
      );
      expect(watcher.onFailure).not.toHaveBeenCalled();
      expect(browserLogout.isOvertakenLogoutRunning()).toBe(isSessionThere);
      request.resolve({ error: null });
      await vi.advanceTimersByTimeAsync(0);
      expect(browserLogout.isOvertakenLogoutRunning()).toBe(false);
    },
  );

  it("test_session_that_an_error_answer_left_behind_is_removed", async () => {
    // For example: Supabase could not refresh the token, and kept the session.
    appSessionStorage.createSessionStorage(storageKey);
    window.localStorage.setItem(storageKey, "invented-session");
    signOutMock.mockResolvedValueOnce({ error: { message: "Refused" } });

    await browserLogout.endBrowserSession();

    expect(window.localStorage.getItem(storageKey)).toBeNull();
    expect(browserLogout.isOvertakenLogoutRunning()).toBe(false);
  });

  it("test_throwing_logout_throws_its_error_and_is_forgotten", async () => {
    const storageError = new Error("Storage failed");
    signOutMock.mockRejectedValueOnce(storageError);

    await expect(browserLogout.endBrowserSession()).rejects.toBe(storageError);

    expect(browserLogout.isLogoutRunning()).toBe(false);
    await browserLogout.endBrowserSession();
    expect(signOutMock).toHaveBeenCalledTimes(2);
  });

  it("test_logout_that_throws_after_the_limit_disturbs_nobody", async () => {
    const request = holdLogoutRequest();
    const logout = watchPromise(browserLogout.endBrowserSession());
    await vi.advanceTimersByTimeAsync(3000);

    // Vitest fails the run when nobody handles this error.
    request.reject(new Error("Storage failed"));
    await vi.advanceTimersByTimeAsync(0);

    expect(logout.state).toBe("resolved");
    expect(browserLogout.isLogoutRunning()).toBe(false);
  });

  it("test_two_logouts_at_the_same_moment_send_one_request", async () => {
    const request = holdLogoutRequest();
    const logouts = [
      watchPromise(browserLogout.endBrowserSession()),
      watchPromise(browserLogout.endBrowserSession()),
    ];

    request.resolve({ error: null });
    await vi.advanceTimersByTimeAsync(0);

    expect(signOutMock).toHaveBeenCalledTimes(1);
    expect(logouts.map(({ state }) => state)).toEqual(["resolved", "resolved"]);
  });

  it("test_new_session_is_ended_while_an_old_request_still_runs", async () => {
    holdLogoutRequest();
    watchPromise(browserLogout.endBrowserSession());

    // The first session is gone, and a new login made a second one.
    browserLogout.rememberSessionRemoval();
    watchPromise(browserLogout.endBrowserSession());
    await vi.advanceTimersByTimeAsync(0);

    expect(signOutMock).toHaveBeenCalledTimes(2);
  });
});

describe("waitForRunningLogouts", () => {
  it.each(["resolve", "reject"] as const)(
    "test_waiting_ends_when_the_request_ends_with_%s",
    async (end) => {
      const request = holdLogoutRequest();
      watchPromise(browserLogout.endBrowserSession());
      const waiting = watchPromise(browserLogout.waitForRunningLogouts());
      await vi.advanceTimersByTimeAsync(100);
      expect(waiting.state).toBe("waiting");

      if (end === "resolve") {
        request.resolve({ error: null });
      } else {
        request.reject(new Error("Storage failed"));
      }
      await vi.advanceTimersByTimeAsync(0);

      expect(waiting.state).toBe("resolved");
      expect(browserLogout.isLogoutRunning()).toBe(false);
    },
  );

  it("test_later_waiting_ends_three_seconds_after_the_start_too", async () => {
    // The user waits for the token refresh and the request together.
    holdLogoutRequest();
    watchPromise(browserLogout.endBrowserSession());
    await vi.advanceTimersByTimeAsync(2000);
    const waiting = watchPromise(browserLogout.waitForRunningLogouts());

    await vi.advanceTimersByTimeAsync(999);
    expect(waiting.state).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1);

    expect(waiting.state).toBe("resolved");
  });
});

describe("places that log out", () => {
  /** Count the matches in each source file of the app that has one. */
  function countInSourceFiles(pattern: RegExp): Record<string, number> {
    const counts: Record<string, number> = {};
    for (const folder of ["app", "components", "features", "lib"]) {
      for (const entry of readdirSync(folder, {
        recursive: true,
        encoding: "utf8",
      })) {
        if (!/\.tsx?$/.test(entry)) {
          continue;
        }
        const filePath = path.posix.join(folder, entry.replaceAll("\\", "/"));
        const matches = readFileSync(filePath, "utf8").match(pattern);
        if (matches !== null) {
          counts[filePath] = matches.length;
        }
      }
    }
    return counts;
  }

  it("test_all_eight_places_use_the_one_function", () => {
    expect(countInSourceFiles(/(await|void) endBrowserSession\(\)/g)).toEqual({
      "features/admin/admin-session-end.ts": 1,
      "features/users/components/SecondFactorStep.tsx": 1,
      "features/users/hooks/useLogIn.ts": 1,
      "features/users/hooks/useLogOut.ts": 1,
      "features/users/hooks/useSetNewPassword.ts": 1,
      "features/users/read-own-account-after-login.ts": 1,
      "lib/ExpiredSessionHandler.tsx": 2,
    });
    expect(countInSourceFiles(/\.signOut\(/g)).toEqual({
      "lib/browser-logout.ts": 1,
    });
  });
});
