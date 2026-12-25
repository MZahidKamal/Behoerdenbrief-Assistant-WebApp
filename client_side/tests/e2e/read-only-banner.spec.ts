/**
 * E2E tests of the banner of a read-only account (T-211; PRD B-09; SCREENS
 * §2.2), with the mocked API: on and off on each page, both UI languages,
 * axe in both themes, and four widths.
 */
import type { Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
  mockGetOwnAccount,
  mockGetSubscription,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import { buildReadOnlyOverview } from "@/tests/support/subscription-overview";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const readOnlyAccount = buildOwnAccountResponse({ is_read_only: true });

/** Give the banner in one UI language. */
const getBanner = (page: Page, locale: EndToEndLocale) =>
  page.getByRole("region", {
    name: messagesByLocale[locale].readOnlyBanner.regionLabel,
  });

for (const locale of endToEndLocales) {
  const texts = messagesByLocale[locale].readOnlyBanner;

  test(`test_read_only_banner_leads_to_subscription_page_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await mockGetSubscription(page, buildReadOnlyOverview());
    await openLoggedInPageAtWidth(page, "/profile", 1440, readOnlyAccount);
    const banner = getBanner(page, locale);
    await expect(banner).toContainText(texts.text);

    await banner.getByRole("link", { name: texts.subscriptionLink }).click();

    // This page has its own read-only part, so the banner is gone.
    await expect(
      page.getByRole("heading", {
        name: messagesByLocale[locale].subscription.readOnlyTitle,
      }),
    ).toBeVisible();
    await expect(banner).toHaveCount(0);
  });

  for (const theme of ["light", "dark"]) {
    test(`test_read_only_home_page_has_no_axe_issue_in_${theme}_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await setLocaleCookie(page, locale);
      await mockGetSubscription(page, buildReadOnlyOverview());
      await openLoggedInPageAtWidth(page, "/dashboard", 1440, readOnlyAccount);

      await expect(getBanner(page, locale)).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
    });
  }

  test(`test_read_only_banner_fits_every_width_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await mockGetSubscription(page, buildReadOnlyOverview());
    for (const width of [375, 768, 1024, 1440]) {
      await openLoggedInPageAtWidth(page, "/dashboard", width, readOnlyAccount);
      await expect(getBanner(page, locale)).toBeVisible();
      await expectNoHorizontalScroll(page);
    }
  });
}

for (const path of ["/dashboard", "/profile", "/subscription"]) {
  test(`test_normal_account_sees_no_banner_on_${path.slice(1)}`, async ({
    page,
  }) => {
    await openLoggedInPageAtWidth(page, path, 1440);

    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(getBanner(page, "en")).toHaveCount(0);
  });
}

test("test_profile_completion_shows_no_banner_for_read_only_account", async ({
  page,
}) => {
  await openLoggedInPageAtWidth(
    page,
    "/complete-profile",
    1440,
    buildOwnAccountResponse({
      account_status: "verified",
      is_profile_complete: false,
      address: null,
      is_read_only: true,
    }),
  );

  await expect(page.locator("#profile-completion-city")).toBeVisible();
  await expect(getBanner(page, "en")).toHaveCount(0);
});

test("test_admin_page_shows_no_banner_for_read_only_account", async ({
  page,
}) => {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(
    page,
    buildOwnAccountResponse({ role: "admin", is_read_only: true }),
  );
  await mockAdminAuthorities(page, [buildMockAuthority(1)]);

  await openHydratedPage(page, "/admin/authorities");

  await expect(
    page.getByRole("heading", {
      level: 1,
      name: englishMessages.adminAuthorities.title,
    }),
  ).toBeVisible();
  await expect(getBanner(page, "en")).toHaveCount(0);
});
