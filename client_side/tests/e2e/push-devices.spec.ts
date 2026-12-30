/**
 * E2E tests of push on the devices (T-323; SCREENS S-14; PRD N-02, P-03;
 * SECURITY §14a). The push functions of the browser are fake, and the API is a
 * real local server, so a test sees which requests really arrive, also while
 * the page changes at a logout.
 */
import type { Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import {
  buildMockSupabaseSession,
  mockUserId,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import { logOutInOtherTab } from "@/tests/e2e/support/other-tab";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";
import {
  buildSecondUserSession,
  changeFakePush,
  installFakePush,
  makeMarkTwoDaysOld,
  PushDeviceServer,
  pushDevicesPath,
  readBrowserAddress,
  readMarkTime,
  secondUserId,
  takeBrowserSteps,
} from "@/tests/e2e/support/push-devices";
import {
  expect,
  test,
  type RealServers,
} from "@/tests/e2e/support/real-servers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import { dataExportsPath } from "@/tests/support/data-export";
import { buildSubscriptionOverview } from "@/tests/support/subscription-overview";

const remindersPath = "/notifications";
const logoutPath = "/auth/v1/logout";
const texts = englishMessages.pushDevices;

/** Start a logged-in browser with a fake push service and real servers. */
async function prepare(
  page: Page,
  servers: RealServers,
): Promise<PushDeviceServer> {
  const pushServer = new PushDeviceServer();
  const account = buildOwnAccountResponse();
  const session = buildMockSupabaseSession();
  servers.auth.answers = {
    [`POST ${logoutPath}`]: { status: 204 },
    "GET /auth/v1/user": { status: 200, body: session.user },
    "POST /auth/v1/token": { status: 200, body: buildSecondUserSession() },
  };
  servers.api.answers = {
    "GET /api/v1/billing/subscription": {
      status: 200,
      body: buildSubscriptionOverview(),
    },
    [`GET ${dataExportsPath}`]: { status: 200, body: { items: [] } },
  };
  servers.api.answerRequest = (request) => {
    if (request.path === "/api/v1/me" && request.method === "GET") {
      return {
        status: 200,
        body: { ...account, id: request.userId ?? account.id },
      };
    }
    if (request.path === "/api/v1/me/notification-settings") {
      Object.assign(account.notification_settings, request.body);
      return { status: 200, body: account.notification_settings };
    }
    return pushServer.answer(request);
  };
  await installFakePush(page);
  await startLoggedIn(page);
  return pushServer;
}

/** Give a button of the card by its name. */
function getButton(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

/** Give the devices of the list; the page has other lists too. */
function getDevices(page: Page, listTitle = texts.listTitle) {
  return page
    .getByRole("list", { name: listTitle, exact: true })
    .getByRole("listitem");
}

/** Turn push on with the button, wait for its end, and forget its steps. */
async function turnOn(page: Page) {
  await openHydratedPage(page, remindersPath);
  await getButton(page, texts.turnOnButton).click();
  await expect(page.getByText(texts.onText)).toBeVisible();
  await expect(page.getByText(texts.currentDevice, { exact: true })).toBeVisible();
  // The switch of the account comes last; until then the page takes no click.
  await expect(getButton(page, texts.turnOffButton)).not.toHaveAttribute(
    "aria-busy",
  );
  await takeBrowserSteps(page);
}

/** Count the arrived requests of a method for push devices. */
function countPushRequests(servers: RealServers, method: string): number {
  return servers.api.arrivedRequests.filter((request) =>
    request.startsWith(`${method} ${pushDevicesPath}`),
  ).length;
}

/** Wait for the request that loads the login page, and give its time. */
async function logOutAndMeasure(page: Page): Promise<number> {
  const loginPageRequest = page.waitForRequest(
    (request) =>
      request.isNavigationRequest() &&
      new URL(request.url()).pathname === "/login",
    { timeout: 5000 },
  );
  const clickedAt = Date.now();
  await getButton(page, englishMessages.logout.button).click();
  await loginPageRequest;
  const waitedTime = Date.now() - clickedAt;
  await expect(page).toHaveURL("/login");
  await expect(page.getByLabel(englishMessages.login.emailLabel)).toBeVisible();
  return waitedTime;
}

test("test_turn_on_asks_in_the_click_and_saves_this_device", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  await openHydratedPage(page, remindersPath);
  await expect(page.getByText(texts.offText)).toBeVisible();
  expect(await takeBrowserSteps(page)).toEqual([]);

  await getButton(page, texts.turnOnButton).click();

  await expect(page.getByText(texts.onText)).toBeVisible();
  await expect(getButton(page, texts.turnOffButton)).toBeFocused();
  await expect(getDevices(page)).toHaveCount(1);
  await expect(getDevices(page)).toContainText("Chrome on Windows");
  await expect(getDevices(page)).toContainText(texts.currentDevice);
  expect(await takeBrowserSteps(page)).toEqual(["ask", "subscribe"]);
  expect(pushServer.rows).toEqual([
    {
      id: "device-1",
      userId: mockUserId,
      address: await readBrowserAddress(page),
      description: "Chrome on Windows",
    },
  ]);
  // The switch of the account was off, so it is on now, also in the form.
  await expect(
    page.getByRole("checkbox", {
      name: englishMessages.reminderSettings.pushLabel,
    }),
  ).toBeChecked();
  expect(servers.api.arrivedRequests).toContain(
    "PATCH /api/v1/me/notification-settings",
  );
});

test("test_turn_off_forgets_this_device", async ({ page, servers }) => {
  const pushServer = await prepare(page, servers);
  await turnOn(page);
  await getButton(page, texts.turnOffButton).click();
  await expect(page.getByText(texts.offText)).toBeVisible();
  await expect(page.getByText(texts.emptyText)).toBeVisible();
  expect(await readBrowserAddress(page)).toBeNull();
  expect(pushServer.rows).toEqual([]);
});

test("test_refused_permission_shows_how_to_allow_it", async ({
  page,
  servers,
}) => {
  await prepare(page, servers);
  await openHydratedPage(page, remindersPath);
  await changeFakePush(page, { permissionAnswer: "denied" });
  await getButton(page, texts.turnOnButton).click();
  await expect(page.getByText(texts.deniedText)).toBeVisible();
  await expect(getButton(page, texts.turnOnButton)).toHaveCount(0);
  expect(countPushRequests(servers, "POST")).toBe(0);
});

test("test_server_without_push_leaves_nothing_in_the_browser", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  pushServer.isPushOff = true;
  await openHydratedPage(page, remindersPath);
  await getButton(page, texts.turnOnButton).click();
  await expect(page.getByText(texts.serverOffText)).toBeVisible();
  await expect(getButton(page, texts.turnOnButton)).toHaveCount(0);
  expect(await readBrowserAddress(page)).toBeNull();
});

test("test_remove_of_another_device_keeps_this_one", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  pushServer.addRow(mockUserId, "https://push.example.test/1", "Safari on iPhone");
  await turnOn(page);
  await page.getByRole("button", { name: /^Remove: Safari on iPhone/ }).click();
  await expect(page.getByText(texts.removedText)).toBeVisible();
  await expect(getDevices(page)).toHaveCount(1);
  await expect(page.getByText(texts.onText)).toBeVisible();
  expect(pushServer.rows.map(({ description }) => description)).toEqual([
    "Chrome on Windows",
  ]);
  expect(await readBrowserAddress(page)).not.toBeNull();
});

