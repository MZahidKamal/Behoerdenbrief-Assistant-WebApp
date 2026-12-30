/**
 * Full-stack test of the way into the app: registration, the code from the
 * email, login, an own page and logout, against the real services. The whole
 * registration scenario comes with TASKS T-360.
 */
import { expect, test, type Locator, type Page } from "@playwright/test";

import { openHydratedPage } from "@/tests/e2e/support/page-helpers";
import { readVerificationCode } from "@/tests/full-stack/support/mailpit";
import { createTestUser } from "@/tests/full-stack/support/test-user";

/**
 * Find a field of the page that the user sees. Next.js keeps the page before
 * hidden in the document, and its fields can have the same label.
 *
 * @param page - The Playwright page.
 * @param label - The whole label.
 * @returns The visible field.
 */
function getVisibleField(page: Page, label: string): Locator {
  return page.getByLabel(label, { exact: true }).filter({ visible: true });
}

test("test_new_user_can_register_verify_log_in_and_log_out", async ({
  page,
  request,
}, testInfo) => {
  const testUser = createTestUser(testInfo);

  await test.step("register", async () => {
    await openHydratedPage(page, "/register");
    await getVisibleField(page, "Email").fill(testUser.email);
    await getVisibleField(page, "First name").fill(testUser.firstName);
    await getVisibleField(page, "Last name").fill(testUser.lastName);
    await getVisibleField(page, "Date of birth").fill(testUser.dateOfBirth);
    await getVisibleField(page, "Password").fill(testUser.password);
    await page.getByRole("checkbox", { name: /disclaimer/ }).check();
    await page.getByRole("checkbox", { name: /privacy terms/ }).check();
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL("/verify-code");
    await expect(page.getByText(testUser.email)).toBeVisible();
  });

  const correctCode = await readVerificationCode(request, testUser.email);

  await test.step("a wrong code is refused", async () => {
    const wrongCode = String((Number(correctCode) + 1) % 1_000_000);
    await getVisibleField(page, "Code").fill(wrongCode.padStart(6, "0"));
    await page.getByRole("button", { name: "Confirm email" }).click();
    await expect(
      page.getByText("The code is not correct or has expired."),
    ).toBeVisible();
  });

  await test.step("the code from the email works", async () => {
    await getVisibleField(page, "Code").fill(correctCode);
    await page.getByRole("button", { name: "Confirm email" }).click();
    await expect(page.getByText("Email confirmed")).toBeVisible();
  });

  await test.step("log in and see the own account", async () => {
    await page.getByRole("link", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/login/);
    await getVisibleField(page, "Email").fill(testUser.email);
    await getVisibleField(page, "Password").fill(testUser.password);
    await page.getByRole("button", { name: "Log in" }).click();
    // A new account has no address yet, so the app opens this page first.
    await expect(page).toHaveURL("/complete-profile");
    // The API reads the name from the database and decrypts it.
    await expect(
      page.getByText(`${testUser.firstName} ${testUser.lastName}`),
    ).toBeVisible();
  });

  await test.step("log out and lose the access", async () => {
    await page.getByRole("button", { name: "Log out" }).click();
    await expect(page).toHaveURL(/\/login/);
    await page.goto("/complete-profile");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("button", { name: "Log in" })).toBeVisible();
  });
});
