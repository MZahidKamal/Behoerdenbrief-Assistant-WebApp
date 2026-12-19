import type { Page } from "@playwright/test";

import {
  answerOnlyThePreflight,
  fulfillJson,
} from "@/tests/e2e/support/mock-http";

// The invented Supabase address of playwright.config.ts; supabase-js adds
// "auth/v1" (supabase-js index.mjs, `new URL("auth/v1", baseUrl)`).
const supabaseAuthBaseUrl = "http://127.0.0.1:54399/auth/v1";

// The localStorage key of the session: "sb-", the first part of the host
// name, "-auth-token" (supabase-js index.mjs, `defaultStorageKey`). For
// 127.0.0.1 that is "sb-127-auth-token"; lib/supabase.ts sets no own key.
const supabaseSessionStorageKey = "sb-127-auth-token";

// Marks in sessionStorage, so a start-up script acts only once per tab,
// also when a later page load runs the script again.
const sessionSeededMarkerKey = "e2e-supabase-session-seeded";
const sessionRemovalFailedMarkerKey = "e2e-supabase-session-removal-failed";

/** The invented user of every logged-in E2E test. */
export const mockUserId = "6f1c2a8e-3b4d-4c5e-9f60-7a8b9c0d1e2f";
export const mockUserEmail = "amina.rahman@example.test";

/** A session as auth-js stores it and as its token endpoint returns it. */
export type MockSupabaseSession = {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  expires_at: number;
  refresh_token: string;
  user: {
    id: string;
    aud: string;
    role: string;
    email: string;
    app_metadata: Record<string, unknown>;
    user_metadata: Record<string, unknown>;
    created_at: string;
  };
};

/**
 * Build a session that is valid for one hour. auth-js accepts a stored
 * session with `access_token`, `refresh_token` and `expires_at`
 * (GoTrueClient `_isValidSession`); one hour is far from the refresh
 * margin, so autoRefreshToken sends no refresh request.
 *
 * @returns The invented session.
 */
export function buildMockSupabaseSession(): MockSupabaseSession {
  const sessionLifetimeInSeconds = 3600;
  return {
    access_token: "invented-e2e-access-token",
    token_type: "bearer",
    expires_in: sessionLifetimeInSeconds,
    expires_at: Math.floor(Date.now() / 1000) + sessionLifetimeInSeconds,
    refresh_token: "invented-e2e-refresh-token",
    user: {
      id: mockUserId,
      aud: "authenticated",
      role: "authenticated",
      email: mockUserEmail,
      app_metadata: {},
      user_metadata: {},
      created_at: "2026-11-02T09:15:00Z",
    },
  };
}

/**
 * Start the tab logged in: before the first page load, write a session
 * into localStorage, as auth-js would after a login. Only the first page
 * load of the tab writes it, so a logout stays a logout.
 *
 * @param page - The Playwright page.
 */
export async function startLoggedIn(page: Page): Promise<void> {
  await page.addInitScript(
    ({ storageKey, storedSession, markerKey }) => {
      if (window.sessionStorage.getItem(markerKey) !== null) {
        return;
      }
      window.sessionStorage.setItem(markerKey, "yes");
      window.localStorage.setItem(storageKey, JSON.stringify(storedSession));
    },
    {
      storageKey: supabaseSessionStorageKey,
      storedSession: buildMockSupabaseSession(),
      markerKey: sessionSeededMarkerKey,
    },
  );
}

/**
 * Answer the logout request of `signOut({ scope: "local" })`
 * (GoTrueAdminApi `signOut`: POST /logout?scope=local) with 204.
 *
 * @param page - The Playwright page.
 */
export async function mockSupabaseLogout(page: Page): Promise<void> {
  await page.route(
    (url) => url.href.startsWith(`${supabaseAuthBaseUrl}/logout`),
    (route) => fulfillJson(route, 204),
  );
}

/**
 * Answer the password login (GoTrueClient `signInWithPassword`:
 * POST /token?grant_type=password) with a new session.
 *
 * @param page - The Playwright page.
 */
export async function mockSupabasePasswordLogin(page: Page): Promise<void> {
  await page.route(
    (url) =>
      url.href === `${supabaseAuthBaseUrl}/token?grant_type=password`,
    (route) => fulfillJson(route, 200, buildMockSupabaseSession()),
  );
}

