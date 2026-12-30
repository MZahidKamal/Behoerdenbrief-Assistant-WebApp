/**
 * E2E tests of the end of a session (T-464; SECURITY §4.2; SCREENS §1.1,
 * §2.3): with every state of the token and of the network, in the middle of a
 * change, and in another tab, the content leaves the page at once, and exactly
 * one login page loads. They use real servers, because they count the requests
 * that arrived.
 */
import type { Page } from "@playwright/test";

import englishMessages from "@/messages/en.json";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import {
  buildMockSupabaseSession,
  buildMockTotpFactor,
  mockTotpFactorId,
  startLoggedIn,
  supabaseSessionStorageKey,
} from "@/tests/e2e/support/mock-supabase-auth";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";
import {
  expect,
  test,
  type LocalServer,
  type RealServers,
} from "@/tests/e2e/support/real-servers";
import { buildPdfFile, chooseFiles } from "@/tests/e2e/support/upload-page";
import { dataExportsPath } from "@/tests/support/data-export";
import { buildSubscriptionOverview } from "@/tests/support/subscription-overview";

const profileTexts = englishMessages.profile;
const refreshRequest = "POST /auth/v1/token?grant_type=refresh_token";
const changeUnconfirmedPath =
  "/login?next=%2Fprofile&reason=change_unconfirmed";

/** Count the requests that arrived at a server. */
function countArrived(server: LocalServer, request: string): number {
  return server.arrivedRequests.filter((arrived) => arrived === request).length;
}

