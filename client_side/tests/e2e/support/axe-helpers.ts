import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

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
 *
 * @param page - The Playwright page.
 * @returns The rules that the page breaks.
 */
export async function findAxeViolations(page: Page) {
  const axeResults = await new AxeBuilder({ page })
    .withTags(wcagLevelAaTags)
    .analyze();
  return axeResults.violations;
}
