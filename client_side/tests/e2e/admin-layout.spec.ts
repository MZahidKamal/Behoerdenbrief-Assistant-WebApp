/**
 * E2E tests of the admin layout (T-117; SCREENS S-16; UI_DESIGN §7.3;
 * MEMORY D-293): the admin navigation for an admin with access, the
 * redirects of a user and a logged-out visitor, the code step for an admin
 * with a factor, the alerts of `403 mfa_required` and
 * `403 admin_session_expired`, axe, narrow widths, 200 % zoom and the
 * keyboard, each in both UI languages. Supabase Auth and the API are mocked.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import {
  buildOwnAccountResponse,
  mockAdminAccessCheck,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  mockSupabaseMfa,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// The first admin page; `/admin` redirects here.
const adminAuthoritiesPath = "/admin/authorities";

/**
 * Log in an admin with a verified factor at `aal2`, let the access check
 * pass, and set the UI language.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The number of access checks the page sent so far.
 */
async function prepareAdminWithAccess(
  page: Page,
  locale: EndToEndLocale,
): Promise<() => number> {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  const getAccessCheckCount = await mockAdminAccessCheck(page);
  await setLocaleCookie(page, locale);
  return getAccessCheckCount;
}

/**
 * Expect no axe violations on the page as it is now.
 *
 * @param page - The Playwright page.
 */
