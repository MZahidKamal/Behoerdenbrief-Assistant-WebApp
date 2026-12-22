/**
 * E2E tests of the field structure of Design System v2.1 (spec.md §3.4
 * "Field structure", "Field rows"; §3.5 "Hint position"; TASKS T-435):
 * label, input, then the messages (the error first, then the hint); the
 * hint and the error look; the inputs of a shared row stay on one line
 * when a label wraps; the error summary links are 44px high on touch
 * screens (DESIGN_HANDOFF §5).
 */
import type { Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  getBox,
  getTokenColour,
  getVerticalGap,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import { mockSupabaseRecoveryLinkCheck } from "@/tests/e2e/support/mock-supabase-auth";
import {
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// A reset link as the reset email builds it (SCREENS S-06).
const resetLinkPath =
  "/reset-password?token_hash=invented-e2e-token-hash&type=recovery";

// The hint line height: 16px in English, 20px in Bengali (spec.md §3.4).
const hintLineHeights: Record<EndToEndLocale, string> = {
  en: "16px",
  bn: "20px",
};

/** One field with a hint, and the steps that open its page. */
type HintFieldCase = {
  fieldName: string;
  inputSelector: string;
  hintSelector: string;
  openPage: (page: Page, width: number) => Promise<void>;
};

const hintFieldCases: HintFieldCase[] = [
  {
    fieldName: "register_date_of_birth",
    inputSelector: "#registration-date-of-birth",
    hintSelector: "#registration-date-of-birth-hint",
    openPage: (page, width) => openPageAtWidth(page, "/register", width),
  },
  {
    fieldName: "register_password",
    inputSelector: "#registration-password",
    hintSelector: "#registration-password-hint",
    openPage: (page, width) => openPageAtWidth(page, "/register", width),
  },
  {
    fieldName: "verify_code",
    inputSelector: "#verification-code",
    hintSelector: "#verification-code-hint",
    openPage: (page, width) => openPageAtWidth(page, "/verify-code", width),
  },
  {
    fieldName: "new_password",
    inputSelector: "#new-password",
    hintSelector: "#new-password-hint",
    openPage: async (page, width) => {
      await mockSupabaseRecoveryLinkCheck(page);
      await openPageAtWidth(page, resetLinkPath, width);
      await expect(page.locator("#new-password")).toBeVisible();
    },
  },
];

/**
 * Give the computed look of a message text: size, weight, line height and
 * colour.
 *
 * @param page - The Playwright page.
 * @param selector - The CSS selector of the message.
 * @returns The four computed values.
 */
async function getMessageLook(page: Page, selector: string) {
  return page.locator(selector).evaluate((messageElement) => {
    const messageStyle = getComputedStyle(messageElement);
    return {
      fontSize: messageStyle.fontSize,
      fontWeight: messageStyle.fontWeight,
      lineHeight: messageStyle.lineHeight,
      colour: messageStyle.color,
    };
  });
}

for (const { fieldName, inputSelector, hintSelector, openPage } of hintFieldCases) {
  test(`test_${fieldName}_hint_sits_6px_under_its_input`, async ({ page }) => {
    await openPage(page, 1440);

    const inputBox = await getBox(page, inputSelector);
    const hintBox = await getBox(page, hintSelector);

    // Label, input, then the hint (spec.md §3.5 "Hint position").
    expect(getVerticalGap(inputBox, hintBox)).toBe(6);
  });
}

for (const locale of endToEndLocales) {
  test(`test_hint_is_12px_light_subtle_text_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await openPageAtWidth(page, "/register", 1440);

    const hintLook = await getMessageLook(
      page,
      "#registration-date-of-birth-hint",
    );

    // 12px at weight 300 in --subtle-foreground; Bengali 20px line.
    expect(hintLook).toEqual({
      fontSize: "12px",
      fontWeight: "300",
      lineHeight: hintLineHeights[locale],
      colour: await getTokenColour(page, "--subtle-foreground"),
    });
  });

  test(`test_field_error_sits_6px_under_input_and_4px_above_hint_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openPageAtWidth(page, "/register", 1440);
    const dateOfBirthInput = page.locator("#registration-date-of-birth");

    // An age under 18 shows the error on blur.
    await dateOfBirthInput.fill("14.05.2012");
    await dateOfBirthInput.blur();
    const errorLocator = page.locator("#registration-date-of-birth-error");
    await expect(errorLocator).toBeVisible();

    // Input, then the error, then the hint (spec.md §3.4): 6px under the
    // input and 4px between the messages (design.html `.msgs`).
    const inputBox = await getBox(page, "#registration-date-of-birth");
    const errorBox = await getBox(page, "#registration-date-of-birth-error");
    const hintBox = await getBox(page, "#registration-date-of-birth-hint");
    expect([
      getVerticalGap(inputBox, errorBox),
      getVerticalGap(errorBox, hintBox),
    ]).toEqual([6, 4]);
  });
}

test("test_field_error_is_12px_destructive_text_with_an_icon", async ({
  page,
}) => {
  await openPageAtWidth(page, "/login", 1440);

  await page.locator("form button[type='submit']").click();
  const errorLocator = page.locator("#login-email-error");
  await expect(errorLocator).toBeVisible();

  // 12px in --destructive, with a 13px circle-alert icon before the text
  // (design.html, field error).
  const errorLook = await getMessageLook(page, "#login-email-error");
  expect([errorLook.fontSize, errorLook.colour]).toEqual([
    "12px",
    await getTokenColour(page, "--destructive"),
  ]);
  const iconBox = await getBox(page, "#login-email-error svg");
  expect([Math.round(iconBox.width), Math.round(iconBox.height)]).toEqual([
    13, 13,
  ]);
});

for (const locale of endToEndLocales) {
  test(`test_name_row_inputs_stay_on_one_line_when_a_label_wraps_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openPageAtWidth(page, "/register", 768);

    // A long first name label wraps to more lines than the last name label.
    await page
      .locator("#registration-first-name-label")
      .evaluate((labelElement) => {
        labelElement.textContent = `${labelElement.textContent} `.repeat(6);
      });

    const firstLabelBox = await getBox(page, "#registration-first-name-label");
    const lastLabelBox = await getBox(page, "#registration-last-name-label");
    const firstInputBox = await getBox(page, "#registration-first-name");
    const lastInputBox = await getBox(page, "#registration-last-name");

    // The labels sit at the bottom of their row and the inputs share one
    // line (spec.md §3.4 "Field rows").
    expect(firstLabelBox.height).toBeGreaterThan(lastLabelBox.height);
    expect([
      Math.round(lastLabelBox.y + lastLabelBox.height),
      Math.round(lastInputBox.y),
    ]).toEqual([
      Math.round(firstLabelBox.y + firstLabelBox.height),
      Math.round(firstInputBox.y),
    ]);
  });
}

test("test_name_row_without_errors_keeps_6px_and_16px_at_768px", async ({
  page,
}) => {
  await openPageAtWidth(page, "/register", 768);

  const firstLabelBox = await getBox(page, "#registration-first-name-label");
  const lastLabelBox = await getBox(page, "#registration-last-name-label");
  const firstInputBox = await getBox(page, "#registration-first-name");
  const lastInputBox = await getBox(page, "#registration-last-name");
  const dateLabelBox = await getBox(page, "#registration-date-of-birth-label");

  // 6px from each label to its input, and the next block 16px under the
  // row: an empty messages row adds no space (spec.md §3.4).
  expect([
    getVerticalGap(firstLabelBox, firstInputBox),
    getVerticalGap(lastLabelBox, lastInputBox),
    getVerticalGap(lastInputBox, dateLabelBox),
  ]).toEqual([6, 6, 16]);
});

test("test_name_row_with_one_error_keeps_inputs_on_one_line_at_768px", async ({
  page,
}) => {
  await openPageAtWidth(page, "/register", 768);
  const firstNameInput = page.locator("#registration-first-name");

  // Digits are not allowed in a name, so only the first name shows an
  // error on blur.
  await firstNameInput.fill("123");
  await firstNameInput.blur();
  await expect(page.locator("#registration-first-name-error")).toBeVisible();

  const firstInputBox = await getBox(page, "#registration-first-name");
  const lastInputBox = await getBox(page, "#registration-last-name");
  const errorBox = await getBox(page, "#registration-first-name-error");
  const dateLabelBox = await getBox(page, "#registration-date-of-birth-label");

  // The error 6px under its input; both inputs on one line; the next
  // block 16px under the taller field (the one with the error).
  expect([
    getVerticalGap(firstInputBox, errorBox),
    Math.round(lastInputBox.y - firstInputBox.y),
    getVerticalGap(errorBox, dateLabelBox),
  ]).toEqual([6, 0, 16]);
});

/** One postal code and city row, and the steps that open its form. */
type AddressRowCase = {
  formName: string;
  idPrefix: string;
  /** The space between the hint of the row and the submit button. */
  hintToButtonGap: number;
  openForm: (page: Page) => Promise<void>;
};

const addressRowCases: AddressRowCase[] = [
  {
    formName: "complete_profile",
    idPrefix: "profile-completion",
    // 16px under the field, the 8px form gap, 20px above the button in
    // the sheet footer (S-08 v1.3 design.html).
    hintToButtonGap: 44,
    openForm: async (page) => {
      await openLoggedInPageAtWidth(
        page,
        "/complete-profile",
        768,
        buildOwnAccountResponse({
          account_status: "verified",
          is_profile_complete: false,
          address: null,
        }),
      );
    },
  },
  {
    formName: "personal_data",
    idPrefix: "personal-data",
    // 16px under the field cell, then the 20px form gap (S-13 v2.3
    // design.html `field-grid`).
    hintToButtonGap: 36,
    openForm: async (page) => {
      await openLoggedInPageAtWidth(page, "/profile", 768);
      await page.getByRole("button", { name: "Edit personal data" }).click();
    },
  },
];

for (const {
  formName,
  idPrefix,
  hintToButtonGap,
  openForm,
} of addressRowCases) {
  test(`test_${formName}_address_row_keeps_hint_under_input_at_768px`, async ({
    page,
  }) => {
    await openForm(page);

    const postalLabelBox = await getBox(page, `label[for='${idPrefix}-postal-code']`);
    const cityLabelBox = await getBox(page, `label[for='${idPrefix}-city']`);
    const postalInputBox = await getBox(page, `#${idPrefix}-postal-code`);
    const cityInputBox = await getBox(page, `#${idPrefix}-city`);
    const postalHintBox = await getBox(page, `#${idPrefix}-postal-code-hint`);
    const submitBox = await getBox(page, "form button[type='submit']");

    // 6px from each label to its input and from the input to the hint;
    // both inputs on one line; the space after the row (the hint ends the
    // taller field).
    expect([
      getVerticalGap(postalLabelBox, postalInputBox),
      getVerticalGap(cityLabelBox, cityInputBox),
      Math.round(cityInputBox.y - postalInputBox.y),
      getVerticalGap(postalInputBox, postalHintBox),
      getVerticalGap(postalHintBox, submitBox),
    ]).toEqual([6, 6, 0, 6, hintToButtonGap]);
  });
}

