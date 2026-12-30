/**
 * Unit tests for the steps of a push device (TASKS T-323): a message must
 * never reach the next person on a shared device, whatever the browser, the
 * network and other tabs do.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  PushBrowserError,
  subscribeLimitInMilliseconds,
} from "@/features/notifications/push-browser";
import {
  checkPushDevice,
  forgetRemovedPushDevice,
  leavePushDevice,
  recheckAfterMilliseconds,
  turnOffPushDevice,
  turnOnPushDevice,
} from "@/features/notifications/push-device";
import {
  readPushDeviceMark,
  writePushDeviceMark,
} from "@/features/notifications/push-device-mark";
import { pushRequestLimitInMilliseconds } from "@/features/notifications/push-subscription-requests";
import { buildApiError } from "@/tests/support/api-error";
import {
  FakePushBrowser,
  FakePushServer,
  firstUserId,
  inventedPublicKey,
  markStorageKey,
  otherInventedPublicKey,
  removeSession,
  secondUserId,
  storeSession,
} from "@/tests/support/fake-push-browser";

// The mock is created before vi.mock runs, so the factory can use it.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

let browser: FakePushBrowser;
let server: FakePushServer;

/** Give the token of the user whose session is stored. */
async function getAccessToken(): Promise<string> {
  const session = JSON.parse(
    window.localStorage.getItem("invented-session") ?? "null",
  ) as { access_token: string } | null;
  if (session === null) {
    throw buildApiError(401, "authentication_required");
  }
  return session.access_token;
}

/** Turn push on for a user. */
function turnOn(userId = firstUserId, publicKey = inventedPublicKey) {
  return turnOnPushDevice({ userId, publicKey, getAccessToken });
}

/** Start the app with this user, or with nobody. */
function startApp(
  userId: string | null = firstUserId,
  publicKey: string | null = inventedPublicKey,
) {
  return checkPushDevice({ userId, publicKey, getAccessToken });
}

/** Give the methods of all requests since the last call. */
function takeRequests() {
  return server.requests.splice(0).map(({ method }) => method);
}

/** Turn push on and forget the requests and steps of it. */
async function startWithPushOn(): Promise<string | undefined> {
  await turnOn();
  takeRequests();
  browser.steps.length = 0;
  return browser.subscription?.endpoint;
}

/** Make the last confirmation of the server older. */
function makeMarkOlder(milliseconds: number) {
  const mark = readPushDeviceMark();
  if (mark === null) {
    throw new Error("There is no mark.");
  }
  writePushDeviceMark({ ...mark, checkedAt: mark.checkedAt - milliseconds });
}

beforeEach(() => {
  window.localStorage.clear();
  browser = new FakePushBrowser();
  browser.install();
  server = new FakePushServer();
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(server.answer);
  storeSession(firstUserId);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  browser.uninstall();
});

