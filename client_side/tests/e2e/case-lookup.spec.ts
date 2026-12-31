/**
 * E2E tests of the case lookup on the home page (T-421; SCREENS S-09; PRD
 * C-02, C-03; MEMORY D-357): the way from the authority to the case with the
 * mouse and with the keyboard, axe, and long values on small windows.
 * Supabase Auth and the API are mocked, and all values are invented.
 */
import type { Page } from "@playwright/test";

import type { components } from "@/lib/api/schema";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { buildMockProblem } from "@/tests/e2e/support/controlled-get-requests";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import { apiBaseUrl } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import {
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  benefitCase,
  buildCaseContact,
  buildCaseDetail,
  buildCaseNumber,
  caseListPath,
  healthInsurance,
  insuranceCase,
  jobcenter,
  objectionCase,
  olderRowFields,
} from "@/tests/support/letter-case";
import { removeGermanTags } from "@/tests/support/message-text";

type CaseDetail = components["schemas"]["CaseResponse"];

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

// The health insurance has an older letter with another contact.
const insuranceDetail = buildCaseDetail(insuranceCase, {
  contacts: [
    buildCaseContact(),
    buildCaseContact({
      ...olderRowFields,
      officer_name: "Herr Vorher",
      phone: "040 1234 0 (Zentrale)",
    }),
  ],
  reference_numbers: [
    buildCaseNumber(),
    buildCaseNumber({ ...olderRowFields, value: "A000000001" }),
  ],
});

/** Answer the list and the details like the API; an unknown id gives 404. */
async function mockCases(
  page: Page,
  caseDetails: readonly CaseDetail[] = [
    buildCaseDetail(benefitCase),
    buildCaseDetail(objectionCase),
    insuranceDetail,
  ],
): Promise<void> {
  await page.route(`${apiBaseUrl}${caseListPath}`, (route) =>
    fulfillJson(route, 200, {
      items: caseDetails.map(({ id, authority, case_reference, contacts }) => ({
        id,
        authority,
        case_reference,
        newest_letter_date: contacts[0]?.source_letter_date ?? null,
      })),
    }),
  );
  await page.route(`${apiBaseUrl}${caseListPath}/*`, async (route) => {
    const caseId = route.request().url().split("/").at(-1);
    const caseDetail = caseDetails.find(({ id }) => id === caseId);
    await (caseDetail === undefined
      ? fulfillJson(route, 404, buildMockProblem(404, "not_found"))
      : fulfillJson(route, 200, caseDetail));
  });
}

