/**
 * E2E tests of the optional 2FA for users (T-108; SCREENS S-03, S-13;
 * SECURITY §4.1; MEMORY D-292): the code step of the login and its
 * Cancel, the setup with the QR code and its Cancel, turning 2FA off, and
 * the password change of a user with 2FA, each in both UI languages and
 * with axe on every new screen. T-432 adds the code step of the password
 * reset and the way to the login after a `403 mfa_required` (SCREENS S-06;
 * MEMORY D-211). Supabase Auth and the API are mocked; the API mocks refuse
 * a session at `aal1` of a user with 2FA, like the server.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import { openProfilePageWithTwoFactorState } from "@/tests/e2e/support/logged-in-page";
import {
  mockChangeOwnAccount,
  mockChangeOwnPassword,
  mockChangeOwnPasswordError,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  mockSupabaseLogout,
  mockSupabaseMfa,
  mockSupabasePasswordLogin,
  mockSupabaseRecoveryLinkCheck,
  mockTotpCode,
  mockTotpSecret,
  mockUserEmail,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const testPassword = "invented-e2e-passphrase";
const newPassword = "invented-e2e-new-passphrase";
const wrongCode = "000000";

// The first name in the personal data form of the profile page.
const firstNameSelector = "#personal-data-first-name";

// The localStorage key of the session (see mock-supabase-auth.ts).
const supabaseSessionStorageKey = "sb-127-auth-token";

/**
 * Read the `aal` claim of a token in the JWT form.
 *
 * @param accessToken - The token.
 * @returns The claim.
 */
function readAssuranceLevel(accessToken: string): unknown {
  const payloadPart = accessToken.split(".")[1] ?? "";
  const payload = JSON.parse(Buffer.from(payloadPart, "base64url").toString());
  return (payload as { aal?: unknown }).aal;
}

/**
 * Read the `aal` claim of the session that auth-js stored in the tab.
 *
 * @param page - The Playwright page.
 * @returns The claim.
 */
async function readStoredAssuranceLevel(page: Page): Promise<unknown> {
  const storedSession = await page.evaluate(
    (storageKey) => window.localStorage.getItem(storageKey),
    supabaseSessionStorageKey,
  );
  const { access_token: accessToken } = JSON.parse(storedSession ?? "{}") as {
    access_token: string;
  };
  return readAssuranceLevel(accessToken);
}

/**
 * Expect no axe violations on the page as it is now.
 *
 * @param page - The Playwright page.
 */
async function expectNoAxeViolations(page: Page): Promise<void> {
  expect(await findAxeViolations(page)).toEqual([]);
}

/**
 * Open the login page of a user with 2FA and send the password.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The state of the MFA mock.
 */
async function sendPasswordOfTwoFactorUser(page: Page, locale: EndToEndLocale) {
  const verifiedFactors = [buildMockTotpFactor("verified")];
  const mfaState = await mockSupabaseMfa(page, verifiedFactors);
  await mockSupabasePasswordLogin(page, { factors: verifiedFactors });
  await mockGetOwnAccount(page);
  await setLocaleCookie(page, locale);
  await openHydratedPage(page, "/login");
  await page.locator("#login-email").fill(mockUserEmail);
  await page.locator("#login-password").fill(testPassword);
  await page.locator("#login-password").press("Enter");
  return mfaState;
}

/**
 * Open the reset link of a user with 2FA on a phone width. The link gives
 * a session at level `aal1`.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The state of the MFA mock.
 */
async function openResetLinkOfTwoFactorUser(page: Page, locale: EndToEndLocale) {
  const verifiedFactors = [buildMockTotpFactor("verified")];
  const mfaState = await mockSupabaseMfa(page, verifiedFactors);
  await mockSupabaseRecoveryLinkCheck(page, { factors: verifiedFactors });
  await setLocaleCookie(page, locale);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/reset-password?token_hash=invented-token-hash&type=recovery");
  return mfaState;
}

