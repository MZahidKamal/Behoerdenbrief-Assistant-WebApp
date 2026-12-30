/**
 * Component tests for the card with the push devices (SCREENS S-14; PRD N-02,
 * P-03; TASKS T-323): a clear text for every state, no button that cannot
 * work, and the permission only in the click.
 */
import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PushDevicesCard } from "@/features/notifications/components/PushDevicesCard";
import { pushDeviceListQueryKey } from "@/features/notifications/hooks/usePushDeviceList";
import { turnOnPushDevice } from "@/features/notifications/push-device";
import { readPushDeviceMark } from "@/features/notifications/push-device-mark";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { createQueryClient } from "@/lib/query-client";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import {
  buildAccessToken,
  FakePushBrowser,
  FakePushServer,
  firstUserId,
  inventedPublicKey,
  markStorageKey,
  otherInventedPublicKey,
  secondUserId,
  storeSession,
} from "@/tests/support/fake-push-browser";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mock is created before vi.mock runs, so the factory can use it.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

// One object for all renders, as the real provider gives it.
const authSession = vi.hoisted(() => ({
  status: "authenticated",
  user: { id: "11111111-1111-4111-8111-111111111111" },
  getAccessToken: async () => "token-of-11111111-1111-4111-8111-111111111111",
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => authSession,
}));

const texts = englishMessages.pushDevices;

let browser: FakePushBrowser;
let server: FakePushServer;
let isAccountOn: boolean;
const changeAccount = vi.fn();

/** Render the card for a logged-in user. */
function renderCard(): QueryClient {
  const queryClient = createQueryClient();
  const ownAccount: OwnAccount = buildOwnAccount();
  queryClient.setQueryData<OwnAccount>(ownAccountQueryKey, {
    ...ownAccount,
    notification_settings: {
      ...ownAccount.notification_settings,
      reminder_push_enabled: isAccountOn,
    },
  });
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <PushDevicesCard />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return queryClient;
}

/** Turn push on before the page opens. */
async function startWithPushOn() {
  browser.permission = "granted";
  await turnOnPushDevice({
    userId: firstUserId,
    publicKey: inventedPublicKey,
    getAccessToken: authSession.getAccessToken,
  });
  browser.steps.length = 0;
}

