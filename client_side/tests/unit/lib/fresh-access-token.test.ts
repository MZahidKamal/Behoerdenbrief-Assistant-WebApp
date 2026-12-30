/**
 * Unit tests for lib/fresh-access-token.ts (T-467, SECURITY §4.2): a session
 * that could not be refreshed now is told apart from a missing one. The
 * storage is the real one; the Supabase client is a fake.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  getFreshAccessToken,
  retrySessionRefresh,
  SessionUnavailableError,
} from "@/lib/fresh-access-token";
import { createSessionStorage } from "@/lib/session-storage";

const fakes = vi.hoisted(() => ({
  getSession: vi.fn(),
  refreshWithTemporaryClient: vi.fn(),
  refreshActivityCount: 0,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({ getSession: fakes.getSession }),
  refreshWithTemporaryClient: fakes.refreshWithTemporaryClient,
}));

vi.mock("@/lib/auth-request", () => ({
  authRequestLimitInMilliseconds: 10_000,
  getRefreshActivityCount: () => fakes.refreshActivityCount,
}));

const storageKey = "invented-session-key";
const noSessionNow = {
  data: { session: null },
  error: { status: 0, message: "Supabase message" },
};

/** Store a session whose access token ends after the given seconds. */
function storeSession(accessToken: string, secondsLeft: number): void {
  window.localStorage.setItem(
    storageKey,
    JSON.stringify({
      access_token: accessToken,
      refresh_token: "invented-refresh-token",
      expires_at: Math.floor(Date.now() / 1000) + secondsLeft,
      user: { id: "user-a" },
    }),
  );
}

/** Keep how a call ends, so a test can read it at any time. */
function watchEnd(call: Promise<string | undefined>): () => unknown {
  let end: unknown = "waiting";
  call.then(
    (accessToken) => (end = accessToken),
    (error) => (end = error),
  );
  return () => end;
}

beforeEach(() => {
  vi.useFakeTimers({ now: new Date("2026-12-30T12:00:00Z") });
  window.localStorage.clear();
  createSessionStorage(storageKey);
  fakes.refreshActivityCount = 0;
  fakes.getSession.mockReset();
  fakes.getSession.mockResolvedValue(noSessionNow);
  fakes.refreshWithTemporaryClient.mockReset();
  fakes.refreshWithTemporaryClient.mockResolvedValue(undefined);
});

afterEach(() => {
  vi.useRealTimers();
});

describe("getFreshAccessToken", () => {
  it("test_good_stored_token_is_used_without_asking_supabase", async () => {
    storeSession("stored-token", 91);

    await expect(getFreshAccessToken()).resolves.toBe("stored-token");

    expect(fakes.getSession).not.toHaveBeenCalled();
  });

  it("test_token_that_ends_soon_is_refreshed_first", async () => {
    storeSession("old-token", 90);
    fakes.getSession.mockResolvedValue({
      data: { session: { access_token: "new-token" } },
      error: null,
    });

    await expect(getFreshAccessToken()).resolves.toBe("new-token");
  });

  it("test_no_session_gives_no_token_and_no_error", async () => {
    fakes.getSession.mockResolvedValue({ data: { session: null }, error: null });

    await expect(getFreshAccessToken()).resolves.toBeUndefined();
  });

  it("test_refused_refresh_gives_no_token_and_no_error", async () => {
    storeSession("old-token", -60);
    fakes.getSession.mockImplementation(async () => {
      // Like auth-js after a clear refusal of the server.
      window.localStorage.removeItem(storageKey);
      return { data: { session: null }, error: { status: 400 } };
    });

    await expect(getFreshAccessToken()).resolves.toBeUndefined();
    expect(fakes.refreshWithTemporaryClient).not.toHaveBeenCalled();
  });

  it("test_silent_server_ends_in_an_error_after_ten_seconds", async () => {
    storeSession("old-token", -60);
    fakes.getSession.mockReturnValue(new Promise(() => undefined));
    const readEnd = watchEnd(getFreshAccessToken());

    await vi.advanceTimersByTimeAsync(9_999);
    expect(readEnd()).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1);

    expect(readEnd()).toBeInstanceOf(SessionUnavailableError);
    expect(readEnd()).toMatchObject({ status: 0, code: "network_error" });
    expect(window.localStorage.getItem(storageKey)).not.toBeNull();
  });

  it("test_session_of_another_tab_is_used_after_the_waiting", async () => {
    storeSession("old-token", -60);
    fakes.getSession.mockReturnValue(new Promise(() => undefined));
    const readEnd = watchEnd(getFreshAccessToken());
    await vi.advanceTimersByTimeAsync(5_000);
    storeSession("token-of-another-tab", 3_600);

    await vi.advanceTimersByTimeAsync(5_000);

    expect(readEnd()).toBe("token-of-another-tab");
  });

  it("test_failed_request_of_now_is_not_sent_a_second_time", async () => {
    storeSession("old-token", -60);
    fakes.getSession.mockImplementation(async () => {
      fakes.refreshActivityCount += 2;
      return noSessionNow;
    });

    await expect(getFreshAccessToken()).rejects.toBeInstanceOf(
      SessionUnavailableError,
    );

    expect(fakes.refreshWithTemporaryClient).not.toHaveBeenCalled();
  });

  it("test_remembered_failure_is_followed_by_a_real_try", async () => {
    storeSession("old-token", -60);
    fakes.refreshWithTemporaryClient.mockImplementation(async () => {
      storeSession("new-token", 3_600);
    });

    await expect(getFreshAccessToken()).resolves.toBe("new-token");
  });

  it("test_real_try_that_fails_too_ends_in_an_error", async () => {
    storeSession("old-token", -60);
    fakes.refreshWithTemporaryClient.mockRejectedValue(new Error("Failed"));

    await expect(getFreshAccessToken()).rejects.toBeInstanceOf(
      SessionUnavailableError,
    );
  });

  it("test_real_try_that_is_refused_gives_no_token", async () => {
    storeSession("old-token", -60);
    fakes.refreshWithTemporaryClient.mockImplementation(async () => {
      window.localStorage.removeItem(storageKey);
    });

    await expect(getFreshAccessToken()).resolves.toBeUndefined();
  });
});

describe("retrySessionRefresh", () => {
  it("test_retry_sends_a_real_try_while_supabase_still_waits", async () => {
    storeSession("old-token", -60);
    fakes.getSession.mockReturnValue(new Promise(() => undefined));
    fakes.refreshWithTemporaryClient.mockImplementation(async () => {
      storeSession("new-token", 3_600);
    });

    expect(await retrySessionRefresh()).toBe("new-token");
    expect(fakes.getSession).not.toHaveBeenCalled();
  });

  it("test_retry_ends_in_an_error_after_ten_seconds", async () => {
    storeSession("old-token", -60);
    fakes.refreshWithTemporaryClient.mockReturnValue(
      new Promise(() => undefined),
    );
    const readEnd = watchEnd(retrySessionRefresh());

    await vi.advanceTimersByTimeAsync(9_999);
    expect(readEnd()).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1);

    expect(readEnd()).toBeInstanceOf(SessionUnavailableError);
  });

  it("test_retry_uses_a_session_that_another_tab_has_refreshed", async () => {
    storeSession("token-of-another-tab", 3_600);

    expect(await retrySessionRefresh()).toBe("token-of-another-tab");
    expect(fakes.refreshWithTemporaryClient).not.toHaveBeenCalled();
  });
});
