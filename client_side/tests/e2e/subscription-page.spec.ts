/**
 * E2E tests of the subscription page, the usage card and the message after
 * the profile completion (T-210; SCREENS S-08, S-09, S-15; PRD B-02, B-07 to
 * B-09; MEMORY K-66, D-327), with the mocked API: each state in both UI
 * languages, axe in both themes, and four widths.
 */
import type { Page } from "@playwright/test";

import type { SubscriptionOverview } from "@/features/billing/subscription-types";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  buildOwnAccountResponse,
  mockChangeOwnAccount,
  mockGetSubscription,
} from "@/tests/e2e/support/mock-api";
import {
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  buildPaidSubscription,
  buildReadOnlyOverview,
  buildSubscriptionOverview,
  buildUsage,
} from "@/tests/support/subscription-overview";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const pageWidths = [375, 768, 1024, 1440];

// One long German word as a name, to test the narrow widths.
const veryLongWordName =
  "Donaudampfschifffahrtsgesellschaftskapitänsmützenfabrikationsverwaltung";

// Each state of the page with the texts that only this state shows.
type SubscriptionTextKey = keyof typeof englishMessages.subscription;
const pageStates: {
  stateName: string;
  subscriptionOverview: SubscriptionOverview;
  textKeys: SubscriptionTextKey[];
}[] = [
  {
    stateName: "trial",
    subscriptionOverview: buildSubscriptionOverview(),
    textKeys: ["planKindTrial", "statusTrial", "trialEndsLabel", "usageTitle"],
  },
  {
    stateName: "paid_plan",
    subscriptionOverview: buildSubscriptionOverview({
      subscription: buildPaidSubscription(),
      usage: buildUsage({
        limit_scope: "per_authority",
        remaining_this_month: null,
        per_authority: [
          {
            authority_id: "11111111-1111-4111-8111-111111111111",
            display_name: veryLongWordName,
            used_this_month: 3,
            remaining_this_month: 7,
          },
        ],
      }),
    }),
    textKeys: ["planKindPaid", "statusActive", "renewsLabel", "usageTitle"],
  },
  {
    stateName: "past_due",
    subscriptionOverview: buildReadOnlyOverview(
      buildPaidSubscription({ subscription_status: "past_due" }),
    ),
    textKeys: ["readOnlyTitle", "readOnlyPaymentFailedText", "statusPastDue"],
  },
  {
    stateName: "no_plan",
    subscriptionOverview: buildReadOnlyOverview(),
    textKeys: ["readOnlyTitle", "readOnlyNoSubscriptionText", "noPlanText"],
  },
];

