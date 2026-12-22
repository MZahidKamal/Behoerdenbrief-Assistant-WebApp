/**
 * E2E tests of the page /complete-profile and of the account check before
 * every page after the login (S-08 v1.3 spec.md §2, §3; TASKS T-444): the
 * page head on the aurora field, long texts, the address grid, a pasted
 * postal code, and the button "Try again" while the account loads again.
 */
import type { Page, Route } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { measureTextContrasts } from "@/tests/e2e/support/contrast-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  apiBaseUrl,
  buildOwnAccountResponse,
  mockGetOwnAccountError,
} from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import { startLoggedIn } from "@/tests/e2e/support/mock-supabase-auth";
import {
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The longest names the API takes: 100 characters without a space.
const longestName = "Wolfeschlegelsteinhausenbergerdorff"
  .repeat(3)
  .slice(0, 100);

const addressLineSelector = "#profile-completion-address-line";
const postalCodeSelector = "#profile-completion-postal-code";
const citySelector = "#profile-completion-city";

/**
 * Open /complete-profile as a verified user without an address.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 * @param names - The names of the user, when a test needs other ones.
 */
async function openCompleteProfilePage(
  page: Page,
  width: number,
  names: { first_name?: string; last_name?: string } = {},
): Promise<void> {
  await openLoggedInPageAtWidth(
    page,
    "/complete-profile",
    width,
    buildOwnAccountResponse({
      account_status: "verified",
      is_profile_complete: false,
      address: null,
      ...names,
    }),
  );
  await expect(page.locator(postalCodeSelector)).toBeVisible();
}

/**
 * Take `GET /api/v1/me` and answer each request only when the test says so.
 *
 * @param page - The Playwright page.
 * @returns The number of requests so far, and a function that answers the
 *   oldest open request.
 */
async function controlGetOwnAccount(page: Page) {
  const openRoutes: Route[] = [];
  let requestCount = 0;
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me`,
    async (route) => {
      if (route.request().method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      requestCount += 1;
      openRoutes.push(route);
    },
  );
  return {
    getRequestCount: () => requestCount,
    answerOldestRequest: async (status: number, body: unknown) => {
      await expect.poll(() => openRoutes.length).toBeGreaterThan(0);
      await fulfillJson(openRoutes.shift() as Route, status, body);
    },
  };
}

// A 4xx answer, so the query does not try again by itself (lib/query-client).
const rateLimitedProblem = {
  type: "about:blank",
  title: "Invented E2E error",
  status: 429,
  detail: "Invented E2E error detail.",
  code: "rate_limited",
};

/**
 * Copy a text in the street field and paste it into the postal code field
 * with the keyboard, so the browser applies its own paste rules.
 *
 * @param page - The Playwright page.
 * @param text - The text to paste.
 */
async function pasteIntoPostalCodeField(page: Page, text: string) {
  await page.locator(addressLineSelector).fill(text);
  await page.locator(addressLineSelector).press("ControlOrMeta+a");
  await page.locator(addressLineSelector).press("ControlOrMeta+c");
  await page.locator(postalCodeSelector).press("ControlOrMeta+v");
}

/**
 * Take `PATCH /api/v1/me` with the completed account.
 *
 * @param page - The Playwright page.
 * @returns The bodies of the requests, in order.
 */
async function mockSaveAddress(page: Page): Promise<unknown[]> {
  const requestBodies: unknown[] = [];
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/me`,
    async (route) => {
      if (route.request().method() !== "PATCH") {
        await route.fallback();
        return;
      }
      requestBodies.push(route.request().postDataJSON());
      await fulfillJson(route, 200, buildOwnAccountResponse());
    },
  );
  return requestBodies;
}

