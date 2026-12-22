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

// The day of every screenshot, so the year in the site footer is always
// 2026 (MEMORY D-316 Q5). It lies in the past on purpose: the mocked
// session expires one hour after the real time (buildMockSupabaseSession),
// so for this browser clock it never expires.
const screenshotTime = new Date("2026-06-15T10:00:00Z");

/**
 * Stop the browser clock at a fixed day, before the first page load, so no
 * date moves and no baseline depends on the day of the run.
 *
 * @param page - The Playwright page.
 */
export async function stopBrowserClock(page: Page): Promise<void> {
  await page.clock.setFixedTime(screenshotTime);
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
