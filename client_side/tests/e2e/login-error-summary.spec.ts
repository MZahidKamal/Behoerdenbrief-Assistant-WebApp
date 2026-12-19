/**
 * E2E tests of the error summary on the login page (SCREENS S-03,
 * UI_DESIGN §11): after a failed submit it takes the focus, and each of
 * its links moves the focus to its field.
 */
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";

import { openHydratedPage } from "@/tests/e2e/support/page-helpers";

// Each field of the login form, with its label and input id.
const loginFields = [
  { fieldName: "email", fieldLabel: "Email", fieldId: "login-email" },
  { fieldName: "password", fieldLabel: "Password", fieldId: "login-password" },
];

/** The error summary of the login form. */
function getErrorSummary(page: Page) {
  return page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
}

test("test_empty_submit_moves_focus_to_error_summary", async ({ page }) => {
  await openHydratedPage(page, "/login");

  await page.getByRole("button", { name: "Log in" }).click();

  const errorSummary = getErrorSummary(page);
  await expect(errorSummary).toBeFocused();
  await expect(errorSummary.getByRole("link")).toHaveCount(loginFields.length);
});

for (const { fieldName, fieldLabel, fieldId } of loginFields) {
  test(`test_error_summary_link_moves_focus_to_${fieldName}_field`, async ({
    page,
  }) => {
    await openHydratedPage(page, "/login");
    await page.getByRole("button", { name: "Log in" }).click();
    const summaryLink = getErrorSummary(page).getByRole("link", {
      name: new RegExp(`^${fieldLabel}: `),
    });
    await expect(summaryLink).toHaveAttribute("href", `#${fieldId}`);

    await summaryLink.press("Enter");

    await expect(page.locator(`#${fieldId}`)).toBeFocused();
  });
}