describe("turnOnPushDevice", () => {
  it("test_device_is_saved_and_the_mark_has_no_address_and_no_key", async () => {
    await turnOn();
    expect(server.getUsersOf(browser.subscription?.endpoint)).toEqual([
      firstUserId,
    ]);
    expect(browser.subscribeOptions[0]?.userVisibleOnly).toBe(true);
    expect(readPushDeviceMark()).toMatchObject({
      state: "on",
      userId: firstUserId,
      subscriptionId: "device-1",
    });
    const storedText = window.localStorage.getItem(markStorageKey);
    expect(storedText).not.toMatch(/fcm|https|invented|public-|secret-/);
  });

  it("test_old_subscription_is_never_used_again", async () => {
    const oldAddress = browser.makeSubscription().endpoint;
    server.addRow(secondUserId, { endpointUrl: oldAddress });
    await turnOn();
    expect(browser.steps).toEqual(["unsubscribe", "subscribe"]);
    expect(browser.subscription?.endpoint).not.toBe(oldAddress);
  });

  it.each([
    [500, "internal_error"],
    [503, "service_unavailable"],
  ])(
    "test_refused_post_with_%i_removes_the_new_subscription",
    async (status, code) => {
      const refusal = buildApiError(status, code);
      server.errors.POST = refusal;
      await expect(turnOn()).rejects.toBe(refusal);
      expect(browser.subscription).toBeNull();
      expect(readPushDeviceMark()).toBeNull();
    },
  );

  it("test_silent_server_ends_at_the_limit_and_push_is_off", async () => {
    vi.useFakeTimers();
    server.silentMethods = ["POST"];
    const result = turnOn().catch((error: unknown) => error);
    // The fingerprint does not follow the fake clock.
    await vi.waitFor(() => {
      expect(server.requests).toHaveLength(1);
    });
    await vi.advanceTimersByTimeAsync(pushRequestLimitInMilliseconds);
    expect(await result).toMatchObject({ code: "network_error" });
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_failed_subscribe_sends_nothing", async () => {
    browser.subscribeMode = "throws";
    await expect(turnOn()).rejects.toThrow("Invented browser error");
    expect(takeRequests()).toEqual([]);
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_subscription_after_the_limit_is_removed", async () => {
    vi.useFakeTimers();
    browser.subscribeMode = "silent";
    const result = turnOn().catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(subscribeLimitInMilliseconds);
    expect(await result).toBeInstanceOf(PushBrowserError);

    await browser.answerLate();
    vi.useRealTimers();
    await vi.waitFor(() => {
      expect(browser.steps).toEqual(["subscribe", "unsubscribe"]);
    });
    expect(browser.subscription).toBeNull();
    expect(takeRequests()).toEqual([]);
  });

  it("test_late_subscription_of_a_second_try_that_worked_stays", async () => {
    vi.useFakeTimers();
    browser.subscribeMode = "silent";
    const result = turnOn().catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(subscribeLimitInMilliseconds);
    await result;
    vi.useRealTimers();
    browser.subscribeMode = "works";
    await startWithPushOn();

    // The browser gives the same subscription for the first call too.
    await browser.answerLate();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(browser.steps).toEqual([]);
    expect(browser.subscription).not.toBeNull();
  });

  it("test_late_subscription_that_replaces_the_one_in_use_is_removed", async () => {
    vi.useFakeTimers();
    browser.subscribeMode = "silent";
    const result = turnOn().catch((error: unknown) => error);
    await vi.advanceTimersByTimeAsync(subscribeLimitInMilliseconds);
    await result;
    vi.useRealTimers();
    browser.subscribeMode = "works";
    const usedAddress = await startWithPushOn();

    // The first call brings another address, which the server does not know.
    const lateAddress = browser.makeSubscription().endpoint;
    expect(lateAddress).not.toBe(usedAddress);
    await browser.answerLate();
    await vi.waitFor(() => {
      expect(browser.steps).toEqual(["unsubscribe"]);
    });
    expect(browser.subscription).toBeNull();
  });

  it("test_logout_while_the_post_runs_leaves_nothing_behind", async () => {
    server.beforeAnswer = (method) => {
      if (method === "POST") {
        leavePushDevice();
        removeSession();
      }
    };
    await expect(turnOn()).rejects.toBeInstanceOf(PushBrowserError);
    await vi.waitFor(() => {
      expect(server.rows).toEqual([]);
    });
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_logout_before_the_post_sends_no_post", async () => {
    browser.subscribeMode = "silent";
    const result = turnOn().catch((error: unknown) => error);
    await vi.waitFor(() => {
      expect(browser.steps).toEqual(["subscribe"]);
    });
    leavePushDevice();
    await browser.answerLate();
    expect(await result).toBeInstanceOf(PushBrowserError);
    expect(takeRequests()).toEqual([]);
    expect(browser.subscription).toBeNull();
  });

  it("test_session_that_ends_meanwhile_saves_no_device", async () => {
    browser.subscribeMode = "silent";
    const result = turnOn().catch((error: unknown) => error);
    await vi.waitFor(() => {
      expect(browser.steps).toEqual(["subscribe"]);
    });
    storeSession(secondUserId);
    await browser.answerLate();
    expect(await result).toBeInstanceOf(PushBrowserError);
    expect(server.rows).toEqual([]);
    expect(browser.subscription).toBeNull();
  });

  it("test_another_server_key_makes_a_new_subscription", async () => {
    const oldAddress = await startWithPushOn();
    browser.makeSubscription(otherInventedPublicKey);
    await turnOn();
    await vi.waitFor(() => {
      expect(server.rows.map(({ id }) => id)).toEqual(["device-2"]);
    });
    expect(browser.steps).toEqual(["unsubscribe", "subscribe"]);
    expect(browser.subscription?.endpoint).not.toBe(oldAddress);
  });

  it("test_storage_that_refuses_the_mark_keeps_push_off", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Invented storage error");
    });
    await expect(turnOn()).rejects.toThrow("Invented storage error");
    expect(browser.steps).toEqual([]);
    expect(browser.subscription).toBeNull();
  });
});