for (const locale of endToEndLocales) {
  test(`test_complete_profile_head_texts_lie_on_the_aurora_field_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openCompleteProfilePage(page, 1440);

    // The contrast test of aurora-field.spec.ts measures these texts, so
    // the whole head must be in its list as text directly on the page.
    const pageTexts = (await measureTextContrasts(page))
      .filter(({ isOnPageBackground }) => isOnPageBackground)
      .map(({ text }) => text.trim())
      .join(" ");
    const headTexts = await page
      .locator("[data-slot='page-head'] h1, [data-slot='page-head'] p")
      .evaluateAll((elements) =>
        elements.flatMap((element) => {
          const textWalker = document.createTreeWalker(
            element,
            NodeFilter.SHOW_TEXT,
          );
          const texts: string[] = [];
          while (textWalker.nextNode()) {
            const text = textWalker.currentNode.textContent?.trim() ?? "";
            if (text !== "") {
              texts.push(text);
            }
          }
          return texts;
        }),
      );
    expect(headTexts.length).toBeGreaterThanOrEqual(5);
    expect(headTexts.filter((text) => !pageTexts.includes(text))).toEqual([]);
  });

  // 320px, and 640px as a 1280px window at 200 % zoom.
  for (const width of [320, 640]) {
    test(`test_complete_profile_long_name_is_not_cut_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      // The light band that moves over the button (btn-sweep) is wider than
      // the button and would count as cut content.
      await page.emulateMedia({ reducedMotion: "reduce" });
      await setLocaleCookie(page, locale);
      await openCompleteProfilePage(page, width, {
        first_name: longestName,
        last_name: longestName,
      });

      await expectNoHorizontalScroll(page);
      // The card hides what does not fit, so each block is checked too.
      const cutElements = await page
        .locator(
          "[data-slot='page-head'], [data-slot='page-head'] *, main [data-slot='card'], main label, main button",
        )
        .evaluateAll((elements) =>
          elements
            .filter((element) => element.scrollWidth > element.clientWidth)
            .filter((element) => getComputedStyle(element).display !== "inline")
            .map((element) => element.outerHTML.slice(0, 120)),
        );
      expect(cutElements).toEqual([]);
    });
  }

  for (const { width, rowSelectors } of [
    { width: 768, rowSelectors: [postalCodeSelector, citySelector] },
    {
      width: 1024,
      rowSelectors: [addressLineSelector, postalCodeSelector, citySelector],
    },
  ]) {
    test(`test_address_row_with_one_error_keeps_one_line_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openCompleteProfilePage(page, width);

      await page.locator(postalCodeSelector).fill("12");
      await page.locator(postalCodeSelector).blur();
      await expect(page.locator(`${postalCodeSelector}-error`)).toBeVisible();

      const inputTops = [];
      for (const rowSelector of rowSelectors) {
        inputTops.push(Math.round((await getBox(page, rowSelector)).y));
      }
      expect(new Set(inputTops).size).toBe(1);
      expect(
        await page.locator(`${addressLineSelector}-error`).count(),
      ).toBe(0);
    });
  }

  test(`test_account_check_error_has_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await startLoggedIn(page);
    await mockGetOwnAccountError(page, 429, "rate_limited");
    await openPageAtWidth(page, "/dashboard", 320);
    await expect(page.locator("main [role='alert'] button")).toBeVisible();

    await expectNoHorizontalScroll(page);
    expect(await findAxeViolations(page)).toEqual([]);
  });
}

test("test_pasted_postal_code_with_city_is_saved_as_five_digits", async ({
  page,
}) => {
  const requestBodies = await mockSaveAddress(page);
  await openCompleteProfilePage(page, 1440);

  await pasteIntoPostalCodeField(page, "60311 Frankfurt");
  await expect(page.locator(postalCodeSelector)).toHaveValue("60311");
  await page.locator(addressLineSelector).fill("Musterstraße 1");
  await page.locator(citySelector).fill("Frankfurt am Main");
  await page.locator(citySelector).press("Enter");

  await expect.poll(() => requestBodies).toEqual([
    {
      address_line: "Musterstraße 1",
      postal_code: "60311",
      city: "Frankfurt am Main",
    },
  ]);
});

test("test_pasted_postal_code_after_a_space_shows_format_error", async ({
  page,
}) => {
  const requestBodies = await mockSaveAddress(page);
  await openCompleteProfilePage(page, 1440);

  // The browser cuts the paste to five characters, so one digit is lost.
  await pasteIntoPostalCodeField(page, " 60311");
  await expect(page.locator(postalCodeSelector)).toHaveValue(" 6031");
  await page.locator(addressLineSelector).fill("Musterstraße 1");
  await page.locator(citySelector).fill("Frankfurt am Main");
  await page.locator(citySelector).press("Enter");

  // The user sees the format error, and nothing is saved.
  await expect(page.locator(`${postalCodeSelector}-error`)).toHaveText(
    "This entry has a wrong format.",
  );
  await expect(page.getByRole("alert").getByRole("link")).toHaveCount(1);
  expect(requestBodies).toEqual([]);
});

test("test_retry_button_keeps_focus_during_slow_second_error_and_success", async ({
  page,
}) => {
  await startLoggedIn(page);
  const ownAccountAnswers = await controlGetOwnAccount(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/dashboard");
  await ownAccountAnswers.answerOldestRequest(429, rateLimitedProblem);
  const retryButton = page.getByRole("button", { name: "Try again" });
  await expect(retryButton).toBeVisible();
  const firstRequestCount = ownAccountAnswers.getRequestCount();

  // First retry: slow, then a second error. More key presses and clicks
  // start no other request.
  await retryButton.focus();
  await page.keyboard.press("Enter");
  await expect(retryButton).toHaveAttribute("aria-busy", "true");
  await expect(retryButton).toBeFocused();
  await page.keyboard.press("Enter");
  await retryButton.click({ force: true });
  await expect(page.locator("main").getByRole("status")).toHaveText(
    "Loading your account …",
  );
  await ownAccountAnswers.answerOldestRequest(429, rateLimitedProblem);
  await expect(retryButton).not.toHaveAttribute("aria-busy", "true");
  await expect(retryButton).toBeFocused();
  expect(ownAccountAnswers.getRequestCount()).toBe(firstRequestCount + 1);

  // Second retry: slow, then the account.
  await page.keyboard.press("Enter");
  await expect(retryButton).toHaveAttribute("aria-busy", "true");
  await expect(retryButton).toBeFocused();
  await ownAccountAnswers.answerOldestRequest(200, buildOwnAccountResponse());
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Home");
  await expect(retryButton).toHaveCount(0);
  expect(ownAccountAnswers.getRequestCount()).toBe(firstRequestCount + 2);
});
