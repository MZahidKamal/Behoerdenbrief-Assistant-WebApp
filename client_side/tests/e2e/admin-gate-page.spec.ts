/**
 * E2E tests of the look and the arrangement of the admin area (S-16 v1.3
 * spec.md §2, §3; TASKS T-449): the two checks in one status sheet, "Try
 * again" of the admin check, the head of the 2FA gate, the ended session,
 * the navigation rail, and the authorities page beside it. The access
 * rules are in admin-layout.spec.ts and admin-two-factor-gate.spec.ts.
 */
import type { Locator, Page } from "@playwright/test";

import {
  comparePageHeadWithPageTexts,
  measureTextContrasts,
} from "@/tests/e2e/support/contrast-helpers";
import {
  buildMockProblem,
  controlGetRequests,
} from "@/tests/e2e/support/controlled-get-requests";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getCutElements,
  getTokenColour,
  getVerticalGap,
} from "@/tests/e2e/support/layout-helpers";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
  mockAdminAccessCheck,
  mockAdminAccessCheckByAssuranceLevel,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import {
  buildMockTotpFactor,
  mockSupabaseLogout,
  mockSupabaseMfa,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const themes = ["light", "dark"] as const;

const adminAuthoritiesPath = "/admin/authorities";
const adminAccessCheckApiPath = "/api/v1/admin/authorities";
const adminAccount = buildOwnAccountResponse({ role: "admin" });

const sheetSelector = "main [data-slot='card']";
const railSelector = "[data-slot='admin-rail']";
const railLinksSelector = `${railSelector} a`;

// A long German word and many long names, for the narrower column.
const longWord =
  "Donaudampfschifffahrtsgesellschaftskapitänsmützenfabrikationsverwaltung";
const crowdedAuthority = buildMockAuthority(1, {
  display_name: longWord,
  description: longWord,
  alternative_names: Array.from(
    { length: 6 },
    (_, index) => `Bundesagentur-für-Arbeit-Rechtsabteilung-${index}`,
  ),
});

/**
 * Log in an admin with 2FA at `aal2`; the test mocks the admin requests.
 *
 * @param page - The Playwright page.
 */
async function startAsAdmin(page: Page): Promise<void> {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, adminAccount);
}

/**
 * Open the authorities page beside the rail.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openAuthoritiesPage(page: Page, width: number): Promise<void> {
  await openPageAtWidth(page, adminAuthoritiesPath, width);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

/**
 * Watch the page from its first moment and report every admin navigation
 * and every admin page title that is ever in it, also for one frame.
 *
 * @param page - The Playwright page.
 * @returns A function that gives the reports so far.
 */
async function watchAdminContent(page: Page): Promise<() => string[]> {
  const reports: string[] = [];
  await page.exposeFunction("reportAdminContent", (report: string) => {
    reports.push(report);
  });
  await page.addInitScript(
    ({ navigationLabel, pageTitle }) => {
      const report = (
        window as unknown as { reportAdminContent: (text: string) => void }
      ).reportAdminContent;
      new MutationObserver((mutations) => {
        for (const node of mutations.flatMap(({ addedNodes }) => [
          ...addedNodes,
        ])) {
          if (!(node instanceof Element)) {
            continue;
          }
          for (const element of [node, ...node.querySelectorAll("nav, h1")]) {
            if (element.getAttribute("aria-label") === navigationLabel) {
              report("navigation");
            }
            if (element.tagName === "H1" && element.textContent === pageTitle) {
              report("page title");
            }
          }
        }
      }).observe(document, { childList: true, subtree: true });
    },
    {
      navigationLabel: englishMessages.adminNavigation.navigationLabel,
      pageTitle: englishMessages.adminAuthorities.title,
    },
  );
  return () => reports;
}

/**
 * Give the low contrasts of the page as it is now.
 *
 * @param page - The Playwright page.
 * @returns The texts below their limit.
 */
