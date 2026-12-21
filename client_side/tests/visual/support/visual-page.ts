import type { Locator, Page } from "@playwright/test";

import { expect } from "@/tests/e2e/support/end-to-end-test";
import type { EndToEndLocale } from "@/tests/e2e/support/page-helpers";

/**
 * Set the language cookie NEXT_LOCALE before a page opens, as
 * setLocaleCookie (tests/e2e/support/page-helpers.ts) does, with the
 * domain taken from the base URL of the visual config.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language to set.
 * @param baseUrl - The base URL of the tests.
 */
export async function setVisualLocaleCookie(
  page: Page,
  locale: EndToEndLocale,
  baseUrl: string,
): Promise<void> {
  await page.context().addCookies([
    {
      name: "NEXT_LOCALE",
      value: locale,
      domain: new URL(baseUrl).hostname,
      path: "/",
    },
  ]);
}

/**
 * Stop the browser clock at the time the test starts, before the first
 * page load, so no date moves during the screenshots. It is not a fixed
 * date: the mocked session expires one hour after the real time
 * (buildMockSupabaseSession), and no built page shows the date.
 *
 * @param page - The Playwright page.
 */
export async function stopBrowserClock(page: Page): Promise<void> {
  await page.clock.setFixedTime(new Date());
}

/**
 * Wait until the page shows its ready element, every web font is loaded
 * and, unless a request is held on purpose, no request is running.
 *
 * @param page - The Playwright page.
 * @param readyElement - The element that shows the state is complete.
 * @param waitForIdleNetwork - False when a test holds a request.
 */
export async function waitForStablePage(
  page: Page,
  readyElement: Locator,
  waitForIdleNetwork: boolean,
): Promise<void> {
  await expect(readyElement).toBeVisible();
  if (waitForIdleNetwork) {
    await page.waitForLoadState("networkidle");
  }
  const fontStatus = await page.evaluate(async () => {
    await document.fonts.ready;
    return document.fonts.status;
  });
  expect(fontStatus).toBe("loaded");
}