describe("turnOffPushDevice", () => {
  it("test_browser_and_server_both_forget_the_device", async () => {
    await startWithPushOn();
    await turnOffPushDevice(firstUserId, getAccessToken);
    expect(browser.subscription).toBeNull();
    expect(server.rows).toEqual([]);
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_one_of_both_is_enough", async () => {
    await startWithPushOn();
    server.errors.DELETE = buildApiError(500, "internal_error");
    await turnOffPushDevice(firstUserId, getAccessToken);
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();

    server.errors = {};
    await startWithPushOn();
    browser.unsubscribeMode = "throws";
    await turnOffPushDevice(firstUserId, getAccessToken);
    expect(server.getUsersOf(browser.subscription?.endpoint)).toEqual([]);
    expect(readPushDeviceMark()?.state).toBe("ended");
  });

  it("test_push_stays_on_when_both_fail", async () => {
    await startWithPushOn();
    const refusal = buildApiError(500, "internal_error");
    server.errors.DELETE = refusal;
    browser.unsubscribeMode = "throws";
    await expect(
      turnOffPushDevice(firstUserId, getAccessToken),
    ).rejects.toBe(refusal);
    expect(readPushDeviceMark()?.state).toBe("on");
  });

  it("test_logout_wins_over_a_turning_off_that_fails", async () => {
    await startWithPushOn();
    browser.unsubscribeMode = "throws";
    let failDelete: (error: Error) => void = () => undefined;
    fakeApiClient.requestApi.mockImplementationOnce(
      () =>
        new Promise((_resolve, reject) => {
          failDelete = reject;
        }),
    );
    const result = turnOffPushDevice(firstUserId, getAccessToken).catch(
      () => undefined,
    );
    await vi.waitFor(() => {
      expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(2);
    });
    leavePushDevice();
    failDelete(buildApiError(500, "internal_error"));
    await result;
    expect(readPushDeviceMark()?.state).toBe("ended");
  });
});

describe("leavePushDevice", () => {
  it("test_logout_ends_push_here_and_on_the_server_at_once", async () => {
    await startWithPushOn();
    leavePushDevice();
    // Before any waiting: the page can go away now.
    expect(readPushDeviceMark()?.state).toBe("ended");
    expect(server.requests).toEqual([
      { method: "DELETE", userId: firstUserId, id: "device-1" },
    ]);
    expect(server.sentOptions.at(-1)?.keepalive).toBe(true);
    await vi.waitFor(() => {
      expect(readPushDeviceMark()).toBeNull();
    });
    expect(browser.subscription).toBeNull();
    expect(server.rows).toEqual([]);
  });

  it("test_lost_logout_steps_are_repeated_at_the_next_start", async () => {
    const address = await startWithPushOn();
    browser.unsubscribeMode = "silent";
    server.errors.DELETE = buildApiError(0, "network_error");
    leavePushDevice();
    removeSession();
    expect(server.getUsersOf(address)).toEqual([firstUserId]);
    expect(readPushDeviceMark()?.state).toBe("ended");

    // The login page loads: nobody is logged in.
    browser.unsubscribeMode = "works";
    await startApp(null);
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_logout_without_a_mark_removes_the_subscription_too", async () => {
    browser.makeSubscription();
    leavePushDevice();
    await vi.waitFor(() => {
      expect(browser.subscription).toBeNull();
    });
    expect(takeRequests()).toEqual([]);
  });

  it("test_old_token_sends_no_delete_but_the_browser_forgets", async () => {
    await startWithPushOn();
    storeSession(firstUserId, -60);
    leavePushDevice();
    await vi.waitFor(() => {
      expect(browser.subscription).toBeNull();
    });
    expect(takeRequests()).toEqual([]);
  });

  it("test_logout_never_uses_the_token_of_another_user", async () => {
    await startWithPushOn();
    storeSession(secondUserId);
    leavePushDevice();
    await vi.waitFor(() => {
      expect(browser.subscription).toBeNull();
    });
    expect(takeRequests()).toEqual([]);
  });
});

