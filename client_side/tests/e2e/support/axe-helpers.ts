import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

import { waitForAnimationsToEnd } from "@/tests/e2e/support/animation-helpers";

// The axe rule tags of WCAG 2.0, 2.1 and 2.2, levels A and AA.
const wcagLevelAaTags = [
  "wcag2a",
  "wcag2aa",
  "wcag21a",
  "wcag21aa",
  "wcag22aa",
];

/**
 * Run axe on the page as it is now, against WCAG 2.2 AA (UI_DESIGN §12).
 * After a client redirect the page title can come a moment later than the
 * content, so the check waits for a non-empty title first (MEMORY K-74).
 * It also waits until nothing moves any more, because axe would measure the
 * pale colours of a menu that still fades in (MEMORY K-104).
 *
 * @param page - The Playwright page.
 * @returns The rules that the page breaks.
 */
export async function findAxeViolations(page: Page) {
  await expect(page).toHaveTitle(/\S/);
  await waitForAnimationsToEnd(page.locator("html"));
  const axeResults = await new AxeBuilder({ page })
    .withTags(wcagLevelAaTags)
    .analyze();
  return axeResults.violations;
}
