/**
 * Component tests for the check at the start of the app (TASKS T-323): it runs
 * once for each user of a page load, and only a real logout takes push away.
 */
import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PushDeviceCheck } from "@/features/notifications/components/PushDeviceCheck";
import {
  checkPushDevice,
  leavePushDevice,
} from "@/features/notifications/push-device";
import { useLogOut } from "@/features/users/hooks/useLogOut";
import { endBrowserSession } from "@/lib/browser-logout";
import { createQueryClient } from "@/lib/query-client";
import {
  FakePushBrowser,
  firstUserId,
  inventedPublicKey,
  secondUserId,
} from "@/tests/support/fake-push-browser";

vi.mock("@/features/notifications/push-device", () => ({
  checkPushDevice: vi.fn(async () => undefined),
  leavePushDevice: vi.fn(),
}));

vi.mock("@/lib/browser-logout", () => ({
  endBrowserSession: vi.fn(async () => undefined),
}));

// The session of now; a test changes it and renders again.
const authSession = vi.hoisted(() => ({
  current: {
    status: "loading",
    user: null as { id: string } | null,
    getAccessToken: async () => "invented-token",
  },
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => authSession.current,
}));

let browser: FakePushBrowser;

/** Set the session, and give an element that React renders again. */
function showSession(status: string, userId: string | null) {
  authSession.current = {
    ...authSession.current,
    status,
    user: userId === null ? null : { id: userId },
  };
  return <PushDeviceCheck />;
}

/** Give the user of each check. */
function getCheckedUserIds() {
  return vi.mocked(checkPushDevice).mock.calls.map(([{ userId }]) => userId);
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubEnv("NEXT_PUBLIC_VAPID_PUBLIC_KEY", inventedPublicKey);
  browser = new FakePushBrowser();
  browser.install();
});

afterEach(() => {
  cleanup();
  browser.uninstall();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("PushDeviceCheck: the start of the app", () => {
  it("test_check_runs_once_per_page_load_for_the_same_user", () => {
    const { rerender } = render(showSession("authenticated", firstUserId));
    rerender(showSession("authenticated", firstUserId));
    rerender(showSession("session_unavailable", null));
    rerender(showSession("authenticated", firstUserId));
    expect(getCheckedUserIds()).toEqual([firstUserId]);
    expect(vi.mocked(checkPushDevice).mock.calls[0][0].publicKey).toBe(
      inventedPublicKey,
    );
  });

  it("test_login_of_another_user_on_the_same_page_is_checked_too", () => {
    const { rerender } = render(showSession("unauthenticated", null));
    rerender(showSession("authenticated", secondUserId));
    expect(getCheckedUserIds()).toEqual([null, secondUserId]);
  });

  it.each([
    "loading",
    "session_unavailable",
    "second_factor_required",
    "logging_out",
  ])("test_status_%s_decides_nothing", (status) => {
    render(showSession(status, null));
    expect(getCheckedUserIds()).toEqual([]);
  });

  it("test_browser_without_push_checks_nothing", () => {
    browser.uninstall();
    render(showSession("authenticated", firstUserId));
    expect(getCheckedUserIds()).toEqual([]);
  });
});

describe("PushDeviceCheck: the logout", () => {
  it("test_logout_button_takes_push_away_before_the_session_ends", async () => {
    render(showSession("authenticated", firstUserId));
    const queryClient = createQueryClient();
    const { result } = renderHook(() => useLogOut(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      ),
    });
    act(() => {
      result.current.mutate();
    });
    await waitFor(() => {
      expect(endBrowserSession).toHaveBeenCalledOnce();
    });
    expect(leavePushDevice).toHaveBeenCalledOnce();
    expect(vi.mocked(leavePushDevice).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(endBrowserSession).mock.invocationCallOrder[0],
    );
  });
});
