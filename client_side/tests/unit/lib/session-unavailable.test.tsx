/**
 * Unit tests for AuthSessionProvider with a stored session that could not be
 * refreshed yet (T-467; SECURITY §4.2; SCREENS §1.1): it is neither logged in
 * nor logged out. The storage is the real one; the Supabase client is a fake.
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthSessionProvider, useAuthSession } from "@/lib/AuthSessionProvider";
import { createQueryClient } from "@/lib/query-client";
import { createSessionStorage } from "@/lib/session-storage";
import type { AuthChangeEvent, Session } from "@/lib/supabase";

type AuthListener = (event: AuthChangeEvent, session: Session | null) => void;

const fakes = vi.hoisted(() => ({
  getSession: vi.fn(),
  refreshWithTemporaryClient: vi.fn(),
  onAuthStateChange: vi.fn(),
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    getSession: fakes.getSession,
    onAuthStateChange: fakes.onAuthStateChange,
  }),
  refreshWithTemporaryClient: fakes.refreshWithTemporaryClient,
}));

const storageKey = "invented-session-key";
let sendAuthEvent: AuthListener;

/** Build a session whose access token ends after the given seconds. */
function buildSession(secondsLeft: number): Session {
  return {
    access_token: `token-with-${secondsLeft}-seconds`,
    refresh_token: "invented-refresh-token",
    expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + secondsLeft,
    token_type: "bearer",
    user: {
      id: "user-a",
      app_metadata: {},
      user_metadata: {},
      aud: "authenticated",
      created_at: "2026-12-01T00:00:00Z",
    },
  };
}

function storeSession(session: Session): void {
  window.localStorage.setItem(storageKey, JSON.stringify(session));
}

function fireAuthEvent(event: AuthChangeEvent, session: Session | null): void {
  act(() => sendAuthEvent(event, session));
}

function renderAuthSession() {
  const queryClient = createQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>
      <AuthSessionProvider>{children}</AuthSessionProvider>
    </QueryClientProvider>
  );
  return renderHook(() => useAuthSession(), { wrapper }).result;
}

beforeEach(() => {
  vi.useFakeTimers({ now: new Date("2026-12-30T12:00:00Z") });
  window.localStorage.clear();
  createSessionStorage(storageKey);
  window.history.replaceState(null, "", "/profile");
  fakes.getSession.mockReset();
  fakes.refreshWithTemporaryClient.mockReset();
  fakes.onAuthStateChange.mockReset();
  fakes.onAuthStateChange.mockImplementation((listener: AuthListener) => {
    sendAuthEvent = listener;
    return { data: { subscription: { unsubscribe: vi.fn() } } };
  });
});

afterEach(() => {
  vi.useRealTimers();
  window.history.replaceState(null, "", "/");
});

describe("the first load with an old token", () => {
  beforeEach(() => {
    storeSession(buildSession(-60));
  });

  it("test_status_is_known_after_ten_seconds_without_an_event", () => {
    const result = renderAuthSession();

    act(() => vi.advanceTimersByTime(9_999));
    expect(result.current.status).toBe("loading");
    act(() => vi.advanceTimersByTime(1));

    expect(result.current.status).toBe("session_unavailable");
    expect(result.current.user).toBeNull();
  });

  it("test_empty_first_event_is_no_logout_while_a_session_is_stored", () => {
    const result = renderAuthSession();

    fireAuthEvent("INITIAL_SESSION", null);

    expect(result.current.status).toBe("session_unavailable");
    expect(result.current.sessionEndCount).toBe(0);
  });

  it("test_late_refresh_logs_the_user_in", () => {
    const result = renderAuthSession();
    act(() => vi.advanceTimersByTime(10_000));

    fireAuthEvent("TOKEN_REFRESHED", buildSession(3_600));

    expect(result.current.status).toBe("authenticated");
    // The empty first event of the library can still come after it.
    fireAuthEvent("INITIAL_SESSION", null);
    expect(result.current.status).toBe("authenticated");
  });

  it("test_clear_refusal_ends_the_waiting", () => {
    const result = renderAuthSession();
    act(() => vi.advanceTimersByTime(10_000));

    fireAuthEvent("SIGNED_OUT", null);

    expect(result.current.status).toBe("unauthenticated");
    // No user was logged in on this page, so the guard leads to the login.
    expect(result.current.sessionEndPage).toBeNull();
  });

  it("test_logout_in_another_tab_ends_the_waiting", () => {
    const result = renderAuthSession();
    fireAuthEvent("INITIAL_SESSION", null);
    window.localStorage.removeItem(storageKey);

    act(() => {
      window.dispatchEvent(new Event("storage"));
    });

    expect(result.current.status).toBe("unauthenticated");
  });

  it.each(["storage", "pageshow"])(
    "test_session_of_another_tab_is_taken_on_%s",
    async (eventName) => {
      const result = renderAuthSession();
      fireAuthEvent("INITIAL_SESSION", null);
      const newSession = buildSession(3_600);
      storeSession(newSession);
      fakes.getSession.mockResolvedValue({
        data: { session: newSession },
        error: null,
      });

      await act(async () => {
        window.dispatchEvent(new Event(eventName));
      });

      expect(result.current.status).toBe("authenticated");
    },
  );

  it("test_retry_follows_the_stored_session_without_a_message", async () => {
    const result = renderAuthSession();
    fireAuthEvent("INITIAL_SESSION", null);
    const newSession = buildSession(3_600);
    fakes.refreshWithTemporaryClient.mockImplementation(async () => {
      storeSession(newSession);
    });
    fakes.getSession.mockResolvedValue({
      data: { session: newSession },
      error: null,
    });

    await act(() => result.current.retrySession());

    expect(result.current.status).toBe("authenticated");
  });

  it("test_failed_retry_keeps_the_status_and_throws_nothing", async () => {
    const result = renderAuthSession();
    fireAuthEvent("INITIAL_SESSION", null);
    fakes.refreshWithTemporaryClient.mockRejectedValue(new Error("Failed"));

    await act(() => result.current.retrySession());

    expect(result.current.status).toBe("session_unavailable");
  });
});

describe("a page that is already open", () => {
  it("test_empty_event_does_not_end_a_stored_session", () => {
    storeSession(buildSession(3_600));
    const result = renderAuthSession();
    fireAuthEvent("INITIAL_SESSION", buildSession(3_600));

    fireAuthEvent("INITIAL_SESSION", null);

    expect(result.current.status).toBe("authenticated");
    expect(result.current.user?.id).toBe("user-a");
    expect(result.current.sessionEndCount).toBe(0);
  });

  it("test_empty_event_ends_a_session_that_is_gone", () => {
    storeSession(buildSession(3_600));
    const result = renderAuthSession();
    fireAuthEvent("INITIAL_SESSION", buildSession(3_600));
    window.localStorage.removeItem(storageKey);

    fireAuthEvent("INITIAL_SESSION", null);

    expect(result.current.status).toBe("unauthenticated");
    expect(result.current.sessionEndCount).toBe(1);
  });

  it("test_time_limit_changes_nothing_for_a_known_status", () => {
    storeSession(buildSession(3_600));
    const result = renderAuthSession();
    fireAuthEvent("INITIAL_SESSION", buildSession(3_600));

    act(() => vi.advanceTimersByTime(10_000));

    expect(result.current.status).toBe("authenticated");
  });
});

describe("the first load without a session", () => {
  it("test_empty_first_event_means_nobody_is_logged_in", () => {
    const result = renderAuthSession();

    fireAuthEvent("INITIAL_SESSION", null);

    expect(result.current.status).toBe("unauthenticated");
  });
});
