/**
 * Unit tests for the service worker in public/service-worker.js
 * (MEMORY D-149; API_DESIGN §1.3; SECURITY §14a). The real file runs in a
 * Node vm context with a fake `self`, so the tests need no browser.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { describe, expect, it, vi } from "vitest";

// The worker file is read once; every test runs it again in a new context.
const serviceWorkerSource = readFileSync(
  path.resolve(__dirname, "../../../public/service-worker.js"),
  "utf8",
);

const APP_ORIGIN = "http://localhost:3000";
const FALLBACK_TITLE = "Behördenbrief Assistant";
const FALLBACK_BODY = "A deadline for one of your letters is coming up.";

type WorkerEventListener = (event: Record<string, unknown>) => void;

type FakeWindowClient = { url: string; focus: ReturnType<typeof vi.fn> };

// Harmless fakes for `caches` and `fetch`. A changed worker that uses them
// keeps running, so a test fails on its own check and not on a crash.
const harmlessFakeCache = {
  add: () => Promise.resolve(),
  addAll: () => Promise.resolve(),
  put: () => Promise.resolve(),
  match: () => Promise.resolve(undefined),
  delete: () => Promise.resolve(false),
  keys: () => Promise.resolve([]),
};
const harmlessFakeByForbiddenName: Record<string, unknown> = {
  caches: {
    open: () => Promise.resolve(harmlessFakeCache),
    match: () => Promise.resolve(undefined),
    has: () => Promise.resolve(false),
    delete: () => Promise.resolve(false),
    keys: () => Promise.resolve([]),
  },
  fetch: () => Promise.resolve({ ok: true, status: 200 }),
};

// Runs the worker file with a fake `self`. Every browser call is a spy.
// Reading `caches` or `fetch` (on `self` or as a global) is counted, so a
// test can prove that the worker never caches and never fetches.
function loadServiceWorker(openWindowClients: FakeWindowClient[] = []) {
  const listenersByEventType = new Map<string, WorkerEventListener[]>();
  const forbiddenGlobalAccess = vi.fn();
  const browserSpies = {
    skipWaiting: vi.fn(() => Promise.resolve()),
    claim: vi.fn(() => Promise.resolve()),
    showNotification: vi.fn(() => Promise.resolve()),
    matchAll: vi.fn(() => Promise.resolve(openWindowClients)),
    openWindow: vi.fn(() => Promise.resolve(null)),
  };

  const fakeSelf = {
    location: { origin: APP_ORIGIN },
    registration: { showNotification: browserSpies.showNotification },
    clients: {
      claim: browserSpies.claim,
      matchAll: browserSpies.matchAll,
      openWindow: browserSpies.openWindow,
    },
    skipWaiting: browserSpies.skipWaiting,
    addEventListener: (eventType: string, listener: WorkerEventListener) => {
      const listeners = listenersByEventType.get(eventType) ?? [];
      listeners.push(listener);
      listenersByEventType.set(eventType, listeners);
    },
  };
  const workerContext = { self: fakeSelf, URL };
  for (const target of [fakeSelf, workerContext]) {
    for (const forbiddenName of ["caches", "fetch"]) {
      Object.defineProperty(target, forbiddenName, {
        get: () => {
          forbiddenGlobalAccess(forbiddenName);
          return harmlessFakeByForbiddenName[forbiddenName];
        },
      });
    }
  }
  vm.runInNewContext(serviceWorkerSource, workerContext);

  // Calls every listener of one event type with a fake event, then waits
  // for all promises the worker passed to waitUntil.
  async function dispatchWorkerEvent(
    eventType: string,
    eventFields: Record<string, unknown> = {},
  ) {
    const waitedPromises: Promise<unknown>[] = [];
    const event = {
      ...eventFields,
      waitUntil: (promise: Promise<unknown>) => waitedPromises.push(promise),
    };
    for (const listener of listenersByEventType.get(eventType) ?? []) {
      listener(event);
    }
    await Promise.all(waitedPromises);
    return { waitUntilCallCount: waitedPromises.length };
  }

  return { listenersByEventType, forbiddenGlobalAccess, browserSpies, dispatchWorkerEvent };
}

// Fake PushMessageData whose json() returns the given value.
function createPushData(message: unknown) {
  return { json: () => message };
}

// Fake notification as the browser passes it to notificationclick.
function createNotification(notificationData: unknown) {
  return { data: notificationData, close: vi.fn() };
}

// Fake app window (WindowClient) with a focus spy.
function createWindowClient(): FakeWindowClient {
  return { url: `${APP_ORIGIN}/dashboard`, focus: vi.fn(() => Promise.resolve()) };
}

describe("service worker events", () => {
  it("test_service_worker_listens_only_to_install_activate_push_and_notificationclick_when_loaded", () => {
    // Act
    const { listenersByEventType } = loadServiceWorker();

    // Assert
    expect([...listenersByEventType.keys()].sort()).toEqual([
      "activate",
      "install",
      "notificationclick",
      "push",
    ]);
    for (const listeners of listenersByEventType.values()) {
      expect(listeners).toHaveLength(1);
    }
  });

  it("test_service_worker_never_reads_caches_or_fetch_when_every_event_runs", async () => {
    // Arrange
    const { forbiddenGlobalAccess, dispatchWorkerEvent } = loadServiceWorker();

    // Act
    await dispatchWorkerEvent("install");
    await dispatchWorkerEvent("activate");
    await dispatchWorkerEvent("push", { data: createPushData({ title: "T", body: "B", url: "/" }) });
    await dispatchWorkerEvent("notificationclick", {
      notification: createNotification({ openPath: "/" }),
    });

    // Assert
    expect(forbiddenGlobalAccess).not.toHaveBeenCalled();
  });
});

describe("service worker install and activate", () => {
  it("test_install_skips_waiting_inside_wait_until_when_new_version_installs", async () => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();

    // Act
    const { waitUntilCallCount } = await dispatchWorkerEvent("install");

    // Assert
    expect(browserSpies.skipWaiting).toHaveBeenCalledOnce();
    expect(waitUntilCallCount).toBe(1);
  });

  it("test_activate_claims_open_pages_inside_wait_until_when_version_activates", async () => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();

    // Act
    const { waitUntilCallCount } = await dispatchWorkerEvent("activate");

    // Assert
    expect(browserSpies.claim).toHaveBeenCalledOnce();
    expect(waitUntilCallCount).toBe(1);
  });
});

describe("service worker push", () => {
  it("test_push_reads_a_message_that_the_server_filled_with_spaces", async () => {
    // Arrange: every message has 2,048 bytes (MEMORY D-377).
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();
    const message = { title: "রিমাইন্ডার", body: "3 দিন বাকি", url: "/letters" };
    const messageBytes = new TextEncoder().encode(JSON.stringify(message));
    const filledBytes = new Uint8Array(2048).fill(" ".charCodeAt(0));
    filledBytes.set(messageBytes);
    const messageText = new TextDecoder().decode(filledBytes);

    // Act
    await dispatchWorkerEvent("push", {
      data: { json: () => JSON.parse(messageText) as unknown },
    });

    // Assert
    expect(browserSpies.showNotification).toHaveBeenCalledExactlyOnceWith(
      message.title,
      {
        body: message.body,
        icon: "/icons/icon-192.png",
        data: { openPath: "/letters" },
      },
    );
  });

  it("test_push_shows_title_body_icon_and_path_when_message_is_valid", async () => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();
    const pushData = createPushData({
      title: "Reminder",
      body: "A deadline for one of your letters is in 3 days.",
      url: "/letters",
    });

    // Act
    const { waitUntilCallCount } = await dispatchWorkerEvent("push", { data: pushData });

    // Assert
    expect(browserSpies.showNotification).toHaveBeenCalledExactlyOnceWith("Reminder", {
      body: "A deadline for one of your letters is in 3 days.",
      icon: "/icons/icon-192.png",
      data: { openPath: "/letters" },
    });
    expect(waitUntilCallCount).toBe(1);
  });

  it.each([
    ["push_has_no_data", null],
    ["data_is_not_json", { json: () => { throw new SyntaxError("Unexpected token"); } }],
    ["message_is_an_array", createPushData(["Reminder", "Body"])],
    ["message_is_a_string", createPushData("Reminder")],
    ["title_is_missing", createPushData({ body: "Body" })],
    ["body_is_missing", createPushData({ title: "Reminder" })],
    ["title_is_only_spaces", createPushData({ title: "   ", body: "Body" })],
    ["body_is_empty", createPushData({ title: "Reminder", body: "" })],
    ["title_is_a_number", createPushData({ title: 3, body: "Body" })],
  ])("test_push_shows_fallback_title_and_body_when_%s", async (_condition, pushData) => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();

    // Act
    await dispatchWorkerEvent("push", { data: pushData });

    // Assert
    expect(browserSpies.showNotification).toHaveBeenCalledExactlyOnceWith(FALLBACK_TITLE, {
      body: FALLBACK_BODY,
      icon: "/icons/icon-192.png",
      data: { openPath: "/" },
    });
  });

  it("test_push_keeps_path_query_and_hash_when_url_is_full_same_origin_url", async () => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();
    const pushData = createPushData({
      title: "Reminder",
      body: "Body",
      url: `${APP_ORIGIN}/letters?tab=open#deadline`,
    });

    // Act
    await dispatchWorkerEvent("push", { data: pushData });

    // Assert
    expect(browserSpies.showNotification).toHaveBeenCalledWith(
      "Reminder",
      expect.objectContaining({ data: { openPath: "/letters?tab=open#deadline" } }),
    );
  });

  it.each([
    ["url_is_another_site", "https://example.com/letters"],
    ["url_is_protocol_relative", "//example.com/letters"],
    ["url_is_another_port", "http://localhost:3001/letters"],
    ["url_is_javascript", "javascript:alert(1)"],
    ["url_cannot_be_read", "http://["],
    ["url_is_empty", ""],
    ["url_is_not_a_string", 42],
    ["url_is_missing", undefined],
  ])("test_push_uses_root_path_when_%s", async (_condition, url) => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();
    const pushData = createPushData({ title: "Reminder", body: "Body", url });

    // Act
    await dispatchWorkerEvent("push", { data: pushData });

    // Assert
    expect(browserSpies.showNotification).toHaveBeenCalledWith(
      "Reminder",
      expect.objectContaining({ data: { openPath: "/" } }),
    );
  });
});

describe("service worker notification click", () => {
  it("test_notification_click_closes_notification_and_focuses_app_window_when_one_is_open", async () => {
    // Arrange
    const openAppWindow = createWindowClient();
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker([openAppWindow]);
    const notification = createNotification({ openPath: "/letters" });

    // Act
    const { waitUntilCallCount } = await dispatchWorkerEvent("notificationclick", { notification });

    // Assert
    expect(notification.close).toHaveBeenCalledOnce();
    expect(browserSpies.matchAll).toHaveBeenCalledExactlyOnceWith({
      type: "window",
      includeUncontrolled: true,
    });
    expect(openAppWindow.focus).toHaveBeenCalledOnce();
    expect(browserSpies.openWindow).not.toHaveBeenCalled();
    expect(waitUntilCallCount).toBe(1);
  });

  it("test_notification_click_opens_window_at_path_when_no_app_window_is_open", async () => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();
    const notification = createNotification({ openPath: "/letters?tab=open" });

    // Act
    await dispatchWorkerEvent("notificationclick", { notification });

    // Assert
    expect(notification.close).toHaveBeenCalledOnce();
    expect(browserSpies.openWindow).toHaveBeenCalledExactlyOnceWith("/letters?tab=open");
  });

  it.each([
    ["path_is_another_site", { openPath: "https://example.com/letters" }],
    ["path_is_protocol_relative", { openPath: "//example.com/letters" }],
    ["data_has_no_path", {}],
    ["notification_has_no_data", undefined],
  ])("test_notification_click_opens_root_path_when_%s", async (_condition, notificationData) => {
    // Arrange
    const { browserSpies, dispatchWorkerEvent } = loadServiceWorker();
    const notification = createNotification(notificationData);

    // Act
    await dispatchWorkerEvent("notificationclick", { notification });

    // Assert
    expect(browserSpies.openWindow).toHaveBeenCalledExactlyOnceWith("/");
  });
});
