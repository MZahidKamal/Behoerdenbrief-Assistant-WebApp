import type { Page, Route } from "@playwright/test";

import type { SubscriptionOverview } from "@/features/billing/subscription-types";
import type { components } from "@/lib/api/schema";
import {
  answerOnlyThePreflight,
  fulfillJson,
} from "@/tests/e2e/support/mock-http";
import {
  mockUserEmail,
  mockUserId,
  userHasVerifiedFactor,
} from "@/tests/e2e/support/mock-supabase-auth";
import { dataExportsPath } from "@/tests/support/data-export";
import { caseListPath } from "@/tests/support/letter-case";
import { buildSubscriptionOverview } from "@/tests/support/subscription-overview";

// The invented API address of playwright.config.ts; requestApi adds the
// path (lib/api/client.ts `buildRequestUrl`).
export const apiBaseUrl = "http://127.0.0.1:54398";

/** Tell whether a URL is `/api/v1/billing/subscription` of the mocked API. */
function isSubscriptionUrl(url: URL): boolean {
  return url.href === `${apiBaseUrl}/api/v1/billing/subscription`;
}

/** The body of `GET /api/v1/me` (generated API types). */
export type OwnAccountResponse = components["schemas"]["OwnAccountResponse"];

/**
 * Build the own account of the invented E2E user: an active user with a
 * complete profile, so the user pages show (UserRouteGuard).
 *
 * @param changedFields - Fields that differ from the default account.
 * @returns The account as `GET /api/v1/me` returns it.
 */
export function buildOwnAccountResponse(
  changedFields: Partial<OwnAccountResponse> = {},
): OwnAccountResponse {
  return {
    id: mockUserId,
    customer_number: "K-100001",
    email: mockUserEmail,
    first_name: "Amina",
    last_name: "Rahman",
    date_of_birth: "1990-04-12",
    address: {
      address_line: "Musterstraße 1",
      postal_code: "10115",
      city: "Berlin",
    },
    account_status: "active",
    role: "user",
    is_profile_complete: true,
    is_read_only: false,
    notification_settings: {
      reminder_email_enabled: true,
      reminder_push_enabled: false,
      reminder_days_before_deadline: [7, 3, 1],
    },
    created_at: "2026-11-02T09:15:00Z",
    ...changedFields,
  };
}

// Read the `aal` claim from the bearer token of a request, or undefined.
// The invented tokens are unsigned JWTs (mock-supabase-auth.ts).
function readRequestAssuranceLevel(authorizationHeader: string | undefined): unknown {
  const payloadPart = authorizationHeader?.split(" ")[1]?.split(".")[1];
  if (payloadPart === undefined) {
    return undefined;
  }
  const payload = JSON.parse(Buffer.from(payloadPart, "base64url").toString()) as {
    aal?: unknown;
  };
  return payload.aal;
}

// Refuse a user request like `get_current_user` (API_DESIGN §2.2, MEMORY
// D-211): 403 `mfa_required` when the user has a verified factor and the
// token is not at level `aal2`. Gives true when it answered.
async function refuseMissingSecondFactor(
  page: Page,
  route: Route,
): Promise<boolean> {
  const request = route.request();
  if (
    request.method() === "OPTIONS" ||
    !userHasVerifiedFactor(page) ||
    readRequestAssuranceLevel(request.headers().authorization) === "aal2"
  ) {
    return false;
  }
  await fulfillJson(route, 403, {
    type: "about:blank",
    title: "Invented E2E error",
    status: 403,
    detail: "Invented E2E error detail.",
    code: "mfa_required",
  });
  return true;
}

/**
 * Answer `GET /api/v1/cases` (useCaseList) with an empty list, so the home
 * page has no case lookup. It is a route of the context, so a route of the
 * page wins. mockGetOwnAccount calls it; a test that answers the account in
 * its own way and opens the home page calls it itself.
 *
 * @param page - The Playwright page.
 */
export async function mockEmptyCaseList(page: Page): Promise<void> {
  await page
    .context()
    .route(`${apiBaseUrl}${caseListPath}`, (route) =>
      fulfillJson(route, 200, { items: [] }),
    );
}

/**
 * Answer `GET /api/v1/me` (useOwnAccount, useLogIn) with the account, or
 * with 403 `mfa_required` like the server.
 * Other methods on the same path fall through to the next handler, and
 * at the end to the guard.
 *
 * The home page also reads the subscription, so this gives a running trial
 * as its default answer. It is a route of the context: a mockGetSubscription
 * of the test wins, also when it was called before. The same is true for the
 * data exports of the profile page and the push devices of the reminders page:
 * there are none by default. There is also no case, so the home page has no
 * case lookup.
 *
 * @param page - The Playwright page.
 * @param ownAccount - The account to return.
 */