test("test_logout_forgets_the_device_here_and_on_the_server", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  await turnOn(page);
  await logOutAndMeasure(page);
  await expect.poll(() => pushServer.rows).toEqual([]);
  expect(await readBrowserAddress(page)).toBeNull();
  expect(countPushRequests(servers, "DELETE")).toBe(1);
});

test("test_logout_does_not_wait_for_a_silent_server_or_push_service", async ({
  page,
  servers,
}) => {
  await prepare(page, servers);
  await turnOn(page);
  servers.api.silentPath = `${pushDevicesPath}/device-1`;
  await changeFakePush(page, { isNextUnsubscribeLost: true });

  const waitedTime = await logOutAndMeasure(page);

  expect(waitedTime).toBeLessThan(2500);
  // Both got lost, so the login page takes the subscription away.
  await expect.poll(() => readBrowserAddress(page)).toBeNull();
  expect(await takeBrowserSteps(page)).toEqual(["unsubscribe", "unsubscribe"]);
});

test("test_logout_keeps_its_three_seconds_when_everything_is_silent", async ({
  page,
  servers,
}) => {
  await prepare(page, servers);
  await turnOn(page);
  servers.api.silentPath = `${pushDevicesPath}/device-1`;
  servers.auth.silentPath = logoutPath;
  const waitedTime = await logOutAndMeasure(page);
  expect(waitedTime).toBeGreaterThan(2900);
  expect(waitedTime).toBeLessThan(5000);
  expect(await readBrowserAddress(page)).toBeNull();
});