/** Press a button by its name. */
function press(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

/** Wait until a text shows. */
async function expectText(text: string) {
  await waitFor(() => {
    expect(screen.queryByText(text)).not.toBeNull();
  });
}

/** Wait until the error with this text shows. */
async function expectAlert(text: string) {
  await waitFor(() => {
    expect(screen.queryByRole("alert")?.textContent ?? "").toContain(text);
  });
}

/** Give the devices of the list as texts. */
function getDeviceTexts(): (string | null)[] {
  return screen.queryAllByRole("listitem").map((item) => item.textContent);
}

/** Check that the card offers neither "turn on" nor "turn off". */
function expectNoDeviceButton() {
  expect(screen.queryByRole("button", { name: texts.turnOnButton })).toBeNull();
  expect(screen.queryByRole("button", { name: texts.turnOffButton })).toBeNull();
}

beforeEach(() => {
  window.localStorage.clear();
  vi.stubEnv("NEXT_PUBLIC_VAPID_PUBLIC_KEY", inventedPublicKey);
  storeSession(firstUserId);
  isAccountOn = true;
  browser = new FakePushBrowser();
  browser.install();
  server = new FakePushServer();
  changeAccount.mockReset();
  changeAccount.mockImplementation(async (changes: object) => ({
    ...buildOwnAccount().notification_settings,
    ...changes,
  }));
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(async (path, options) =>
    path === "/api/v1/me/notification-settings"
      ? changeAccount(options.body)
      : server.answer(path, options),
  );
});

afterEach(() => {
  cleanup();
  browser.uninstall();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe("PushDevicesCard: states", () => {
  it("test_browser_without_push_has_a_text_and_no_button", async () => {
    vi.unstubAllGlobals();
    browser.uninstall();
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    renderCard();
    await expectText(texts.unsupportedText);
    expectNoDeviceButton();
  });

  it("test_iphone_tab_says_to_add_the_app_to_the_home_screen", async () => {
    vi.unstubAllGlobals();
    browser.uninstall();
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X)",
    );
    renderCard();
    await expectText(texts.homeScreenText);
    expectNoDeviceButton();
  });

  it("test_blocked_messages_say_how_to_allow_them_again", async () => {
    browser.permission = "denied";
    renderCard();
    await expectText(texts.deniedText);
    expectNoDeviceButton();

    // The user allows them in the settings and comes back.
    browser.permission = "default";
    fireEvent.focus(window);
    await expectText(texts.offText);
  });

  it.each([undefined, "", "A".repeat(43)])(
    "test_public_key_'%s'_means_that_push_is_off",
    async (publicKey) => {
      vi.stubEnv("NEXT_PUBLIC_VAPID_PUBLIC_KEY", publicKey);
      renderCard();
      await expectText(texts.serverOffText);
      expectNoDeviceButton();
    },
  );

  it("test_push_functions_that_fail_count_as_not_supported", async () => {
    browser.getSubscriptionMode = "throws";
    renderCard();
    await expectText(texts.unsupportedText);
    expectNoDeviceButton();
  });

  it("test_open_page_never_asks_for_the_permission", async () => {
    renderCard();
    await expectText(texts.offText);
    expect(browser.steps).toEqual([]);
  });

  it("test_device_that_is_on_shows_in_the_list_as_this_device", async () => {
    await startWithPushOn();
    server.addRow(firstUserId, { device_description: null });
    renderCard();
    await expectText(texts.onText);
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(2);
    });
    const [thisDevice, otherDevice] = getDeviceTexts();
    expect(thisDevice).toContain(texts.currentDevice);
    expect(otherDevice).toContain(texts.unknownDevice);
    expect(otherDevice).not.toContain(texts.currentDevice);
  });

  it("test_mark_of_another_user_is_not_this_device", async () => {
    await startWithPushOn();
    const mark = readPushDeviceMark();
    window.localStorage.setItem(
      markStorageKey,
      JSON.stringify({ ...mark, userId: secondUserId }),
    );
    renderCard();
    await expectText(texts.offText);
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
    expect(getDeviceTexts()[0]).not.toContain(texts.currentDevice);
  });

  it("test_subscription_for_an_old_server_key_must_be_renewed", async () => {
    await startWithPushOn();
    vi.stubEnv("NEXT_PUBLIC_VAPID_PUBLIC_KEY", otherInventedPublicKey);
    renderCard();
    await expectText(texts.renewalText);
    expect(browser.steps).toEqual([]);

    press(texts.turnOnButton);
    await waitFor(() => {
      expect(browser.steps).toEqual(["ask", "unsubscribe", "subscribe"]);
    });
  });

  it("test_account_switch_that_is_off_is_named", async () => {
    isAccountOn = false;
    await startWithPushOn();
    renderCard();
    await expectText(texts.accountOffText);
  });
});

