/**
 * E2E tests of the admin authorities page (T-119; SCREENS S-17; PRD AD-01;
 * MEMORY D-293, D-300): loading, the list, the empty state, adding,
 * editing with other names, activating and deactivating, the checks, the
 * errors of the API (a name conflict, field errors, a 500, `mfa_required`
 * and `admin_session_expired`), axe in the light and the dark theme, narrow
 * widths and the keyboard, each in both UI languages. Supabase Auth and the
 * API are mocked; the list mock keeps its state like API_DESIGN §5.2.
 */
import type { Page } from "@playwright/test";

import type { AdminAuthority } from "@/features/admin/authority-types";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import {
  buildMockAuthority,
  mockAdminAuthorities,
  type MockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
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
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const adminAuthoritiesPath = "/admin/authorities";

// Invented authorities (German names, as on real letters).
const techniker = buildMockAuthority(1, {
  display_name: "Techniker Krankenkasse (TK)",
  description: "Gesetzliche Krankenkasse",
  alternative_names: ["Die Techniker"],
});
const jobcenter = buildMockAuthority(2, {
  display_name: "Jobcenter Frankfurt am Main",
  is_active: false,
  knowledge_source_count: 8,
  indexed_knowledge_source_count: 6,
});

// A name of one very long German word, and 20 long other names, to test the
// narrow widths.
const veryLongWordName =
  "Donaudampfschifffahrtsgesellschaftskapitänsmützenfabrikationsverwaltung";
const twentyLongNames = Array.from(
  { length: 20 },
  (_, index) =>
    `Bundesagentur-für-Arbeit-Agentur-Frankfurt-Rechtsabteilung-${index + 10}`,
);
const crowdedAuthority = buildMockAuthority(3, {
  display_name: veryLongWordName,
  description: veryLongWordName,
  alternative_names: twentyLongNames,
});

/**
 * Put values into a text with `{name}`-style placeholders.
 *
 * @param template - The text from the message files.
 * @param values - The value of each placeholder.
 * @returns The text with the values.
 */
function fillText(template: string, values: Record<string, string>): string {
  return Object.entries(values).reduce(
    (text, [placeholderName, value]) =>
      text.replace(`{${placeholderName}}`, value),
    template,
  );
}

/**
 * Log in an admin with a verified factor at `aal2`, mock the authorities
 * endpoints, and set the UI language.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @param authorities - The authorities the mock starts with.
 * @returns The controls of the mock.
 */
async function prepareAdmin(
  page: Page,
  locale: EndToEndLocale,
  authorities: AdminAuthority[],
): Promise<MockAdminAuthorities> {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  const mock = await mockAdminAuthorities(page, authorities);
  await setLocaleCookie(page, locale);
  return mock;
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
  const texts = messages.adminAuthorities;
  const guardTexts = messages.adminRouteGuard;

  /** Give the status line of the page. */
  const getStatusLine = (page: Page) => page.locator("p[role='status']");

  /** Give the h2 card heading of an authority name. */
  const getCardHeading = (page: Page, name: string) =>
    page.getByRole("heading", { level: 2, name, exact: true });

  /** Give the Edit button of an authority. */
  const getEditButton = (page: Page, name: string) =>
    page.getByRole("button", {
      name: fillText(texts.editButtonLabel, { name }),
    });

  /** Give the Activate or Deactivate button of an authority. */
  const getToggleButton = (
    page: Page,
    name: string,
    labelTemplate: string,
  ) => page.getByRole("button", { name: fillText(labelTemplate, { name }) });

  /** Give the error summary of the form. */
  const getErrorSummary = (page: Page) =>
    page.getByRole("alert").filter({ hasText: texts.errorSummaryTitle });

  test(`test_authorities_show_loading_text_then_the_list_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    const releaseList = mock.holdNextList();

    await openHydratedPage(page, adminAuthoritiesPath);

    await expect(page.getByText(guardTexts.loadingText)).toBeVisible();
    releaseList();
    await expect(
      page.getByRole("heading", { level: 1, name: texts.title }),
    ).toBeVisible();
    await expect(getCardHeading(page, techniker.display_name)).toBeVisible();
  });

  test(`test_authorities_list_shows_each_authority_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdmin(page, locale, [jobcenter, techniker]);

    await openHydratedPage(page, adminAuthoritiesPath);

    await expect(page.getByText(texts.introText)).toBeVisible();
    await expect(page.getByText(texts.noDeleteText)).toBeVisible();
    // The server sorts by name: Jobcenter comes before Techniker.
    await expect(page.getByRole("heading", { level: 2 })).toHaveText([
      jobcenter.display_name,
      techniker.display_name,
    ]);
    const heading = getCardHeading(page, techniker.display_name);
    await expect(heading).toHaveAttribute("lang", "de");
    const technikerCard = page
      .getByRole("listitem")
      .filter({ has: heading });
    await expect(technikerCard.getByText("Gesetzliche Krankenkasse")).toHaveAttribute(
      "lang",
      "de",
    );
    await expect(technikerCard.getByText("Die Techniker")).toHaveAttribute(
      "lang",
      "de",
    );
    await expect(technikerCard.getByText(texts.statusActive)).toBeVisible();
    await expect(technikerCard.getByText("18.12.2026")).toBeVisible();
    const jobcenterCard = page
      .getByRole("listitem")
      .filter({ has: getCardHeading(page, jobcenter.display_name) });
    await expect(jobcenterCard.getByText(texts.statusInactive)).toBeVisible();
    await expect(
      jobcenterCard.getByText(
        fillText(texts.sourcesValue, { indexed: "6", total: "8" }),
      ),
    ).toBeVisible();
    await expect(jobcenterCard.getByText(texts.noAlternativeNames)).toBeVisible();
  });

  test(`test_authority_form_survives_failed_reload_on_return_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    const nameField = page.getByLabel(texts.displayNameLabel, { exact: true });
    await nameField.fill("Finanzamt Frankfurt");

    // The admin comes back to the window, and the list cannot be loaded; a
    // 4xx answer, so the query does not try again by itself.
    mock.failNext("GET", { status: 429, code: "rate_limited" });
    await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));

    const alert = page.getByRole("alert").filter({
      hasText: texts.listErrorTitle,
    });
    await expect(alert).toBeVisible();
    await expect(nameField).toHaveValue("Finanzamt Frankfurt");
    await expect(nameField).toBeFocused();
    await expectNoAxeViolations(page);

    await page.getByRole("button", { name: texts.retryButton }).click();
    await expect(alert).toHaveCount(0);
    await expect(nameField).toHaveValue("Finanzamt Frankfurt");
  });

  test(`test_authorities_empty_list_shows_text_and_new_button_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdmin(page, locale, []);

    await openHydratedPage(page, adminAuthoritiesPath);

    await expect(page.getByText(texts.emptyText)).toBeVisible();
    await expect(page.getByRole("button", { name: texts.newButton })).toBeVisible();
    await expect(page.getByRole("list", { name: texts.listLabel })).toHaveCount(0);
  });

  test(`test_authorities_add_shows_card_status_and_focus_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);

    await page.getByRole("button", { name: texts.newButton }).click();
    await expect(
      page.getByRole("heading", { level: 2, name: texts.createTitle }),
    ).toBeVisible();
    await expect(page.locator("#authority-display-name")).toBeFocused();
    await page.locator("#authority-display-name").fill("Jobcenter Offenbach");
    await page.locator("#authority-description").fill("Arbeitsvermittlung");
    await page
      .getByRole("button", { name: texts.addAlternativeNameButton })
      .click();
    await expect(page.locator("#authority-alternative-names-0")).toBeFocused();
    await page.locator("#authority-alternative-names-0").fill("JC Offenbach");
    await page.getByRole("checkbox", { name: texts.activeLabel }).click();
    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(getStatusLine(page)).toHaveText(
      fillText(texts.createdText, { name: "Jobcenter Offenbach" }),
    );
    await expect(getCardHeading(page, "Jobcenter Offenbach")).toBeVisible();
    await expect(page.getByRole("button", { name: texts.newButton })).toBeFocused();
    expect(
      mock.getRequests().filter((request) => request.method === "POST"),
    ).toEqual([
      expect.objectContaining({
        body: {
          display_name: "Jobcenter Offenbach",
          description: "Arbeitsvermittlung",
          alternative_names: ["JC Offenbach"],
          is_active: true,
        },
      }),
    ]);
  });

  test(`test_authorities_form_checks_fields_and_focuses_summary_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    await page
      .getByRole("button", { name: texts.addAlternativeNameButton })
      .click();
    await page.locator("#authority-description").fill("a".repeat(1001));

    await page.getByRole("button", { name: texts.saveButton }).click();

    const errorSummary = getErrorSummary(page);
    await expect(errorSummary).toBeFocused();
    await expect(
      errorSummary.getByRole("link", {
        name: `${texts.displayNameLabel}: ${messages.fieldErrors.required}`,
      }),
    ).toBeVisible();
    await expect(
      errorSummary.getByRole("link", {
        name: `${texts.descriptionLabel}: ${messages.fieldErrors.too_long}`,
      }),
    ).toBeVisible();
    await expect(
      errorSummary.getByRole("link", {
        name: `${fillText(texts.alternativeNameLabel, { number: "1" })}: ${messages.fieldErrors.required}`,
      }),
    ).toBeVisible();
    await expect(page.locator("#authority-display-name-error")).toHaveText(
      messages.fieldErrors.required,
    );
    await expect(page.locator("#authority-display-name")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(
      mock.getRequests().filter((request) => request.method === "POST"),
    ).toEqual([]);
    await expectNoAxeViolations(page);
  });

  test(`test_authorities_equal_other_names_show_a_list_error_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    await page.locator("#authority-display-name").fill("Jobcenter");
    for (const rowIndex of [0, 1]) {
      await page
        .getByRole("button", { name: texts.addAlternativeNameButton })
        .click();
      await page
        .locator(`#authority-alternative-names-${rowIndex}`)
        .fill(rowIndex === 0 ? "JC" : "jc");
    }

    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(page.locator("#authority-alternative-names-error")).toHaveText(
      texts.alternativeNamesDuplicateText,
    );
    await expect(getErrorSummary(page)).toBeFocused();
  });

  test(`test_authorities_name_conflict_shows_error_at_the_name_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    await page
      .locator("#authority-display-name")
      .fill("techniker krankenkasse (tk)");

    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(page.locator("#authority-display-name-error")).toHaveText(
      messages.errors.authority_name_exists,
    );
    await expect(getErrorSummary(page)).toBeFocused();
    await expect(page.locator("#authority-display-name")).toHaveValue(
      "techniker krankenkasse (tk)",
    );
    await expectNoAxeViolations(page);
  });

  test(`test_authorities_field_errors_of_the_api_show_at_fields_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    await page.locator("#authority-display-name").fill("Jobcenter");
    await page
      .getByRole("button", { name: texts.addAlternativeNameButton })
      .click();
    await page.locator("#authority-alternative-names-0").fill("JC");
    mock.failNext("POST", {
      status: 422,
      code: "validation_failed",
      errors: [
        { pointer: "/display_name", code: "too_long", detail: "x" },
        { pointer: "/alternative_names/0", code: "too_short", detail: "x" },
      ],
    });

    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(page.locator("#authority-display-name-error")).toHaveText(
      messages.fieldErrors.too_long,
    );
    await expect(page.locator("#authority-alternative-names-0-error")).toHaveText(
      messages.fieldErrors.too_short,
    );
    await expect(getErrorSummary(page)).toBeFocused();
  });

  test(`test_authorities_other_api_error_shows_alert_in_the_form_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    await page.locator("#authority-display-name").fill("Jobcenter");
    mock.failNext("POST", { status: 500, code: "internal_error" });

    await page.getByRole("button", { name: texts.saveButton }).click();

    const alert = page
      .getByRole("alert")
      .filter({ hasText: texts.apiErrorTitle });
    await expect(alert).toContainText(messages.errors.internal_error);
    await expect(page.locator("#authority-display-name")).toHaveValue("Jobcenter");
  });

  test(`test_authorities_edit_changes_name_and_other_names_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker, jobcenter]);
    await openHydratedPage(page, adminAuthoritiesPath);

    await getEditButton(page, techniker.display_name).click();
    await expect(
      page.getByRole("heading", { level: 2, name: texts.editTitle }),
    ).toBeVisible();
    await expect(page.locator("#authority-display-name")).toBeFocused();
    await expect(page.locator("#authority-display-name")).toHaveValue(
      techniker.display_name,
    );
    await expect(page.locator("#authority-alternative-names-0")).toHaveValue(
      "Die Techniker",
    );
    await page.locator("#authority-display-name").fill("Techniker Krankenkasse");
    await page
      .getByRole("button", {
        name: fillText(texts.removeAlternativeNameLabel, { number: "1" }),
      })
      .click();
    await expect(
      page.getByRole("button", { name: texts.addAlternativeNameButton }),
    ).toBeFocused();
    await page
      .getByRole("button", { name: texts.addAlternativeNameButton })
      .click();
    await page.locator("#authority-alternative-names-0").fill("TK");
    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(getStatusLine(page)).toHaveText(
      fillText(texts.savedText, { name: "Techniker Krankenkasse" }),
    );
    await expect(getCardHeading(page, "Techniker Krankenkasse")).toBeVisible();
    await expect(
      getEditButton(page, "Techniker Krankenkasse"),
    ).toBeFocused();
    expect(
      mock.getRequests().filter((request) => request.method === "PATCH"),
    ).toEqual([
      expect.objectContaining({
        body: {
          display_name: "Techniker Krankenkasse",
          alternative_names: ["TK"],
        },
      }),
    ]);
  });

  test(`test_authorities_edit_without_a_change_says_nothing_changed_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);
    await getEditButton(page, techniker.display_name).click();

    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(getStatusLine(page)).toHaveText(texts.noChangesText);
    await expect(getEditButton(page, techniker.display_name)).toBeFocused();
    expect(
      mock.getRequests().filter((request) => request.method === "PATCH"),
    ).toEqual([]);
  });

  test(`test_authorities_cancel_returns_focus_to_the_opening_button_in_${locale}`, async ({
    page,
  }) => {
    await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);

    await page.getByRole("button", { name: texts.newButton }).click();
    await page.getByRole("button", { name: texts.cancelButton }).click();
    await expect(page.getByRole("button", { name: texts.newButton })).toBeFocused();

    await getEditButton(page, techniker.display_name).click();
    await page.locator("#authority-display-name").fill("Typed but not saved");
    await page.getByRole("button", { name: texts.cancelButton }).click();
    await expect(getEditButton(page, techniker.display_name)).toBeFocused();
    await expect(getCardHeading(page, techniker.display_name)).toBeVisible();
    await expect(getStatusLine(page)).toHaveText("");
  });

  test(`test_authorities_deactivate_and_activate_keep_the_focus_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);
    const card = page
      .getByRole("listitem")
      .filter({ has: getCardHeading(page, techniker.display_name) });

    await getToggleButton(
      page,
      techniker.display_name,
      texts.deactivateButtonLabel,
    ).click();

    await expect(getStatusLine(page)).toHaveText(
      fillText(texts.deactivatedText, { name: techniker.display_name }),
    );
    await expect(card.getByText(texts.statusInactive)).toBeVisible();
    const activateButton = getToggleButton(
      page,
      techniker.display_name,
      texts.activateButtonLabel,
    );
    await expect(activateButton).toBeFocused();

    await activateButton.click();

    await expect(getStatusLine(page)).toHaveText(
      fillText(texts.activatedText, { name: techniker.display_name }),
    );
    await expect(card.getByText(texts.statusActive)).toBeVisible();
    await expect(
      getToggleButton(page, techniker.display_name, texts.deactivateButtonLabel),
    ).toBeFocused();
    expect(
      mock.getRequests().filter((request) => request.method === "PATCH"),
    ).toEqual([
      expect.objectContaining({ body: { is_active: false } }),
      expect.objectContaining({ body: { is_active: true } }),
    ]);
  });

  test(`test_authorities_switch_error_shows_an_alert_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);
    mock.failNext("PATCH", { status: 500, code: "internal_error" });

    await getToggleButton(
      page,
      techniker.display_name,
      texts.deactivateButtonLabel,
    ).click();

    const alert = page
      .getByRole("alert")
      .filter({ hasText: texts.toggleErrorTitle });
    await expect(alert).toContainText(messages.errors.internal_error);
    await expect(getStatusLine(page)).toHaveText("");
    await expect(
      getToggleButton(page, techniker.display_name, texts.deactivateButtonLabel),
    ).toBeVisible();
  });

  test(`test_authorities_mfa_required_on_save_shows_the_2fa_page_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    // The 2FA setup page reads the factors of the user from Supabase.
    await mockSupabaseMfa(page, []);
    await openHydratedPage(page, adminAuthoritiesPath);
    await page.getByRole("button", { name: texts.newButton }).click();
    await page.locator("#authority-display-name").fill("Jobcenter");
    mock.refuseEveryRequest({ status: 403, code: "mfa_required" });

    await page.getByRole("button", { name: texts.saveButton }).click();

    await expect(
      page.getByRole("heading", {
        level: 1,
        name: guardTexts.twoFactorSetupTitle,
      }),
    ).toBeVisible();
    await expect(page.locator("#authority-display-name")).toHaveCount(0);
  });

  test(`test_authorities_session_expired_on_save_asks_for_new_login_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);
    // openHydratedPage does not wait for the list: refuse only after it is
    // shown, or a slow runner gets the refusal as the first list answer.
    await expect(getCardHeading(page, techniker.display_name)).toBeVisible();
    mock.refuseEveryRequest({ status: 403, code: "admin_session_expired" });

    await getToggleButton(
      page,
      techniker.display_name,
      texts.deactivateButtonLabel,
    ).click();

    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: guardTexts.sessionExpiredTitle }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: guardTexts.logInAgainButton }),
    ).toBeVisible();
  });

  for (const themeChoice of ["light", "dark"] as const) {
    for (const pageState of ["list", "form"] as const) {
      test(`test_authorities_${pageState}_has_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
        page,
      }) => {
        await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
        await prepareAdmin(page, locale, [techniker, jobcenter]);

        await openHydratedPage(page, adminAuthoritiesPath);
        if (pageState === "form") {
          await getEditButton(page, techniker.display_name).click();
          await page
            .getByRole("button", { name: texts.addAlternativeNameButton })
            .click();
        }

        await expect(page.locator("html")).toHaveClass(
          new RegExp(`\\b${themeChoice}\\b`),
        );
        await expectNoAxeViolations(page);
      });
    }
  }

  // 375 px is a phone; 1280px at 200 % zoom leaves 640 CSS pixels
  // (DESIGN_HANDOFF §5).
  for (const width of [320, 375, 640]) {
    test(`test_authorities_list_has_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await prepareAdmin(page, locale, [crowdedAuthority, jobcenter]);

      await openPageAtWidth(page, adminAuthoritiesPath, width);

      await expect(getCardHeading(page, veryLongWordName)).toBeVisible();
      await expectNoHorizontalScroll(page);
      // The Card hides what does not fit (overflow-hidden), so no text may be
      // wider than its card: the name, description and other names must wrap.
      const cardWidths = await page
        .locator("ul li [data-slot='card']")
        .evaluateAll((cards) =>
          cards.map(({ scrollWidth, clientWidth }) => ({ scrollWidth, clientWidth })),
        );
      expect(cardWidths).toHaveLength(2);
      for (const { scrollWidth, clientWidth } of cardWidths) {
        expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
      }
      // The long word wraps inside the card, and the buttons stay inside the
      // width (the card is taller than the screen, so only the sideways
      // position counts).
      for (const element of [
        getCardHeading(page, veryLongWordName),
        getToggleButton(page, veryLongWordName, texts.deactivateButtonLabel),
        getEditButton(page, veryLongWordName),
      ]) {
        const box = await element.boundingBox();
        expect(box).not.toBeNull();
        const { x, width: elementWidth } = box as NonNullable<typeof box>;
        expect(x).toBeGreaterThanOrEqual(0);
        expect(x + elementWidth).toBeLessThanOrEqual(width);
      }
    });

    test(`test_authorities_form_has_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await prepareAdmin(page, locale, [crowdedAuthority]);

      await openPageAtWidth(page, adminAuthoritiesPath, width);
      await getEditButton(page, veryLongWordName).click();

      await expect(page.locator("#authority-alternative-names-19")).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expect(
        page.getByRole("button", { name: texts.addAlternativeNameButton }),
      ).toBeDisabled();
      await expect(page.getByText(texts.alternativeNamesFullText)).toBeVisible();
    });
  }

  test(`test_authorities_work_with_keyboard_only_in_${locale}`, async ({
    page,
  }) => {
    const mock = await prepareAdmin(page, locale, [techniker]);
    await openHydratedPage(page, adminAuthoritiesPath);

    // Enter on the New button opens the form; the name field takes the focus.
    await page.getByRole("button", { name: texts.newButton }).focus();
    await page.keyboard.press("Enter");
    await expect(page.locator("#authority-display-name")).toBeFocused();
    await page.keyboard.type("Jobcenter Hanau");

    // Tab order: description, Add other name.
    await page.keyboard.press("Tab");
    await expect(page.locator("#authority-description")).toBeFocused();
    await page.keyboard.press("Tab");
    const addButton = page.getByRole("button", {
      name: texts.addAlternativeNameButton,
    });
    await expect(addButton).toBeFocused();
    await expect(addButton).toHaveCSS("outline-style", "solid");
    await page.keyboard.press("Enter");
    await expect(page.locator("#authority-alternative-names-0")).toBeFocused();
    await page.keyboard.type("JC Hanau");

    // Remove with Enter: the focus goes to the Add button.
    await page.keyboard.press("Tab");
    await expect(
      page.getByRole("button", {
        name: fillText(texts.removeAlternativeNameLabel, { number: "1" }),
      }),
    ).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(addButton).toBeFocused();

    // The checkbox takes Space; Enter in the Save button saves.
    await page.keyboard.press("Tab");
    const activeCheckbox = page.getByRole("checkbox", {
      name: texts.activeLabel,
    });
    await expect(activeCheckbox).toBeFocused();
    await page.keyboard.press("Space");
    await expect(activeCheckbox).toHaveAttribute("aria-checked", "true");
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: texts.saveButton })).toBeFocused();
    await page.keyboard.press("Enter");

    await expect(getStatusLine(page)).toHaveText(
      fillText(texts.createdText, { name: "Jobcenter Hanau" }),
    );
    await expect(page.getByRole("button", { name: texts.newButton })).toBeFocused();
    expect(
      mock.getRequests().filter((request) => request.method === "POST"),
    ).toEqual([
      expect.objectContaining({
        body: {
          display_name: "Jobcenter Hanau",
          description: null,
          alternative_names: [],
          is_active: true,
        },
      }),
    ]);
  });
}