function countLogouts(servers: RealServers): number {
  return countArrived(servers.auth, "POST /auth/v1/logout?scope=local");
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

/** Set the answers for a logged-in user, with or without 2FA. */
function answerForUser(servers: RealServers, hasSecondFactor = false): void {
  const factors = hasSecondFactor ? [buildMockTotpFactor("verified")] : [];
  const session = buildMockSupabaseSession({ factors });
  servers.auth.answers = {
    "POST /auth/v1/logout": { status: 204 },
    "POST /auth/v1/token": { status: 200, body: session },
    "GET /auth/v1/user": { status: 200, body: session.user },
    [`POST /auth/v1/factors/${mockTotpFactorId}/challenge`]: {
      status: 200,
      body: { id: "invented-challenge", type: "totp", expires_at: 4102444800 },
    },
    [`POST /auth/v1/factors/${mockTotpFactorId}/verify`]: {
      status: 200,
      body: buildMockSupabaseSession({ assuranceLevel: "aal2", factors }),
    },
  };
  servers.api.answers = {
    "GET /api/v1/me": { status: 200, body: buildOwnAccountResponse() },
    "GET /api/v1/billing/subscription": {
      status: 200,
      body: buildSubscriptionOverview(),
    },
    [`GET ${dataExportsPath}`]: { status: 200, body: { items: [] } },
  };
}

/** Let "Prepare my data" get `403 mfa_required`. */
function refuseDataExport(servers: RealServers): void {
  servers.api.answers[`POST ${dataExportsPath}`] = {
    status: 403,
    body: {
      type: "about:blank",
      title: "Invented E2E error",
      status: 403,
      code: "mfa_required",
      instance: dataExportsPath,
    },
  };
}

/** Click "Prepare my data", and wait until its `403` has arrived. */
async function getMfaRequired(page: Page): Promise<void> {
  const refusal = page.waitForResponse(
    (response) =>
      response.status() === 403 && response.url().endsWith(dataExportsPath),
  );
  await getButton(page, englishMessages.dataExport.startButton).click();
  await (await refusal).finished();
}

function getButton(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

/** Open the profile page, which shows the name of the user. */
async function openProfile(page: Page): Promise<void> {
  await openHydratedPage(page, "/profile");
  await expect(page.locator("main")).toContainText("Amina Rahman");
  await expect(getButton(page, englishMessages.logout.button)).toBeVisible();
}

/** Send the password form of a user with 2FA. */
async function sendPasswordChange(page: Page): Promise<void> {
  await getButton(page, profileTexts.changePasswordButton).click();
  for (const [label, value] of [
    [profileTexts.currentPasswordLabel, "invented-password-1"],
    [profileTexts.newPasswordLabel, "invented-password-2"],
    [profileTexts.passwordRepeatLabel, "invented-password-2"],
    [profileTexts.twoFactorCodeLabel, "123456"],
  ]) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
  await getButton(page, profileTexts.savePasswordButton).click();
}

async function clickLogOut(page: Page): Promise<void> {
  await getButton(page, englishMessages.logout.button).click();
}

/** The logout text stands alone, long before the 3 seconds are over. */
async function expectNoContent(page: Page): Promise<void> {
  await expect(page.locator("main")).toHaveText(
    englishMessages.userRouteGuard.loggingOutText,
    { timeout: 1000 },
  );
}

/** The login form is there, and the browser holds no session. */
async function expectLoginPage(page: Page, path: string): Promise<void> {
  await expect(page).toHaveURL(path);
  await expect(page.getByLabel(englishMessages.login.emailLabel)).toBeVisible();
  expect(await readStoredSession(page)).toBeNull();
}

for (const { state, isExpired, prepare, logoutCount } of [
  {
    state: "good_token_and_slow_server",
    isExpired: false,
    prepare: (auth: LocalServer) => {
      auth.delayInMilliseconds = 700;
    },
    logoutCount: 1,
  },
  {
    state: "expired_token_and_slow_server",
    isExpired: true,
    prepare: (auth: LocalServer) => {
      auth.delayInMilliseconds = 400;
    },
    logoutCount: 1,
  },
  {
    state: "expired_token_and_no_network",
    isExpired: true,
    prepare: (auth: LocalServer) => {
      auth.isUnreachable = true;
    },
    logoutCount: 0,
  },
  {
    state: "expired_token_and_silent_server",
    isExpired: true,
    prepare: (auth: LocalServer) => {
      auth.silentPath = "/auth/v1/token";
    },
    logoutCount: 0,
  },
]) {
  test(`test_log_out_with_${state}`, async ({ page, servers }) => {
    answerForUser(servers);
    await startLoggedIn(page);
    await openProfile(page);
    const loginPageLoads = collectLoginPageLoads(page);
    if (isExpired) {
      await expireStoredToken(page);
    }
    prepare(servers.auth);

    const loginPageRequest = page.waitForRequest(
      (request) =>
        request.isNavigationRequest() &&
        new URL(request.url()).pathname === "/login",
      { timeout: 5000 },
    );
    await clickLogOut(page);
    await expectNoContent(page);
    await loginPageRequest;

    await expectLoginPage(page, "/login");
    expect(loginPageLoads).toEqual(["/login"]);
    expect(countLogouts(servers)).toBe(logoutCount);
  });
}

test("test_late_refresh_answer_brings_no_session_back", async ({
  page,
  context,
  servers,
}) => {
  answerForUser(servers);
  await startLoggedIn(page);
  await openProfile(page);
  // A second tab without the app hears every change of the browser storage.
  const observerTab = await context.newPage();
  await observerTab.route(
    (url) => url.pathname === "/observer",
    (route) => route.fulfill({ contentType: "text/html", body: "Observer" }),
  );
  await observerTab.goto("/observer");
  // The login page waits, so the old page is still there for the answer.
  const loginPageHold = Promise.withResolvers<void>();
  await page.route(
    (url) => url.pathname === "/login",
    async (route) => {
      await loginPageHold.promise;
      await route.continue();
    },
  );
  const loginPageLoads = collectLoginPageLoads(page);
  const sendRefreshAnswer = servers.auth.holdAnswers("POST /auth/v1/token");
  const sessionChanges = await observerTab.evaluateHandle((storageKey) => {
    const changes: string[] = [];
    window.addEventListener("storage", ({ key, newValue }) => {
      if (key === storageKey) {
        changes.push(newValue === null ? "removed" : "saved");
      }
    });
    return changes;
  }, supabaseSessionStorageKey);
  await expireStoredToken(page);
  await expect.poll(() => sessionChanges.jsonValue()).toEqual(["saved"]);
  const loginPageRequest = page.waitForRequest(
    (request) => new URL(request.url()).pathname === "/login",
  );
  await clickLogOut(page);
  await expectNoContent(page);
  await loginPageRequest;
  expect(countArrived(servers.auth, refreshRequest)).toBe(1);
  expect(await readStoredSession(observerTab)).toBeNull();

  const refreshAnswer = page.waitForResponse((response) =>
    response.url().endsWith("/token?grant_type=refresh_token"),
  );
  sendRefreshAnswer();
  await (await refreshAnswer).finished();
  loginPageHold.resolve();

  await expectLoginPage(page, "/login");
  expect(await sessionChanges.jsonValue()).toEqual(["saved", "removed"]);
  expect(loginPageLoads).toEqual(["/login"]);
  expect(countLogouts(servers)).toBe(0);
});

for (const tokenState of ["good", "expired"] as const) {
  test(`test_other_tab_notices_the_logout_with_${tokenState}_token`, async ({
    page,
    context,
    servers,
  }) => {
    answerForUser(servers);
    await startLoggedIn(page);
    await openProfile(page);
    const otherTab = await context.newPage();
    await openProfile(otherTab);
    const loginPageLoads = collectLoginPageLoads(otherTab);
    if (tokenState === "expired") {
      servers.auth.silentPath = "/auth/v1/token";
      await expireStoredToken(page);
    }

    await clickLogOut(page);

    await expectLoginPage(page, "/login");
    const pathOfOtherTab = "/login?next=%2Fprofile&reason=session_ended";
    await expectLoginPage(otherTab, pathOfOtherTab);
    expect(loginPageLoads).toEqual([pathOfOtherTab]);
    expect(countLogouts(servers)).toBe(tokenState === "good" ? 1 : 0);
  });
}

test("test_logout_in_another_tab_during_a_password_change_with_2fa", async ({
  page,
  context,
  servers,
}) => {
  answerForUser(servers, true);
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await openProfile(page);
  const verifyRequest = `POST /auth/v1/factors/${mockTotpFactorId}/verify`;
  servers.auth.holdAnswers(verifyRequest);
  await sendPasswordChange(page);
  await expect.poll(() => countArrived(servers.auth, verifyRequest)).toBe(1);
  const loginPageLoads = collectLoginPageLoads(page);

  // The other tab gets the session that waits for its code, and ends it.
  const otherTab = await context.newPage();
  await openHydratedPage(otherTab, "/login");
  await getButton(otherTab, englishMessages.login.secondFactorCancel).click();

  await expectLoginPage(page, changeUnconfirmedPath);
  await expect(
    page.getByText(englishMessages.login.changeUnconfirmedText),
  ).toBeVisible();
  expect(loginPageLoads).toEqual([changeUnconfirmedPath]);
  expect(countLogouts(servers)).toBe(1);
  expect(countArrived(servers.api, "POST /api/v1/me/password")).toBe(0);
});

test("test_mfa_required_waits_for_a_running_save", async ({
  page,
  servers,
}) => {
  answerForUser(servers);
  refuseDataExport(servers);
  servers.api.answers["PATCH /api/v1/me"] = {
    status: 200,
    body: buildOwnAccountResponse(),
  };
  await startLoggedIn(page);
  await openProfile(page);
  const loginPageLoads = collectLoginPageLoads(page);
  const saveEnds: string[] = [];
  page.on("requestfinished", (request) => {
    if (request.method() === "PATCH") {
      saveEnds.push("saved");
    }
  });
  page.on("requestfailed", (request) => {
    if (request.method() === "PATCH") {
      saveEnds.push("stopped");
    }
  });
  const sendSaveAnswer = servers.api.holdAnswers("PATCH /api/v1/me");
  await getButton(page, profileTexts.editButton).click();
  await page
    .getByLabel(englishMessages.registration.firstNameLabel, { exact: true })
    .fill("Amena");
  await getButton(page, profileTexts.saveButton).click();
  await expect
    .poll(() => countArrived(servers.api, "PATCH /api/v1/me"))
    .toBe(1);

  await getMfaRequired(page);
  expect(loginPageLoads).toEqual([]);
  sendSaveAnswer();

  await expect.poll(() => saveEnds).toEqual(["saved"]);
  await expectLoginPage(page, changeUnconfirmedPath);
  await expect(
    page.getByText(englishMessages.login.changeUnconfirmedText),
  ).toBeVisible();
  expect(saveEnds).toEqual(["saved"]);
  expect(loginPageLoads).toEqual([changeUnconfirmedPath]);
  expect(countLogouts(servers)).toBe(1);
  // Nothing is sent a second time.
  expect(countArrived(servers.api, "PATCH /api/v1/me")).toBe(1);
  expect(countArrived(servers.api, `POST ${dataExportsPath}`)).toBe(1);
});

/** Start an upload that waits for its answer, and open the profile page. */
async function openProfileDuringUpload(page: Page, servers: RealServers) {
  servers.api.answers["POST /api/v1/letters"] = {
    status: 201,
    body: { transaction_number: "V-2026-000002" },
  };
  await openHydratedPage(page, "/upload");
  const loginPageLoads = collectLoginPageLoads(page);
  const questions: string[] = [];
  page.on("dialog", (dialog) => {
    questions.push(dialog.type());
    void dialog.accept();
  });
  const sendUploadAnswer = servers.api.holdAnswers("POST /api/v1/letters");
  await chooseFiles(page, [buildPdfFile("invented.pdf")]);
  await getButton(page, englishMessages.letterUpload.sendButton).click();
  await expect
    .poll(() => countArrived(servers.api, "POST /api/v1/letters"))
    .toBe(1);
  await page
    .getByRole("link", { name: englishMessages.userNavigation.profileLink })
    .first()
    .click();
  await expect(page).toHaveURL("/profile");
  return { loginPageLoads, questions, sendUploadAnswer };
}

test("test_missing_2fa_code_waits_for_a_running_upload_without_a_question", async ({
  page,
  servers,
}) => {
  answerForUser(servers, true);
  refuseDataExport(servers);
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  const { loginPageLoads, questions, sendUploadAnswer } =
    await openProfileDuringUpload(page, servers);
  // A wrong code in the password form leaves a session without the 2FA step.
  const verifyPath = `/auth/v1/factors/${mockTotpFactorId}/verify`;
  servers.auth.answers[`POST ${verifyPath}`] = {
    status: 422,
    body: { code: "mfa_verification_failed", message: "Invented wrong code" },
  };
  const wrongCodeAnswer = page.waitForResponse((response) =>
    response.url().endsWith(verifyPath),
  );
  await sendPasswordChange(page);
  await (await wrongCodeAnswer).finished();

  await getMfaRequired(page);
  expect(loginPageLoads).toEqual([]);
  sendUploadAnswer();

  await page.waitForURL(({ pathname }) => pathname === "/login");
  expect(questions).toEqual([]);
  await expect(page).toHaveURL(changeUnconfirmedPath);
  await expect(
    page.getByLabel(englishMessages.login.secondFactorCodeLabel),
  ).toBeVisible();
  await expect(
    page.getByText(englishMessages.login.changeUnconfirmedText),
  ).toBeVisible();
  expect(loginPageLoads).toEqual([changeUnconfirmedPath]);
  // The session stays; only its code is missing.
  expect(countLogouts(servers)).toBe(0);
  expect(countArrived(servers.api, "POST /api/v1/letters")).toBe(1);
});

test("test_mfa_required_waits_for_a_running_upload_and_then_logs_out", async ({
  page,
  servers,
}) => {
  answerForUser(servers);
  refuseDataExport(servers);
  await startLoggedIn(page);
  const { loginPageLoads, questions, sendUploadAnswer } =
    await openProfileDuringUpload(page, servers);

  await getMfaRequired(page);
  expect(loginPageLoads).toEqual([]);
  sendUploadAnswer();

  await expectLoginPage(page, changeUnconfirmedPath);
  expect(questions).toEqual([]);
  expect(loginPageLoads).toEqual([changeUnconfirmedPath]);
  expect(countLogouts(servers)).toBe(1);
  expect(countArrived(servers.api, "POST /api/v1/letters")).toBe(1);
});

// Safari 16.4, Chrome 111 and Firefox 111 are the oldest browsers of the app.
// The test browser is new, so each page loses a function they do not have.
test.describe("an older browser", () => {
  test.beforeEach(async ({ page, servers }) => {
    await page.addInitScript(() => {
      delete (Promise as Partial<PromiseConstructor>).withResolvers;
    });
    answerForUser(servers);
    await startLoggedIn(page);
  });

  test.afterEach(async ({ page }) => {
    expect(await page.evaluate(() => "withResolvers" in Promise)).toBe(false);
  });

  test("test_older_browser_sends_a_letter", async ({ page, servers }) => {
    servers.api.answers["POST /api/v1/letters"] = {
      status: 201,
      body: { transaction_number: "V-2026-000002" },
    };
    await openHydratedPage(page, "/upload");
    await chooseFiles(page, [buildPdfFile("invented.pdf")]);

    await getButton(page, englishMessages.letterUpload.sendButton).click();

    await expect
      .poll(() => countArrived(servers.api, "POST /api/v1/letters"))
      .toBe(1);
    await expect(
      page.getByText(englishMessages.letterUpload.arrivedTitle).first(),
    ).toBeVisible();
  });

  test("test_older_browser_logs_out", async ({ page, servers }) => {
    await openProfile(page);
    const loginPageLoads = collectLoginPageLoads(page);

    await clickLogOut(page);

    await expectLoginPage(page, "/login");
    expect(loginPageLoads).toEqual(["/login"]);
    expect(countLogouts(servers)).toBe(1);
  });

  // Firefox has `Intl.Segmenter` only since 125.
  test("test_older_browser_opens_the_profile_without_a_segmenter", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      Reflect.deleteProperty(Intl, "Segmenter");
    });
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await openProfile(page);

    // The initials of "Amina Rahman" in the page head.
    await expect(page.getByText("AR", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => "Segmenter" in Intl)).toBe(false);
    expect(pageErrors).toEqual([]);
  });

  test("test_older_browser_leaves_after_mfa_required", async ({
    page,
    servers,
  }) => {
    refuseDataExport(servers);
    await openProfile(page);
    const loginPageLoads = collectLoginPageLoads(page);

    await getMfaRequired(page);

    await expectLoginPage(page, changeUnconfirmedPath);
    expect(loginPageLoads).toEqual([changeUnconfirmedPath]);
  });
});
