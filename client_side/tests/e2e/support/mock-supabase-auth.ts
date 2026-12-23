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

/** A TOTP factor of the user, as Supabase Auth returns it. */
export type MockSupabaseFactor = {
  id: string;
  factor_type: "totp";
  status: "verified" | "unverified";
  created_at: string;
  updated_at: string;
};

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
    factors?: MockSupabaseFactor[];
  };
};

/** The options of an invented session (MEMORY D-292). */
export type MockSupabaseSessionOptions = {
  /** The `aal` claim of the token; `aal1` by default (password only). */
  assuranceLevel?: "aal1" | "aal2";
  /** The factors of the user; none by default. */
  factors?: MockSupabaseFactor[];
};

// Encode a JSON value as one Base64url part of a JWT.
function encodeTokenPart(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString("base64url");
}

/**
 * Build an invented access token in the JWT form. auth-js reads its
 * payload in the browser (GoTrueClient `getAuthenticatorAssuranceLevel`
 * calls `decodeJWT`, which needs three Base64url parts); nothing checks
 * the signature, because the API is mocked too.
 *
 * @param assuranceLevel - The `aal` claim.
 * @returns The token.
 */
function buildMockAccessToken(assuranceLevel: "aal1" | "aal2"): string {
  return [
    encodeTokenPart({ alg: "HS256", typ: "JWT" }),
    encodeTokenPart({ sub: mockUserId, role: "authenticated", aal: assuranceLevel }),
    "invented-e2e-signature",
  ].join(".");
}

/**
 * Build a session that is valid for one hour. auth-js accepts a stored
 * session with `access_token`, `refresh_token` and `expires_at`
 * (GoTrueClient `_isValidSession`); one hour is far from the refresh
 * margin, so autoRefreshToken sends no refresh request.
 *
 * @param options - The `aal` level and the factors; see the type.
 * @returns The invented session.
 */
export function buildMockSupabaseSession(
  options: MockSupabaseSessionOptions = {},
): MockSupabaseSession {
  const sessionLifetimeInSeconds = 3600;
  return {
    access_token: buildMockAccessToken(options.assuranceLevel ?? "aal1"),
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
      factors: options.factors,
    },
  };
}

/**
 * Start the tab logged in: before the first page load, write a session
 * into localStorage, as auth-js would after a login. Only the first page
 * load of the tab writes it, so a logout stays a logout.
 *
 * @param page - The Playwright page.
 * @param options - The `aal` level and the factors of the session.
 */