async function getLowContrasts(page: Page) {
  return (await measureTextContrasts(page)).filter(
    ({ ratio, requiredRatio }) => ratio < requiredRatio,
  );
}

/**
 * Tell whether the middle of an element is what a click there reaches.
 *
 * @param element - The element.
 * @returns True when nothing lies over it.
 */
async function isReachableByMouse(element: Locator): Promise<boolean> {
  return element.evaluate((node) => {
    const box = node.getBoundingClientRect();
    const topElement = document.elementFromPoint(
      box.x + box.width / 2,
      box.y + box.height / 2,
    );
    return topElement !== null && node.contains(topElement);
  });
}

/**
 * Watch the page from its first moment and report the text of every new
 * status element, as a screen reader hears it.
 *
 * @param page - The Playwright page.
 * @returns The texts so far; the list grows with the page.
 */
async function watchStatusTexts(page: Page): Promise<string[]> {
  const statusTexts: string[] = [];
  await page.exposeFunction("reportStatusText", (text: string) => {
    statusTexts.push(text);
  });
  await page.addInitScript(() => {
    // The browser can list an element more than once: alone and inside its
    // parents.
    const reportedElements = new WeakSet<Element>();
    new MutationObserver((mutations) => {
      for (const { addedNodes } of mutations) {
        for (const node of addedNodes) {
          const statusElements =
            node instanceof Element
              ? [node, ...node.querySelectorAll("*")].filter(
                  (element) => element.getAttribute("role") === "status",
                )
              : [];
          for (const statusElement of statusElements) {
            const { textContent } = statusElement;
            if (textContent !== "" && !reportedElements.has(statusElement)) {
              reportedElements.add(statusElement);
              (
                window as unknown as { reportStatusText: (text: string) => void }
              ).reportStatusText(textContent);
            }
          }
        }
      }
    }).observe(document, { childList: true, subtree: true });
  });
  return statusTexts;
}

for (const width of [375, 1440]) {
  test(`test_admin_checks_share_one_sheet_and_say_texts_once_at_${width}px`, async ({
    page,
  }) => {
    const statusTexts = await watchStatusTexts(page);
    await startLoggedIn(page, {
      assuranceLevel: "aal2",
      factors: [buildMockTotpFactor("verified")],
    });
    const accountAnswers = await controlGetRequests(page, "/api/v1/me");
    await controlGetRequests(page, adminAccessCheckApiPath);
    await openPageAtWidth(page, adminAuthoritiesPath, width);
    await expect(
      page.getByText(englishMessages.userRouteGuard.loadingText),
    ).toBeVisible();
    // The first text is in the server HTML. While the page starts, React
    // sometimes replaces it with an equal element, so the count begins with
    // the account request, when the page has started.
    await expect.poll(accountAnswers.getRequestCount).toBe(1);
    expect(new Set(statusTexts)).toEqual(
      new Set([englishMessages.userRouteGuard.loadingText]),
    );
    statusTexts.length = 0;
    const accountSheetBox = await getBox(page, sheetSelector);
    await accountAnswers.answerOldestRequest(200, adminAccount);
    await expect(
      page.getByText(englishMessages.adminRouteGuard.loadingText),
    ).toBeVisible();

    // The second sheet stands exactly where the first one was, and only
    // its own text is new.
    expect(await getBox(page, sheetSelector)).toEqual(accountSheetBox);
    expect(accountSheetBox.height).toBe(280);
    await expect(page.locator(sheetSelector)).toHaveCount(1);
    expect(statusTexts).toEqual([englishMessages.adminRouteGuard.loadingText]);
  });
}

