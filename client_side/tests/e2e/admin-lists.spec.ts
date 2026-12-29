/**
 * E2E tests of the admin pages with a list to read (T-333, T-334; SCREENS
 * S-21, S-22, S-24; PRD AD-08, AD-09, AD-13; MEMORY D-353): the requests that
 * the browser really sends, because each load of users or invoices writes an
 * audit entry; the search text, which never goes into the address; the
 * filters, the keyboard, the end of the admin session, axe and small widths.
 * Supabase Auth and the API are mocked.
 */
import type { Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { prepareAdminListPage } from "@/tests/e2e/support/built-pages";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import {
  mockAdminInvoices,
  mockAdminUsers,
  mockAuditLogs,
} from "@/tests/e2e/support/mock-admin-lists";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  buildAdminInvoice,
  buildAdminUser,
  buildAuditLogEntry,
  draftInvoiceFields,
  secondAdmin,
} from "@/tests/support/admin-lists";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const usersPath = "/admin/users";
const billingPath = "/admin/billing";
const auditLogPath = "/admin/audit-log";

// 21 accounts are two pages.
const manyUsers = Array.from({ length: 21 }, (_value, index) =>
  buildAdminUser(index + 1),
);
const searchedEmail = "person2@example.test";

const longWord = "x".repeat(240);
const crowdedUser = buildAdminUser(1, {
  email: `${longWord}@example.test`,
  first_name: longWord,
  account_status: "purged",
  subscription_status: "past_due",
});
const crowdedInvoices = [
  buildAdminInvoice(1, draftInvoiceFields),
  buildAdminInvoice(2, {
    invoice_number: longWord,
    invoice_status: "uncollectible",
    amount_cents: 123456789,
  }),
];
const crowdedEntries = [
  buildAuditLogEntry(1, {
    target_table: `table_${longWord}`,
    change_details: {
      [`field_${longWord}`]: { old: null, new: longWord },
      other_names: { old: [], new: ["TK", longWord, null, true] },
      settings: { old: { size: 1 }, new: { name: longWord } },
      title: { old: "", new: "Zeile 1\nZeile 2 <b>fett</b>" },
    },
  }),
  buildAuditLogEntry(2, { ...secondAdmin, target_table: "users" }),
];

/** Give the titles of all cards. */
const getCardTitles = (page: Page) =>
  page.getByRole("listitem").getByRole("heading", { level: 2 });