export async function mockGetOwnAccount(
  page: Page,
  ownAccount: OwnAccountResponse = buildOwnAccountResponse(),
): Promise<void> {
  await page
    .context()
    .route(isSubscriptionUrl, (route) =>
      fulfillJson(route, 200, buildSubscriptionOverview()),
    );
  await page
    .context()
    .route(`${apiBaseUrl}/api/v1/me/push-subscriptions`, (route) =>
      fulfillJson(route, 200, { items: [] }),
    );
  await mockEmptyCaseList(page);
  await page.context().route(
    (url) => url.href === `${apiBaseUrl}${dataExportsPath}`,
    async (route) => {
      if (route.request().method() === "POST") {
        await route.fallback();
        return;
      }
      await fulfillJson(route, 200, { items: [] });
    },
  );
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me`,
    async (route) => {
      const method = route.request().method();
      if (method === "GET" || method === "OPTIONS") {
        if (!(await refuseMissingSecondFactor(page, route))) {
          await fulfillJson(route, 200, ownAccount);
        }
        return;
      }
      await route.fallback();
    },
  );
}

/**
 * Answer `GET /api/v1/billing/subscription` (useSubscriptionOverview).
 *
 * @param page - The Playwright page.
 * @param answer - The subscription overview, or the status and the code of
 *   an API error.
 */
export async function mockGetSubscription(
  page: Page,
  answer: SubscriptionOverview | { status: number; code: string },
): Promise<void> {
  await page.route(isSubscriptionUrl, async (route) => {
    if (!("status" in answer)) {
      await fulfillJson(route, 200, answer);
      return;
    }
    await fulfillJson(route, answer.status, {
      type: "about:blank",
      title: "Invented E2E error",
      status: answer.status,
      detail: "Invented E2E error detail.",
      code: answer.code,
    });
  });
}

/**
 * Answer `PATCH /api/v1/me` (useCompleteProfile, useChangeOwnAccount) with
 * the account and keep the body of each request. Call it after
 * mockGetOwnAccount or before it: other methods go to the next handler.
 *
 * @param page - The Playwright page.
 * @param changedAccount - The account that the save returns.
 * @returns The bodies of the requests, in order.
 */
export async function mockChangeOwnAccount(
  page: Page,
  changedAccount: OwnAccountResponse = buildOwnAccountResponse(),
): Promise<unknown[]> {
  const requestBodies: unknown[] = [];
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me`,
    async (route) => {
      if (route.request().method() !== "PATCH") {
        await route.fallback();
        return;
      }
      requestBodies.push(route.request().postDataJSON());
      if (!(await refuseMissingSecondFactor(page, route))) {
        await fulfillJson(route, 200, changedAccount);
      }
    },
  );
  return requestBodies;
}

/**
 * Answer `POST /api/v1/me/password` (useChangeOwnPassword) with 204 and
 * keep the bearer token of each request, so a test can check which
 * session sent it.
 *
 * @param page - The Playwright page.
 * @returns The `Authorization` headers of the requests, in order.
 */
export async function mockChangeOwnPassword(page: Page): Promise<string[]> {
  const authorizationHeaders: string[] = [];
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me/password`,
    async (route) => {
      const request = route.request();
      if (request.method() === "POST") {
        authorizationHeaders.push(request.headers()["authorization"] ?? "");
      }
      if (!(await refuseMissingSecondFactor(page, route))) {
        await fulfillJson(route, 204);
      }
    },
  );
  return authorizationHeaders;
}

/**
 * Let `POST /api/v1/me/password` fail with an API error, for example 403
 * `recent_login_required` when the reset link was opened too long ago.
 *
 * @param page - The Playwright page.
 * @param status - The HTTP status of the error.
 * @param code - The API error code.
 */
export async function mockChangeOwnPasswordError(
  page: Page,
  status: number,
  code: string,
): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me/password`,
    async (route) => {
      if (!(await refuseMissingSecondFactor(page, route))) {
        await fulfillJson(route, status, {
          type: "about:blank",
          title: "Invented E2E error",
          status,
          detail: "Invented E2E error detail.",
          code,
        });
      }
    },
  );
}

/**
 * Answer `GET /api/v1/me` with an API error as Problem Details with a
 * `code` (lib/api/client.ts reads `code`, `title` and `detail`), for
 * example 403 `account_deleted`.
 *
 * @param page - The Playwright page.
 * @param status - The HTTP status of the error.
 * @param code - The API error code.
 */
export async function mockGetOwnAccountError(
  page: Page,
  status: number,
  code: string,
): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me`,
    async (route) => {
      const method = route.request().method();
      if (method === "GET" || method === "OPTIONS") {
        await fulfillJson(route, status, {
          type: "about:blank",
          title: "Invented E2E error",
          status,
          detail: "Invented E2E error detail.",
          code,
        });
        return;
      }
      await route.fallback();
    },
  );
}

/**
 * Answer the admin access check `GET /api/v1/admin/authorities`
 * (AdminRouteGuard, MEMORY D-293): an empty list, or an API error with a
 * `code`, for example 403 `mfa_required`.
 *
 * @param page - The Playwright page.
 * @param refusal - The status and code of the error; leave out for access.
 * @returns The number of access checks the page sent so far.
 */
export async function mockAdminAccessCheck(
  page: Page,
  refusal?: { status: number; code: string },
): Promise<() => number> {
  let accessCheckCount = 0;
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/admin/authorities`,
    async (route) => {
      const method = route.request().method();
      if (method === "OPTIONS") {
        await answerOnlyThePreflight(route);
        return;
      }
      if (method !== "GET") {
        await route.fallback();
        return;
      }
      accessCheckCount += 1;
      if (refusal === undefined) {
        await fulfillJson(route, 200, { items: [] });
        return;
      }
      await fulfillJson(route, refusal.status, {
        type: "about:blank",
        title: "Invented E2E error",
        status: refusal.status,
        detail: "Invented E2E error detail.",
        code: refusal.code,
      });
    },
  );
  return () => accessCheckCount;
}

