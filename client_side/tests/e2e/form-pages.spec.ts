/**
 * E2E tests of the error summaries of the 8 forms (UI_DESIGN §11, §12;
 * TASKS T-429): the summary takes the focus and every link moves the
 * focus to its field, at 375px; axe with the summary shown and no
 * sideways scroll at 320px, in English and Bengali. Login and register in
 * English stay in login-error-summary.spec.ts, register-page.spec.ts,
 * accessibility.spec.ts and login-page.spec.ts.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import {
  buildOwnAccountResponse,
  mockGetOwnAccount,
  type OwnAccountResponse,
} from "@/tests/e2e/support/mock-api";
import {
  mockSupabaseMfa,
  mockSupabaseRecoveryLinkCheck,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The title of every error summary (messages: errorSummaryTitle).
const errorSummaryTitles: Record<EndToEndLocale, string> = {
  en: "Please fix the following:",
  bn: "অনুগ্রহ করে এগুলো ঠিক করুন:",
};

// The buttons that open the two edit forms of the profile page.
const editPersonalDataButtonTexts: Record<EndToEndLocale, string> = {
  en: "Edit personal data",
  bn: "ব্যক্তিগত তথ্য পরিবর্তন করুন",
};
const changePasswordButtonTexts: Record<EndToEndLocale, string> = {
  en: "Change password",
  bn: "পাসওয়ার্ড পরিবর্তন করুন",
};

// The fields of the personal data form, which starts filled.
const personalDataFieldIds = [
  "personal-data-first-name",
  "personal-data-last-name",
  "personal-data-date-of-birth",
  "personal-data-address-line",
  "personal-data-postal-code",
  "personal-data-city",
];

// A reset link as the reset email builds it (SCREENS S-06).
const resetLinkPath =
  "/reset-password?token_hash=invented-e2e-token-hash&type=recovery";

// The width of the focus and axe tests, and the narrowest width.
const phoneWidth = 375;
const narrowestWidth = 320;

/** One form: its fields and the steps that show its error summary. */
type FormCase = {
  formName: string;
  /** The ids of the fields, each the target of one summary link. */
  fieldIds: string[];
  /** Open the page at a width and send the form with errors. */
  showErrorSummary: (
    page: Page,
    locale: EndToEndLocale,
    width: number,
  ) => Promise<void>;
};

/**
 * Send the open form.
 *
 * @param page - The Playwright page.
 */
async function submitForm(page: Page): Promise<void> {
  await page.locator("form button[type='submit']").click();
}

/**
 * Open a user page at a width as the invented, logged-in user with a
 * mocked session and a mocked `GET /api/v1/me`.
 *
 * @param page - The Playwright page.
 * @param path - The path to open.
 * @param width - The window width in CSS pixels.
 * @param ownAccount - The account that `GET /api/v1/me` returns.
 */
async function openLoggedInPageAtWidth(
  page: Page,
  path: string,
  width: number,
  ownAccount: OwnAccountResponse = buildOwnAccountResponse(),
): Promise<void> {
  await startLoggedIn(page);
  await mockGetOwnAccount(page, ownAccount);
  // The security card reads the 2FA state (MEMORY D-292).
  await mockSupabaseMfa(page);
  await openPageAtWidth(page, path, width);
}

