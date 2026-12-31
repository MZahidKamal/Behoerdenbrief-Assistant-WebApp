/**
 * Full-stack test of scenario 8 (ARCHITECTURE §9.3, TASKS T-365) against the
 * real services: the reminder settings and push on a device, seen from two
 * browsers of the same user. Only the push functions of the browser are fake,
 * so no push service is needed. The phone runs in the Bengali UI, tablet and
 * desktop in English.
 */
import {
  expect,
  test,
  type BrowserContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { createTranslator } from "next-intl";

import {
  openHydratedPage,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";
import {
  installFakePush,
  readBrowserAddress,
  takeBrowserSteps,
} from "@/tests/e2e/support/push-devices";
import {
  chooseLanguage,
  logOut,
  registerAndLogIn,
  sendLogin,
} from "@/tests/full-stack/support/account-steps";
import { countPushDevices } from "@/tests/full-stack/support/stack-script";
import { createTestUser } from "@/tests/full-stack/support/test-user";

const remindersPath = "/notifications";

/**
 * Remember every request of a browser that leaves this computer.
 *
 * @param context - The browser.
 * @param outsideRequests - Gets the origin of each such request.
 */
function watchOutsideRequests(
  context: BrowserContext,
  outsideRequests: string[],
): void {
  context.on("request", (request) => {
    const { protocol, hostname, origin } = new URL(request.url());
    if (protocol.startsWith("http") && hostname !== "127.0.0.1") {
      outsideRequests.push(origin);
    }
  });
}

test("test_reminder_settings_and_push_work_in_two_browsers", async ({
  page,
  browser,
  request,
}, testInfo) => {
  const { locale, messages } = chooseLanguage(testInfo);
  const { pushDevices, reminderSettings } = messages;
  const translateReminders = createTranslator({
    locale,
    messages,
    namespace: "reminderSettings",
  });
  const testUser = createTestUser(testInfo);

  // Another browser of the same user, as on another device.
  const otherContext = await browser.newContext();
  const otherPage = await otherContext.newPage();
  const outsideRequests: string[] = [];
  for (const browserPage of [page, otherPage]) {
    watchOutsideRequests(browserPage.context(), outsideRequests);
    await installFakePush(browserPage);
    await setLocaleCookie(browserPage, locale);
  }

  /** Give a checkbox of the settings. */
  function getCheckbox(browserPage: Page, name: string): Locator {
    return browserPage.getByRole("checkbox", { name, exact: true });
  }

  /** Give the checkbox of a day before the deadline. */
  function getDay(browserPage: Page, count: number): Locator {
    return getCheckbox(browserPage, translateReminders("dayLabel", { count }));
  }

  /** Give the devices of the list; the page has other lists too. */
  function getDevices(browserPage: Page): Locator {
    return browserPage
      .getByRole("list", { name: pushDevices.listTitle, exact: true })
      .getByRole("listitem");
  }

  /** Open the page again and check the settings that this test has saved. */
  async function expectSavedSettings(
    browserPage: Page,
    isPushEnabled: boolean,
  ): Promise<void> {
    await openHydratedPage(browserPage, remindersPath);
    const { emailLabel, otherDaysLabel, pushLabel } = reminderSettings;
    await expect(getCheckbox(browserPage, emailLabel)).not.toBeChecked();
    await expect(getCheckbox(browserPage, pushLabel)).toBeChecked({
      checked: isPushEnabled,
    });
    await expect(getDay(browserPage, 7)).not.toBeChecked();
    await expect(getDay(browserPage, 3)).toBeChecked();
    await expect(getDay(browserPage, 1)).toBeChecked();
    await expect(
      browserPage.getByLabel(otherDaysLabel, { exact: true }),
    ).toHaveValue("30, 14");
  }

  /** Check that no device is left, on both pages and in the database. */
  async function expectNoDevice(): Promise<void> {
    await expect.poll(() => countPushDevices(testUser.email)).toBe(0);
    await openHydratedPage(otherPage, remindersPath);
    await expect(otherPage.getByText(pushDevices.emptyText)).toBeVisible();
  }

  /** Turn push on with the button and wait until every step is done. */
  async function turnOn(): Promise<void> {
    await page
      .getByRole("button", { name: pushDevices.turnOnButton, exact: true })
      .click();
    await expect(page.getByText(pushDevices.onText)).toBeVisible();
    await expect(getDevices(page)).toHaveCount(1);
    await expect(getDevices(page)).toContainText(pushDevices.currentDevice);
    // The switch of the account comes last.
    await expect(
      page.getByRole("button", { name: pushDevices.turnOffButton, exact: true }),
    ).not.toHaveAttribute("aria-busy");
    expect(countPushDevices(testUser.email)).toBe(1);
  }

  await test.step("a new user is not asked for the permission", async () => {
    await registerAndLogIn(page, request, messages, testUser);
    await openHydratedPage(page, remindersPath);
    await expect(page.getByText(pushDevices.offText)).toBeVisible();
    await expect(page.getByText(pushDevices.emptyText)).toBeVisible();
    // The values of a new account (PRD N-03).
    await expect(getCheckbox(page, reminderSettings.emailLabel)).toBeChecked();
    await expect(getDay(page, 7)).toBeChecked();
    expect(await takeBrowserSteps(page)).toEqual([]);
  });

  await test.step("changed settings stay, also in the other browser", async () => {
    await getCheckbox(page, reminderSettings.emailLabel).uncheck();
    await getDay(page, 7).uncheck();
    await page
      .getByLabel(reminderSettings.otherDaysLabel, { exact: true })
      .fill("14 30");
    await page
      .getByRole("button", { name: reminderSettings.saveButton, exact: true })
      .click();
    await expect(page.getByText(reminderSettings.savedText)).toBeVisible();
    await expectSavedSettings(page, false);

    await openHydratedPage(otherPage, "/login");
    await sendLogin(otherPage, messages, testUser);
    await expect(otherPage).toHaveURL("/dashboard");
    await expectSavedSettings(otherPage, false);
    // Neither saving nor loading has asked for the permission.
    expect(await takeBrowserSteps(page)).toEqual([]);
    expect(await takeBrowserSteps(otherPage)).toEqual([]);
  });

  await test.step("only the click asks, and it asks once", async () => {
    await turnOn();
    expect(await takeBrowserSteps(page)).toEqual(["ask", "subscribe"]);
    // The other browser shows the device, but push is still off there. The
    // click has turned on only the push switch of the account.
    await expectSavedSettings(otherPage, true);
    await expect(getDevices(otherPage)).toHaveCount(1);
    await expect(getDevices(otherPage)).not.toContainText(
      pushDevices.currentDevice,
    );
    await expect(otherPage.getByText(pushDevices.offText)).toBeVisible();
    expect(await takeBrowserSteps(otherPage)).toEqual([]);
  });

  await test.step("turning off removes the device everywhere", async () => {
    await page
      .getByRole("button", { name: pushDevices.turnOffButton, exact: true })
      .click();
    await expect(page.getByText(pushDevices.offText)).toBeVisible();
    await expect(page.getByText(pushDevices.emptyText)).toBeVisible();
    expect(await readBrowserAddress(page)).toBeNull();
    expect(await takeBrowserSteps(page)).toEqual(["unsubscribe"]);
    await expectNoDevice();
  });

  await test.step("a logout removes the device too", async () => {
    await turnOn();
    // The browser remembers the first answer.
    expect(await takeBrowserSteps(page)).toEqual(["subscribe"]);
    await logOut(page, messages);
    // Both sides forget the device at once (MEMORY D-379). The other browser
    // keeps its own login.
    await expectNoDevice();
    await expect.poll(() => readBrowserAddress(page)).toBeNull();
    await expect
      .poll(() => page.evaluate(() => localStorage.getItem("push-device")))
      .toBeNull();
    expect(await takeBrowserSteps(page)).toEqual(["unsubscribe"]);
  });

  await otherContext.close();
  expect(outsideRequests).toEqual([]);
});
