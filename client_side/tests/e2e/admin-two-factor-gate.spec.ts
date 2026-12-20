/**
 * E2E tests of the admin 2FA gate (T-118; SCREENS S-16; API_DESIGN §2.2;
 * SECURITY §4.2): the 2FA setup after `403 mfa_required` up to the admin
 * page, a wrong setup code, the new login after `403
 * admin_session_expired`, axe in the light and the dark theme, narrow
 * widths, a logged-out visitor at 375 px and the keyboard, each in both UI
 * languages. Supabase Auth and the API are mocked.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import {
  buildOwnAccountResponse,
  mockAdminAccessCheck,
  mockAdminAccessCheckByAssuranceLevel,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  mockSupabaseLogout,
  mockSupabaseMfa,
  mockTotpCode,
  startLoggedIn,
  type MockSupabaseMfaState,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// The first admin page; `/admin` redirects here.
const adminAuthoritiesPath = "/admin/authorities";

// A code that the mocked Supabase Auth refuses.
const wrongCode = "000000";

// The ids of the setup code field and of its error text (TwoFactorSettings).
const setupCodeFieldSelector = "#two-factor-setup-code";
const setupCodeErrorSelector = "#two-factor-setup-code-error";

// The two gate states of an admin.
type GateState = "setup" | "expired";

/**
 * Log in an admin without 2FA at `aal1`: the access check refuses with
 * `403 mfa_required` until the token is at `aal2`.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The MFA mock state and the number of access checks so far.
 */
async function prepareAdminWithoutTwoFactor(
  page: Page,
  locale: EndToEndLocale,
): Promise<{ mfaState: MockSupabaseMfaState; getAccessCheckCount: () => number }> {
  await startLoggedIn(page, { assuranceLevel: "aal1", factors: [] });
  const mfaState = await mockSupabaseMfa(page, []);
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  const getAccessCheckCount = await mockAdminAccessCheckByAssuranceLevel(page);
  await setLocaleCookie(page, locale);
  return { mfaState, getAccessCheckCount };
}

/**
 * Log in an admin with 2FA at `aal2` whose admin session is too old: the
 * access check refuses with `403 admin_session_expired`.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 */
async function prepareAdminWithExpiredSession(
  page: Page,
  locale: EndToEndLocale,
): Promise<void> {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  await mockAdminAccessCheck(page, { status: 403, code: "admin_session_expired" });
  await mockSupabaseLogout(page);
  await setLocaleCookie(page, locale);
}

/**
 * Expect no axe violations on the page as it is now.
 *
 * @param page - The Playwright page.
 */