for (const locale of endToEndLocales) {
  const texts = messagesByLocale[locale].subscription;
  const messageTexts = messagesByLocale[locale].profileCompletedMessage;

  /** Wait until the subscription page shows its plan card. */
  const expectPlanCard = (page: Page) =>
    expect(page.getByRole("region", { name: texts.planTitle })).toBeVisible();

  for (const { stateName, subscriptionOverview, textKeys } of pageStates) {
    test(`test_subscription_page_shows_${stateName}_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await mockGetSubscription(page, subscriptionOverview);
      await openLoggedInPageAtWidth(page, "/subscription", 1440);

      await expectPlanCard(page);
      const pageContent = page.locator("main");
      for (const textKey of textKeys) {
        await expect(
          pageContent.getByText(texts[textKey], { exact: true }),
        ).toBeVisible();
      }
      // No part of T-311 to T-313 is promised: no button and no link.
      await expect(pageContent.getByRole("button")).toHaveCount(0);
      // The links of the navigation above the page do not count.
      await expect(
        pageContent.locator("a:not([data-slot='user-navigation'] a)"),
      ).toHaveCount(0);
    });

    for (const theme of ["light", "dark"]) {
      test(`test_subscription_page_${stateName}_has_no_axe_issue_in_${theme}_${locale}`, async ({
        page,
      }) => {
        await storeThemeChoiceBeforeEveryLoad(page, theme);
        await setLocaleCookie(page, locale);
        await mockGetSubscription(page, subscriptionOverview);
        await openLoggedInPageAtWidth(page, "/subscription", 1440);

        await expectPlanCard(page);
        expect(await findAxeViolations(page)).toEqual([]);
      });
    }

    test(`test_subscription_page_${stateName}_fits_every_width_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await mockGetSubscription(page, subscriptionOverview);
      for (const width of pageWidths) {
        await openLoggedInPageAtWidth(page, "/subscription", width);
        await expectPlanCard(page);
        await expectNoHorizontalScroll(page);
        // A card hides what does not fit, so its own width counts too.
        expect(await getCutElements(page, "main [data-slot='card']")).toEqual([]);
      }
    });
  }

  test(`test_subscription_error_retry_loads_the_page_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    // A 4xx answer, so the query does not try again by itself.
    await mockGetSubscription(page, { status: 429, code: "rate_limited" });
    await openLoggedInPageAtWidth(page, "/subscription", 375);
    await expect(
      page.getByRole("alert").filter({ hasText: texts.loadErrorTitle }),
    ).toBeVisible();
    expect(await findAxeViolations(page)).toEqual([]);

    await mockGetSubscription(page, buildSubscriptionOverview());
    await page.getByRole("button", { name: texts.retryButton }).press("Enter");

    await expectPlanCard(page);
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  });

  test(`test_usage_card_leads_to_the_subscription_page_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoggedInPageAtWidth(page, "/dashboard", 1440);
    await expect(page.getByRole("progressbar")).toBeVisible();

    await page.getByRole("link", { name: texts.subscriptionLink }).click();

    await expect(page).toHaveURL(/\/subscription$/);
    await expectPlanCard(page);
  });

  test(`test_usage_card_fits_every_width_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    for (const width of pageWidths) {
      await openLoggedInPageAtWidth(page, "/dashboard", width);
      await expect(page.getByRole("progressbar")).toBeVisible();
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, "main [data-slot='card']")).toEqual([]);
    }
  });

  for (const theme of ["light", "dark"]) {
    test(`test_home_page_with_message_has_no_axe_issue_in_${theme}_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await setLocaleCookie(page, locale);
      await mockGetSubscription(page, buildReadOnlyOverview());
      await saveAddressOfNewAccount(page);

      await expect(page.getByText(messageTexts.noPlanText)).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
    });
  }

  test(`test_trial_message_shows_once_and_not_after_reload_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await saveAddressOfNewAccount(page);

    // The message is on the home page, and the URL and the storage of the
    // browser know nothing of it.
    const message = page
      .getByRole("status")
      .filter({ hasText: messageTexts.trialStartedTitle });
    await expect(message).toContainText("16.01.2027");
    expect(new URL(page.url()).search).toBe("");
    const storedKeys = await page.evaluate(() => [
      ...Object.keys(window.localStorage),
      ...Object.keys(window.sessionStorage),
    ]);
    expect(storedKeys.filter((key) => /profile|completion/i.test(key))).toEqual(
      [],
    );

    await page.reload();

    await expect(page.getByRole("progressbar")).toBeVisible();
    await expect(message).toHaveCount(0);
  });

  test(`test_trial_message_is_gone_after_another_page_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await saveAddressOfNewAccount(page);
    const message = page.getByText(messageTexts.trialStartedTitle);
    await expect(message).toBeVisible();

    // Next.js keeps the page that the user left, with its state.
    await page.getByRole("link", { name: texts.subscriptionLink }).click();
    await expectPlanCard(page);
    await page.goBack();

    await expect(page.getByRole("progressbar")).toBeVisible();
    await expect(message).toBeHidden();
  });
}

/**
 * Save the address of a new account on `/complete-profile`, and wait for the
 * home page.
 *
 * @param page - The Playwright page.
 */
async function saveAddressOfNewAccount(page: Page): Promise<void> {
  // The mock keeps this object, so a later `GET /me` has the saved account.
  const ownAccount = buildOwnAccountResponse({
    account_status: "verified",
    is_profile_complete: false,
    address: null,
  });
  await mockChangeOwnAccount(page);
  await openLoggedInPageAtWidth(page, "/complete-profile", 1440, ownAccount);
  await page
    .locator("#profile-completion-address-line")
    .fill("Musterstraße 1");
  await page.locator("#profile-completion-postal-code").fill("60311");
  await page.locator("#profile-completion-city").fill("Frankfurt am Main");
  Object.assign(ownAccount, buildOwnAccountResponse());
  await page.locator("#profile-completion-city").press("Enter");
  await expect(page).toHaveURL(/\/dashboard$/);
}