describe("checkPushDevice: whose subscription it is", () => {
  it("test_another_user_gets_no_messages_of_the_one_before", async () => {
    await startWithPushOn();
    storeSession(secondUserId);
    await startApp(secondUserId);
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
    // Nothing is given to the new user, who never agreed.
    expect(takeRequests()).toEqual([]);
  });

  it("test_subscription_of_another_user_that_stays_is_tried_again", async () => {
    await startWithPushOn();
    storeSession(secondUserId);
    browser.unsubscribeMode = "throws";
    await startApp(secondUserId);
    expect(readPushDeviceMark()?.state).toBe("ended");
    expect(takeRequests()).toEqual([]);

    // Also when the first user comes back, it is not used again.
    browser.unsubscribeMode = "works";
    storeSession(firstUserId);
    await startApp(firstUserId);
    expect(browser.subscription).toBeNull();
  });

  it("test_session_that_ended_without_a_logout_keeps_push_on", async () => {
    const address = await startWithPushOn();
    removeSession();
    await startApp(null);
    expect(browser.subscription?.endpoint).toBe(address);
    expect(readPushDeviceMark()?.state).toBe("on");
    expect(browser.steps).toEqual([]);
  });

  it.each([null, firstUserId])(
    "test_subscription_without_a_mark_is_removed_for_%s",
    async (userId) => {
      browser.makeSubscription();
      await startApp(userId);
      expect(browser.subscription).toBeNull();
      expect(takeRequests()).toEqual([]);
    },
  );

  it("test_broken_mark_counts_as_no_mark", async () => {
    await startWithPushOn();
    window.localStorage.setItem(markStorageKey, '{"state":"on"}');
    await startApp();
    expect(browser.subscription).toBeNull();
  });

  it("test_turning_on_that_was_cut_off_is_cleaned_up", async () => {
    await startWithPushOn();
    const mark = readPushDeviceMark();
    if (mark !== null) {
      writePushDeviceMark({ ...mark, state: "turning_on" });
    }
    await startApp();
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_subscription_that_the_browser_dropped_leaves_the_server", async () => {
    await startWithPushOn();
    browser.subscription = null;
    await startApp();
    await vi.waitFor(() => {
      expect(server.rows).toEqual([]);
    });
    expect(readPushDeviceMark()).toBeNull();
    expect(browser.steps).toEqual([]);
  });
});

describe("checkPushDevice: the same user", () => {
  it("test_fresh_mark_sends_nothing", async () => {
    await startWithPushOn();
    makeMarkOlder(recheckAfterMilliseconds - 60_000);
    await startApp();
    expect(takeRequests()).toEqual([]);
    expect(browser.subscription).not.toBeNull();
  });

  it.each([
    ["old", recheckAfterMilliseconds + 1],
    ["future", -60_000],
  ])("test_%s_mark_is_confirmed_quietly", async (_name, age) => {
    await startWithPushOn();
    makeMarkOlder(age);
    const oldTime = readPushDeviceMark()?.checkedAt;
    await startApp();
    expect(takeRequests()).toEqual(["GET", "POST"]);
    expect(readPushDeviceMark()?.checkedAt).not.toBe(oldTime);
    expect(browser.steps).toEqual([]);
  });

  it("test_changed_keys_are_sent_again", async () => {
    await startWithPushOn();
    browser.changeKeys();
    await startApp();
    expect(takeRequests()).toEqual(["GET", "POST"]);
    // The second start has nothing new to say.
    await startApp();
    expect(takeRequests()).toEqual([]);
  });

  it("test_device_that_was_removed_elsewhere_does_not_come_back", async () => {
    await startWithPushOn();
    makeMarkOlder(recheckAfterMilliseconds + 1);
    server.rows = [];
    await startApp();
    expect(takeRequests()).toEqual(["GET"]);
    expect(server.rows).toEqual([]);
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_device_removed_between_list_and_post_does_not_come_back", async () => {
    await startWithPushOn();
    makeMarkOlder(recheckAfterMilliseconds + 1);
    server.beforeAnswer = (method) => {
      if (method === "GET") {
        server.rows = [];
      }
    };
    await startApp();
    await vi.waitFor(() => {
      expect(server.rows).toEqual([]);
    });
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_new_address_replaces_the_old_row", async () => {
    await startWithPushOn();
    const newAddress = browser.makeSubscription().endpoint;
    await startApp();
    expect(server.rows.map(({ endpointUrl }) => endpointUrl)).toEqual([
      newAddress,
    ]);
    expect(readPushDeviceMark()?.subscriptionId).toBe("device-2");
  });

  it("test_new_address_of_a_device_that_was_just_removed_goes_too", async () => {
    await startWithPushOn();
    browser.makeSubscription();
    server.beforeAnswer = (method) => {
      if (method === "GET") {
        server.rows = [];
      }
    };
    await startApp();
    await vi.waitFor(() => {
      expect(server.rows).toEqual([]);
    });
    expect(browser.subscription).toBeNull();
  });

  it("test_logout_while_the_check_runs_leaves_nothing_behind", async () => {
    await startWithPushOn();
    makeMarkOlder(recheckAfterMilliseconds + 1);
    server.beforeAnswer = (method) => {
      if (method === "POST") {
        leavePushDevice();
        removeSession();
      }
    };
    await startApp();
    await vi.waitFor(() => {
      expect(browser.subscription).toBeNull();
    });
    expect(server.rows).toEqual([]);
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_device_saved_again_after_the_logout_is_deleted_again", async () => {
    await startWithPushOn();
    makeMarkOlder(recheckAfterMilliseconds + 1);
    fakeApiClient.requestApi.mockImplementation((path, options) => {
      if (options.method === "POST") {
        // The `DELETE` of the logout overtakes the `POST` on its way.
        leavePushDevice();
        removeSession();
      }
      return server.answer(path, options);
    });
    await startApp();
    await vi.waitFor(() => {
      expect(server.rows).toEqual([]);
    });
    expect(server.requests.map(({ method, id }) => [method, id])).toEqual([
      ["GET", undefined],
      ["DELETE", "device-1"],
      ["POST", undefined],
      ["DELETE", "device-2"],
    ]);
  });

  it.each([null, otherInventedPublicKey])(
    "test_check_changes_nothing_with_the_server_key_%s",
    async (publicKey) => {
      const address = await startWithPushOn();
      makeMarkOlder(recheckAfterMilliseconds + 1);
      await startApp(firstUserId, publicKey);
      expect(takeRequests()).toEqual([]);
      expect(browser.steps).toEqual([]);
      expect(browser.subscription?.endpoint).toBe(address);
    },
  );

  it.each(["GET", "POST"])(
    "test_failed_%s_shows_nothing_and_keeps_push_on",
    async (method) => {
      await startWithPushOn();
      makeMarkOlder(recheckAfterMilliseconds + 1);
      server.errors[method] = buildApiError(500, "internal_error");
      await expect(startApp()).resolves.toBeUndefined();
      expect(readPushDeviceMark()?.state).toBe("on");
      expect(browser.subscription).not.toBeNull();
    },
  );

  it.each(["throws", "silent"] as const)(
    "test_push_manager_that_%s_ends_the_check_without_an_error",
    async (mode) => {
      vi.useFakeTimers();
      browser.getSubscriptionMode = mode;
      const check = startApp();
      await vi.advanceTimersByTimeAsync(10_000);
      await expect(check).resolves.toBeUndefined();
      expect(browser.steps).toEqual([]);
    },
  );
});

