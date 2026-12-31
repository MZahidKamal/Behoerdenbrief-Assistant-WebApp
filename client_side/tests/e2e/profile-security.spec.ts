/**
 * E2E tests of the Security section of the profile page and of the shared
 * 2FA settings on the admin 2FA page (S-13 v2.3 and S-16 v1.3 spec.md;
 * TASKS T-456): the contrast of every 2FA state, the hidden button, the
 * password form while 2FA changes below it, the setup layout with its
 * hidden key, and the show and hide buttons. Supabase Auth and the API are
 * mocked; every key and QR code is invented.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { builtPages, openBuiltPage } from "@/tests/e2e/support/built-pages";
import { measureTextContrasts } from "@/tests/e2e/support/contrast-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getCutElements,
  getInputLineTops,
  getTokenColour,
} from "@/tests/e2e/support/layout-helpers";
import { openProfilePageWithTwoFactorState } from "@/tests/e2e/support/logged-in-page";
import { mockChangeOwnPassword } from "@/tests/e2e/support/mock-api";
import {
  mockSupabasePasswordLogin,
  mockTotpCode,
  mockTotpSecret,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const testPassword = "invented-e2e-passphrase";
const newPassword = "invented-e2e-new-passphrase";
const wrongCode = "000000";

const setupKeySelector = "#two-factor-setup-key";
const setupCodeSelector = "#two-factor-setup-code";
const turnOffCodeSelector = "#two-factor-turn-off-code";
const passwordCodeSelector = "#password-change-second-factor-code";

/**
 * Click a button of the page by its name.
 *
 * @param page - The Playwright page.
 * @param buttonName - The accessible name of the button.
 */
async function clickButton(page: Page, buttonName: string): Promise<void> {
  await page.getByRole("button", { name: buttonName, exact: true }).click();
}

/**
 * Fill the three password fields of the password change form.
 *
 * @param page - The Playwright page.
 */
async function fillPasswords(page: Page): Promise<void> {
  await page.locator("#password-change-current-password").fill(testPassword);
  await page.locator("#password-change-new-password").fill(newPassword);
  await page.locator("#password-change-new-password-repeat").fill(newPassword);
}

/**
 * Give the texts of the 2FA settings that are too weak or lie outside a
 * card, where --success and --subtle-foreground are not allowed (MEMORY
 * D-321).
 *
 * @param page - The Playwright page, in its final state.
 * @returns The number of 2FA texts, and the texts with a problem.
 */
async function checkTwoFactorTexts(page: Page) {
  const settingsText = await page
    .locator("section[aria-labelledby='two-factor-title']")
    .innerText();
  // The page title lies on the page, not on a card, and its last word can
  // also be a word of the settings ("2FA").
  const twoFactorTexts = (await measureTextContrasts(page)).filter(
    ({ text, isInPageTitle }) => settingsText.includes(text) && !isInPageTitle,
  );
  return {
    textCount: twoFactorTexts.length,
    problems: twoFactorTexts.filter(
      ({ ratio, requiredRatio, isOnPageBackground, text }) =>
        ratio < requiredRatio ||
        (isOnPageBackground && !/^\d*$/.test(text)),
    ),
  };
}