test("test_admin_retry_keeps_focus_during_slow_second_error_and_success", async ({
  page,
}) => {
  const getAdminContentReports = await watchAdminContent(page);
  await startAsAdmin(page);
  const accessAnswers = await controlGetRequests(page, adminAccessCheckApiPath);
  await openPageAtWidth(page, adminAuthoritiesPath, 1440);
  await accessAnswers.answerOldestRequest(429, buildMockProblem(429, "rate_limited"));
  const retryButton = page.getByRole("button", {
    name: englishMessages.adminRouteGuard.retryButton,
  });
  await expect(retryButton).toBeVisible();
  const firstRequestCount = accessAnswers.getRequestCount();

  // First repeat: slow, then another error. More key presses and clicks
  // start no other request.
  await retryButton.focus();
  await page.keyboard.press("Enter");
  await expect(retryButton).toHaveAttribute("aria-busy", "true");
  await expect(retryButton).toBeFocused();
  await page.keyboard.press("Enter");
  await retryButton.click({ force: true });
  await expect(page.locator("main").getByRole("status")).toHaveText(
    englishMessages.adminRouteGuard.loadingText,
  );
  await expect(page.locator("main")).toContainText(
    englishMessages.errors.rate_limited,
  );
  await accessAnswers.answerOldestRequest(
    409,
    buildMockProblem(409, "authority_name_exists"),
  );
  await expect(retryButton).not.toHaveAttribute("aria-busy", "true");
  await expect(retryButton).toBeFocused();
  await expect(page.locator("main")).not.toContainText(
    englishMessages.errors.rate_limited,
  );
  expect(accessAnswers.getRequestCount()).toBe(firstRequestCount + 1);

  // Second repeat: slow, then access. Until then no admin content was in
  // the page, not even for a moment.
  await page.keyboard.press("Enter");
  await expect(retryButton).toHaveAttribute("aria-busy", "true");
  expect(getAdminContentReports()).toEqual([]);
  await accessAnswers.answerOldestRequest(200, { items: [] });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(retryButton).toHaveCount(0);
  await expect(
    page.getByText(englishMessages.adminRouteGuard.errorTitle),
  ).toHaveCount(0);
  expect(new Set(getAdminContentReports())).toEqual(
    new Set(["navigation", "page title"]),
  );
});

test("test_admin_retry_opens_2fa_gate_when_answer_is_mfa_required", async ({
  page,
}) => {
  const getAdminContentReports = await watchAdminContent(page);
  await startLoggedIn(page, { assuranceLevel: "aal1", factors: [] });
  await mockSupabaseMfa(page, []);
  await mockGetOwnAccount(page, adminAccount);
  const accessAnswers = await controlGetRequests(page, adminAccessCheckApiPath);
  await openPageAtWidth(page, adminAuthoritiesPath, 1440);
  await accessAnswers.answerOldestRequest(429, buildMockProblem(429, "rate_limited"));

  await page
    .getByRole("button", { name: englishMessages.adminRouteGuard.retryButton })
    .press("Enter");
  await accessAnswers.answerOldestRequest(403, buildMockProblem(403, "mfa_required"));

  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    englishMessages.adminRouteGuard.twoFactorSetupTitle,
  );
  await expect(
    page.getByText(englishMessages.adminRouteGuard.errorTitle),
  ).toHaveCount(0);
  expect(getAdminContentReports()).toEqual([]);
});

// Everybody who may not see an admin page: where they end, and that no
// admin content was ever in the page.
const visitorsWithoutAccess: {
  name: string;
  prepare: (page: Page) => Promise<void>;
  endUrl: RegExp;
}[] = [
  {
    name: "user",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page);
    },
    endUrl: /\/dashboard$/,
  },
  {
    name: "logged_out",
    prepare: async () => {},
    endUrl: /\/login\?next=%2Fadmin%2Fauthorities$/,
  },
  {
    name: "code_session",
    prepare: async (page) => {
      const factors = [buildMockTotpFactor("verified")];
      await startLoggedIn(page, { assuranceLevel: "aal1", factors });
      await mockSupabaseMfa(page, factors);
      await mockGetOwnAccount(page, adminAccount);
    },
    endUrl: /\/login\?next=%2Fadmin%2Fauthorities$/,
  },
  {
    name: "ended_session",
    prepare: async (page) => {
      await startAsAdmin(page);
      await mockAdminAccessCheck(page, { status: 401, code: "session_expired" });
      await mockSupabaseLogout(page);
    },
    endUrl: /\/login\?next=%2Fadmin%2Fauthorities&reason=session_ended$/,
  },
];

