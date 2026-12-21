import type { Page } from "@playwright/test";

import {
  buildOwnAccountResponse,
  mockGetOwnAccount,
  type OwnAccountResponse,
} from "@/tests/e2e/support/mock-api";
import {
  mockSupabaseMfa,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import { openPageAtWidth } from "@/tests/e2e/support/page-helpers";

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