export async function startLoggedIn(
  page: Page,
  options: MockSupabaseSessionOptions = {},
): Promise<void> {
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
      storedSession: buildMockSupabaseSession(options),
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
 * @param options - The `aal` level and the factors of the new session.
 */
export async function mockSupabasePasswordLogin(
  page: Page,
  options: MockSupabaseSessionOptions = {},
): Promise<void> {
  await page.route(
    (url) =>
      url.href === `${supabaseAuthBaseUrl}/token?grant_type=password`,
    (route) => fulfillJson(route, 200, buildMockSupabaseSession(options)),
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
 * with a new session, so the page shows the new-password form, or first the
 * code step for a user with 2FA.
 *
 * @param page - The Playwright page.
 * @param options - The `aal` level and the factors of the new session.
 */
export async function mockSupabaseRecoveryLinkCheck(
  page: Page,
  options: MockSupabaseSessionOptions = {},
): Promise<void> {
  await page.route(
    (url) => url.href.startsWith(`${supabaseAuthBaseUrl}/verify`),
    (route) => fulfillJson(route, 200, buildMockSupabaseSession(options)),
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
 * Refuse the reset link check (POST /verify) with a Supabase Auth error
 * status, for example 403 for a used or expired link. The app keeps only
 * the status (password-reset-errors.ts `RecoveryLinkFailedError`).
 *
 * @param page - The Playwright page.
 * @param status - The HTTP status of the refusal.
 */
export async function refuseSupabaseRecoveryLinkCheck(
  page: Page,
  status: number,
): Promise<void> {
  await page.route(
    (url) => url.href.startsWith(`${supabaseAuthBaseUrl}/verify`),
    (route) =>
      fulfillJson(route, status, {
        code: status,
        error_code: "otp_expired",
        msg: "Email link is invalid or has expired",
      }),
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

/** The id of the invented TOTP factor. */
export const mockTotpFactorId = "0b7d4e2a-9c1f-4a3b-8e6d-5f2c1a0b9e8d";

/** The only code the mocked Supabase Auth accepts. */
export const mockTotpCode = "123456";

/** The invented secret of a TOTP setup. */
export const mockTotpSecret = "INVENTEDE2ETOTPSECRET";

// A small SVG with a `#`: a QR code image source that does not encode the
// SVG text would be cut at the `#` and show no image.
const mockQrCodeSvg =
  '<svg xmlns="http://www.w3.org/2000/svg" width="192" height="192" ' +
  'viewBox="0 0 4 4"><rect width="4" height="4" fill="#ffffff"/>' +
  '<rect width="2" height="2" fill="#000000"/></svg>';

/**
 * Build the invented TOTP factor.
 *
 * @param status - Verified after a good code, unverified during setup.
 * @returns The factor.
 */
export function buildMockTotpFactor(
  status: "verified" | "unverified",
): MockSupabaseFactor {
  return {
    id: mockTotpFactorId,
    factor_type: "totp",
    status,
    created_at: "2026-12-19T09:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
  };
}

/** What the MFA mock saw: the factors now, and the checked codes. */
export type MockSupabaseMfaState = {
  factors: MockSupabaseFactor[];
  checkedCodes: string[];
  /**
   * When set, the answer to a good code waits for it. The factor is already
   * verified then, as in the database of the real service.
   */
  goodCodeAnswerDelay?: Promise<void>;
};

// The MFA state of each page, so the API mocks know what the server reads
// from the database (MEMORY D-211).
const mfaStateByPage = new WeakMap<Page, MockSupabaseMfaState>();

/**
 * Tell whether the invented user has a verified factor right now, as the
 * server reads it from `auth.mfa_factors`. A page without `mockSupabaseMfa`
 * has a user without 2FA.
 *
 * @param page - The Playwright page.
 * @returns True when a factor is verified.
 */
export function userHasVerifiedFactor(page: Page): boolean {
  const factors = mfaStateByPage.get(page)?.factors ?? [];
  return factors.some((factor) => factor.status === "verified");
}

/**
 * Mock the MFA endpoints of Supabase Auth with a small state, so a setup,
 * a code check and a removal change what the next request returns
 * (GoTrueClient: `getUser` GET /user, `_enroll` POST /factors,
 * `_challenge` POST /factors/{id}/challenge, `_verify`
 * POST /factors/{id}/verify, `_unenroll` DELETE /factors/{id}). A good
 * code answers with a session at level `aal2`; any other code with 422.
 *
 * @param page - The Playwright page.
 * @param initialFactors - The factors of the user at the start.
 * @returns The state, which the test can read.
 */
export async function mockSupabaseMfa(
  page: Page,
  initialFactors: MockSupabaseFactor[] = [],
): Promise<MockSupabaseMfaState> {
  const mfaState: MockSupabaseMfaState = {
    factors: [...initialFactors],
    checkedCodes: [],
  };
  mfaStateByPage.set(page, mfaState);

  await page.route(
    (url) => url.href === `${supabaseAuthBaseUrl}/user`,
    async (route) => {
      const method = route.request().method();
      if (method !== "GET" && method !== "OPTIONS") {
        await route.fallback();
        return;
      }
      const session = buildMockSupabaseSession({ factors: mfaState.factors });
      await fulfillJson(route, 200, session.user);
    },
  );

  await page.route(
    (url) => url.href.startsWith(`${supabaseAuthBaseUrl}/factors`),
    async (route) => {
      const request = route.request();
      if (request.method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      const pathParts = new URL(request.url()).pathname.split("/");
      // "/auth/v1/factors" or "/auth/v1/factors/{id}" or ".../{id}/verify".
      const factorId = pathParts[4];
      const action = pathParts[5];

      if (factorId === undefined) {
        mfaState.factors = [buildMockTotpFactor("unverified")];
        await fulfillJson(route, 200, {
          id: mockTotpFactorId,
          type: "totp",
          friendly_name: "",
          totp: {
            qr_code: mockQrCodeSvg,
            secret: mockTotpSecret,
            uri: "otpauth://totp/invented",
          },
        });
        return;
      }
      if (action === "challenge") {
        await fulfillJson(route, 200, {
          id: "invented-e2e-challenge-id",
          type: "totp",
          expires_at: Math.floor(Date.now() / 1000) + 300,
        });
        return;
      }
      if (action === "verify") {
        const { code } = request.postDataJSON() as { code: string };
        mfaState.checkedCodes.push(code);
        if (code !== mockTotpCode) {
          await fulfillJson(route, 422, {
            code: 422,
            error_code: "mfa_verification_failed",
            msg: "Invalid TOTP code entered",
          });
          return;
        }
        mfaState.factors = [buildMockTotpFactor("verified")];
        await mfaState.goodCodeAnswerDelay;
        await fulfillJson(
          route,
          200,
          buildMockSupabaseSession({
            assuranceLevel: "aal2",
            factors: mfaState.factors,
          }),
        );
        return;
      }
      // DELETE /factors/{id}
      mfaState.factors = mfaState.factors.filter(
        (factor) => factor.id !== factorId,
      );
      await fulfillJson(route, 200, { id: factorId });
    },
  );

  return mfaState;
}
