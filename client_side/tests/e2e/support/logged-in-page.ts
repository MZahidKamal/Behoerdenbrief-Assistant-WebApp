import type { Page } from "@playwright/test";

import {
  buildOwnAccountResponse,
  mockGetOwnAccount,
  type OwnAccountResponse,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  mockSupabaseMfa,
  startLoggedIn,
  type MockSupabaseMfaState,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

/**
 * Open a user page at a width as the invented, logged-in user with a
 * mocked session and a mocked `GET /api/v1/me`.
 *
 * @param page - The Playwright page.
 * @param path - The path to open.
 * @param width - The window width in CSS pixels.
 * @param ownAccount - The account that `GET /api/v1/me` returns.
 */
export async function openLoggedInPageAtWidth(
  page: Page,
  path: string,
  width: number,
  ownAccount: OwnAccountResponse = buildOwnAccountResponse(),
): Promise<void> {
  await startLoggedIn(page);
  await mockGetOwnAccount(page, ownAccount);
  // The security card reads the 2FA state (MEMORY D-292).
  await mockSupabaseMfa(page);
  await openPageAtWidth(page, path, width);
}

/**
 * Open the profile page, logged in, with 2FA on or off.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @param hasTwoFactor - True for a user with a verified factor (`aal2`).
 * @param width - The window width in CSS pixels.
 * @returns The state of the MFA mock.
 */
export async function openProfilePageWithTwoFactorState(
  page: Page,
  locale: EndToEndLocale,
  hasTwoFactor: boolean,
  width = 1280,
): Promise<MockSupabaseMfaState> {
  const factors = hasTwoFactor ? [buildMockTotpFactor("verified")] : [];
  await startLoggedIn(page, {
    assuranceLevel: hasTwoFactor ? "aal2" : "aal1",
    factors,
  });
  const mfaState = await mockSupabaseMfa(page, factors);
  await mockGetOwnAccount(page);
  await setLocaleCookie(page, locale);
  await openPageAtWidth(page, "/profile", width);
  return mfaState;
}