for (const { name, prepare, endUrl } of visitorsWithoutAccess) {
  test(`test_admin_content_is_never_in_the_page_for_${name}`, async ({
    page,
  }) => {
    const getAdminContentReports = await watchAdminContent(page);
    await prepare(page);

    await page.goto(adminAuthoritiesPath);

    await expect(page).toHaveURL(endUrl);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(getAdminContentReports()).toEqual([]);
  });
}

for (const theme of themes) {
  test(`test_admin_error_and_ended_session_sheets_look_as_designed_${theme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await storeThemeChoiceBeforeEveryLoad(page, theme);
    await startAsAdmin(page);
    let refusal = { status: 429, code: "rate_limited" };
    await page.route(`**${adminAccessCheckApiPath}`, (route) =>
      fulfillJson(
        route,
        refusal.status,
        buildMockProblem(refusal.status, refusal.code),
      ),
    );

    for (const { nextRefusal, buttonText } of [
      {
        nextRefusal: { status: 429, code: "rate_limited" },
        buttonText: englishMessages.adminRouteGuard.retryButton,
      },
      {
        nextRefusal: { status: 403, code: "admin_session_expired" },
        buttonText: englishMessages.adminRouteGuard.logInAgainButton,
      },
    ]) {
      refusal = nextRefusal;
      for (const width of [375, 1440]) {
        await openPageAtWidth(page, adminAuthoritiesPath, width);
        const mainButton = page.getByRole("button", { name: buttonText });
        await expect(mainButton).toBeVisible();

        // The primary button at size lg with the light sweep: full width
        // on a phone, else as wide as its text.
        await expect(mainButton).toHaveClass(/\bbtn-sweep\b/);
        await expect(mainButton).toHaveCSS(
          "background-color",
          await getTokenColour(page, "--primary"),
        );
        const buttonBox = await mainButton.boundingBox();
        const alertBox = await getBox(page, "main [data-slot='alert']");
        expect(buttonBox?.height).toBe(44);
        if (width === 375) {
          expect(buttonBox?.width).toBe(alertBox.width);
        } else {
          expect(buttonBox?.width).toBeLessThan(250);
          expect(buttonBox?.x).toBe(alertBox.x);
        }

        // One sheet over the full content width.
        const sheetBox = await getBox(page, sheetSelector);
        expect(sheetBox.width).toBe(width === 375 ? 343 : 1100);
        expect(sheetBox.height).toBeGreaterThanOrEqual(280);
        await expectNoHorizontalScroll(page);
        expect(await getLowContrasts(page)).toEqual([]);
      }
    }

    // The clock mark stands on the left of the alert, 24px beside it, and
    // above it on a phone.
    const markSelector = "main .gate-mark-amber";
    const markBox = await getBox(page, markSelector);
    const wideAlertBox = await getBox(page, "main [data-slot='alert']");
    expect([markBox.width, markBox.height]).toEqual([56, 56]);
    expect(wideAlertBox.x - (markBox.x + markBox.width)).toBe(24);
    await expect(page.locator(markSelector)).toHaveAttribute("aria-hidden", "true");
    await page.setViewportSize({ width: 375, height: 900 });
    expect(
      getVerticalGap(
        await getBox(page, markSelector),
        await getBox(page, "main [data-slot='alert']"),
      ),
    ).toBe(20);
  });
}

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];

  test(`test_admin_2fa_gate_head_and_card_look_as_designed_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await startLoggedIn(page, { assuranceLevel: "aal1", factors: [] });
    await mockSupabaseMfa(page, []);
    await mockGetOwnAccount(page, adminAccount);
    await mockAdminAccessCheckByAssuranceLevel(page);

    for (const { width, markSize, contentWidth } of [
      { width: 375, markSize: 72, contentWidth: 343 },
      { width: 768, markSize: 104, contentWidth: 720 },
      { width: 1440, markSize: 104, contentWidth: 1100 },
    ]) {
      await openPageAtWidth(page, adminAuthoritiesPath, width);
      const title = page.getByRole("heading", { level: 1 });
      await expect(title).toHaveText(messages.adminRouteGuard.twoFactorSetupTitle);
      await expect(title.locator("em")).toHaveText(
        locale === "en" ? "2FA" : "লাগে",
      );

      // The 2FA mark in place of the avatar, hidden from screen readers.
      const mark = page.locator("[data-slot='page-head'] .gate-mark");
      await expect(mark).toHaveAttribute("aria-hidden", "true");
      const markBox = await getBox(page, "[data-slot='page-head'] .gate-mark");
      expect([markBox.width, markBox.height]).toEqual([markSize, markSize]);
      await expect(page.locator("[data-slot='initials-avatar']")).toHaveCount(0);

      // The text is 8px under the title and at most 720px wide; the head
      // and the card are 32px apart and as wide as the content.
      const leadBox = await getBox(page, "[data-slot='page-head'] p");
      expect(getVerticalGap(await getBox(page, "main h1"), leadBox)).toBe(8);
      expect(leadBox.width).toBeLessThanOrEqual(720);
      const headBox = await getBox(page, "[data-slot='page-head']");
      const cardBox = await getBox(page, sheetSelector);
      expect(getVerticalGap(headBox, cardBox)).toBe(32);
      expect([headBox.width, cardBox.width]).toEqual([contentWidth, contentWidth]);
      await expectNoHorizontalScroll(page);
    }

    // The contrast test of aurora-field.spec.ts measures these texts.
    const { headTexts, missingTexts } = await comparePageHeadWithPageTexts(page);
    expect(headTexts.length).toBeGreaterThanOrEqual(3);
    expect(missingTexts).toEqual([]);
  });

  test(`test_admin_rail_stands_beside_or_above_the_page_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await startAsAdmin(page);
    await mockAdminAuthorities(page, [crowdedAuthority]);

    for (const { width, gap } of [
      { width: 320, gap: 24 },
      { width: 375, gap: 24 },
      { width: 768, gap: 32 },
      { width: 1024, gap: 40 },
      { width: 1440, gap: 40 },
    ]) {
      await openAuthoritiesPage(page, width);
      const railBox = await getBox(page, railSelector);
      const pageBox = await getBox(page, "[data-slot='admin-page']");
      if (width < 768) {
        expect(getVerticalGap(railBox, pageBox)).toBe(gap);
        expect(railBox.width).toBe(pageBox.width);
      } else {
        expect(railBox.width).toBe(248);
        expect(pageBox.x - (railBox.x + railBox.width)).toBe(gap);
        expect(railBox.y).toBe(pageBox.y);
      }
      await expectNoHorizontalScroll(page);
      expect(
        await getCutElements(
          page,
          `${railSelector}, ${railSelector} *, main h1, main [data-slot='card'], main [data-slot='card'] *`,
        ),
      ).toEqual([]);
    }

    // A label that is too long for one line wraps, in a taller link.
    const authoritiesLink = page.locator(railLinksSelector).first();
    const linkHeight = (await authoritiesLink.boundingBox())?.height ?? 0;
    await authoritiesLink.locator("span").evaluate((label) => {
      label.textContent = `${label.textContent} `.repeat(4);
    });
    const tallLinkHeight = (await authoritiesLink.boundingBox())?.height ?? 0;
    expect(tallLinkHeight).toBeGreaterThan(linkHeight + 15);
    expect(await getCutElements(page, `${railSelector}, ${railSelector} *`)).toEqual(
      [],
    );
  });

  for (const width of [768, 1024]) {
    test(`test_authorities_form_with_error_fits_beside_rail_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await setLocaleCookie(page, locale);
      await startAsAdmin(page);
      await mockAdminAuthorities(page, [crowdedAuthority]);
      await openAuthoritiesPage(page, width);

      await page.locator("[data-slot='admin-page'] li button").first().click();
      await page.locator("#authority-display-name").fill("");
      await page.locator("#authority-display-name").press("Enter");
      await expect(page.getByRole("alert").getByRole("link")).toBeVisible();

      // The checkbox has no text, only a larger invisible touch area.
      await expectNoHorizontalScroll(page);
      expect(
        await getCutElements(
          page,
          "main [data-slot='card'], main [data-slot='card'] *:not(input, .sr-only, [role='checkbox'])",
        ),
      ).toEqual([]);
    });
  }
}