/**
 * Refuse the password login with a Supabase Auth error status, for
 * example 400 for a wrong password. The app keeps only the status
 * (login-errors.ts `LoginFailedError`).
 *
 * @param page - The Playwright page.
 * @param status - The HTTP status of the refusal.
 */
export async function mockSupabasePasswordLoginRefusal(
  page: Page,
  status: number,
): Promise<void> {
  await page.route(
    (url) =>
      url.href === `${supabaseAuthBaseUrl}/token?grant_type=password`,
    (route) =>
      fulfillJson(route, status, {
        code: status,
        error_code: "invalid_credentials",
        msg: "Invalid login credentials",
      }),
  );
}

/**
 * Hold the password login: it never answers, so the submit button stays
 * busy.
 *
 * @param page - The Playwright page.
 */
export async function holdSupabasePasswordLogin(page: Page): Promise<void> {
  await page.route(
    (url) =>
      url.href === `${supabaseAuthBaseUrl}/token?grant_type=password`,
    answerOnlyThePreflight,
  );
}

/**
 * Start the tab with an expired session in localStorage. auth-js then
 * refreshes it before it reports the login status (GoTrueClient
 * `_recoverAndRefresh`).
 *
 * @param page - The Playwright page.
 */
export async function startWithExpiredSession(page: Page): Promise<void> {
  const expiredSession = buildMockSupabaseSession();
  expiredSession.expires_at = Math.floor(Date.now() / 1000) - 60;
  await page.addInitScript(
    ({ storageKey, storedSession, markerKey }) => {
      if (window.sessionStorage.getItem(markerKey) !== null) {
        return;
      }
      window.sessionStorage.setItem(markerKey, "yes");
      window.localStorage.setItem(storageKey, JSON.stringify(storedSession));
    },
    {
      storageKey: supabaseSessionStorageKey,
      storedSession: expiredSession,
      markerKey: sessionSeededMarkerKey,
    },
  );
}

/**
 * Hold the token refresh (POST /token?grant_type=refresh_token): it never
 * answers, so the login status stays unknown.
 *
 * @param page - The Playwright page.
 */
export async function holdSupabaseTokenRefresh(page: Page): Promise<void> {
  await page.route(
    (url) =>
      url.href === `${supabaseAuthBaseUrl}/token?grant_type=refresh_token`,
    answerOnlyThePreflight,
  );
}

/**
 * Accept the reset link check (GoTrueClient `verifyOtp`: POST /verify)
 * with a new session, so the page shows the new-password form.
 *
 * @param page - The Playwright page.
 */
export async function mockSupabaseRecoveryLinkCheck(page: Page): Promise<void> {
  await page.route(
    (url) => url.href.startsWith(`${supabaseAuthBaseUrl}/verify`),
    (route) => fulfillJson(route, 200, buildMockSupabaseSession()),
  );
}

/**
 * Hold the reset link check (POST /verify): it never answers, so the page
 * keeps showing "Checking the link …".
 *
 * @param page - The Playwright page.
 */
export async function holdSupabaseRecoveryLinkCheck(page: Page): Promise<void> {
  await page.route(
    (url) => url.href.startsWith(`${supabaseAuthBaseUrl}/verify`),
    answerOnlyThePreflight,
  );
}

/**
 * Make the first removal of the session from localStorage throw, once per
 * tab. Then `signOut` throws (GoTrueClient `_signOut` keeps the removal
 * error and throws it after the logout request), and the app shows the
 * logout error under the header (useLogOut, LogoutArea).
 *
 * @param page - The Playwright page.
 */
export async function failFirstSessionRemoval(page: Page): Promise<void> {
  await page.addInitScript(
    ({ storageKey, markerKey }) => {
      const originalRemoveItem = Storage.prototype.removeItem;
      Storage.prototype.removeItem = function removeItemOrFailOnce(
        this: Storage,
        key: string,
      ) {
        const isFirstSessionRemoval =
          this === window.localStorage &&
          key === storageKey &&
          window.sessionStorage.getItem(markerKey) === null;
        if (isFirstSessionRemoval) {
          window.sessionStorage.setItem(markerKey, "yes");
          throw new DOMException("Invented E2E storage failure.");
        }
        originalRemoveItem.call(this, key);
      };
    },
    {
      storageKey: supabaseSessionStorageKey,
      markerKey: sessionRemovalFailedMarkerKey,
    },
  );
}
