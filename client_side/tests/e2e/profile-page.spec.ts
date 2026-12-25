/**
 * E2E tests of the profile page (S-13 v2.3 spec.md §2, §3; TASKS T-446):
 * the page head on the aurora field, the sheet with its title column, long
 * values, the personal data form with its field grid, the hidden Edit
 * button, the status region and a pasted postal code. The Security section
 * has its own spec.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { comparePageHeadWithPageTexts } from "@/tests/e2e/support/contrast-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getCutElements,
  getInputLineTops,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  buildOwnAccountResponse,
  mockChangeOwnAccount,
  type OwnAccountResponse,
} from "@/tests/e2e/support/mock-api";
import {
  pasteTextIntoField,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// The longest values the API takes, without a space.
const longWord = "Wolfeschlegelsteinhausenbergerdorff".repeat(8);
const accountWithLongValues = buildOwnAccountResponse({
  first_name: longWord.slice(0, 100),
  last_name: longWord.slice(0, 100),
  email: `${longWord.slice(0, 64)}@${longWord.slice(0, 60)}.example.test`,
  address: {
    address_line: longWord.slice(0, 200),
    postal_code: "10115",
    city: longWord.slice(0, 100),
  },
});

const firstNameSelector = "#personal-data-first-name";
const lastNameSelector = "#personal-data-last-name";
const dateOfBirthSelector = "#personal-data-date-of-birth";
const addressLineSelector = "#personal-data-address-line";
const postalCodeSelector = "#personal-data-postal-code";
const citySelector = "#personal-data-city";

/**
 * Open the profile page and its personal data form.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @param width - The window width in CSS pixels.
 * @param ownAccount - The account, when a test needs another one.
 */
async function openPersonalDataForm(
  page: Page,
  locale: EndToEndLocale,
  width: number,
  ownAccount?: OwnAccountResponse,
): Promise<void> {
  await setLocaleCookie(page, locale);
  await openLoggedInPageAtWidth(page, "/profile", width, ownAccount);
  await page
    .getByRole("button", { name: messagesByLocale[locale].profile.editButton })
    .click();
  await expect(page.locator(firstNameSelector)).toBeFocused();
}