for (const locale of endToEndLocales) {
  const texts = messagesByLocale[locale].caseLookup;

  /** Give the section, the two choices, the panel and its button. */
  const getSection = (page: Page) =>
    page.getByRole("region", { name: removeGermanTags(texts.title) });
  const getAuthoritySelect = (page: Page) =>
    page.getByRole("combobox", { name: texts.authorityLabel, exact: true });
  const getCaseSelect = (page: Page) =>
    page.getByRole("combobox", {
      name: removeGermanTags(texts.caseLabel),
      exact: true,
    });
  const getInsurancePanel = (page: Page) =>
    page.getByRole("region", { name: "Versichertennummer: A123456789" });
  const getOlderButton = (page: Page) =>
    page.getByRole("button", { name: texts.olderButton, exact: true });

  for (const width of [375, 1440]) {
    test(`test_mouse_leads_to_a_case_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await mockCases(page);
      await openLoggedInPageAtWidth(page, "/dashboard", width);

      // The section lies below the cards, over the full content width.
      await expect(getSection(page)).toBeVisible();
      const gridBox = await getBox(page, "main div:has(> a.link-card)");
      const sectionBox = await getBox(page, "[data-slot='case-lookup']");
      expect(sectionBox.y).toBeGreaterThanOrEqual(gridBox.y + gridBox.height);
      expect(sectionBox.width).toBeCloseTo(gridBox.width, 0);

      await getAuthoritySelect(page).selectOption(jobcenter.id);
      await getCaseSelect(page).selectOption(objectionCase.id);
      await expect(
        page.getByRole("region", { name: "Aktenzeichen: W 77/26" }),
      ).toContainText(texts.sourceWithoutDateText);

      // The other authority has one case, so it is chosen already.
      await getAuthoritySelect(page).selectOption(healthInsurance.id);
      const panel = getInsurancePanel(page);
      await expect(panel).toContainText("12.11.2026");
      await expect(
        panel.getByRole("link", { name: "040 1234 0" }),
      ).toHaveAttribute("href", "tel:04012340");
      await expect(
        panel.getByRole("link", { name: "service@kasse.example" }),
      ).toHaveAttribute("href", "mailto:service@kasse.example");

      await expect(panel.getByText("Herr Vorher")).toHaveCount(0);
      await getOlderButton(page).click();
      await expect(panel.getByText("Herr Vorher")).toBeVisible();
      await expect(panel.getByText(texts.olderBadge, { exact: true })).toHaveCount(
        2,
      );
      await expectNoHorizontalScroll(page);

      // Nothing of the case is in the address or in the browser storage.
      expect(new URL(page.url()).search + new URL(page.url()).hash).toBe("");
      const storedText = await page.evaluate(
        () => JSON.stringify(localStorage) + JSON.stringify(sessionStorage),
      );
      expect(storedText).not.toContain("A123456789");
      expect(storedText).not.toContain(insuranceCase.id);
    });
  }

  test(`test_keyboard_alone_leads_to_the_older_details_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await mockCases(page);
    await openLoggedInPageAtWidth(page, "/dashboard", 1440);
    await expect(getAuthoritySelect(page)).toBeVisible();

    // Tab reaches the section after the cards.
    await expect(async () => {
      await page.keyboard.press("Tab");
      await expect(getAuthoritySelect(page)).toBeFocused({ timeout: 100 });
    }).toPass({ intervals: [0] });

    // The arrow key takes the next authority, and the focus stays.
    await page.keyboard.press("ArrowDown");
    await expect(getAuthoritySelect(page)).toHaveValue(jobcenter.id);
    await page.keyboard.press("Tab");
    await expect(getCaseSelect(page)).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(
      page.getByRole("region", { name: "BG-Nummer: 12345//0067890" }),
    ).toContainText(texts.currentContactTitle);
    await expect(getCaseSelect(page)).toBeFocused();

    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("ArrowDown");
    await expect(getInsurancePanel(page)).toContainText("Frau Beispiel");
    await expect(getAuthoritySelect(page)).toBeFocused();

    // The case, the phone and the email come before the older details.
    for (let step = 0; step < 4; step += 1) {
      await page.keyboard.press("Tab");
    }
    await expect(getOlderButton(page)).toBeFocused();
    await expect(getOlderButton(page)).toHaveAttribute("aria-expanded", "false");
    await page.keyboard.press("Enter");
    await expect(getOlderButton(page)).toHaveAttribute("aria-expanded", "true");
    await expect(getInsurancePanel(page).getByText("Herr Vorher")).toBeVisible();
    await expect(getOlderButton(page)).toBeFocused();
  });

  for (const themeChoice of ["light", "dark"] as const) {
    test(`test_cases_have_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
      await setLocaleCookie(page, locale);
      // The list still names a case that is gone.
      await mockCases(page);
      await page.route(`${apiBaseUrl}${caseListPath}/${benefitCase.id}`, (route) =>
        fulfillJson(route, 404, buildMockProblem(404, "not_found")),
      );
      await openLoggedInPageAtWidth(page, "/dashboard", 1440);
      await expect(getAuthoritySelect(page)).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);

      await getAuthoritySelect(page).selectOption(jobcenter.id);
      await getCaseSelect(page).selectOption(benefitCase.id);
      await expect(getSection(page).getByText(texts.goneTitle)).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);

      await getAuthoritySelect(page).selectOption(healthInsurance.id);
      await getOlderButton(page).click();
      await expect(getInsurancePanel(page).getByText("Herr Vorher")).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
    });
  }

  for (const width of [320, 640]) {
    test(`test_long_case_values_wrap_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      // Values without a space, as long as a letter can print them.
      const longWord = "Donaudampfschifffahrtsgesellschaft".repeat(4);
      const longNumber = "1234567890".repeat(5);
      const longValues = {
        department: longWord,
        officer_name: longWord,
        phone: longNumber,
        email: `${"langername".repeat(6)}@${"kasse".repeat(10)}.example`,
        address: `${longWord}\n20099 Hamburg`,
      };
      await setLocaleCookie(page, locale);
      await mockCases(page, [
        {
          ...buildCaseDetail(insuranceCase, {
            contacts: [
              buildCaseContact(longValues),
              buildCaseContact({ ...longValues, ...olderRowFields }),
            ],
            reference_numbers: [
              buildCaseNumber({ value: longNumber, label: longWord.slice(0, 50) }),
              buildCaseNumber({ ...olderRowFields, value: longNumber }),
            ],
          }),
          case_reference: {
            kind: "versichertennummer",
            label: longWord.slice(0, 50),
            value: longNumber,
          },
        },
      ]);
      await openLoggedInPageAtWidth(page, "/dashboard", width);
      await getOlderButton(page).click();
      await expect(page.getByText(texts.olderContactsTitle)).toBeVisible();

      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
    });
  }
}
