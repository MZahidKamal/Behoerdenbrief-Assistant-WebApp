/**
 * E2E tests of the logout request (T-463; SECURITY §4.2; SCREENS §2.3): it
 * must reach the server before the login page loads as a new page. They use
 * real servers, because the proof is the request that arrived, not the one
 * that the browser started.
 */
import type { Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import {
  buildMockSupabaseSession,
  buildMockTotpFactor,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";
import {
  expect,
  test,
  type LocalServer,
  type RealServers,
} from "@/tests/e2e/support/real-servers";
import { buildSubscriptionOverview } from "@/tests/support/subscription-overview";

const logoutPath = "/auth/v1/logout";

/** Count the logout requests that arrived at the server. */
function countArrivedLogouts(authServer: LocalServer): number {
  return authServer.arrivedRequests.filter(
    (request) => request === `POST ${logoutPath}?scope=local`,
  ).length;
}

/** Collect the address of each login page that loads as a new page. */
function collectLoginPageLoads(page: Page): string[] {
  const loginPageLoads: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (request.isNavigationRequest() && url.pathname === "/login") {
      loginPageLoads.push(`${url.pathname}${url.search}`);
    }
  });
  return loginPageLoads;
}

/** Set the answers for a logged-in user on the home and profile page. */
function answerForUser(servers: RealServers): void {
  const session = buildMockSupabaseSession();
  servers.auth.answers = {
    [`POST ${logoutPath}`]: { status: 204 },
    "GET /auth/v1/user": { status: 200, body: session.user },
  };
  servers.api.answers = {
    "GET /api/v1/me": { status: 200, body: buildOwnAccountResponse() },
    "GET /api/v1/billing/subscription": {
      status: 200,
      body: buildSubscriptionOverview(),
    },
  };
}

/** Set the answers for an admin; the access check gives `accessAnswer`. */
function answerForAdmin(
  servers: RealServers,
  accessAnswer: { status: number; body: unknown },
): void {
  answerForUser(servers);
  servers.api.answers["GET /api/v1/me"] = {
    status: 200,
    body: buildOwnAccountResponse({ role: "admin" }),
  };
  servers.api.answers["GET /api/v1/admin/authorities"] = accessAnswer;
}

/** The body of an API error (API_DESIGN §3). */
function buildApiErrorAnswer(status: number, code: string) {
  return {
    status,
    body: { type: "about:blank", title: "Invented E2E error", status, code },
  };
}

/** Open a user page and wait for its Logout button. */
async function openPageWithLogoutButton(page: Page, path: string) {
  await openHydratedPage(page, path);
  const logoutButton = page.getByRole("button", {
    name: englishMessages.logout.button,
  });
  await expect(logoutButton).toBeVisible();
  return logoutButton;
}

for (const delayInMilliseconds of [0, 60, 300]) {
  test(`test_logout_button_request_arrives_with_${delayInMilliseconds}_ms_delay`, async ({
    page,
    servers,
  }) => {
    answerForUser(servers);
    servers.auth.delayInMilliseconds = delayInMilliseconds;
    await startLoggedIn(page);
    const logoutButton = await openPageWithLogoutButton(page, "/dashboard");
    const loginPageLoads = collectLoginPageLoads(page);

    await logoutButton.click();

    await expect(page).toHaveURL("/login");
    await expect(page.getByLabel(englishMessages.login.emailLabel)).toBeVisible();
    await expect.poll(() => countArrivedLogouts(servers.auth)).toBe(1);
    expect(loginPageLoads).toEqual(["/login"]);
  });
}

test("test_401_of_the_api_sends_one_logout_request", async ({
  page,
  servers,
}) => {
  answerForUser(servers);
  servers.auth.delayInMilliseconds = 300;
  servers.api.answers["GET /api/v1/billing/subscription"] = buildApiErrorAnswer(
    401,
    "session_expired",
  );
  await startLoggedIn(page);
  const loginPageLoads = collectLoginPageLoads(page);

  await page.goto("/dashboard");

  const loginPath = "/login?next=%2Fdashboard&reason=session_ended";
  await expect(page).toHaveURL(loginPath);
  await expect.poll(() => countArrivedLogouts(servers.auth)).toBe(1);
  expect(loginPageLoads).toEqual([loginPath]);
});

