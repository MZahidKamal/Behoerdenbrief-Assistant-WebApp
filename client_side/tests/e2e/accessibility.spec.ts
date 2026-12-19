/**
 * axe checks of the logged-out site header and the login page against
 * WCAG 2.2 AA (UI_DESIGN §12): the page in both UI languages, the open
 * language menu, and the shown error summary.
 */
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";

import {
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

// The axe rule tags of WCAG 2.0, 2.1 and 2.2, levels A and AA.
const wcagLevelAaTags = [
  "wcag2a",
  "wcag2aa",
  "wcag21a",
  "wcag21aa",
  "wcag22aa",
];

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

/**
 * Run axe on the page as it is now.
 *
 * @param page - The Playwright page.
 * @returns The rules that the page breaks.
 */
async function findAxeViolations(page: Page) {
  const axeResults = await new AxeBuilder({ page })
    .withTags(wcagLevelAaTags)
    .analyze();
  return axeResults.violations;
}

for (const locale of endToEndLocales) {
  test(`test_login_page_has_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openHydratedPage(page, "/login");

    const axeViolations = await findAxeViolations(page);

    expect(axeViolations).toEqual([]);
  });
}

test("test_open_language_menu_has_no_axe_violations", async ({ page }) => {
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Language: EN" }).click();
  await expect(page.getByRole("menu")).toBeVisible();

  const axeViolations = await findAxeViolations(page);

  expect(axeViolations).toEqual([]);
});

test("test_shown_error_summary_has_no_axe_violations", async ({ page }) => {
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Log in" }).click();
  const errorSummary = page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
  await expect(errorSummary).toBeFocused();

  const axeViolations = await findAxeViolations(page);

  expect(axeViolations).toEqual([]);
});