describe("forgetRemovedPushDevice", () => {
  it("test_removed_device_is_turned_off_here", async () => {
    await startWithPushOn();
    server.rows = [];
    await forgetRemovedPushDevice(
      readPushDeviceMark()?.attemptId ?? "",
      getAccessToken,
    );
    expect(browser.subscription).toBeNull();
    expect(readPushDeviceMark()).toBeNull();
  });

  it("test_old_list_does_not_turn_push_off", async () => {
    await startWithPushOn();
    await forgetRemovedPushDevice(
      readPushDeviceMark()?.attemptId ?? "",
      getAccessToken,
    );
    expect(takeRequests()).toEqual(["GET"]);
    expect(browser.subscription).not.toBeNull();
    expect(readPushDeviceMark()?.state).toBe("on");
  });
});

describe("several tabs", () => {
  it("test_steps_run_one_after_the_other_but_the_logout_waits_for_nobody", async () => {
    let lockEnd: Promise<unknown> = Promise.resolve();
    const request = vi.fn((_name: string, steps: () => Promise<unknown>) => {
      const result = lockEnd.then(steps);
      lockEnd = result.catch(() => undefined);
      return result;
    });
    Object.defineProperty(navigator, "locks", {
      configurable: true,
      value: { request },
    });

    // Two tabs at the same moment: one device is left, and it is used.
    const results = await Promise.allSettled([turnOn(), turnOn()]);
    expect(results.map(({ status }) => status)).toEqual([
      "fulfilled",
      "fulfilled",
    ]);
    await vi.waitFor(() => {
      expect(server.rows).toHaveLength(1);
    });
    expect(server.getUsersOf(browser.subscription?.endpoint)).toEqual([
      firstUserId,
    ]);
    expect(request.mock.calls.map(([name]) => name)).toEqual([
      "push-device",
      "push-device",
    ]);

    leavePushDevice();
    expect(request).toHaveBeenCalledTimes(2);
    expect(readPushDeviceMark()?.state).toBe("ended");
  });
});