for (const locale of endToEndLocales) {
  const loginTexts = messagesByLocale[locale].login;
  const profileTexts = messagesByLocale[locale].profile;
  const fieldErrorTexts = messagesByLocale[locale].fieldErrors;

  test(`test_login_2fa_code_step_wrong_then_good_code_in_${locale}`, async ({
    page,
  }) => {
    const mfaState = await sendPasswordOfTwoFactorUser(page, locale);

    const codeField = page.locator("#login-second-factor-code");
    await expect(
      page.getByRole("heading", { level: 1, name: loginTexts.secondFactorTitle }),
    ).toBeVisible();
    await expect(codeField).toBeFocused();
    await expectNoAxeViolations(page);

    await codeField.fill(wrongCode);
    await codeField.press("Enter");
    await expect(page.locator("#login-second-factor-code-error")).toHaveText(
      fieldErrorTexts.second_factor_code_wrong,
    );
    await expectNoAxeViolations(page);

    await codeField.fill(mockTotpCode);
    await codeField.press("Enter");
    await expect(page).toHaveURL(/\/dashboard$/);
    expect(mfaState.checkedCodes).toEqual([wrongCode, mockTotpCode]);
    expect(await readStoredAssuranceLevel(page)).toBe("aal2");
  });

  test(`test_login_2fa_cancel_shows_password_form_in_${locale}`, async ({
    page,
  }) => {
    await mockSupabaseLogout(page);
    await sendPasswordOfTwoFactorUser(page, locale);
    await expect(page.locator("#login-second-factor-code")).toBeVisible();

    await page.getByRole("button", { name: loginTexts.secondFactorCancel }).click();

    await expect(page.locator("#login-email")).toBeVisible();
    await expect(page.locator("#login-second-factor-code")).toHaveCount(0);
    expect(
      await page.evaluate(
        (storageKey) => window.localStorage.getItem(storageKey),
        supabaseSessionStorageKey,
      ),
    ).toBeNull();
  });

  test(`test_profile_2fa_setup_with_qr_code_turns_on_in_${locale}`, async ({
    page,
  }) => {
    const mfaState = await openProfilePageWithTwoFactorState(page, locale, false);
    await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();

    await page
      .getByRole("button", { name: profileTexts.turnOnTwoFactorButton })
      .click();

    const qrCodeImage = page.getByAltText(profileTexts.twoFactorQrCodeAlt);
    await expect(qrCodeImage).toBeVisible();
    // A loaded image has a width; a broken `data:` URL loads nothing.
    await expect
      .poll(() => qrCodeImage.evaluate((image: HTMLImageElement) => image.naturalWidth))
      .toBeGreaterThan(0);
    await expect(page.locator("#two-factor-setup-key")).toHaveValue(
      mockTotpSecret,
    );
    await expect(page.locator("#two-factor-setup-code")).toBeFocused();
    await expectNoAxeViolations(page);

    await page.locator("#two-factor-setup-code").fill(mockTotpCode);
    await page.locator("#two-factor-setup-code").press("Enter");

    await expect(page.getByText(profileTexts.twoFactorTurnedOnText)).toBeVisible();
    await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();
    expect(mfaState.factors.map((factor) => factor.status)).toEqual(["verified"]);
    await expectNoAxeViolations(page);
  });

  test(`test_profile_2fa_cancel_setup_removes_new_factor_in_${locale}`, async ({
    page,
  }) => {
    const mfaState = await openProfilePageWithTwoFactorState(page, locale, false);
    await page
      .getByRole("button", { name: profileTexts.turnOnTwoFactorButton })
      .click();
    await expect(page.locator("#two-factor-setup-code")).toBeVisible();

    await page.getByRole("button", { name: profileTexts.cancelButton }).click();

    await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
    await expect.poll(() => mfaState.factors).toEqual([]);
  });

  test(`test_profile_2fa_turn_off_with_code_in_${locale}`, async ({ page }) => {
    const mfaState = await openProfilePageWithTwoFactorState(page, locale, true);
    await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();

    await page
      .getByRole("button", { name: profileTexts.turnOffTwoFactorButton })
      .click();
    await expect(page.locator("#two-factor-turn-off-code")).toBeFocused();
    await expectNoAxeViolations(page);

    await page.locator("#two-factor-turn-off-code").fill(mockTotpCode);
    await page.locator("#two-factor-turn-off-code").press("Enter");

    await expect(page.getByText(profileTexts.twoFactorTurnedOffText)).toBeVisible();
    await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
    expect(mfaState.factors).toEqual([]);
    expect(mfaState.checkedCodes).toEqual([mockTotpCode]);
  });

  test(`test_profile_password_change_with_2fa_uses_aal2_in_${locale}`, async ({
    page,
  }) => {
    const verifiedFactors = [buildMockTotpFactor("verified")];
    await mockSupabasePasswordLogin(page, { factors: verifiedFactors });
    const authorizationHeaders = await mockChangeOwnPassword(page);
    const mfaState = await openProfilePageWithTwoFactorState(page, locale, true);
    await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();

    await page
      .getByRole("button", { name: profileTexts.changePasswordButton })
      .click();
    const codeField = page.locator("#password-change-second-factor-code");
    await expect(codeField).toBeVisible();
    await expectNoAxeViolations(page);
    await page.locator("#password-change-current-password").fill(testPassword);
    await page.locator("#password-change-new-password").fill(newPassword);
    await page.locator("#password-change-new-password-repeat").fill(newPassword);
    await codeField.fill(mockTotpCode);
    await codeField.press("Enter");

    await expect(page.getByText(profileTexts.passwordChangedText)).toBeVisible();
    await expect(page).toHaveURL(/\/profile$/);
    expect(mfaState.checkedCodes).toEqual([mockTotpCode]);
    expect(authorizationHeaders).toHaveLength(1);
    const sentToken = (authorizationHeaders[0] ?? "").replace("Bearer ", "");
    expect(readAssuranceLevel(sentToken)).toBe("aal2");
    // The tab keeps the session of the 2FA check, not one at aal1.
    expect(await readStoredAssuranceLevel(page)).toBe("aal2");
  });

  test(`test_reset_2fa_wrong_then_good_code_sets_password_in_${locale}`, async ({
    page,
  }) => {
    await mockSupabaseLogout(page);
    const authorizationHeaders = await mockChangeOwnPassword(page);
    const mfaState = await openResetLinkOfTwoFactorUser(page, locale);

    const codeField = page.locator("#login-second-factor-code");
    await expect(
      page.getByRole("heading", { level: 1, name: loginTexts.secondFactorTitle }),
    ).toBeVisible();
    await expect(codeField).toBeFocused();
    await expect(page.locator("#new-password")).toHaveCount(0);
    await expectNoHorizontalScroll(page);
    await expectNoAxeViolations(page);

    await codeField.fill(wrongCode);
    await codeField.press("Enter");
    await expect(page.locator("#login-second-factor-code-error")).toHaveText(
      fieldErrorTexts.second_factor_code_wrong,
    );
    await expect(page.locator("#new-password")).toHaveCount(0);
    await expectNoAxeViolations(page);

    await codeField.fill(mockTotpCode);
    await codeField.press("Enter");
    await expect(page.locator("#new-password")).toBeFocused();
    await expectNoAxeViolations(page);

    await page.locator("#new-password").fill(newPassword);
    await page.locator("#new-password-repeat").fill(newPassword);
    await page.locator("#new-password-repeat").press("Enter");
    await expect(page).toHaveURL(/\/login\?reason=password_changed$/);
    expect(mfaState.checkedCodes).toEqual([wrongCode, mockTotpCode]);
    expect(authorizationHeaders).toHaveLength(1);
    const sentToken = (authorizationHeaders[0] ?? "").replace("Bearer ", "");
    expect(readAssuranceLevel(sentToken)).toBe("aal2");
  });

  test(`test_2fa_turned_on_elsewhere_leads_to_login_with_code_in_${locale}`, async ({
    page,
  }) => {
    // This browser still has the login from before the 2FA setup.
    const verifiedFactors = [buildMockTotpFactor("verified")];
    await mockSupabaseLogout(page);
    await startLoggedIn(page);
    await mockSupabaseMfa(page, verifiedFactors);
    await mockSupabasePasswordLogin(page, { factors: verifiedFactors });
    await mockGetOwnAccount(page);
    await setLocaleCookie(page, locale);
    await page.goto("/profile");

    await expect(page).toHaveURL(/\/login\?next=%2Fprofile&reason=session_ended$/);
    await expect(page.getByText(loginTexts.sessionEndedTitle)).toBeVisible();

    await page.locator("#login-email").fill(mockUserEmail);
    await page.locator("#login-password").fill(testPassword);
    await page.locator("#login-password").press("Enter");
    await page.locator("#login-second-factor-code").fill(mockTotpCode);
    await page.locator("#login-second-factor-code").press("Enter");
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();
  });
}

