/**
 * axe checks of the logged-out site header and the login page against
 * WCAG 2.2 AA (UI_DESIGN §12): the page in both UI languages, the open
 * language menu, and the shown error summary.
 */
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";

import {
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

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

for (const locale of endToEndLocales) {
  test(`test_error_summary_links_are_at_least_24px_high_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openHydratedPage(page, "/login");
    await page.locator("button[type='submit']").click();
    const summaryLinks = page.locator("[role='alert'] li > a");
    await expect(summaryLinks).toHaveCount(2);

    const linkHeights = await summaryLinks.evaluateAll((linkElements) =>
      linkElements.map(
        (linkElement) => linkElement.getBoundingClientRect().height,
      ),
    );

    // The 24px target size of WCAG 2.2 AA for each link (MEMORY D-298).
    for (const linkHeight of linkHeights) {
      expect(linkHeight).toBeGreaterThanOrEqual(24);
    }
  });
}