test("test_new_password_from_a_reset_link_sends_one_logout_request", async ({
  page,
  servers,
}) => {
  const resetTexts = englishMessages.passwordReset;
  answerForUser(servers);
  servers.auth.delayInMilliseconds = 300;
  servers.auth.answers["POST /auth/v1/verify"] = {
    status: 200,
    body: buildMockSupabaseSession(),
  };
  servers.api.answers["POST /api/v1/me/password"] = { status: 204 };
  const loginPageLoads = collectLoginPageLoads(page);
  await page.goto("/reset-password?token_hash=invented&type=recovery");

  for (const label of [
    resetTexts.newPasswordLabel,
    resetTexts.passwordRepeatLabel,
  ]) {
    await page.getByLabel(label, { exact: true }).fill("invented-password-1");
  }
  await page.getByRole("button", { name: resetTexts.newPasswordSubmit }).click();

  const loginPath = "/login?reason=password_changed";
  await expect(page).toHaveURL(loginPath);
  await expect.poll(() => countArrivedLogouts(servers.auth)).toBe(1);
  expect(loginPageLoads).toEqual([loginPath]);
});

test("test_cancel_in_the_2fa_step_sends_one_logout_request", async ({
  page,
  servers,
}) => {
  const loginTexts = englishMessages.login;
  answerForUser(servers);
  servers.auth.delayInMilliseconds = 300;
  servers.auth.answers["POST /auth/v1/token"] = {
    status: 200,
    body: buildMockSupabaseSession({
      factors: [buildMockTotpFactor("verified")],
    }),
  };
  await openHydratedPage(page, "/login");
  const emailField = page.getByLabel(loginTexts.emailLabel, { exact: true });
  await emailField.fill("amina.rahman@example.test");
  await page
    .getByLabel(loginTexts.passwordLabel, { exact: true })
    .fill("invented-password-1");
  await page
    .getByRole("button", { name: loginTexts.submit, exact: true })
    .click();

  await page.getByRole("button", { name: loginTexts.secondFactorCancel }).click();

  await expect(emailField).toBeVisible();
  await expect.poll(() => countArrivedLogouts(servers.auth)).toBe(1);
});

test("test_admin_log_in_again_sends_one_logout_request", async ({
  page,
  servers,
}) => {
  answerForAdmin(servers, buildApiErrorAnswer(403, "admin_session_expired"));
  servers.auth.delayInMilliseconds = 300;
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  const loginPageLoads = collectLoginPageLoads(page);
  await page.goto("/admin/authorities");

  await page
    .getByRole("button", { name: englishMessages.adminRouteGuard.logInAgainButton })
    .click();

  const loginPath =
    "/login?next=%2Fadmin%2Fauthorities&reason=session_ended";
  await expect(page).toHaveURL(loginPath);
  await expect.poll(() => countArrivedLogouts(servers.auth)).toBe(1);
  expect(loginPageLoads).toEqual([loginPath]);
});

test("test_silent_auth_server_opens_the_login_page_after_three_seconds", async ({
  page,
  servers,
}) => {
  answerForUser(servers);
  await startLoggedIn(page);
  const logoutButton = await openPageWithLogoutButton(page, "/dashboard");
  servers.auth.silentPath = logoutPath;

  const clickedAt = Date.now();
  await logoutButton.click();
  await page.waitForURL("/login", { waitUntil: "commit" });
  const waitedTime = Date.now() - clickedAt;

  expect(waitedTime).toBeGreaterThan(2900);
  expect(waitedTime).toBeLessThan(6000);
});

for (const [area, path, locale] of [
  ["user", "/profile", "en"],
  ["user", "/profile", "bn"],
  ["admin", "/admin/authorities", "en"],
] as const) {
  test(`test_no_${area}_content_shows_while_the_logout_waits_in_${locale}`, async ({
    page,
    servers,
  }) => {
    const messages = locale === "en" ? englishMessages : bengaliMessages;
    answerForAdmin(servers, { status: 200, body: { items: [] } });
    await setLocaleCookie(page, locale);
    await startLoggedIn(page, {
      assuranceLevel: "aal2",
      factors: [buildMockTotpFactor("verified")],
    });
    await openHydratedPage(page, path);
    const main = page.locator("main");
    const contentBefore = page.getByRole("navigation", {
      name: messages.userNavigation.navigationLabel,
    });
    if (area === "user") {
      await expect(contentBefore).toBeVisible();
      await expect(main).toContainText("Amina Rahman");
    } else {
      await expect(page.locator("[data-slot='admin-page']")).toBeVisible();
    }
    servers.auth.silentPath = logoutPath;

    await page.getByRole("button", { name: messages.logout.button }).click();

    // The text stands alone in the page until the login page loads.
    await expect(main).toHaveText(messages.userRouteGuard.loggingOutText, {
      timeout: 1000,
    });
    await expect(contentBefore).toHaveCount(0);
    expect(new URL(page.url()).pathname).toBe(path);
    await expect(page).toHaveURL("/login");
  });
}