/**
 * Answer the admin access check like `require_admin_role` for an admin
 * (API_DESIGN §2.2, MEMORY D-293): 403 `mfa_required` while the bearer
 * token is not at level `aal2`, then an empty list. A 2FA setup in the
 * page changes the answer.
 *
 * @param page - The Playwright page.
 * @returns The number of access checks the page sent so far.
 */
export async function mockAdminAccessCheckByAssuranceLevel(
  page: Page,
): Promise<() => number> {
  let accessCheckCount = 0;
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/admin/authorities`,
    async (route) => {
      const request = route.request();
      if (request.method() === "OPTIONS") {
        await answerOnlyThePreflight(route);
        return;
      }
      if (request.method() !== "GET") {
        await route.fallback();
        return;
      }
      accessCheckCount += 1;
      if (readRequestAssuranceLevel(request.headers().authorization) === "aal2") {
        await fulfillJson(route, 200, { items: [] });
        return;
      }
      await fulfillJson(route, 403, {
        type: "about:blank",
        title: "Invented E2E error",
        status: 403,
        detail: "Invented E2E error detail.",
        code: "mfa_required",
      });
    },
  );
  return () => accessCheckCount;
}

/**
 * Hold `GET /api/v1/me`: it never answers, so a user page keeps showing
 * "Loading your account …" (UserRouteGuard).
 *
 * @param page - The Playwright page.
 */
export async function holdGetOwnAccount(page: Page): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me`,
    answerOnlyThePreflight,
  );
}

/**
 * Answer `POST /api/v1/registrations` (useCreateRegistration) with an API
 * error as Problem Details with a `code`, for example 409
 * `possible_existing_account`.
 *
 * @param page - The Playwright page.
 * @param status - The HTTP status of the error.
 * @param code - The API error code.
 */
export async function mockCreateRegistrationError(
  page: Page,
  status: number,
  code: string,
): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/registrations`,
    (route) =>
      fulfillJson(route, status, {
        type: "about:blank",
        title: "Invented E2E error",
        status,
        detail: "Invented E2E error detail.",
        code,
      }),
  );
}

/**
 * Hold `POST /api/v1/registrations`: it never answers, so the submit
 * button stays busy.
 *
 * @param page - The Playwright page.
 */
export async function holdCreateRegistration(page: Page): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/registrations`,
    answerOnlyThePreflight,
  );
}

/**
 * Take `POST /api/v1/registrations/verification-code` with 202, so the
 * neutral notice shows and the resend wait starts.
 *
 * @param page - The Playwright page.
 */
export async function mockResendVerificationCode(page: Page): Promise<void> {
  await page.route(
    (url) =>
      url.href === `${apiBaseUrl}/api/v1/registrations/verification-code`,
    (route) => fulfillJson(route, 202, {}),
  );
}

/**
 * Take `POST /api/v1/password-resets` with 202, so the password reset page
 * shows the neutral "request sent" notice.
 *
 * @param page - The Playwright page.
 */
export async function mockRequestPasswordReset(page: Page): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/password-resets`,
    (route) => fulfillJson(route, 202, {}),
  );
}

/**
 * Hold `POST /api/v1/password-resets`: it never answers, so the Send link
 * button stays busy.
 *
 * @param page - The Playwright page.
 */
export async function holdRequestPasswordReset(page: Page): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/password-resets`,
    answerOnlyThePreflight,
  );
}

/**
 * Confirm the code: `POST /api/v1/registrations/verify` answers 200.
 *
 * @param page - The Playwright page.
 */
export async function mockVerifyRegistration(page: Page): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/registrations/verify`,
    (route) => fulfillJson(route, 200, { account_status: "verified" }),
  );
}

/**
 * Let `POST /api/v1/registrations/verify` fail with an API error, for
 * example 400 `invalid_verification_code`.
 *
 * @param page - The Playwright page.
 * @param status - The HTTP status of the error.
 * @param code - The API error code.
 */
export async function mockVerifyRegistrationError(
  page: Page,
  status: number,
  code: string,
): Promise<void> {
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/registrations/verify`,
    (route) =>
      fulfillJson(route, status, {
        type: "about:blank",
        title: "Invented E2E error",
        status,
        detail: "Invented E2E error detail.",
        code,
      }),
  );
}
