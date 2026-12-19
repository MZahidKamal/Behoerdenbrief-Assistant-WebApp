/**
 * E2E tests of the logout from the site header (SECURITY §4.2, MEMORY
 * D-234): a logout that throws shows the compact error alert under the
 * header, and that error does not come back after the next login.
 */
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { mockGetOwnAccount } from "@/tests/e2e/support/mock-api";
import {
  failFirstSessionRemoval,
  mockSupabaseLogout,
  mockSupabasePasswordLogin,
  mockUserEmail,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";

/** The Logout button of the site header. */
function getLogoutButton(page: Page) {
  return page.getByRole("button", { name: "Log out" });
}

/** The compact error alert of a failed logout. */
function getLogoutErrorAlert(page: Page) {
  return page
    .getByRole("alert")
    .filter({ hasText: "Logout failed. Please try again." });
}

/**
 * Open /dashboard logged in, with mocked services, where the first logout
 * throws because the session cannot be removed from the browser storage.
 *
 * @param page - The Playwright page.
 */
async function openDashboardWithFailingFirstLogout(page: Page): Promise<void> {
  await failFirstSessionRemoval(page);
  await startLoggedIn(page);
  await mockSupabaseLogout(page);
  await mockGetOwnAccount(page);
  await openHydratedPage(page, "/dashboard");
  await expect(getLogoutButton(page)).toBeVisible();
}

test("test_logout_error_alert_shows_under_header_when_logout_throws", async ({
  page,
}) => {
  await openDashboardWithFailingFirstLogout(page);

  await getLogoutButton(page).click();

  const logoutErrorAlert = getLogoutErrorAlert(page);
  await expect(logoutErrorAlert).toBeVisible();
  await expect(getLogoutButton(page)).toBeVisible();
  // Under the header and above the page title.
  const headerBox = await page.getByRole("banner").boundingBox();
  const alertBox = await logoutErrorAlert.boundingBox();
  const titleBox = await page.getByRole("heading", { level: 1 }).boundingBox();
  expect(alertBox?.y ?? 0).toBeGreaterThanOrEqual(
    (headerBox?.y ?? 0) + (headerBox?.height ?? 0),
  );
  expect(alertBox?.y ?? 0).toBeLessThan(titleBox?.y ?? 0);
});

test("test_no_old_logout_error_after_logout_and_login_again", async ({
  page,
}) => {
  await mockSupabasePasswordLogin(page);
  await openDashboardWithFailingFirstLogout(page);
  await getLogoutButton(page).click();
  await expect(getLogoutErrorAlert(page)).toBeVisible();
  await getLogoutButton(page).click();
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Email", { exact: true }).fill(mockUserEmail);
  await page
    .getByLabel("Password", { exact: true })
    .fill("invented-e2e-password");

  await page.getByRole("button", { name: "Log in" }).click();

  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(getLogoutButton(page)).toBeVisible();
  await expect(getLogoutErrorAlert(page)).toHaveCount(0);
});