const formCases: FormCase[] = [
  {
    formName: "login",
    fieldIds: ["login-email", "login-password"],
    showErrorSummary: async (page, _locale, width) => {
      await openPageAtWidth(page, "/login", width);
      await submitForm(page);
    },
  },
  {
    formName: "register",
    fieldIds: [
      "registration-email",
      "registration-first-name",
      "registration-last-name",
      "registration-date-of-birth",
      "registration-password",
      "registration-disclaimer-accepted",
      "registration-privacy-terms-accepted",
    ],
    showErrorSummary: async (page, _locale, width) => {
      await openPageAtWidth(page, "/register", width);
      await submitForm(page);
    },
  },
  {
    // Opened directly, so no email is in memory and the email field shows.
    formName: "verify_code",
    fieldIds: ["verification-email", "verification-code"],
    showErrorSummary: async (page, _locale, width) => {
      await openPageAtWidth(page, "/verify-code", width);
      await submitForm(page);
    },
  },
  {
    formName: "reset_request",
    fieldIds: ["password-reset-email"],
    showErrorSummary: async (page, _locale, width) => {
      await openPageAtWidth(page, "/reset-password", width);
      await submitForm(page);
    },
  },
  {
    formName: "new_password",
    fieldIds: ["new-password", "new-password-repeat"],
    showErrorSummary: async (page, _locale, width) => {
      await mockSupabaseRecoveryLinkCheck(page);
      await openPageAtWidth(page, resetLinkPath, width);
      await expect(page.locator("#new-password")).toBeVisible();
      await submitForm(page);
    },
  },
  {
    // A verified account without an address (UserRouteGuard).
    formName: "complete_profile",
    fieldIds: [
      "profile-completion-address-line",
      "profile-completion-postal-code",
      "profile-completion-city",
    ],
    showErrorSummary: async (page, _locale, width) => {
      await openLoggedInPageAtWidth(
        page,
        "/complete-profile",
        width,
        buildOwnAccountResponse({
          account_status: "verified",
          is_profile_complete: false,
          address: null,
        }),
      );
      await submitForm(page);
    },
  },
  {
    formName: "personal_data",
    fieldIds: personalDataFieldIds,
    showErrorSummary: async (page, locale, width) => {
      await openLoggedInPageAtWidth(page, "/profile", width);
      await page
        .getByRole("button", { name: editPersonalDataButtonTexts[locale] })
        .click();
      for (const fieldId of personalDataFieldIds) {
        await page.locator(`#${fieldId}`).fill("");
      }
      await submitForm(page);
    },
  },
  {
    formName: "password_change",
    fieldIds: [
      "password-change-current-password",
      "password-change-new-password",
      "password-change-new-password-repeat",
    ],
    showErrorSummary: async (page, locale, width) => {
      await openLoggedInPageAtWidth(page, "/profile", width);
      await page
        .getByRole("button", { name: changePasswordButtonTexts[locale] })
        .click();
      await submitForm(page);
    },
  },
];

// Login and register in English have their own error summary, axe and
// scroll tests in other specs.
const formNamesWithEnglishTests = new Set(["login", "register"]);
const formCasesWithoutOwnSpec = formCases.filter(
  ({ formName }) => !formNamesWithEnglishTests.has(formName),
);

/**
 * Give the error summary of the page in a UI language.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language of the page.
 * @returns The error summary locator.
 */
function getErrorSummary(page: Page, locale: EndToEndLocale) {
  return page
    .getByRole("alert")
    .filter({ hasText: errorSummaryTitles[locale] });
}

for (const locale of endToEndLocales) {
  for (const { formName, fieldIds, showErrorSummary } of formCases) {
    if (locale === "en" && formNamesWithEnglishTests.has(formName)) {
      continue;
    }
    test(`test_${formName}_summary_focus_and_field_links_in_${locale}_at_375px`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await showErrorSummary(page, locale, phoneWidth);

      const errorSummary = getErrorSummary(page, locale);
      await expect(errorSummary).toBeFocused();
      // Sorted, so the check does not depend on the order of the links.
      const linkTargets = await errorSummary
        .getByRole("link")
        .evaluateAll((links) =>
          links.map((link) => link.getAttribute("href") ?? ""),
        );
      expect([...linkTargets].sort()).toEqual(
        fieldIds.map((fieldId) => `#${fieldId}`).sort(),
      );
      for (const fieldId of fieldIds) {
        await errorSummary.locator(`a[href='#${fieldId}']`).press("Enter");

        await expect(page.locator(`#${fieldId}`)).toBeFocused();
      }
    });
  }

  for (const { formName, showErrorSummary } of formCasesWithoutOwnSpec) {
    test(`test_${formName}_error_summary_state_has_no_axe_violations_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await showErrorSummary(page, locale, phoneWidth);
      await expect(getErrorSummary(page, locale)).toBeVisible();

      const axeViolations = await findAxeViolations(page);

      expect(axeViolations).toEqual([]);
    });

    test(`test_${formName}_page_has_no_sideways_scroll_at_320px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await showErrorSummary(page, locale, narrowestWidth);
      await expect(getErrorSummary(page, locale)).toBeVisible();

      await expectNoHorizontalScroll(page);
    });
  }
}
