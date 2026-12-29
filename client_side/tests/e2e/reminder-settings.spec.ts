/**
 * E2E tests of the reminder settings page (T-322; SCREENS S-14; PRD N-01 to
 * N-04, B-09; MEMORY D-354): the way from the home page, both kinds of
 * digits, no lost day, the keyboard, axe and small widths. Supabase Auth and
 * the API are mocked.
 */
import type { Page } from "@playwright/test";

import type { NotificationSettingsChangeRequest } from "@/features/notifications/hooks/useChangeNotificationSettings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import {
  apiBaseUrl,
  buildOwnAccountResponse,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import { startLoggedIn } from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const remindersPath = "/notifications";

/** Log in with these stored days and answer each save like the API. */
async function prepareAccount(
  page: Page,
  storedDays: number[],
  isReadOnly = false,
) {
  const account = buildOwnAccountResponse({
    is_read_only: isReadOnly,
    notification_settings: {
      reminder_email_enabled: true,
      reminder_push_enabled: false,
      reminder_days_before_deadline: storedDays,
    },
  });
  const sentChanges: NotificationSettingsChangeRequest[] = [];
  await startLoggedIn(page);
  await mockGetOwnAccount(page, account);
  await page.route(
    `${apiBaseUrl}/api/v1/me/notification-settings`,
    async (route) => {
      if (route.request().method() === "OPTIONS") {
        await fulfillJson(route, 204);
        return;
      }
      const changes = route.request().postDataJSON();
      sentChanges.push(changes);
      // GET /me gives this same account, so a reload shows the new values.
      Object.assign(account.notification_settings, changes);
      await fulfillJson(route, 200, account.notification_settings);
    },
  );
  return sentChanges;
}

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const texts = messages.reminderSettings;
  const dayTexts =
    locale === "en"
      ? { 7: "7 days before", 3: "3 days before", 1: "1 day before" }
      : { 7: "7 দিন আগে", 3: "3 দিন আগে", 1: "1 দিন আগে" };

  /** Give a checkbox by its label. */
  const getCheckbox = (page: Page, name: string) =>
    page.getByRole("checkbox", { name, exact: true });

  /** Give the field for the other days. */
  const getOtherDaysField = (page: Page) =>
    page.getByLabel(texts.otherDaysLabel, { exact: true });

  /** Give the "Save" button. */
  const getSaveButton = (page: Page) =>
    page.getByRole("button", { name: texts.saveButton, exact: true });

  test(`test_home_page_leads_to_the_reminders_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await prepareAccount(page, [7, 3, 1]);
    await openHydratedPage(page, "/dashboard");
    await page
      .getByRole("link", { name: messages.dashboard.remindersLink, exact: true })
      .click();
    await expect(page).toHaveURL(/\/notifications$/);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(texts.title);
    await expect(page.getByText(texts.privacyText)).toBeVisible();
  });

  test(`test_save_keeps_unknown_days_and_reads_both_digits_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    const sentChanges = await prepareAccount(page, [45, 30, 7], true);
    await openHydratedPage(page, remindersPath);
    await expect(getOtherDaysField(page)).toHaveValue("45, 30");

    // Only a checkbox: the stored 45 and 30 stay.
    await getCheckbox(page, dayTexts[1]).click();
    await getSaveButton(page).click();
    await expect(page.getByText(texts.savedText)).toBeVisible();

    // Bengali and Western digits, one day twice, and one with a checkbox.
    await getOtherDaysField(page).fill("৪৫ 30, ১৪ 14, ৩");
    await getSaveButton(page).click();
    await expect(getOtherDaysField(page)).toHaveValue("45, 30, 14");
    await expect(getCheckbox(page, dayTexts[3])).toBeChecked();

    // Only the email.
    await getCheckbox(page, texts.emailLabel).click();
    await getSaveButton(page).click();
    await expect(page.getByText(texts.savedText)).toBeVisible();
    await expect.poll(() => sentChanges).toEqual([
      { reminder_days_before_deadline: [45, 30, 7, 1] },
      { reminder_days_before_deadline: [45, 30, 14, 7, 3, 1] },
      { reminder_email_enabled: false },
    ]);

    // Nothing changed: no request.
    await getSaveButton(page).click();
    await expect(page.getByText(texts.noChangesText)).toBeVisible();
    expect(sentChanges).toHaveLength(3);

    // A new page load shows the same values.
    await page.reload();
    await expect(getOtherDaysField(page)).toHaveValue("45, 30, 14");
    await expect(getCheckbox(page, texts.emailLabel)).not.toBeChecked();
    await expect(getCheckbox(page, dayTexts[7])).toBeChecked();
  });

  test(`test_form_works_with_the_keyboard_only_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    const sentChanges = await prepareAccount(page, [7]);
    await openHydratedPage(page, remindersPath);

    // No day at all: the summary leads to the first checkbox.
    await getCheckbox(page, dayTexts[7]).focus();
    await page.keyboard.press("Space");
    await getOtherDaysField(page).focus();
    await page.keyboard.press("Enter");
    // Next.js has an own, empty alert for the page title.
    const summary = page
      .getByRole("alert")
      .filter({ hasText: texts.errorSummaryTitle });
    await expect(summary).toBeFocused();
    await expect(summary).toContainText(texts.noDayText);
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await expect(getCheckbox(page, dayTexts[7])).toBeFocused();

    // The next checkbox, and Enter in the field saves.
    await page.keyboard.press("Tab");
    await expect(getCheckbox(page, dayTexts[3])).toBeFocused();
    await page.keyboard.press("Space");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    await expect(getOtherDaysField(page)).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(getSaveButton(page)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByText(texts.savedText)).toBeVisible();
    await expect(getSaveButton(page)).toBeFocused();
    expect(sentChanges).toEqual([{ reminder_days_before_deadline: [3] }]);
  });

  for (const themeChoice of ["light", "dark"] as const) {
    test(`test_reminders_have_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
      await setLocaleCookie(page, locale);
      await prepareAccount(page, [7, 3, 1]);
      await openHydratedPage(page, remindersPath);
      await expect(getSaveButton(page)).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
      await getOtherDaysField(page).fill("61");
      await getSaveButton(page).click();
      await expect(page.getByRole("alert").getByRole("link")).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
    });
  }

  // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
  for (const width of [320, 640]) {
    test(`test_reminders_have_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await prepareAccount(
        page,
        Array.from({ length: 60 }, (_value, index) => 60 - index),
      );
      await openPageAtWidth(page, remindersPath, width);
      await getOtherDaysField(page).fill("61");
      await getSaveButton(page).click();
      await expect(page.getByRole("alert").getByRole("link")).toBeVisible();
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
    });
  }
}