test("test_admin_rail_links_have_the_designed_states", async ({ page }) => {
  await startAsAdmin(page);
  await mockAdminAccessCheck(page);
  await openAuthoritiesPage(page, 1440);
  const openPageLink = page.locator(railLinksSelector).first();
  const backLink = page.locator(railLinksSelector).last();
  const accentTextColour = await getTokenColour(page, "--accent-text");
  const foregroundColour = await getTokenColour(page, "--foreground");

  // The open page: weight 500, a 2px bar on the left, its icon in the
  // accent colour. The bar and the tint together show it, not colour alone.
  await expect(openPageLink).toHaveCSS("font-weight", "500");
  await expect(openPageLink).toHaveCSS("color", foregroundColour);
  await expect(openPageLink.locator("svg.lucide-building-2")).toHaveCSS(
    "color",
    accentTextColour,
  );
  expect(
    await openPageLink.evaluate((link) => {
      const barStyle = getComputedStyle(link, "::before");
      return [barStyle.width, barStyle.top, barStyle.bottom, barStyle.backgroundColor];
    }),
  ).toEqual(["2px", "8px", "8px", accentTextColour]);

  // A link at rest, with the mouse on it, and with the keyboard focus: the
  // ring lies inside the item, so the rail cannot cut it.
  await expect(backLink).toHaveCSS(
    "color",
    await getTokenColour(page, "--muted-foreground"),
  );
  await expect(backLink).toHaveCSS("font-weight", "400");
  await expect(backLink.locator("svg.lucide-arrow-left")).toHaveAttribute(
    "aria-hidden",
    "true",
  );
  expect((await backLink.boundingBox())?.height).toBe(36);
  await backLink.hover();
  await expect(backLink).toHaveCSS("color", foregroundColour);
  await expect(backLink).toHaveCSS(
    "background-color",
    await getTokenColour(page, "--accent"),
  );
  // The other page links stand between the open page and the back link.
  await openPageLink.focus();
  const linkCount = await page.locator(railLinksSelector).count();
  for (let step = 1; step < linkCount; step += 1) {
    await page.keyboard.press("Tab");
  }
  await expect(backLink).toBeFocused();
  await expect(backLink).toHaveCSS("outline-width", "2px");
  await expect(backLink).toHaveCSS("outline-offset", "-2px");
});