async function expectNoAxeViolations(page: Page): Promise<void> {
  expect(await findAxeViolations(page)).toEqual([]);
}

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const adminRouteGuardTexts = messages.adminRouteGuard;
  const adminNavigationTexts = messages.adminNavigation;
  const profileTexts = messages.profile;

  /**
   * Prepare an admin in a gate state.
   *
   * @param page - The Playwright page.
   * @param gateState - The gate state.
   */
  async function prepareGateState(page: Page, gateState: GateState): Promise<void> {
    if (gateState === "setup") {
      await prepareAdminWithoutTwoFactor(page, locale);
    } else {
      await prepareAdminWithExpiredSession(page, locale);
    }
  }

  /**
   * Expect the visible marker of a gate state.
   *
   * @param page - The Playwright page.
   * @param gateState - The gate state.
   */
  async function expectGateState(page: Page, gateState: GateState): Promise<void> {
    if (gateState === "setup") {
      await expect(
        page.getByRole("heading", {
          level: 1,
          name: adminRouteGuardTexts.twoFactorSetupTitle,
        }),
      ).toBeVisible();
    } else {
      await expect(
        page.getByRole("button", { name: adminRouteGuardTexts.logInAgainButton }),
      ).toBeVisible();
    }
  }

  test(`test_admin_gate_turns_on_2fa_and_shows_admin_page_in_${locale}`, async ({
    page,
  }) => {
    const { mfaState, getAccessCheckCount } = await prepareAdminWithoutTwoFactor(
      page,
      locale,
    );
    await openHydratedPage(page, adminAuthoritiesPath);
    await expectGateState(page, "setup");
    await expect(page.getByText(adminRouteGuardTexts.twoFactorSetupText)).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 2, name: profileTexts.twoFactorTitle }),
    ).toBeVisible();
    await expect(
      page.getByRole("navigation", { name: adminNavigationTexts.navigationLabel }),
    ).toHaveCount(0);

    await page.getByRole("button", { name: profileTexts.turnOnTwoFactorButton }).click();
    await expect(page.getByAltText(profileTexts.twoFactorQrCodeAlt)).toBeVisible();
    const codeField = page.locator(setupCodeFieldSelector);
    await codeField.fill(mockTotpCode);
    await codeField.press("Enter");

    // The access check runs again with the `aal2` token, and the admin
    // page title takes the focus.
    await expect(
      page.getByRole("navigation", { name: adminNavigationTexts.navigationLabel }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 1, name: messages.adminAuthorities.title }),
    ).toBeFocused();
    expect(getAccessCheckCount()).toBe(2);
    expect(mfaState.checkedCodes).toEqual([mockTotpCode]);
  });

  test(`test_admin_gate_shows_wrong_code_error_in_${locale}`, async ({ page }) => {
    const { getAccessCheckCount } = await prepareAdminWithoutTwoFactor(page, locale);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: profileTexts.turnOnTwoFactorButton }).click();
    const codeField = page.locator(setupCodeFieldSelector);
    await expect(codeField).toBeFocused();

    await codeField.fill(wrongCode);
    await codeField.press("Enter");

    await expect(page.locator(setupCodeErrorSelector)).toHaveText(
      messages.fieldErrors.second_factor_code_wrong,
    );
    await expectGateState(page, "setup");
    expect(getAccessCheckCount()).toBe(1);
    await expectNoAxeViolations(page);
  });

  test(`test_admin_gate_logs_in_again_after_expired_session_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdminWithExpiredSession(page, locale);
    await openHydratedPage(page, adminAuthoritiesPath);
    // Next.js has its own empty route announcer with role "alert".
    const expiredAlert = page
      .getByRole("alert")
      .filter({ hasText: adminRouteGuardTexts.sessionExpiredTitle });
    await expect(expiredAlert).toContainText(adminRouteGuardTexts.sessionExpiredText);
    await expect(
      page.getByRole("navigation", { name: adminNavigationTexts.navigationLabel }),
    ).toHaveCount(0);

    await page
      .getByRole("button", { name: adminRouteGuardTexts.logInAgainButton })
      .click();

    // ExpiredSessionHandler leads to the login page, which comes back to
    // the admin page after the login.
    await expect(page).toHaveURL(
      /\/login\?next=%2Fadmin%2Fauthorities&reason=session_ended$/,
    );
    await expect(page.getByText(messages.login.sessionEndedText)).toBeVisible();
  });

  for (const gateState of ["setup", "expired"] as const) {
    for (const themeChoice of ["light", "dark"] as const) {
      test(`test_admin_gate_has_no_axe_violations_on_${gateState}_in_${themeChoice}_in_${locale}`, async ({
        page,
      }) => {
        await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
        await prepareGateState(page, gateState);

        await openHydratedPage(page, adminAuthoritiesPath);

        await expectGateState(page, gateState);
        await expect(page.locator("html")).toHaveClass(new RegExp(`\\b${themeChoice}\\b`));
        await expectNoAxeViolations(page);
      });
    }

    // 375 px is a phone; 1280px at 200 % zoom leaves 640 CSS pixels
    // (DESIGN_HANDOFF §5).
    for (const width of [320, 375, 640]) {
      test(`test_admin_gate_has_no_sideways_scroll_at_${width}px_on_${gateState}_in_${locale}`, async ({
        page,
      }) => {
        await prepareGateState(page, gateState);

        await openPageAtWidth(page, adminAuthoritiesPath, width);

        await expectGateState(page, gateState);
        await expectNoHorizontalScroll(page);
      });
    }
  }

  test(`test_admin_gate_sends_logged_out_visitor_to_login_at_375px_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);

    await openPageAtWidth(page, adminAuthoritiesPath, 375);

    await expect(page).toHaveURL(/\/login\?next=%2Fadmin%2Fauthorities$/);
    await expectNoHorizontalScroll(page);
  });

  test(`test_admin_gate_works_with_keyboard_only_in_${locale}`, async ({ page }) => {
    await prepareAdminWithoutTwoFactor(page, locale);
    await openHydratedPage(page, adminAuthoritiesPath);
    const turnOnButton = page.getByRole("button", {
      name: profileTexts.turnOnTwoFactorButton,
    });

    // Enter on the button opens the setup, and the code field takes the
    // focus; Enter in the field sends the code.
    await turnOnButton.focus();
    await page.keyboard.press("Enter");
    const codeField = page.locator(setupCodeFieldSelector);
    await expect(codeField).toBeFocused();
    await page.keyboard.type(mockTotpCode);
    await page.keyboard.press("Enter");

    await expect(
      page.getByRole("heading", { level: 1, name: messages.adminAuthorities.title }),
    ).toBeFocused();
  });
}