describe("PushDevicesCard: turn on", () => {
  it("test_question_comes_in_the_click_before_everything_else", async () => {
    renderCard();
    await screen.findByText(texts.offText);
    server.requests.length = 0;
    const requestCount = fakeApiClient.requestApi.mock.calls.length;

    press(texts.turnOnButton);
    // Still inside the click: nothing was waited for, and nothing else ran.
    expect(browser.steps).toEqual(["ask"]);
    expect(fakeApiClient.requestApi).toHaveBeenCalledTimes(requestCount);

    await expectText(texts.onText);
    expect(browser.steps).toEqual(["ask", "subscribe"]);
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
    expect(changeAccount).not.toHaveBeenCalled();
  });

  it("test_two_clicks_in_one_moment_ask_once", async () => {
    renderCard();
    await screen.findByText(texts.offText);
    const button = screen.getByRole("button", { name: texts.turnOnButton });
    act(() => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    expect(browser.steps).toEqual(["ask"]);
    await screen.findByText(texts.onText);
  });

  it("test_account_switch_is_turned_on_after_the_device", async () => {
    isAccountOn = false;
    const queryClient = renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await waitFor(() => {
      expect(changeAccount).toHaveBeenCalledExactlyOnceWith({
        reminder_push_enabled: true,
      });
    });
    expect(server.getUsersOf(browser.subscription?.endpoint)).toHaveLength(1);
    await waitFor(() => {
      expect(
        queryClient.getQueryData<OwnAccount>(ownAccountQueryKey)
          ?.notification_settings.reminder_push_enabled,
      ).toBe(true);
    });
    expect(screen.queryByText(texts.accountOffText)).toBeNull();
  });

  it("test_failed_account_switch_says_so_and_the_device_stays_on", async () => {
    isAccountOn = false;
    changeAccount.mockRejectedValue(buildApiError(500, "internal_error"));
    renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await expectAlert(texts.accountErrorTitle);
    expect(screen.queryByText(texts.onText)).not.toBeNull();
    expect(browser.subscription).not.toBeNull();
    expect(readPushDeviceMark()?.state).toBe("on");
  });

  it("test_refused_question_subscribes_nothing", async () => {
    browser.permissionAnswer = "denied";
    renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await expectText(texts.deniedText);
    expectNoDeviceButton();
    expect(browser.steps).toEqual(["ask"]);
    expect(server.requests.map(({ method }) => method)).not.toContain("POST");
  });

  it("test_closed_question_says_that_push_stays_off", async () => {
    browser.permissionAnswer = "default";
    renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await expectText(texts.notAllowedText);
    expect(browser.steps).toEqual(["ask"]);
  });

  it("test_server_error_shows_and_push_is_off", async () => {
    server.errors.POST = buildApiError(500, "internal_error");
    renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await expectAlert(texts.turnOnErrorTitle);
    expect(screen.queryByText(texts.offText)).not.toBeNull();
    expect(browser.subscription).toBeNull();
  });

  it("test_error_of_the_browser_shows_no_detail", async () => {
    browser.subscribeMode = "throws";
    renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await expectAlert(texts.browserErrorText);
    expect(screen.getByRole("alert").textContent).not.toContain("Invented");
  });

  it("test_503_takes_the_button_away_and_keeps_the_focus", async () => {
    server.errors.POST = buildApiError(503, "service_unavailable");
    renderCard();
    await screen.findByText(texts.offText);
    screen.getByRole("button", { name: texts.turnOnButton }).focus();
    press(texts.turnOnButton);
    await expectText(texts.serverOffText);
    expectNoDeviceButton();
    expect(screen.queryByRole("alert")).toBeNull();
    await waitFor(() => {
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
  });
});

describe("PushDevicesCard: turn off and remove", () => {
  it("test_turn_off_removes_this_device_everywhere", async () => {
    await startWithPushOn();
    renderCard();
    await screen.findByText(texts.onText);
    press(texts.turnOffButton);
    await expectText(texts.offText);
    await expectText(texts.emptyText);
    expect(server.rows).toEqual([]);
    expect(browser.subscription).toBeNull();
  });

  it("test_turn_off_that_fails_says_so_and_push_stays_on", async () => {
    await startWithPushOn();
    browser.unsubscribeMode = "throws";
    server.errors.DELETE = buildApiError(500, "internal_error");
    renderCard();
    await screen.findByText(texts.onText);
    press(texts.turnOffButton);
    await expectAlert(texts.turnOffErrorTitle);
    expect(screen.queryByText(texts.onText)).not.toBeNull();
  });

  it("test_remove_of_another_device_keeps_this_one", async () => {
    await startWithPushOn();
    const otherRow = server.addRow(firstUserId);
    renderCard();
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(2);
    });
    const otherItem = screen.getAllByRole("listitem")[1];
    const button = within(otherItem).getByRole("button");
    button.focus();
    fireEvent.click(button);
    await expectText(texts.removedText);
    expect(server.rows.map(({ id }) => id)).not.toContain(otherRow.id);
    expect(getDeviceTexts()).toHaveLength(1);
    expect(browser.subscription).not.toBeNull();
    expect(screen.queryByText(texts.onText)).not.toBeNull();
    await waitFor(() => {
      expect(document.activeElement?.textContent).toBe(texts.listTitle);
    });
  });

  it("test_remove_of_this_device_in_the_list_turns_push_off", async () => {
    await startWithPushOn();
    renderCard();
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
    fireEvent.click(
      within(screen.getByRole("listitem")).getByRole("button"),
    );
    await expectText(texts.offText);
    await waitFor(() => {
      expect(browser.subscription).toBeNull();
    });
  });

  it("test_device_that_is_gone_already_counts_as_removed", async () => {
    server.addRow(firstUserId);
    renderCard();
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
    server.rows = [];
    fireEvent.click(
      within(screen.getByRole("listitem")).getByRole("button"),
    );
    await expectText(texts.removedText);
    expect(getDeviceTexts()).toEqual([]);
  });

  it("test_failed_remove_shows_the_error_and_keeps_the_device", async () => {
    server.addRow(firstUserId);
    server.errors.DELETE = buildApiError(500, "internal_error");
    renderCard();
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
    fireEvent.click(
      within(screen.getByRole("listitem")).getByRole("button"),
    );
    await expectAlert(texts.removeErrorTitle);
    expect(getDeviceTexts()).toHaveLength(1);
  });
});

describe("PushDevicesCard: other tabs and the server", () => {
  it("test_change_in_another_tab_shows_here", async () => {
    // Arrange: keep the state "on" aside, and open the page without it.
    await startWithPushOn();
    const markText = window.localStorage.getItem(markStorageKey) ?? "";
    const { subscription } = browser;
    const { rows } = server;
    window.localStorage.removeItem(markStorageKey);
    browser.subscription = null;
    server.rows = [];
    renderCard();
    await screen.findByText(texts.offText);

    // The other tab writes the storage; this one gets only the event.
    browser.subscription = subscription;
    server.rows = rows;
    window.localStorage.setItem(markStorageKey, markText);
    fireEvent(window, new StorageEvent("storage", { key: markStorageKey }));
    await expectText(texts.onText);
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });

    browser.subscription = null;
    server.rows = [];
    window.localStorage.removeItem(markStorageKey);
    fireEvent(window, new StorageEvent("storage", { key: markStorageKey }));
    await expectText(texts.offText);
    await expectText(texts.emptyText);
  });

  it("test_device_that_was_removed_elsewhere_is_turned_off_here", async () => {
    await startWithPushOn();
    server.rows = [];
    renderCard();
    await expectText(texts.offText);
    await waitFor(() => {
      expect(browser.subscription).toBeNull();
    });
    expect(readPushDeviceMark()).toBeNull();
    expect(server.rows).toEqual([]);
  });

  it("test_list_error_has_a_button_to_try_again", async () => {
    server.errors.GET = buildApiError(403, "forbidden");
    renderCard();
    await expectAlert(texts.listErrorTitle);
    server.errors = {};
    server.addRow(firstUserId);
    press(texts.retryButton);
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
  });

  it("test_cache_holds_no_address_and_no_key", async () => {
    const queryClient = renderCard();
    await screen.findByText(texts.offText);
    press(texts.turnOnButton);
    await waitFor(() => {
      expect(getDeviceTexts()).toHaveLength(1);
    });
    const cached = JSON.stringify([
      queryClient.getQueryCache().getAll().map(({ queryKey, state }) => [
        queryKey,
        state.data,
      ]),
      queryClient.getMutationCache().getAll().map(({ state }) => state),
    ]);
    expect(cached).not.toMatch(/fcm|public-1|secret-1/);
    expect(cached).not.toContain(buildAccessToken(firstUserId));
    expect(queryClient.getQueryData(pushDeviceListQueryKey)).toBeDefined();
  });
});