test("test_admin_rail_stays_reachable_in_a_low_window", async ({ page }) => {
  await startAsAdmin(page);
  await mockAdminAuthorities(
    page,
    Array.from({ length: 6 }, (_, index) => buildMockAuthority(index + 1)),
  );
  await page.setViewportSize({ width: 1024, height: 400 });
  await page.goto(adminAuthoritiesPath);
  await expect(page.getByRole("heading", { name: "Behörde 6" })).toBeAttached();

  for (const scrollTop of [0, 600]) {
    await page.evaluate((top) => {
      window.scrollTo(0, top);
    }, scrollTop);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(scrollTop);
    const railBox = await getBox(page, railSelector);
    // Scrolled, the rail stands 24px under the top of the window and shows
    // every link. At the top of the page the rail starts lower, so its last
    // link can lie under the edge of such a low window until the scroll.
    if (scrollTop > 0) {
      expect(railBox.y).toBe(24);
      expect(railBox.y + railBox.height).toBeLessThanOrEqual(400);
      for (const link of await page.locator(railLinksSelector).all()) {
        expect(await isReachableByMouse(link)).toBe(true);
      }
    }

    // The rail covers no part of the admin page.
    const pageBox = await getBox(page, "[data-slot='admin-page']");
    expect(railBox.x + railBox.width).toBeLessThanOrEqual(pageBox.x);
  }

  // With so many links that the rail is higher than the window, it scrolls
  // inside, and the last link still comes into view with the keyboard.
  await page.locator(`${railSelector} ul`).evaluate((list) => {
    const firstItem = list.firstElementChild as HTMLElement;
    for (let copy = 0; copy < 15; copy += 1) {
      list.append(firstItem.cloneNode(true));
    }
  });
  const lastLink = page.locator(railLinksSelector).last();
  await lastLink.focus();
  await expect(lastLink).toBeInViewport({ ratio: 1 });
  expect(await isReachableByMouse(lastLink)).toBe(true);
});

