/**
 * E2E tests of the time limit for requests to Supabase Auth (T-467; SECURITY
 * §4.2; SCREENS §1.1, §2.3): a silent server leaves no page and no button
 * waiting, and a refresh that was cut off logs nobody out. They use real
 * servers, because a mock cannot stay silent, and because they check which
 * requests arrive.
 *
 * Only the clock of the page is moved, never the one of the servers: the limit
 * is a timer of the page, and a silent server is as silent after one second as
 * after ten. The first test waits in real time.
 */
import type { Page } from "@playwright/test";

import englishMessages from "@/messages/en.json";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import {
  buildMockSupabaseSession,
  buildMockTotpFactor,
  mockTotpFactorId,
  mockTotpSecret,
  startLoggedIn,
  startWithExpiredSession,
  supabaseSessionStorageKey,
  type MockSupabaseSessionOptions,
} from "@/tests/e2e/support/mock-supabase-auth";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";
import {
  expect,
  test,
  type LocalServer,
  type RealServers,
} from "@/tests/e2e/support/real-servers";
import { dataExportsPath } from "@/tests/support/data-export";
import { buildSubscriptionOverview } from "@/tests/support/subscription-overview";

const loginTexts = englishMessages.login;
const profileTexts = englishMessages.profile;
const guardTexts = englishMessages.userRouteGuard;
const networkErrorText = englishMessages.errors.network_error;

const limitInMilliseconds = 10_000;
const tokenPath = "/auth/v1/token";
const tokenKey = `POST ${tokenPath}`;
const refreshRequest = `${tokenKey}?grant_type=refresh_token`;
const passwordRequest = `${tokenKey}?grant_type=password`;
const factorPath = `/auth/v1/factors/${mockTotpFactorId}`;
const verifyKey = `POST ${factorPath}/verify`;
const verifiedFactors = [buildMockTotpFactor("verified")];

/** Count the requests that arrived at a server. */
function countArrived(server: LocalServer, request: string): number {
  return server.arrivedRequests.filter((arrived) => arrived === request).length;
}

/**
 * Lose every answer to one method and path. The preflight still gets its
 * answer, so the requests themselves arrive and can be counted.
 */
function loseEveryAnswer(server: LocalServer, requestKey: string): void {
  server.lostAnswerCounts[requestKey] = Number.POSITIVE_INFINITY;
}

/** Build a session with its own refresh token, as after a real refresh. */
function buildNextSession(options: MockSupabaseSessionOptions = {}) {
  return {
    ...buildMockSupabaseSession(options),
    refresh_token: "invented-e2e-next-refresh-token",
  };
}

/** Set the answers for a logged-in user, with or without 2FA. */
function answerForUser(servers: RealServers, hasSecondFactor = false): void {
  const factors = hasSecondFactor ? verifiedFactors : [];
  const session = buildNextSession({ factors });
  servers.auth.answers = {
    "POST /auth/v1/logout": { status: 204 },
    [tokenKey]: { status: 200, body: session },
    "GET /auth/v1/user": { status: 200, body: session.user },
    [`POST ${factorPath}/challenge`]: {
      status: 200,
      body: { id: "invented-challenge", type: "totp", expires_at: 4102444800 },
    },
    [verifyKey]: {
      status: 200,
      body: buildNextSession({
        assuranceLevel: "aal2",
        factors: verifiedFactors,
      }),
    },
  };
  servers.api.answers = {
    "GET /api/v1/me": { status: 200, body: buildOwnAccountResponse() },
    "PATCH /api/v1/me": { status: 200, body: buildOwnAccountResponse() },
    "POST /api/v1/me/password": { status: 204 },
    "GET /api/v1/billing/subscription": {
      status: 200,
      body: buildSubscriptionOverview(),
    },
    [`GET ${dataExportsPath}`]: { status: 200, body: { items: [] } },
  };
}

