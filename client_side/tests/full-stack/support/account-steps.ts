/**
 * The steps from the registration to the logout that every full-stack test
 * needs (TASKS T-360, T-365). A step only fills in a page and sends it; the
 * test itself checks what comes next.
 */
import {
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
  type TestInfo,
} from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import {
  openHydratedPage,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { readVerificationCode } from "@/tests/full-stack/support/mailpit";
import type { TestUser } from "@/tests/full-stack/support/test-user";
import { removeGermanTags } from "@/tests/support/message-text";

/** All texts of one UI language. */
export type Messages = typeof englishMessages;

/**
 * Choose the UI language: Bengali on the phone, English elsewhere.
 *
 * @param testInfo - The running test; its project is the device.
 * @returns The language and its texts.
 */
export function chooseLanguage(testInfo: TestInfo): {
  locale: EndToEndLocale;
  messages: Messages;
} {
  return testInfo.project.name === "phone"
    ? { locale: "bn", messages: bengaliMessages }
    : { locale: "en", messages: englishMessages };
}

/**
 * Find a field of the page that the user sees. Next.js keeps the page before
 * hidden in the document, and its fields can have the same label.
 *
 * @param page - The Playwright page.
 * @param label - The whole label.
 * @returns The visible field.
 */
export function getVisibleField(page: Page, label: string): Locator {
  return page.getByLabel(label, { exact: true }).filter({ visible: true });
}

/**
 * Fill in the registration form and send it.
 *
 * @param page - The Playwright page. It opens the form itself.
 * @param messages - The texts of the UI language.
 * @param person - The person to register.
 */
export async function sendRegistration(
  page: Page,
  messages: Messages,
  person: TestUser,
): Promise<void> {
  const texts = messages.registration;
  await openHydratedPage(page, "/register");
  await getVisibleField(page, texts.emailLabel).fill(person.email);
  await getVisibleField(page, texts.firstNameLabel).fill(person.firstName);
  await getVisibleField(page, texts.lastNameLabel).fill(person.lastName);
  await getVisibleField(page, texts.dateOfBirthLabel).fill(person.dateOfBirth);
  await getVisibleField(page, texts.passwordLabel).fill(person.password);
  for (const name of [
    texts.disclaimerConsentLabel,
    texts.privacyConsentLabel,
  ]) {
    await page.getByRole("checkbox", { name }).check();
  }
  await page.getByRole("button", { name: texts.submit, exact: true }).click();
}

/**
 * Fill in the code of the email and send it.
 *
 * @param page - The page after the registration.
 * @param messages - The texts of the UI language.
 * @param code - The code to send.
 */
export async function sendVerificationCode(
  page: Page,
  messages: Messages,
  code: string,
): Promise<void> {
  const texts = messages.verificationCode;
  await getVisibleField(page, texts.codeLabel).fill(code);
  await page.getByRole("button", { name: texts.submit }).click();
}

/**
 * Fill in the open login form and send it.
 *
 * @param page - The login page.
 * @param messages - The texts of the UI language.
 * @param person - The registered person.
 */
export async function sendLogin(
  page: Page,
  messages: Messages,
  person: TestUser,
): Promise<void> {
  const texts = messages.login;
  await getVisibleField(page, texts.emailLabel).fill(person.email);
  await getVisibleField(page, texts.passwordLabel).fill(person.password);
  await page.getByRole("button", { name: texts.submit }).click();
}

/**
 * Fill in an invented address and send it.
 *
 * @param page - The page that asks a new account for its address.
 * @param messages - The texts of the UI language.
 */
export async function sendAddress(
  page: Page,
  messages: Messages,
): Promise<void> {
  const texts = messages.completeProfile;
  for (const [label, value] of [
    [texts.addressLineLabel, "Erfundene Straße 1"],
    [texts.postalCodeLabel, "60311"],
    [texts.cityLabel, "Frankfurt am Main"],
  ]) {
    await getVisibleField(page, removeGermanTags(label)).fill(value);
  }
  await page.getByRole("button", { name: texts.submit }).click();
}

/**
 * Log out and wait for the login page.
 *
 * @param page - A page of a logged-in user.
 * @param messages - The texts of the UI language.
 */
export async function logOut(page: Page, messages: Messages): Promise<void> {
  await page.getByRole("button", { name: messages.logout.button }).click();
  await expect(page).toHaveURL(/\/login/);
}

/**
 * Register a new person and log in, up to the dashboard. For tests that need
 * an account but do not test the registration.
 *
 * @param page - The Playwright page.
 * @param request - The client for Mailpit.
 * @param messages - The texts of the UI language.
 * @param person - The new person.
 */
export async function registerAndLogIn(
  page: Page,
  request: APIRequestContext,
  messages: Messages,
  person: TestUser,
): Promise<void> {
  await sendRegistration(page, messages, person);
  await expect(page).toHaveURL("/verify-code");
  const code = await readVerificationCode(request, person.email);
  await sendVerificationCode(page, messages, code);
  await page
    .getByRole("link", { name: messages.verificationCode.loginLink })
    .click();
  await expect(page).toHaveURL(/\/login/);
  await sendLogin(page, messages, person);
  await expect(page).toHaveURL("/complete-profile");
  await sendAddress(page, messages);
  await expect(page).toHaveURL("/dashboard");
}