test("test_stacked_postal_code_and_city_are_16px_apart_at_375px", async ({
  page,
}) => {
  await openLoggedInPageAtWidth(
    page,
    "/complete-profile",
    375,
    buildOwnAccountResponse({
      account_status: "verified",
      is_profile_complete: false,
      address: null,
    }),
  );

  const postalInputBox = await getBox(page, "#profile-completion-postal-code");
  const postalHintBox = await getBox(page, "#profile-completion-postal-code-hint");
  const cityLabelBox = await getBox(page, "label[for='profile-completion-city']");

  // Below 768px the row stacks: the city starts 16px under the postal
  // code hint (S-08 v1.3 design.html `addr-grid`).
  expect([
    getVerticalGap(postalInputBox, postalHintBox),
    getVerticalGap(postalHintBox, cityLabelBox),
  ]).toEqual([6, 16]);
});

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_error_summary_links_are_44px_high_in_touch_mode", async ({
    page,
  }) => {
    await openPageAtWidth(page, "/register", 375);

    await page.locator("form button[type='submit']").click();
    const summaryLinks = page.getByRole("alert").getByRole("link");
    await expect(summaryLinks.first()).toBeVisible();

    // At least 44px high on touch screens (DESIGN_HANDOFF §5); the five
    // field links are one 24px line, so exactly 44px. The two consent
    // links wrap at 375px and grow with their text.
    const linkHeights = await summaryLinks.evaluateAll((links) =>
      links.map((link) => Math.round(link.getBoundingClientRect().height)),
    );
    expect(linkHeights).toHaveLength(7);
    expect(linkHeights.slice(0, 5)).toEqual(Array(5).fill(44));
    expect(
      linkHeights.every((linkHeight) => linkHeight >= 44),
      `every link is at least 44px: ${linkHeights.join(", ")}`,
    ).toBe(true);
  });
});