for (const locale of endToEndLocales) {
  const profileTexts = messagesByLocale[locale].profile;

  test(`test_profile_head_texts_lie_on_the_aurora_field_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoggedInPageAtWidth(page, "/profile", 1440);

    // The contrast test of aurora-field.spec.ts measures these texts, so
    // the title, the name and the email must be in its list.
    const { headTexts, missingTexts } = await comparePageHeadWithPageTexts(page);
    expect(headTexts).toEqual([
      profileTexts.title,
      "Amina Rahman",
      "amina.rahman@example.test",
    ]);
    expect(missingTexts).toEqual([]);
  });

  test(`test_profile_name_uses_instrument_serif_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await openLoggedInPageAtWidth(page, "/profile", 1440);

    // In both languages, unlike a Bengali h2 (S-13 v2.3 spec.md §2).
    await expect(page.locator("main h1 ~ p").first()).toHaveCSS(
      "font-family",
      /^"?Instrument Serif/,
    );
  });

  // Below 1024px the title column stands above the content; from 1024px it
  // stands beside it, 300px wide.
  for (const { width, isBesideContent } of [
    { width: 768, isBesideContent: false },
    { width: 1024, isBesideContent: true },
  ]) {
    test(`test_profile_section_title_column_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openLoggedInPageAtWidth(page, "/profile", width);

      const accountSection = page.getByRole("region", {
        name: profileTexts.accountTitle,
      });
      await expect(accountSection).toHaveCount(1);
      const titleBox = await accountSection.locator("h2").boundingBox();
      const contentBox = await accountSection.locator("dl").boundingBox();
      const gapToContent = (contentBox?.x ?? 0) - (titleBox?.x ?? 0);
      expect(Math.round(gapToContent)).toBe(isBesideContent ? 340 : 0);
    });
  }

  // 320px, and 640px as a 1280px window at 200 % zoom.
  for (const width of [320, 640]) {
    test(`test_profile_long_values_are_not_cut_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      // The light band of the main button would count as cut content.
      await page.emulateMedia({ reducedMotion: "reduce" });
      await setLocaleCookie(page, locale);
      await openLoggedInPageAtWidth(page, "/profile", width, accountWithLongValues);
      const checkedElements =
        "[data-slot='page-head'], [data-slot='page-head'] *, main [data-slot='card'], main [data-slot='card'] :not(svg, svg *, input)";

      // The head, the read-only boxes and the read view.
      await expect(page.getByText(accountWithLongValues.email)).toHaveCount(2);
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, checkedElements)).toEqual([]);

      await page.getByRole("button", { name: profileTexts.editButton }).click();
      await expect(page.locator(firstNameSelector)).toBeVisible();
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, checkedElements)).toEqual([]);
    });
  }

  for (const { width, rows } of [
    {
      width: 768,
      rows: [
        [firstNameSelector, lastNameSelector],
        [dateOfBirthSelector, addressLineSelector],
        [postalCodeSelector, citySelector],
      ],
    },
    {
      width: 1024,
      rows: [
        [firstNameSelector, lastNameSelector],
        [dateOfBirthSelector, addressLineSelector],
        [postalCodeSelector, citySelector],
      ],
    },
    {
      width: 1279,
      rows: [
        [firstNameSelector, lastNameSelector],
        [dateOfBirthSelector, addressLineSelector],
        [postalCodeSelector, citySelector],
      ],
    },
    {
      width: 1280,
      rows: [
        [firstNameSelector, lastNameSelector, dateOfBirthSelector],
        [addressLineSelector, postalCodeSelector, citySelector],
      ],
    },
  ]) {
    test(`test_personal_data_rows_keep_one_line_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await openPersonalDataForm(page, locale, width);

      // One field with an error, and one label that needs several lines.
      await page.locator(postalCodeSelector).fill("12");
      await page.locator(postalCodeSelector).blur();
      await expect(page.locator(`${postalCodeSelector}-error`)).toBeVisible();
      await page
        .locator(`label[for='${lastNameSelector.slice(1)}']`)
        .evaluate((label) => {
          label.textContent = `${label.textContent} রাস্তা ও বাড়ির নম্বর `.repeat(4);
        });

      const rowTops: number[] = [];
      for (const row of rows) {
        const lineTops = await getInputLineTops(page, row);
        expect(lineTops, row.join(" ")).toHaveLength(1);
        rowTops.push(lineTops[0]);
      }
      // Each row is on its own line, in the order of the form.
      expect(rowTops).toEqual([...new Set(rowTops)].sort((a, b) => a - b));
      const lastNameLabelBox = await getBox(
        page,
        `label[for='${lastNameSelector.slice(1)}']`,
      );
      expect(lastNameLabelBox.height).toBeGreaterThan(30);
      expect(await page.locator("main [aria-invalid='true']").count()).toBe(1);
      await expectNoHorizontalScroll(page);
    });
  }

  test(`test_edit_button_is_unreachable_while_form_is_open_in_${locale}`, async ({
    page,
  }) => {
    await openPersonalDataForm(page, locale, 1440);
    const editButton = page.locator("main button", {
      hasText: profileTexts.editButton,
    });

    // Hidden, not removed: it is in the page, but not for the keyboard and
    // not for a screen reader (getByRole leaves hidden elements out).
    await expect(editButton).toHaveCount(1);
    await expect(editButton).toBeHidden();
    await expect(
      page.getByRole("button", { name: profileTexts.editButton }),
    ).toHaveCount(0);
    // The stop before the form is the last link of the navigation.
    await page.keyboard.press("Shift+Tab");
    await expect(
      page.locator("[data-slot='user-navigation'] a").last(),
    ).toBeFocused();

    // Cancel shows the button again and gives it the focus.
    await page.getByRole("button", { name: profileTexts.cancelButton }).click();
    await expect(editButton).toBeVisible();
    await expect(editButton).toBeFocused();
  });

  test(`test_personal_data_save_announces_status_once_in_${locale}`, async ({
    page,
  }) => {
    const requestBodies = await mockChangeOwnAccount(
      page,
      buildOwnAccountResponse({ first_name: "Amira" }),
    );
    await openPersonalDataForm(page, locale, 1440);
    const personalDataSection = page.getByRole("region", {
      name: profileTexts.personalDataTitle,
    });
    const statusRegion = personalDataSection.getByRole("status");

    // The region is in the page, empty, while the form is open.
    await expect(statusRegion).toHaveCount(1);
    await expect(statusRegion).toBeEmpty();
    const openFormStatusRegion = await statusRegion.elementHandle();

    await page.locator(firstNameSelector).fill("Amira");
    await page.locator(firstNameSelector).press("Enter");

    // The same region now has the text, once, with a decorative icon.
    await expect(statusRegion).toHaveText(profileTexts.savedText);
    await expect(page.getByText(profileTexts.savedText)).toHaveCount(1);
    await expect(statusRegion.locator("svg")).toHaveAttribute("aria-hidden", "true");
    expect(
      await statusRegion.evaluate(
        (region, earlierRegion) => region === earlierRegion,
        openFormStatusRegion,
      ),
    ).toBe(true);
    expect(requestBodies).toEqual([{ first_name: "Amira" }]);
    await expect(
      page.getByRole("button", { name: profileTexts.editButton }),
    ).toBeFocused();
    await expect(page.locator("[data-slot='page-head']")).toContainText(
      "Amira Rahman",
    );
    expect(await findAxeViolations(page)).toEqual([]);
  });
}

test("test_profile_pasted_postal_code_with_city_is_saved_as_five_digits", async ({
  page,
}) => {
  const requestBodies = await mockChangeOwnAccount(page);
  await openPersonalDataForm(page, "en", 1440);

  await pasteTextIntoField(
    page,
    addressLineSelector,
    postalCodeSelector,
    "60311 Frankfurt",
  );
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

test("test_profile_pasted_postal_code_after_a_space_shows_format_error", async ({
  page,
}) => {
  const requestBodies = await mockChangeOwnAccount(page);
  await openPersonalDataForm(page, "en", 1440);

  // The browser cuts the paste to five characters, so one digit is lost;
  // the user sees the format error, and nothing is saved (as on S-08).
  await pasteTextIntoField(page, addressLineSelector, postalCodeSelector, " 60311");
  await expect(page.locator(postalCodeSelector)).toHaveValue(" 6031");
  await page.locator(citySelector).press("Enter");

  await expect(page.locator(`${postalCodeSelector}-error`)).toHaveText(
    englishMessages.fieldErrors.invalid_format,
  );
  expect(requestBodies).toEqual([]);
});
