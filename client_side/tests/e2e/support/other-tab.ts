/**
 * What another tab of the same browser does with the login. auth-js tells it
 * to this tab exactly like this. After a login as another user, this tab
 * keeps its page; after a logout, it loads the login page as a new page.
 */
import type { Page } from "@playwright/test";

import { buildMockSupabaseSession } from "@/tests/e2e/support/mock-supabase-auth";

const channelName = "sb-127-auth-token";

/**
 * Let another tab log in as another user.
 *
 * @param page - The Playwright page, logged in as the first user.
 */
export async function logInAsSecondUserInOtherTab(page: Page): Promise<void> {
  const secondSession = buildMockSupabaseSession();
  secondSession.user.id = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
  await page.evaluate(
    ({ name, session }) => {
      localStorage.setItem(name, JSON.stringify(session));
      new BroadcastChannel(name).postMessage({ event: "SIGNED_IN", session });
    },
    { name: channelName, session: secondSession },
  );
}

/**
 * Let another tab log out.
 *
 * @param page - The Playwright page.
 */
export async function logOutInOtherTab(page: Page): Promise<void> {
  await page.evaluate((name) => {
    localStorage.removeItem(name);
    new BroadcastChannel(name).postMessage({
      event: "SIGNED_OUT",
      session: null,
    });
  }, channelName);
}