function getButton(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

/** Collect the path of each page that loads as a new page. */
function collectPageLoads(page: Page): string[] {
  const pageLoads: string[] = [];
  page.on("request", (request) => {
    if (request.isNavigationRequest()) {
      const url = new URL(request.url());
      pageLoads.push(`${url.pathname}${url.search}`);
    }
  });
  return pageLoads;
}

function readStoredSession(page: Page): Promise<string | null> {
  return page.evaluate(
    (storageKey) => window.localStorage.getItem(storageKey),
    supabaseSessionStorageKey,
  );
}

/** Let the stored access token run out while the page is open. */
async function expireStoredToken(page: Page): Promise<void> {
  await page.evaluate((storageKey) => {
    const session = JSON.parse(window.localStorage.getItem(storageKey) ?? "{}");
    session.expires_at = Math.floor(Date.now() / 1000) - 60;
    window.localStorage.setItem(storageKey, JSON.stringify(session));
  }, supabaseSessionStorageKey);
}

/** Wait for a request at the silent server, and let the limit run out. */
async function letRequestRunOut(
  page: Page,
  server: LocalServer,
  request: string,
  requestNumber = 1,
): Promise<void> {
  await expect
    .poll(() => countArrived(server, request))
    .toBeGreaterThanOrEqual(requestNumber);
  await page.clock.fastForward(limitInMilliseconds);
}

/**
 * Let auth-js give up on the first refresh of a page: three requests in its
 * window of 30 seconds.
 */
async function letWholeRefreshRunOut(
  page: Page,
  servers: RealServers,
): Promise<void> {
  for (const requestNumber of [1, 2, 3]) {
    await expect
      .poll(async () => {
        // The pause of auth-js between two tries.
        await page.clock.fastForward(100);
        return countArrived(servers.auth, refreshRequest);
      })
      .toBe(requestNumber);
    await page.clock.fastForward(limitInMilliseconds);
  }
}

async function expectProfile(page: Page): Promise<void> {
  await expect(page.locator("main")).toContainText("Amina Rahman");
}

/** The error of the route guard, on the page that the user opened. */
async function expectGuardError(page: Page, timeout?: number): Promise<void> {
  await expect(page.getByText(guardTexts.errorTitle)).toBeVisible({ timeout });
  await expect(page.getByText(networkErrorText)).toBeVisible();
  await expect(getButton(page, guardTexts.retryButton)).toBeEnabled();
  await expect(page).toHaveURL("/profile");
}

/** Every request that needs a login had a token. */
function expectOnlyRequestsWithToken(servers: RealServers): void {
  expect(servers.api.requestsWithoutToken).toEqual([]);
}

async function openProfile(page: Page): Promise<void> {
  await page.clock.install();
  await openHydratedPage(page, "/profile");
  await expectProfile(page);
}

/** Open the personal data form, and save another first name. */
async function saveFirstName(page: Page): Promise<void> {
  await getButton(page, profileTexts.editButton).click();
  await page
    .getByLabel(englishMessages.registration.firstNameLabel, { exact: true })
    .fill("Amena");
  await getButton(page, profileTexts.saveButton).click();
}

async function fillLogin(page: Page): Promise<void> {
  await page.getByLabel(loginTexts.emailLabel).fill("amina@example.test");
  await page
    .getByLabel(loginTexts.passwordLabel, { exact: true })
    .fill("invented-password");
}

/** The text of a cut-off, and no text about a wrong password or code. */
async function expectNetworkError(page: Page): Promise<void> {
  await expect(page.getByText(networkErrorText)).toBeVisible();
  await expect(page.getByText(loginTexts.invalidLoginText)).toHaveCount(0);
  for (const code of [
    "second_factor_code_wrong",
    "current_password_wrong",
  ] as const) {
    await expect(
      page.getByText(englishMessages.fieldErrors[code]),
    ).toHaveCount(0);
  }
}

test.describe("first load with an old token", () => {
  test.beforeEach(async ({ page, servers }) => {
    answerForUser(servers);
    await startWithExpiredSession(page);
  });

  test("test_silent_server_shows_the_error_after_ten_seconds", async ({
    page,
    servers,
  }) => {
    // Not even the preflight of the browser gets an answer.
    servers.auth.silentPath = tokenPath;
    const pageLoads = collectPageLoads(page);
    const startedAt = Date.now();

    await page.goto("/profile");
    await expectGuardError(page, 15_000);

    const waitedMilliseconds = Date.now() - startedAt;
    expect(waitedMilliseconds).toBeGreaterThan(9_000);
    expect(waitedMilliseconds).toBeLessThan(14_000);
    expect(pageLoads).toEqual(["/profile"]);
    expect(await readStoredSession(page)).not.toBeNull();
    expect(servers.api.arrivedRequests).toEqual([]);
  });

  test("test_endless_body_shows_the_error_too", async ({ page, servers }) => {
    servers.auth.endlessBodyPath = tokenPath;
    await page.clock.install();
    await page.goto("/profile");

    await letRequestRunOut(page, servers.auth, refreshRequest);

    await expectGuardError(page);
    expect(await readStoredSession(page)).not.toBeNull();
  });

  test("test_answer_shortly_before_the_limit_opens_the_page", async ({
    page,
    servers,
  }) => {
    const sendAnswer = servers.auth.holdAnswers(tokenKey);
    await page.clock.install();
    await page.goto("/profile");
    await expect
      .poll(() => countArrived(servers.auth, refreshRequest))
      .toBe(1);
    await page.clock.fastForward(8_000);
    await expect(page.getByText(guardTexts.loadingText)).toBeVisible();

    sendAnswer();

    await expectProfile(page);
    expect(countArrived(servers.auth, refreshRequest)).toBe(1);
  });

  test("test_page_goes_on_when_a_later_try_of_the_library_works", async ({
    page,
    servers,
  }) => {
    servers.auth.lostAnswerCounts[tokenKey] = 1;
    await page.clock.install();
    await page.goto("/profile");
    const pageLoads = collectPageLoads(page);
    const sendAnswer = servers.auth.holdAnswers(tokenKey);
    await letRequestRunOut(page, servers.auth, refreshRequest);
    await expectGuardError(page);

    sendAnswer();

    await expectProfile(page);
    expect(pageLoads).toEqual([]);
    expectOnlyRequestsWithToken(servers);
  });

  test("test_page_stays_when_the_library_has_given_up", async ({
    page,
    servers,
  }) => {
    loseEveryAnswer(servers.auth, tokenKey);
    await page.clock.install();
    await page.goto("/profile");
    const pageLoads = collectPageLoads(page);

    await letWholeRefreshRunOut(page, servers);

    await expectGuardError(page);
    expect(pageLoads).toEqual([]);
    expect(await readStoredSession(page)).not.toBeNull();
    expect(servers.api.arrivedRequests).toEqual([]);
  });

  test("test_try_again_works_directly_after_the_library_gave_up", async ({
    page,
    servers,
  }) => {
    loseEveryAnswer(servers.auth, tokenKey);
    await page.clock.install();
    await page.goto("/profile");
    await letWholeRefreshRunOut(page, servers);
    await expectGuardError(page);
    const requestCount = countArrived(servers.auth, refreshRequest);
    servers.auth.lostAnswerCounts = {};

    await getButton(page, guardTexts.retryButton).click();

    await expectProfile(page);
    expect(countArrived(servers.auth, refreshRequest)).toBe(requestCount + 1);
  });

  test("test_try_again_shows_the_error_again_for_a_silent_server", async ({
    page,
    servers,
  }) => {
    loseEveryAnswer(servers.auth, tokenKey);
    await page.clock.install();
    await page.goto("/profile");
    await letWholeRefreshRunOut(page, servers);
    await expectGuardError(page);
    const requestCount = countArrived(servers.auth, refreshRequest);

    await getButton(page, guardTexts.retryButton).click();
    await letRequestRunOut(page, servers.auth, refreshRequest, requestCount + 1);

    await expectGuardError(page);
    expect(await readStoredSession(page)).not.toBeNull();
  });

  test("test_clear_refusal_leads_to_the_login_page", async ({
    page,
    servers,
  }) => {
    servers.auth.answers[tokenKey] = {
      status: 400,
      body: { code: "refresh_token_already_used", message: "Invented refusal" },
    };

    await page.goto("/profile");

    await expect(page).toHaveURL("/login?next=%2Fprofile");
    await expect(page.getByLabel(loginTexts.emailLabel)).toBeVisible();
    expect(await readStoredSession(page)).toBeNull();
  });

  test("test_rate_limit_is_no_refusal_of_the_session", async ({
    page,
    servers,
  }) => {
    servers.auth.answers[tokenKey] = {
      status: 429,
      body: { code: "over_request_rate_limit", message: "Invented limit" },
    };
    await page.clock.install();
    await page.goto("/profile");
    await expect
      .poll(() => countArrived(servers.auth, refreshRequest))
      .toBeGreaterThanOrEqual(1);
    await page.clock.fastForward(limitInMilliseconds);

    await expectGuardError(page);
    expect(await readStoredSession(page)).not.toBeNull();
  });

  test("test_other_tab_that_refreshed_opens_this_page", async ({
    page,
    context,
    servers,
  }) => {
    servers.auth.lostAnswerCounts[tokenKey] = 1;
    await page.goto("/profile");
    await expect
      .poll(() => countArrived(servers.auth, refreshRequest))
      .toBe(1);

    const otherTab = await context.newPage();
    await openHydratedPage(otherTab, "/profile");
    await expectProfile(otherTab);

    // The library of this tab still waits for its lost answer.
    await expectProfile(page);
    expect(countArrived(servers.auth, refreshRequest)).toBe(2);
    expectOnlyRequestsWithToken(servers);
  });

  test("test_login_page_offers_the_form_and_logs_in", async ({
    page,
    servers,
  }) => {
    loseEveryAnswer(servers.auth, tokenKey);
    await page.clock.install();
    await page.goto("/login?next=%2Fprofile");
    await expect(
      page.getByText(englishMessages.loggedInUserRedirect.loadingText),
    ).toBeVisible();
    await letRequestRunOut(page, servers.auth, refreshRequest);
    await expect(page.getByLabel(loginTexts.emailLabel)).toBeVisible();
    await fillLogin(page);
    servers.auth.lostAnswerCounts = {};

    await getButton(page, loginTexts.submit).click();

    await expect(page).toHaveURL("/profile");
    await expectProfile(page);
  });
});

test.describe("an open page whose token runs out", () => {
  test.beforeEach(async ({ page, servers }) => {
    answerForUser(servers);
    await startLoggedIn(page);
    await openProfile(page);
    await expireStoredToken(page);
  });

  test("test_save_fails_with_a_normal_error_and_the_page_stays", async ({
    page,
    servers,
  }) => {
    loseEveryAnswer(servers.auth, tokenKey);
    const pageLoads = collectPageLoads(page);

    await saveFirstName(page);
    await letRequestRunOut(page, servers.auth, refreshRequest);

    await expect(page.getByText(networkErrorText)).toBeVisible();
    await expect(getButton(page, profileTexts.saveButton)).toBeEnabled();
    await expect(
      page.getByLabel(englishMessages.registration.firstNameLabel, {
        exact: true,
      }),
    ).toHaveValue("Amena");
    expect(pageLoads).toEqual([]);
    expect(await readStoredSession(page)).not.toBeNull();
    expect(countArrived(servers.api, "PATCH /api/v1/me")).toBe(0);
    expect(countArrived(servers.auth, "POST /auth/v1/logout?scope=local")).toBe(
      0,
    );
    expectOnlyRequestsWithToken(servers);
  });

  test("test_second_save_works_directly_after_the_library_gave_up", async ({
    page,
    servers,
  }) => {
    loseEveryAnswer(servers.auth, tokenKey);
    await saveFirstName(page);
    await letWholeRefreshRunOut(page, servers);
    await expect(page.getByText(networkErrorText)).toBeVisible();
    servers.auth.lostAnswerCounts = {};

    await getButton(page, profileTexts.saveButton).click();

    await expect(page.getByText(profileTexts.savedText)).toBeVisible();
    expect(countArrived(servers.api, "PATCH /api/v1/me")).toBe(1);
    expectOnlyRequestsWithToken(servers);
  });

  test("test_save_works_with_a_slow_server", async ({ page, servers }) => {
    const sendAnswer = servers.auth.holdAnswers(tokenKey);
    await saveFirstName(page);
    await expect
      .poll(() => countArrived(servers.auth, refreshRequest))
      .toBe(1);
    await page.clock.fastForward(8_000);

    sendAnswer();

    await expect(page.getByText(profileTexts.savedText)).toBeVisible();
    expectOnlyRequestsWithToken(servers);
  });

  test("test_save_uses_the_session_of_another_tab", async ({
    page,
    context,
    servers,
  }) => {
    servers.auth.lostAnswerCounts[tokenKey] = 1;
    await saveFirstName(page);
    await expect
      .poll(() => countArrived(servers.auth, refreshRequest))
      .toBe(1);

    const otherTab = await context.newPage();
    await openHydratedPage(otherTab, "/profile");
    await expectProfile(otherTab);
    await page.clock.fastForward(limitInMilliseconds);

    await expect(page.getByText(profileTexts.savedText)).toBeVisible();
    expect(countArrived(servers.auth, refreshRequest)).toBe(2);
    expectOnlyRequestsWithToken(servers);
  });
});

test.describe("a login", () => {
  test.beforeEach(async ({ page, servers }) => {
    answerForUser(servers);
    await page.clock.install();
    await openHydratedPage(page, "/login");
    await fillLogin(page);
  });

  test("test_login_button_is_free_again_and_no_late_login_follows", async ({
    page,
    servers,
  }) => {
    const sendLateAnswer = servers.auth.holdAnswers(tokenKey);
    await getButton(page, loginTexts.submit).click();
    await letRequestRunOut(page, servers.auth, passwordRequest);

    await expectNetworkError(page);
    await expect(getButton(page, loginTexts.submit)).toBeEnabled();
    sendLateAnswer();
    // Long enough for the answer to reach the browser.
    await page.waitForTimeout(500);

    expect(await readStoredSession(page)).toBeNull();
    await expect(page).toHaveURL("/login");
    expect(servers.api.arrivedRequests).toEqual([]);
  });

  test("test_login_works_with_a_slow_server", async ({ page, servers }) => {
    const sendAnswer = servers.auth.holdAnswers(tokenKey);
    await getButton(page, loginTexts.submit).click();
    await expect
      .poll(() => countArrived(servers.auth, passwordRequest))
      .toBe(1);
    await page.clock.fastForward(8_000);

    sendAnswer();

    await expect(page).toHaveURL("/dashboard");
  });
});

test("test_lost_answer_of_a_code_check_is_no_wrong_code", async ({
  page,
  servers,
}) => {
  answerForUser(servers, true);
  await startLoggedIn(page, { factors: verifiedFactors });
  await page.clock.install();
  await page.goto("/login");
  await page.getByLabel(loginTexts.secondFactorCodeLabel).fill("123456");
  servers.auth.lostAnswerCounts[verifyKey] = 1;
  await getButton(page, loginTexts.secondFactorSubmit).click();
  await letRequestRunOut(page, servers.auth, verifyKey);

  await expectNetworkError(page);
  await expect(getButton(page, loginTexts.secondFactorSubmit)).toBeEnabled();
  await expect(page).toHaveURL("/login");

  // The server has checked the code, so its session is at `aal2` now.
  servers.auth.answers[tokenKey] = servers.auth.answers[verifyKey];
  await getButton(page, loginTexts.secondFactorSubmit).click();
  await expect(page).toHaveURL("/dashboard");
});

test("test_code_check_works_with_a_slow_server", async ({ page, servers }) => {
  answerForUser(servers, true);
  await startLoggedIn(page, { factors: verifiedFactors });
  await page.clock.install();
  await page.goto("/login");
  await page.getByLabel(loginTexts.secondFactorCodeLabel).fill("123456");
  const sendAnswer = servers.auth.holdAnswers(verifyKey);
  await getButton(page, loginTexts.secondFactorSubmit).click();
  await expect.poll(() => countArrived(servers.auth, verifyKey)).toBe(1);
  await page.clock.fastForward(8_000);

  sendAnswer();

  await expect(page).toHaveURL("/dashboard");
  expect(countArrived(servers.auth, verifyKey)).toBe(1);
});

/** Open the password form of the profile, and fill it. */
async function fillPasswordChange(page: Page): Promise<void> {
  await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
  await getButton(page, profileTexts.changePasswordButton).click();
  for (const [label, value] of [
    [profileTexts.currentPasswordLabel, "invented-password-1"],
    [profileTexts.newPasswordLabel, "invented-password-2"],
    [profileTexts.passwordRepeatLabel, "invented-password-2"],
  ]) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
}

test("test_password_change_works_with_a_slow_server", async ({
  page,
  servers,
}) => {
  answerForUser(servers);
  await startLoggedIn(page);
  await openProfile(page);
  await fillPasswordChange(page);
  const sendAnswer = servers.auth.holdAnswers(tokenKey);
  await getButton(page, profileTexts.savePasswordButton).click();
  await expect.poll(() => countArrived(servers.auth, passwordRequest)).toBe(1);
  await page.clock.fastForward(8_000);

  sendAnswer();

  await expect(page.getByText(profileTexts.passwordChangedText)).toBeVisible();
  expect(countArrived(servers.auth, passwordRequest)).toBe(1);
});

test("test_password_change_with_a_silent_server_frees_the_button", async ({
  page,
  servers,
}) => {
  answerForUser(servers);
  await startLoggedIn(page);
  await openProfile(page);
  await fillPasswordChange(page);
  loseEveryAnswer(servers.auth, tokenKey);
  const sendButton = getButton(page, profileTexts.savePasswordButton);
  await sendButton.click();
  await letRequestRunOut(page, servers.auth, passwordRequest);

  await expectNetworkError(page);
  await expect(sendButton).toBeEnabled();
  expect(countArrived(servers.api, "POST /api/v1/me/password")).toBe(0);

  servers.auth.lostAnswerCounts = {};
  await sendButton.click();
  await expect(page.getByText(profileTexts.passwordChangedText)).toBeVisible();
});

/** Start the 2FA setup, and send a code whose answer gets lost. */
async function loseTheSetupAnswer(
  page: Page,
  servers: RealServers,
): Promise<void> {
  answerForUser(servers);
  servers.auth.answers["POST /auth/v1/factors"] = {
    status: 200,
    body: {
      id: mockTotpFactorId,
      type: "totp",
      totp: { qr_code: "<svg/>", secret: mockTotpSecret, uri: "otpauth://x" },
    },
  };
  await startLoggedIn(page);
  await openProfile(page);
  await getButton(page, profileTexts.turnOnTwoFactorButton).click();
  await page.getByLabel(profileTexts.twoFactorCodeLabel).fill("123456");
  servers.auth.lostAnswerCounts[verifyKey] = 1;
  await getButton(page, profileTexts.confirmTwoFactorButton).click();
  await letRequestRunOut(page, servers.auth, verifyKey);
  // The server has turned 2FA on, and lifted the session.
  const session = buildNextSession({
    assuranceLevel: "aal2",
    factors: verifiedFactors,
  });
  servers.auth.answers[tokenKey] = { status: 200, body: session };
  servers.auth.answers["GET /auth/v1/user"] = {
    status: 200,
    body: session.user,
  };
  await expectNetworkError(page);
}

test("test_second_try_ends_a_setup_whose_answer_was_lost", async ({
  page,
  servers,
}) => {
  await loseTheSetupAnswer(page, servers);

  await getButton(page, profileTexts.confirmTwoFactorButton).click();

  await expect(page.getByText(profileTexts.twoFactorTurnedOnText)).toBeVisible();
  await expect(page.getByText(profileTexts.twoFactorOnText)).toBeVisible();
  expect(await readStoredSession(page)).toContain("verified");
});

test("test_cancel_removes_a_factor_whose_setup_answer_was_lost", async ({
  page,
  servers,
}) => {
  await loseTheSetupAnswer(page, servers);
  // The server removes a verified factor only for the lifted session, and the
  // browser gets that one with a refresh.
  const removeRequest = `DELETE ${factorPath}`;
  servers.auth.answers[removeRequest] = {
    status: 422,
    body: { code: "insufficient_aal", message: "Invented refusal" },
  };
  const sendRefreshAnswer = servers.auth.holdAnswers(tokenKey);

  await getButton(page, profileTexts.cancelButton).click();
  await expect
    .poll(() => countArrived(servers.auth, refreshRequest))
    .toBe(1);
  servers.auth.answers[removeRequest] = {
    status: 200,
    body: { id: mockTotpFactorId },
  };
  sendRefreshAnswer();

  await expect
    .poll(() => servers.auth.arrivedRequests.slice(-3))
    .toEqual([refreshRequest, removeRequest, "GET /auth/v1/user"]);
});

test("test_lost_answer_of_turning_2fa_off_ends_with_the_right_state", async ({
  page,
  servers,
}) => {
  answerForUser(servers, true);
  servers.auth.answers[`DELETE ${factorPath}`] = {
    status: 200,
    body: { id: mockTotpFactorId },
  };
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: verifiedFactors,
  });
  await openProfile(page);
  await getButton(page, profileTexts.turnOffTwoFactorButton).click();
  await page.getByLabel(profileTexts.twoFactorCodeLabel).fill("123456");
  servers.auth.lostAnswerCounts[`DELETE ${factorPath}`] = 1;
  await getButton(page, profileTexts.turnOffTwoFactorButton).click();
  await expect
    .poll(() => countArrived(servers.auth, `DELETE ${factorPath}`))
    .toBe(1);
  // The server has removed the factor.
  servers.auth.answers["GET /auth/v1/user"] = {
    status: 200,
    body: buildNextSession().user,
  };
  await page.clock.fastForward(limitInMilliseconds);

  await expect(page.getByText(profileTexts.twoFactorOffText)).toBeVisible();
  await expect(
    page.getByText(profileTexts.twoFactorTurnedOffText),
  ).toBeVisible();
});

test("test_silent_server_ends_the_check_of_a_recovery_link", async ({
  page,
  servers,
}) => {
  loseEveryAnswer(servers.auth, "POST /auth/v1/verify");
  await page.clock.install();
  await page.goto("/reset-password?token_hash=invented-hash&type=recovery");
  await letRequestRunOut(page, servers.auth, "POST /auth/v1/verify");

  await expect(page.getByText(networkErrorText)).toBeVisible();
  await expect(
    page.getByRole("textbox", {
      name: englishMessages.passwordReset.emailLabel,
    }),
  ).toBeEnabled();
});