test("test_reset_2fa_cancel_ends_session_and_opens_login", async ({ page }) => {
  await mockSupabaseLogout(page);
  await openResetLinkOfTwoFactorUser(page, "en");
  await expect(page.locator("#login-second-factor-code")).toBeVisible();

  await page
    .getByRole("button", { name: englishMessages.login.secondFactorCancel })
    .click();

  await expect(page).toHaveURL(/\/login$/);
  await expect(page.locator("#login-email")).toBeVisible();
  expect(
    await page.evaluate(
      (storageKey) => window.localStorage.getItem(storageKey),
      supabaseSessionStorageKey,
    ),
  ).toBeNull();
});

test("test_reset_2fa_long_code_step_leads_to_link_too_old", async ({ page }) => {
  // The code took more than 5 minutes, so the API refuses the login entry.
  await mockChangeOwnPasswordError(page, 403, "recent_login_required");
  await openResetLinkOfTwoFactorUser(page, "en");
  await page.locator("#login-second-factor-code").fill(mockTotpCode);
  await page.locator("#login-second-factor-code").press("Enter");

  await page.locator("#new-password").fill(newPassword);
  await page.locator("#new-password-repeat").fill(newPassword);
  await page.locator("#new-password-repeat").press("Enter");

  await expect(
    page.getByText(englishMessages.passwordReset.linkTooOldTitle),
  ).toBeVisible();
});

