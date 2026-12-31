/**
 * Full-stack test of scenario 1 (ARCHITECTURE §9.3, TASKS T-360) against the
 * real services: registration, the same person again, the code from the
 * email, login, the address, the free trial and logout. The phone runs in the
 * Bengali UI, tablet and desktop in English.
 */
import { expect, test, type Page } from "@playwright/test";

import { setLocaleCookie } from "@/tests/e2e/support/page-helpers";
import {
  chooseLanguage,
  getVisibleField,
  logOut,
  sendAddress,
  sendLogin,
  sendRegistration,
  sendVerificationCode,
} from "@/tests/full-stack/support/account-steps";
import {
  findEmails,
  readVerificationCode,
} from "@/tests/full-stack/support/mailpit";
import { countAccounts, readTrialDays } from "@/tests/full-stack/support/stack-script";
import {
  createTestUser,
  writeNameDifferently,
} from "@/tests/full-stack/support/test-user";
import { getPossibleTrialEndDates } from "@/tests/full-stack/support/trial-end";

/**
 * Count the fields of the whole document, hidden ones too, that hold a secret
 * (MEMORY K-136). It gives only a number, so no report shows the secret.
 *
 * @param page - The Playwright page.
 * @param secret - The typed secret.
 * @returns The number of fields.
 */
async function countFieldsWithSecret(
  page: Page,
  secret: string,
): Promise<number> {
  return page.evaluate(
    (searchedText) =>
      [...document.querySelectorAll("input, textarea")].filter((field) =>
        (field as HTMLInputElement | HTMLTextAreaElement).value.includes(
          searchedText,
        ),
      ).length,
    secret,
  );
}

test("test_new_person_registers_once_and_the_free_trial_starts", async ({
  page,
  browser,
  request,
}, testInfo) => {
  const { locale, messages } = chooseLanguage(testInfo);
  const { login, profileCompletedMessage, verificationCode } = messages;
  const testUser = createTestUser(testInfo);
  // The same person, with another email and another spelling of the name.
  const samePerson = {
    ...createTestUser(testInfo),
    ...writeNameDifferently(testUser),
  };
  await setLocaleCookie(page, locale);

  /** Check that the refused registration has left nothing. */
  async function expectNoTraceOfSamePerson(): Promise<void> {
    expect(countAccounts(samePerson.email)).toEqual({ users: 0, logins: 0 });
    expect(await findEmails(request, samePerson.email)).toHaveLength(0);
  }

  await test.step("register", async () => {
    await sendRegistration(page, messages, testUser);
    await expect(page).toHaveURL("/verify-code");
    await expect(page.getByText(testUser.email)).toBeVisible();
    expect(await countFieldsWithSecret(page, testUser.password)).toBe(0);
  });

  await test.step("the browser goes back to an empty password", async () => {
    await page.goBack();
    const { emailLabel, passwordLabel } = messages.registration;
    await expect(getVisibleField(page, emailLabel)).toHaveValue(testUser.email);
    await expect(getVisibleField(page, passwordLabel)).toHaveValue("");
    await expect(page.locator("[aria-invalid=true]")).toHaveCount(0);
    await page.goForward();
    await expect(page.getByText(testUser.email)).toBeVisible();
  });

  await test.step("the same person cannot register again", async () => {
    // Another browser, as on another device.
    const otherContext = await browser.newContext();
    const otherPage = await otherContext.newPage();
    await setLocaleCookie(otherPage, locale);
    await sendRegistration(otherPage, messages, samePerson);
    const { possibleExistingAccountTitle, possibleExistingAccountText } =
      messages.registration;
    await expect(otherPage.getByText(possibleExistingAccountTitle)).toBeVisible();
    await expect(otherPage.getByText(possibleExistingAccountText)).toBeVisible();
    await expect(otherPage).toHaveURL("/register");
    await otherContext.close();
    // The first registration shows that the counts can find something.
    expect(countAccounts(testUser.email)).toEqual({ users: 1, logins: 1 });
    await expectNoTraceOfSamePerson();
  });

  const correctCode = await readVerificationCode(request, testUser.email);

  await test.step("a wrong code is refused", async () => {
    const wrongCode = String((Number(correctCode) + 1) % 1_000_000);
    await sendVerificationCode(page, messages, wrongCode.padStart(6, "0"));
    await expect(
      page.getByText(messages.errors.invalid_verification_code),
    ).toBeVisible();
  });

  await test.step("the code from the email works", async () => {
    await sendVerificationCode(page, messages, correctCode);
    await expect(page.getByText(verificationCode.successTitle)).toBeVisible();
  });

  await test.step("log in and see the own account", async () => {
    await page.getByRole("link", { name: verificationCode.loginLink }).click();
    await expect(page).toHaveURL(/\/login/);
    await sendLogin(page, messages, testUser);
    // A new account has no address yet, so the app opens this page first.
    await expect(page).toHaveURL("/complete-profile");
    // The API reads the name from the database and decrypts it.
    await expect(
      page.getByText(`${testUser.firstName} ${testUser.lastName}`),
    ).toBeVisible();
    expect(await countFieldsWithSecret(page, testUser.password)).toBe(0);
  });

  await test.step("the saved address starts the free trial", async () => {
    const trialDays = readTrialDays();
    const startedAfter = new Date();
    await sendAddress(page, messages);
    await expect(page).toHaveURL("/dashboard");
    await expect(
      page.getByText(profileCompletedMessage.trialStartedTitle),
    ).toBeVisible();
    // The date has only digits and points, so the rest of the text is exact.
    const [textBefore, textAfter] =
      profileCompletedMessage.trialEndText.split("{date}");
    const possibleTexts = getPossibleTrialEndDates(
      startedAfter,
      new Date(),
      trialDays ?? 0,
    ).map((date) => `${textBefore}${date}${textAfter}`);
    const shownText = await page
      .getByText(textBefore.trim())
      .filter({ visible: true })
      .innerText();
    expect(possibleTexts).toContain(shownText);
  });

  await test.step("log out and lose the access", async () => {
    await logOut(page, messages);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("button", { name: login.submit })).toBeVisible();
    // Once more at the end: an email could have come late.
    await expectNoTraceOfSamePerson();
  });
});