test("test_next_user_of_the_browser_gets_no_messages_of_the_first", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  await turnOn(page);
  const firstAddress = await readBrowserAddress(page);

  // The session ends without a logout, so the first user may come back.
  await logOutInOtherTab(page);
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByLabel(englishMessages.login.emailLabel)).toBeVisible();
  expect(await readBrowserAddress(page)).toBe(firstAddress);

  // Another user logs in.
  await page
    .getByLabel(englishMessages.login.emailLabel, { exact: true })
    .fill("second.user@example.test");
  await page
    .getByLabel(englishMessages.login.passwordLabel, { exact: true })
    .fill("invented-password-1");
  await getButton(page, englishMessages.login.submit).click();
  await expect.poll(() => readBrowserAddress(page)).toBeNull();
  await expect(page).not.toHaveURL(/\/login/);
  // Nothing was given to the second user, who never agreed.
  expect(countPushRequests(servers, "POST")).toBe(1);

  // The second user turns push on: a new address, only for this user.
  await turnOn(page);
  const secondAddress = await readBrowserAddress(page);
  expect(secondAddress).not.toBe(firstAddress);
  expect(
    pushServer.rows.filter(({ address }) => address === secondAddress),
  ).toMatchObject([{ userId: secondUserId }]);
});

test("test_start_with_a_fitting_mark_confirms_quietly_once", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  await turnOn(page);
  await page.reload();
  await expect(page.getByText(texts.onText)).toBeVisible();
  // The last confirmation is fresh.
  expect(countPushRequests(servers, "POST")).toBe(1);

  await makeMarkTwoDaysOld(page);
  const oldMarkTime = await readMarkTime(page);
  await openHydratedPage(page, "/dashboard");
  await expect.poll(() => countPushRequests(servers, "POST")).toBe(2);
  // The server counts the request before the page has saved the answer.
  await expect
    .poll(() => readMarkTime(page))
    .toBeGreaterThan(oldMarkTime ?? Infinity);
  await page.reload();
  await openHydratedPage(page, remindersPath);
  await expect(page.getByText(texts.onText)).toBeVisible();
  expect(countPushRequests(servers, "POST")).toBe(2);
  expect(await takeBrowserSteps(page)).toEqual([]);
  expect(pushServer.rows).toHaveLength(1);
});

test("test_device_that_was_removed_elsewhere_stays_removed", async ({
  page,
  servers,
}) => {
  const pushServer = await prepare(page, servers);
  await turnOn(page);
  pushServer.rows = [];
  await makeMarkTwoDaysOld(page);
  await openHydratedPage(page, "/dashboard");
  await expect.poll(() => readBrowserAddress(page)).toBeNull();
  expect(countPushRequests(servers, "POST")).toBe(1);
  await openHydratedPage(page, remindersPath);
  await expect(page.getByText(texts.offText)).toBeVisible();
  expect(pushServer.rows).toEqual([]);
});

test("test_two_tabs_show_the_same_state", async ({ page, servers }) => {
  const pushServer = await prepare(page, servers);
  await openHydratedPage(page, remindersPath);
  await expect(page.getByText(texts.offText)).toBeVisible();
  const otherTab = await page.context().newPage();
  await turnOn(otherTab);

  await expect(page.getByText(texts.onText)).toBeVisible();
  await expect(page.getByText(texts.currentDevice, { exact: true })).toBeVisible();

  await getButton(page, texts.turnOffButton).click();
  await expect(otherTab.getByText(texts.offText)).toBeVisible();
  await expect(otherTab.getByText(texts.emptyText)).toBeVisible();
  expect(pushServer.rows).toEqual([]);
});

for (const themeChoice of ["light", "dark"] as const) {
  test(`test_bengali_card_fits_at_375_px_in_${themeChoice}`, async ({
    page,
    servers,
  }) => {
    const bengaliTexts = bengaliMessages.pushDevices;
    const pushServer = await prepare(page, servers);
    pushServer.addRow(mockUserId, "https://push.example.test/1", null);
    await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
    await setLocaleCookie(page, "bn");
    await openPageAtWidth(page, remindersPath, 375);
    await expect(page.getByText(bengaliTexts.offText)).toBeVisible();
    await expect(page.getByText(bengaliTexts.unknownDevice)).toBeVisible();
    expect(await findAxeViolations(page)).toEqual([]);

    await getButton(page, bengaliTexts.turnOnButton).click();
    await expect(page.getByText(bengaliTexts.onText)).toBeVisible();
    await expect(getDevices(page, bengaliTexts.listTitle)).toHaveCount(2);
    await expectNoHorizontalScroll(page);
    expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
    expect(await findAxeViolations(page)).toEqual([]);
  });
}