/** Come back to the window and to the network, as an admin does. */
async function returnToWindowAndNetwork(page: Page) {
  await page.evaluate(() => {
    window.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("focus"));
  });
  await page.context().setOffline(true);
  await page.context().setOffline(false);
  // A wrong request would start at once; give it time to arrive.
  await page.waitForTimeout(500);
}

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const listTexts = messages.adminLists;
  const userTexts = messages.adminUsers;
  const billingTexts = messages.adminBilling;
  const auditLogTexts = messages.adminAuditLog;

  /** Give a button by its visible text. */
  const getButton = (page: Page, name: string) =>
    page.getByRole("button", { name, exact: true });

  /** Give the search field. */
  const getSearchField = (page: Page) =>
    page.getByLabel(userTexts.searchLabel, { exact: true });

  /** Give the line with the number of rows. */
  const getCountText = (page: Page, count: number) =>
    page.getByText(listTexts.countText.replace("{count}", String(count)), {
      exact: true,
    });

  /** Give the button that shows only the entries of an admin. */
  const getOnlyAdminButton = (page: Page, customerNumber: string) =>
    getButton(
      page,
      auditLogTexts.onlyAdminButtonLabel.replace(
        "{customerNumber}",
        customerNumber,
      ),
    );

  test(`test_users_visit_with_search_and_page_change_sends_three_requests_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    const userMock = await mockAdminUsers(page, manyUsers);

    // The link in the navigation must not load the list before it opens.
    await openHydratedPage(page, "/admin/authorities");
    const usersLink = page.getByRole("link", {
      name: messages.adminNavigation.usersLink,
      exact: true,
    });
    await usersLink.hover();
    await page.waitForTimeout(500);
    expect(userMock.getSentQueries()).toEqual([]);

    await usersLink.click();
    await expect(getCountText(page, 21)).toBeVisible();
    await getButton(page, listTexts.nextPageButton).click();
    await expect(getCardTitles(page)).toHaveText(["C-000021"]);

    // Typing, a click beside the field, the window and the network.
    await getSearchField(page).pressSequentially(` ${searchedEmail} `);
    await page.getByRole("heading", { level: 1 }).click();
    await returnToWindowAndNetwork(page);
    expect(userMock.getSentQueries()).toHaveLength(2);

    await getSearchField(page).press("Enter");
    await expect(getCardTitles(page)).toHaveText(["C-000002"]);
    await returnToWindowAndNetwork(page);
    expect(userMock.getSentQueries()).toEqual([
      { page: "1" },
      { page: "2" },
      { search: searchedEmail, page: "1" },
    ]);
  });

  test(`test_users_search_text_stays_only_in_the_field_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    await mockAdminUsers(page, manyUsers);
    const consoleTexts: string[] = [];
    page.on("console", (message) => consoleTexts.push(message.text()));
    await openHydratedPage(page, usersPath);
    await expect(getCountText(page, 21)).toBeVisible();
    const historyLength = await page.evaluate(() => window.history.length);

    await getSearchField(page).fill(searchedEmail);
    await getButton(page, userTexts.searchButton).click();
    await expect(getCountText(page, 1)).toBeVisible();

    const placesOfText = await page.evaluate(() => ({
      address: window.location.href,
      historyLength: window.history.length,
      historyState: JSON.stringify(window.history.state),
      title: document.title,
      localStorage: JSON.stringify(window.localStorage),
      sessionStorage: JSON.stringify(window.sessionStorage),
      cookies: document.cookie,
    }));
    expect(new URL(placesOfText.address).pathname).toBe(usersPath);
    expect(new URL(placesOfText.address).search).toBe("");
    expect(placesOfText.historyLength).toBe(historyLength);
    expect(placesOfText.title).toBe(userTexts.title);
    expect(JSON.stringify(placesOfText)).not.toContain("person2");
    expect(consoleTexts.join("\n")).not.toContain("person2");
  });

  test(`test_users_form_without_our_handler_sends_no_text_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    await mockAdminUsers(page, manyUsers);
    await openHydratedPage(page, usersPath);
    await expect(getCountText(page, 21)).toBeVisible();
    await getSearchField(page).fill(searchedEmail);

    // form.submit() skips the submit event, like a page without JavaScript.
    const formRequest = page.waitForRequest(
      (request) =>
        request.isNavigationRequest() &&
        new URL(request.url()).pathname === usersPath,
    );
    await page.getByRole("search").evaluate((form) => {
      (form as HTMLFormElement).submit();
    });
    const sentRequest = await formRequest;
    expect(new URL(sentRequest.url()).search).toBe("");
    expect(sentRequest.postData() ?? "").not.toContain("person2");
  });

  test(`test_users_page_opened_again_sends_one_request_and_is_empty_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    const userMock = await mockAdminUsers(page, manyUsers);
    await openHydratedPage(page, usersPath);
    await getSearchField(page).fill(searchedEmail);
    await getSearchField(page).press("Enter");
    await expect(getCountText(page, 1)).toBeVisible();
    const requestCount = userMock.getSentQueries().length;

    // Next.js keeps a left page hidden; nothing of the list may stay in it.
    await page
      .getByRole("link", {
        name: messages.adminNavigation.authoritiesLink,
        exact: true,
      })
      .click();
    await expect(page).toHaveURL(/\/admin\/authorities$/);
    await expect
      .poll(() => page.evaluate(() => document.body.innerHTML))
      .not.toContain("person2@");

    await page
      .getByRole("link", { name: messages.adminNavigation.usersLink, exact: true })
      .click();
    await expect(getCountText(page, 21)).toBeVisible();
    await expect(getSearchField(page)).toHaveValue("");
    await page.waitForTimeout(500);
    expect(userMock.getSentQueries()).toHaveLength(requestCount + 1);
  });

  test(`test_users_errors_need_a_click_and_wrong_search_sends_nothing_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    const userMock = await mockAdminUsers(page, manyUsers);
    await openHydratedPage(page, usersPath);
    await expect(getCountText(page, 21)).toBeVisible();

    await getSearchField(page).fill(" a ");
    await getSearchField(page).press("Enter");
    const errorSummary = page
      .getByRole("alert")
      .filter({ hasText: listTexts.errorSummaryTitle });
    await expect(errorSummary).toBeFocused();
    await errorSummary.getByRole("link").click();
    await expect(getSearchField(page)).toBeFocused();
    expect(userMock.getSentQueries()).toHaveLength(1);

    userMock.failNext("noConnection");
    await getSearchField(page).fill(searchedEmail);
    await getSearchField(page).press("Enter");
    const listAlert = page
      .getByRole("alert")
      .filter({ hasText: listTexts.listErrorTitle });
    await expect(listAlert).toContainText(messages.errors.network_error);
    await page.waitForTimeout(1500);
    expect(userMock.getSentQueries()).toHaveLength(2);

    await getButton(page, listTexts.retryButton).click();
    await expect(getCountText(page, 1)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    await expect(listAlert).toHaveCount(0);
    expect(userMock.getSentQueries()).toHaveLength(3);
  });

  test(`test_users_lost_admin_access_takes_the_data_away_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    const authorityMock = await prepareAdminListPage(page);
    const userMock = await mockAdminUsers(page, manyUsers);
    await openHydratedPage(page, usersPath);
    await expect(page.locator("main")).toContainText("person1@example.test");

    const refusal = { status: 403, code: "admin_session_expired" };
    authorityMock.refuseEveryRequest(refusal);
    userMock.refuseEveryRequest(refusal);
    await getButton(page, listTexts.nextPageButton).click();

    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: messages.adminRouteGuard.sessionExpiredTitle }),
    ).toBeVisible();
    expect(await page.evaluate(() => document.body.innerHTML)).not.toContain(
      "@example.test",
    );
  });

  test(`test_billing_filters_apply_together_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    const invoiceMock = await mockAdminInvoices(page, [
      buildAdminInvoice(1, draftInvoiceFields),
      buildAdminInvoice(2, { issued_at: "2026-12-05T10:00:00Z" }),
      buildAdminInvoice(3, { issued_at: "2026-12-04T10:00:00Z" }),
      buildAdminInvoice(4, {
        issued_at: "2026-12-05T10:00:00Z",
        invoice_status: "open",
      }),
    ]);
    await openHydratedPage(page, billingPath);
    await expect(getCardTitles(page)).toHaveText([
      billingTexts.statusDraft,
      "INVENTED-0002",
      "INVENTED-0003",
      "INVENTED-0004",
    ]);

    // Only the 5th of December: both days are included.
    const fromField = page.getByLabel(listTexts.periodFromLabel, { exact: true });
    const toField = page.getByLabel(listTexts.periodToLabel, { exact: true });
    await page
      .getByLabel(billingTexts.statusLabel, { exact: true })
      .selectOption("paid");
    await fromField.fill("05.12.2026");
    await toField.fill("04.12.2026");
    await toField.press("Enter");
    await expect(page.locator("#admin-filter-to-error")).toHaveText(
      listTexts.periodOrderText,
    );
    await returnToWindowAndNetwork(page);
    expect(invoiceMock.getSentQueries()).toHaveLength(1);

    await toField.fill("05.12.2026");
    await getButton(page, listTexts.applyFiltersButton).click();
    await expect(getCardTitles(page)).toHaveText(["INVENTED-0002"]);
    await getButton(page, listTexts.clearFiltersButton).click();
    await expect(getCountText(page, 4)).toBeVisible();
    await expect(fromField).toHaveValue("");
    expect(invoiceMock.getSentQueries()).toEqual([
      { page: "1" },
      {
        invoice_status: "paid",
        from: "2026-12-05",
        to: "2026-12-05",
        page: "1",
      },
      { page: "1" },
    ]);
    expect(new URL(page.url()).search).toBe("");
  });

  test(`test_audit_log_works_with_the_keyboard_only_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await prepareAdminListPage(page);
    const auditLogMock = await mockAuditLogs(page, crowdedEntries);
    await openHydratedPage(page, auditLogPath);
    await expect(getCountText(page, 2)).toBeVisible();

    // Open and close the details of the first entry.
    const detailsButton = getButton(page, auditLogTexts.detailsButton).first();
    await detailsButton.focus();
    await page.keyboard.press("Enter");
    await expect(detailsButton).toHaveAttribute("aria-expanded", "true");
    const firstCard = page.locator("main li [data-slot='card']").first();
    await expect(firstCard).toContainText("Zeile 2 <b>fett</b>");
    await expect(firstCard.locator("b")).toHaveCount(0);
    await page.keyboard.press("Space");
    await expect(detailsButton).toHaveAttribute("aria-expanded", "false");

    // Show only the second admin, and all admins again.
    await getOnlyAdminButton(page, secondAdmin.admin_customer_number).focus();
    await page.keyboard.press("Enter");
    await expect(getCountText(page, 1)).toBeVisible();
    await getButton(page, auditLogTexts.allAdminsButton).focus();
    await page.keyboard.press("Enter");
    await expect(getCountText(page, 2)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    expect(auditLogMock.getSentQueries()).toEqual([
      { page: "1" },
      { admin_user_id: secondAdmin.admin_user_id, page: "1" },
      { page: "1" },
    ]);
  });

  /** Open the three pages one by one with long values and all their parts. */
  const crowdedPages = [
    {
      name: "users",
      mock: (page: Page) => mockAdminUsers(page, [crowdedUser, ...manyUsers]),
      path: usersPath,
      openEveryPart: async (page: Page) => {
        await getSearchField(page).fill("a");
        await getSearchField(page).press("Enter");
        await expect(page.getByRole("alert").getByRole("link")).toBeVisible();
      },
    },
    {
      name: "billing",
      mock: (page: Page) => mockAdminInvoices(page, crowdedInvoices),
      path: billingPath,
      openEveryPart: async (page: Page) => {
        await page
          .getByLabel(listTexts.periodFromLabel, { exact: true })
          .fill("31.02.2026");
        await getButton(page, listTexts.applyFiltersButton).click();
        await expect(page.getByRole("alert").getByRole("link")).toBeVisible();
      },
    },
    {
      name: "audit_log",
      mock: (page: Page) => mockAuditLogs(page, crowdedEntries),
      path: auditLogPath,
      openEveryPart: async (page: Page) => {
        await getButton(page, auditLogTexts.detailsButton).first().click();
        await expect(page.getByText("field_")).toBeVisible();
      },
    },
  ];

  for (const { name, mock, path, openEveryPart } of crowdedPages) {
    for (const themeChoice of ["light", "dark"] as const) {
      test(`test_${name}_page_has_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
        page,
      }) => {
        await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
        await setLocaleCookie(page, locale);
        await prepareAdminListPage(page);
        await mock(page);
        await openHydratedPage(page, path);
        await expect(getCardTitles(page).first()).toBeVisible();
        expect(await findAxeViolations(page)).toEqual([]);
        await openEveryPart(page);
        expect(await findAxeViolations(page)).toEqual([]);
      });
    }

    // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
    for (const width of [320, 640, 1024]) {
      test(`test_${name}_page_has_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
        page,
      }) => {
        await setLocaleCookie(page, locale);
        await prepareAdminListPage(page);
        await mock(page);
        await openPageAtWidth(page, path, width);
        await expect(getCardTitles(page).first()).toBeVisible();
        await openEveryPart(page);
        await expectNoHorizontalScroll(page);
        // A card hides what does not fit, so its own width counts too.
        expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
      });
    }
  }
}