// Next.js keeps the page before hidden in the document, so these counts look
// at hidden elements too (MEMORY K-137).
test("test_leaving_the_2fa_setup_removes_the_key_from_the_document", async ({
  page,
  context,
}) => {
  const { profile, userNavigation } = englishMessages;
  const countSetupSecrets = () =>
    page.evaluate(
      (secret) =>
        [...document.querySelectorAll("input")].filter(
          ({ value }) => value === secret,
        ).length + document.querySelectorAll("img[src^='data:image/svg']").length,
      mockTotpSecret,
    );
  const mfaState = await openProfilePageWithTwoFactorState(page, "en", false);
  await clickButton(page, profile.turnOnTwoFactorButton);
  await expect(page.locator(setupCodeSelector)).toBeFocused();
  expect(await countSetupSecrets()).toBe(2);

  // Another browser tab is not leaving.
  const otherTab = await context.newPage();
  await otherTab.bringToFront();
  await otherTab.close();
  await page.bringToFront();
  expect(await countSetupSecrets()).toBe(2);

  await page
    .getByRole("link", { name: userNavigation.homeLink, exact: true })
    .click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect.poll(countSetupSecrets).toBe(0);

  await page.goBack();
  const startButton = page.getByRole("button", {
    name: profile.turnOnTwoFactorButton,
  });
  await expect(startButton).toBeEnabled();
  expect(await countSetupSecrets()).toBe(0);
  // The factor on the server stays unverified until the next start.
  expect(mfaState.factors.map(({ status }) => status)).toEqual(["unverified"]);
  await startButton.click();
  await page.locator(setupCodeSelector).fill(mockTotpCode);
  await page.locator(setupCodeSelector).press("Enter");
  await expect(page.getByText(profile.twoFactorOnText)).toBeVisible();
  expect(mfaState.factors.map(({ status }) => status)).toEqual(["verified"]);
});

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const profileTexts = messages.profile;

  for (const theme of ["light", "dark"] as const) {
    test(`test_profile_2fa_texts_keep_contrast_in_every_state_${theme}_${locale}`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await openProfilePageWithTwoFactorState(page, locale, false, 1440);
      const checkedStates: Record<string, unknown[]> = {};

      await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
      const offCheck = await checkTwoFactorTexts(page);
      expect(offCheck.textCount).toBeGreaterThanOrEqual(3);
      checkedStates.off = offCheck.problems;

      await clickButton(page, profileTexts.turnOnTwoFactorButton);
      await expect(page.locator(setupCodeSelector)).toBeFocused();
      checkedStates.setup = (await checkTwoFactorTexts(page)).problems;

      await page.locator(setupCodeSelector).fill(mockTotpCode);
      await page.locator(setupCodeSelector).press("Enter");
      await expect(page.getByText(profileTexts.twoFactorTurnedOnText)).toBeVisible();
      await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();
      checkedStates.on = (await checkTwoFactorTexts(page)).problems;

      await clickButton(page, profileTexts.turnOffTwoFactorButton);
      await page.locator(turnOffCodeSelector).fill(wrongCode);
      await page.locator(turnOffCodeSelector).press("Enter");
      await expect(page.locator(`${turnOffCodeSelector}-error`)).toBeVisible();
      checkedStates.turnOff = (await checkTwoFactorTexts(page)).problems;

      expect(checkedStates).toEqual({ off: [], setup: [], on: [], turnOff: [] });
    });

    test(`test_admin_gate_2fa_texts_lie_on_a_card_${theme}_${locale}`, async ({
      page,
    }) => {
      const adminGate = builtPages.find(({ name }) => name === "admin_gate");
      expect(adminGate).toBeDefined();
      await page.emulateMedia({ reducedMotion: "reduce" });
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await setLocaleCookie(page, locale);
      await adminGate?.prepare?.(page);
      await openBuiltPage(page, adminGate as NonNullable<typeof adminGate>);

      await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
      const offCheck = await checkTwoFactorTexts(page);
      expect(offCheck.textCount).toBeGreaterThanOrEqual(3);
      expect(offCheck.problems).toEqual([]);

      await clickButton(page, profileTexts.turnOnTwoFactorButton);
      await expect(page.locator(setupCodeSelector)).toBeFocused();
      expect((await checkTwoFactorTexts(page)).problems).toEqual([]);
      // The card of the gate has room for both fields on one line.
      await page.setViewportSize({ width: 1024, height: 900 });
      expect(
        await getInputLineTops(page, [setupKeySelector, setupCodeSelector]),
      ).toHaveLength(1);
      await expect(
        page.locator("[data-slot='card'][data-variant='glass']").locator(
          "section[aria-labelledby='two-factor-title']",
        ),
      ).toHaveCount(1);
    });
  }

  test(`test_change_password_button_hides_and_gets_focus_back_in_${locale}`, async ({
    page,
  }) => {
    await mockSupabasePasswordLogin(page);
    await mockChangeOwnPassword(page);
    await openProfilePageWithTwoFactorState(page, locale, false);
    await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
    const changeButton = page.locator("main button", {
      hasText: profileTexts.changePasswordButton,
    });

    await clickButton(page, profileTexts.changePasswordButton);
    await expect(changeButton).toHaveCount(1);
    await expect(changeButton).toBeHidden();
    await expect(
      page.getByRole("button", { name: profileTexts.changePasswordButton }),
    ).toHaveCount(0);
    await page.keyboard.press("Shift+Tab");
    // The stop before the form is the Edit button of the section above.
    await expect(
      page.getByRole("button", { name: profileTexts.editButton }),
    ).toBeFocused();
    await clickButton(page, profileTexts.cancelButton);
    await expect(changeButton).toBeFocused();

    await clickButton(page, profileTexts.changePasswordButton);
    await expect(page.locator("#password-change-current-password")).toHaveValue("");
    await fillPasswords(page);
    await page.locator("#password-change-new-password-repeat").press("Enter");
    await expect(page.getByText(profileTexts.passwordChangedText)).toHaveCount(1);
    await expect(changeButton).toBeFocused();
  });

  test(`test_show_buttons_control_an_existing_field_in_${locale}`, async ({
    page,
  }) => {
    await openProfilePageWithTwoFactorState(page, locale, false);
    await clickButton(page, profileTexts.changePasswordButton);
    await clickButton(page, profileTexts.turnOnTwoFactorButton);
    await expect(page.locator(setupKeySelector)).toBeVisible();

    const showButtons = await page
      .locator("main input + button")
      .evaluateAll((buttons) =>
        buttons.map((button) => ({
          controlledTag: document.getElementById(
            button.getAttribute("aria-controls") ?? "",
          )?.tagName,
          isBesideItsField:
            button.previousElementSibling?.id === button.getAttribute("aria-controls"),
          hasPressedState: button.hasAttribute("aria-pressed"),
        })),
      );
    expect(showButtons).toEqual(
      Array(4).fill({
        controlledTag: "INPUT",
        isBesideItsField: true,
        hasPressedState: false,
      }),
    );
  });

  test(`test_setup_key_is_hidden_again_in_a_new_setup_in_${locale}`, async ({
    page,
  }) => {
    const mfaState = await openProfilePageWithTwoFactorState(page, locale, false);
    await clickButton(page, profileTexts.turnOnTwoFactorButton);
    const keyField = page.locator(setupKeySelector);
    await expect(keyField).toHaveAttribute("type", "password");
    await clickButton(page, profileTexts.showTwoFactorSecret);
    await expect(keyField).toHaveAttribute("type", "text");

    // Cancel removes the unverified factor.
    await clickButton(page, profileTexts.cancelButton);
    await expect.poll(() => mfaState.factors).toEqual([]);
    await expect(
      page.getByRole("button", { name: profileTexts.turnOnTwoFactorButton }),
    ).toBeFocused();

    await clickButton(page, profileTexts.turnOnTwoFactorButton);
    await expect(keyField).toHaveAttribute("type", "password");
    await expect(page.locator("body")).not.toContainText(mockTotpSecret);
  });

  test(`test_wrong_codes_never_change_the_2fa_state_in_${locale}`, async ({
    page,
  }) => {
    const mfaState = await openProfilePageWithTwoFactorState(page, locale, false);
    await clickButton(page, profileTexts.turnOnTwoFactorButton);
    await page.locator(setupCodeSelector).fill(wrongCode);
    await page.locator(setupCodeSelector).press("Enter");
    await expect(page.locator(`${setupCodeSelector}-error`)).toHaveText(
      messages.fieldErrors.second_factor_code_wrong,
    );
    await expect(page.locator(setupKeySelector)).toBeVisible();
    expect(mfaState.factors.map(({ status }) => status)).toEqual(["unverified"]);

    await page.locator(setupCodeSelector).fill(mockTotpCode);
    await page.locator(setupCodeSelector).press("Enter");
    await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();
    await clickButton(page, profileTexts.turnOffTwoFactorButton);
    await page.locator(turnOffCodeSelector).fill(wrongCode);
    await page.locator(turnOffCodeSelector).press("Enter");
    await expect(page.locator(`${turnOffCodeSelector}-error`)).toBeVisible();
    expect(mfaState.factors.map(({ status }) => status)).toEqual(["verified"]);
  });

  // 320px, and 640px as a 1280px window at 200 % zoom.
  for (const width of [320, 640]) {
    test(`test_security_forms_are_not_cut_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      const checkedElements =
        "main [data-slot='card'], main [data-slot='card'] :not(svg, svg *, input)";
      await openProfilePageWithTwoFactorState(page, locale, false, width);
      await clickButton(page, profileTexts.changePasswordButton);
      await clickButton(page, profileTexts.turnOnTwoFactorButton);
      await expect(page.locator(setupCodeSelector)).toBeFocused();

      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, checkedElements)).toEqual([]);
      expect(await findAxeViolations(page)).toEqual([]);

      await page.locator(setupCodeSelector).fill(mockTotpCode);
      await page.locator(setupCodeSelector).press("Enter");
      await clickButton(page, profileTexts.turnOffTwoFactorButton);
      await expect(page.locator(turnOffCodeSelector)).toBeFocused();
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, checkedElements)).toEqual([]);
    });
  }

  // The QR code stands above the fields, beside them from 768px. The key
  // and the code share a line when the form has room for both: at 1024px
  // the profile column is too narrow for six digits beside the key.
  for (const { width, isQrCodeBeside, lineCount } of [
    { width: 375, isQrCodeBeside: false, lineCount: 2 },
    { width: 768, isQrCodeBeside: true, lineCount: 2 },
    { width: 1024, isQrCodeBeside: true, lineCount: 2 },
    { width: 1280, isQrCodeBeside: true, lineCount: 1 },
  ]) {
    test(`test_setup_code_shows_all_six_digits_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await openProfilePageWithTwoFactorState(page, locale, false, width);
      await clickButton(page, profileTexts.turnOnTwoFactorButton);
      const codeField = page.locator(setupCodeSelector);
      await codeField.fill(wrongCode);

      const hiddenTextWidth = await codeField.evaluate(
        (field) => field.scrollWidth - field.clientWidth,
      );
      expect(hiddenTextWidth).toBe(0);
    });

    test(`test_setup_layout_with_an_error_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await openProfilePageWithTwoFactorState(page, locale, false, width);
      await clickButton(page, profileTexts.turnOnTwoFactorButton);
      await page.locator(setupCodeSelector).fill("12");
      await page.locator(setupCodeSelector).press("Enter");
      await expect(page.locator(`${setupCodeSelector}-error`)).toBeVisible();

      const qrCodeBox = await getBox(page, "main img");
      const keyBox = await getBox(page, setupKeySelector);
      expect(keyBox.x > qrCodeBox.x + qrCodeBox.width).toBe(isQrCodeBeside);
      expect(
        await getInputLineTops(page, [setupKeySelector, setupCodeSelector]),
      ).toHaveLength(lineCount);
      const codeFieldBox = await getBox(page, setupCodeSelector);
      expect(codeFieldBox.width).toBeLessThanOrEqual(200);
    });
  }
}

test("test_turn_off_submit_is_the_only_filled_red_button", async ({ page }) => {
  await openProfilePageWithTwoFactorState(page, "en", true);
  const profileTexts = englishMessages.profile;
  const turnOffButton = page.getByRole("button", {
    name: profileTexts.turnOffTwoFactorButton,
  });
  await expect(turnOffButton).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");

  await turnOffButton.click();

  await expect(page.locator(turnOffCodeSelector)).toBeFocused();
  await expect(turnOffButton).toHaveCSS(
    "background-color",
    await getTokenColour(page, "--destructive"),
  );
});

test("test_password_form_follows_2fa_turned_on_and_off_below", async ({ page }) => {
  const profileTexts = englishMessages.profile;
  await mockSupabasePasswordLogin(page);
  const authorizationHeaders = await mockChangeOwnPassword(page);
  await openProfilePageWithTwoFactorState(page, "en", false);
  await clickButton(page, profileTexts.changePasswordButton);
  await fillPasswords(page);

  // 2FA goes on below the open form: Save now needs a code.
  await clickButton(page, profileTexts.turnOnTwoFactorButton);
  await page.locator(setupCodeSelector).fill(mockTotpCode);
  await page.locator(setupCodeSelector).press("Enter");
  await expect(page.locator(passwordCodeSelector)).toBeVisible();
  await clickButton(page, profileTexts.savePasswordButton);
  await expect(page.locator(`${passwordCodeSelector}-error`)).toHaveText(
    englishMessages.fieldErrors.six_digits_required,
  );
  expect(authorizationHeaders).toEqual([]);

  // 2FA goes off again: Save works without a code.
  await clickButton(page, profileTexts.turnOffTwoFactorButton);
  await page.locator(turnOffCodeSelector).fill(mockTotpCode);
  await page.locator(turnOffCodeSelector).press("Enter");
  await expect(page.locator(passwordCodeSelector)).toHaveCount(0);
  await clickButton(page, profileTexts.savePasswordButton);
  await expect(page.getByText(profileTexts.passwordChangedText)).toBeVisible();
  expect(authorizationHeaders).toHaveLength(1);
});