async function expectNoAxeViolations(page: Page): Promise<void> {
  expect(await findAxeViolations(page)).toEqual([]);
}

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const adminNavigationTexts = messages.adminNavigation;
  const adminRouteGuardTexts = messages.adminRouteGuard;

  test(`test_admin_layout_shows_navigation_for_admin_in_${locale}`, async ({
    page,
  }) => {
    const getAccessCheckCount = await prepareAdminWithAccess(page, locale);

    await openHydratedPage(page, "/admin");

    await expect(page).toHaveURL(/\/admin\/authorities$/);
    const adminNavigation = page.getByRole("navigation", {
      name: adminNavigationTexts.navigationLabel,
    });
    await expect(adminNavigation).toBeVisible();
    await expect(
      adminNavigation.getByText(adminNavigationTexts.adminLabel, { exact: true }),
    ).toBeVisible();
    await expect(
      adminNavigation.getByRole("link", {
        name: adminNavigationTexts.authoritiesLink,
      }),
    ).toHaveAttribute("aria-current", "page");
    await expect(
      adminNavigation.getByRole("link", { name: adminNavigationTexts.userAreaLink }),
    ).toHaveAttribute("href", "/dashboard");
    await expect(
      page.getByRole("heading", {
        level: 1,
        name: messages.adminAuthorities.title,
      }),
    ).toBeVisible();
    expect(getAccessCheckCount()).toBeGreaterThan(0);
    await expectNoAxeViolations(page);
  });

  test(`test_admin_layout_sends_user_to_dashboard_in_${locale}`, async ({
    page,
  }) => {
    // No admin access check is mocked: the guard of end-to-end-test.ts
    // fails the test if the page sends one for a user.
    await startLoggedIn(page);
    await mockGetOwnAccount(page);
    await setLocaleCookie(page, locale);

    await page.goto(adminAuthoritiesPath);

    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(
      page.getByRole("navigation", { name: adminNavigationTexts.navigationLabel }),
    ).toHaveCount(0);
  });

  test(`test_admin_layout_sends_logged_out_visitor_to_login_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);

    await page.goto("/admin");

    // The guards never render the page of `/admin`, so its redirect does not
    // run; after the login `/admin` opens and redirects.
    await expect(page).toHaveURL(/\/login\?next=%2Fadmin$/);
  });

  test(`test_admin_layout_keeps_admin_page_in_login_next_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);

    await page.goto(adminAuthoritiesPath);

    await expect(page).toHaveURL(/\/login\?next=%2Fadmin%2Fauthorities$/);
  });

  test(`test_admin_layout_asks_admin_with_factor_for_code_in_${locale}`, async ({
    page,
  }) => {
    // An `aal1` session with a verified factor waits for its code
    // (`second_factor_required`, MEMORY D-292). No admin access check is
    // mocked, so a request would fail the test.
    const verifiedFactors = [buildMockTotpFactor("verified")];
    await startLoggedIn(page, { assuranceLevel: "aal1", factors: verifiedFactors });
    await mockSupabaseMfa(page, verifiedFactors);
    await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
    await setLocaleCookie(page, locale);

    await page.goto(adminAuthoritiesPath);

    await expect(page).toHaveURL(/\/login\?next=%2Fadmin%2Fauthorities$/);
    await expect(
      page.getByRole("heading", {
        level: 1,
        name: messages.login.secondFactorTitle,
      }),
    ).toBeVisible();
  });

  for (const refusal of [
    { errorCode: "mfa_required", assuranceLevel: "aal1", factorCount: 0 },
    { errorCode: "admin_session_expired", assuranceLevel: "aal2", factorCount: 1 },
  ] as const) {
    test(`test_admin_layout_shows_${refusal.errorCode}_alert_in_${locale}`, async ({
      page,
    }) => {
      const factors =
        refusal.factorCount === 0 ? [] : [buildMockTotpFactor("verified")];
      await startLoggedIn(page, { assuranceLevel: refusal.assuranceLevel, factors });
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAccessCheck(page, { status: 403, code: refusal.errorCode });
      await setLocaleCookie(page, locale);

      await openHydratedPage(page, adminAuthoritiesPath);

      // Next.js has its own empty route announcer with role "alert".
      const refusedAlert = page
        .getByRole("alert")
        .filter({ hasText: adminRouteGuardTexts.refusedTitle });
      await expect(refusedAlert).toContainText(adminRouteGuardTexts.refusedTitle);
      await expect(refusedAlert).toContainText(messages.errors[refusal.errorCode]);
      await expect(
        page.getByRole("navigation", {
          name: adminNavigationTexts.navigationLabel,
        }),
      ).toHaveCount(0);
      await expectNoAxeViolations(page);
    });
  }

  // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
  for (const width of [320, 640]) {
    test(`test_admin_layout_has_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await prepareAdminWithAccess(page, locale);

      await openPageAtWidth(page, adminAuthoritiesPath, width);

      const adminNavigation = page.getByRole("navigation", {
        name: adminNavigationTexts.navigationLabel,
      });
      await expect(adminNavigation).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expect(
        adminNavigation.getByRole("link", {
          name: adminNavigationTexts.userAreaLink,
        }),
      ).toBeInViewport();
    });
  }

  test(`test_admin_layout_works_with_keyboard_only_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdminWithAccess(page, locale);
    await openHydratedPage(page, adminAuthoritiesPath);
    const adminNavigation = page.getByRole("navigation", {
      name: adminNavigationTexts.navigationLabel,
    });
    const authoritiesLink = adminNavigation.getByRole("link", {
      name: adminNavigationTexts.authoritiesLink,
    });
    const userAreaLink = adminNavigation.getByRole("link", {
      name: adminNavigationTexts.userAreaLink,
    });

    // Tab order: the authorities link, then the back link, each with the
    // visible 2px focus ring (UI_DESIGN §12).
    await authoritiesLink.focus();
    await page.keyboard.press("Tab");
    await expect(userAreaLink).toBeFocused();
    await expect(userAreaLink).toHaveCSS("outline-style", "solid");
    await expect(userAreaLink).toHaveCSS("outline-width", "2px");
    await page.keyboard.press("Shift+Tab");
    await expect(authoritiesLink).toBeFocused();
    await expect(authoritiesLink).toHaveCSS("outline-style", "solid");
    await expect(authoritiesLink).toHaveCSS("outline-width", "2px");

    // Enter on the back link opens the user area.
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/dashboard$/);
  });
}