test("test_password_form_wrong_code_then_save_leads_to_code_step", async ({
  page,
}) => {
  const profileTexts = englishMessages.profile;
  const verifiedFactors = [buildMockTotpFactor("verified")];
  await mockSupabasePasswordLogin(page, { factors: verifiedFactors });
  await openProfilePageWithTwoFactorState(page, "en", true);
  const requestBodies = await mockChangeOwnAccount(page);
  await page
    .getByRole("button", { name: profileTexts.changePasswordButton })
    .click();
  await page.locator("#password-change-current-password").fill(testPassword);
  await page.locator("#password-change-new-password").fill(newPassword);
  await page.locator("#password-change-new-password-repeat").fill(newPassword);
  await page.locator("#password-change-second-factor-code").fill(wrongCode);
  await page.locator("#password-change-second-factor-code").press("Enter");
  await expect(
    page.locator("#password-change-second-factor-code-error"),
  ).toBeVisible();

  // The new login is at aal1 now, so the next save is refused.
  await page.getByRole("button", { name: profileTexts.editButton }).click();
  await page.locator(firstNameSelector).fill("Amira");
  await page.locator(firstNameSelector).press("Enter");

  // The refused save is named above the code step (SCREENS §2.3).
  await expect(page).toHaveURL(
    /\/login\?next=%2Fprofile&reason=change_unconfirmed$/,
  );
  await expect(page.locator("#login-second-factor-code")).toBeVisible();
  await expect(
    page
      .getByRole("status")
      .filter({ hasText: englishMessages.login.changeUnconfirmedText }),
  ).toBeFocused();
  expect(requestBodies).toHaveLength(1);
  await page.locator("#login-second-factor-code").fill(mockTotpCode);
  await page.locator("#login-second-factor-code").press("Enter");
  await expect(page).toHaveURL(/\/profile$/);
});

test("test_late_refusal_during_2fa_setup_keeps_the_user_logged_in", async ({
  page,
}) => {
  const profileTexts = englishMessages.profile;
  const mfaState = await openProfilePageWithTwoFactorState(page, "en", false);
  const requestBodies = await mockChangeOwnAccount(page);
  let releaseGoodCodeAnswer: () => void = () => undefined;
  mfaState.goodCodeAnswerDelay = new Promise<void>((resolve) => {
    releaseGoodCodeAnswer = resolve;
  });
  await page.getByRole("button", { name: profileTexts.editButton }).click();
  await page.locator(firstNameSelector).fill("Amira");
  await page
    .getByRole("button", { name: profileTexts.turnOnTwoFactorButton })
    .click();
  await page.locator("#two-factor-setup-code").fill(mockTotpCode);
  await page.locator("#two-factor-setup-code").press("Enter");
  await expect.poll(() => mfaState.checkedCodes).toEqual([mockTotpCode]);

  // The factor counts already, but this tab still has the aal1 token.
  const refusedAnswer = page.waitForResponse(
    (response) =>
      response.request().method() === "PATCH" && response.status() === 403,
  );
  await page.locator(firstNameSelector).press("Enter");
  await refusedAnswer;
  expect(requestBodies).toHaveLength(1);
  await expect(page.getByText(englishMessages.errors.mfa_required)).toBeVisible();
  releaseGoodCodeAnswer();

  // The user stays on the page, logged in at the new level, and saves again.
  await expect(page.getByText(profileTexts.twoFactorTurnedOnText)).toBeVisible();
  expect(await readStoredAssuranceLevel(page)).toBe("aal2");
  await page.locator(firstNameSelector).press("Enter");
  await expect(page.getByText(profileTexts.savedText)).toBeVisible();
  await expect(page).toHaveURL(/\/profile$/);
});