for (const theme of themes) {
  test(`test_admin_rail_and_form_texts_keep_contrast_on_the_glows_${theme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await storeThemeChoiceBeforeEveryLoad(page, theme);
    await startAsAdmin(page);
    await mockAdminAuthorities(
      page,
      Array.from({ length: 6 }, (_, index) => buildMockAuthority(index + 1)),
    );
    const railTexts = Object.values(englishMessages.adminNavigation).filter(
      (text) => text !== englishMessages.adminNavigation.navigationLabel,
    );

    // At 1024 x 400 the scrolled rail lies on the strongest amber glow.
    for (const { width, height, scrollTop } of [
      { width: 1440, height: 900, scrollTop: 0 },
      { width: 375, height: 667, scrollTop: 0 },
      { width: 1024, height: 400, scrollTop: 0 },
      { width: 1024, height: 400, scrollTop: 260 },
    ]) {
      await page.setViewportSize({ width, height });
      await page.goto(adminAuthoritiesPath);
      await expect(page.getByRole("heading", { name: "Behörde 6" })).toBeAttached();
      await page.evaluate((top) => {
        window.scrollTo(0, top);
      }, scrollTop);
      const contrasts = await measureTextContrasts(page);
      expect(contrasts.map(({ text }) => text)).toEqual(
        expect.arrayContaining(railTexts),
      );
      expect(
        contrasts.filter(({ ratio, requiredRatio }) => ratio < requiredRatio),
      ).toEqual([]);
    }

    // The open form and the status text after it closed, in the column
    // beside the rail; no text on the field has a colour for cards only.
    await page.setViewportSize({ width: 1024, height: 768 });
    await page.goto(adminAuthoritiesPath);
    await page
      .getByRole("button", { name: englishMessages.adminAuthorities.newButton })
      .click();
    await page.locator("#authority-display-name").press("Enter");
    await expect(page.getByRole("alert").getByRole("link")).toBeVisible();
    expect(await getLowContrasts(page)).toEqual([]);
    await page.locator("#authority-display-name").fill("Jobcenter");
    await page.locator("#authority-display-name").press("Enter");
    await expect(page.locator("p[role='status']")).toContainText("Jobcenter");
    const statusContrasts = await measureTextContrasts(page);
    expect(
      statusContrasts.filter(({ ratio, requiredRatio }) => ratio < requiredRatio),
    ).toEqual([]);
    const cardOnlyColours = [
      await getTokenColour(page, "--subtle-foreground"),
      await getTokenColour(page, "--success"),
    ].map((colour) => colour.replaceAll(",", ""));
    expect(
      statusContrasts.filter(
        ({ isOnPageBackground, textColour }) =>
          isOnPageBackground && cardOnlyColours.includes(textColour),
      ),
    ).toEqual([]);
  });
}
