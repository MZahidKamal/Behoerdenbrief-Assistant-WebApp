/**
 * E2E tests of S-05 Verification code v1.1 inside the auth frame
 * (DESIGN_HANDOFF §5, §7.3, §7.6; docs/design/S-05/v1.1/): the title, the
 * lead text, the spacing of the card, the code field, the buttons, the
 * focus after "Send code again", the neutral note in its status region,
 * the countdown, the success and error states with mocked services, the
 * touch sizes, the tab order and axe in both UI languages. The page is
 * opened directly, so no email is in memory and the email field shows.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getLinkLook,
  getMonoFontFamily,
  getTokenColour,
  getVerticalGap,
} from "@/tests/e2e/support/layout-helpers";
import {
  mockResendVerificationCode,
  mockVerifyRegistration,
  mockVerifyRegistrationError,
} from "@/tests/e2e/support/mock-api";
import {
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The four test widths of DESIGN_HANDOFF §9.
const testWidths = [375, 768, 1024, 1440];

// The texts the tests look for, in each UI language (DESIGN_HANDOFF §7.6).
const verifyTexts = {
  en: {
    title: "Confirm your email",
    accentWord: "email",
    resendButton: "Send code again",
  },
  bn: {
    title: "আপনার ইমেইল নিশ্চিত করুন",
    accentWord: "করুন",
    resendButton: "আবার কোড পাঠান",
  },
};

// An invented email and a code of six digits.
const testEmail = "rahim@example.com";
const testCode = "482913";

// The lead text under the title.
const leadTextSelector = "h1 + p";

// The status region of the neutral note, inside the card.
const statusRegionSelector = "h1 ~ div [role='status']";

/**
 * Open the verification code page at a width, in a tall window.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openVerifyPageAtWidth(page: Page, width: number): Promise<void> {
  await openPageAtWidth(page, "/verify-code", width);
}

/**
 * Give the "Send code again" button in the UI language.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The button locator.
 */
function getResendButton(page: Page, locale: EndToEndLocale = "en") {
  return page.getByRole("button", {
    name: verifyTexts[locale].resendButton,
    exact: true,
  });
}

/**
 * Give the position and size of a located element; it fails on its own
 * assert when the element has no box.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The box of the "Send code again" button.
 */
async function getResendButtonBox(page: Page, locale: EndToEndLocale) {
  const resendBox = await getResendButton(page, locale).boundingBox();
  expect(resendBox, "box of the resend button").not.toBeNull();
  return resendBox as NonNullable<typeof resendBox>;
}

/**
 * Ask for a new code with a typed email; the service takes it (202).
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 */
async function sendCodeAgain(
  page: Page,
  locale: EndToEndLocale = "en",
): Promise<void> {
  await mockResendVerificationCode(page);
  await page.locator("#verification-email").fill(testEmail);
  await getResendButton(page, locale).click();
  await expect(page.locator(statusRegionSelector)).not.toBeEmpty();
}

/**
 * Send a valid email and code.
 *
 * @param page - The Playwright page.
 */
async function submitValidCode(page: Page): Promise<void> {
  await page.locator("#verification-email").fill(testEmail);
  await page.locator("#verification-code").fill(testCode);
  await page.locator("button[type='submit']").click();
}

for (const locale of endToEndLocales) {
  test(`test_verify_title_puts_last_word_in_accent_em_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openVerifyPageAtWidth(page, 1440);

    // The last word of the title key is the accent word; the heading stays
    // one text (DESIGN_HANDOFF §5 "Rules to come", spec.md §2).
    const heading = page.locator("h1");
    await expect(heading).toHaveText(verifyTexts[locale].title);
    const accentWords = heading.locator("em");
    await expect(accentWords).toHaveCount(1);
    await expect(accentWords).toHaveText(verifyTexts[locale].accentWord);
    await expect(accentWords).toHaveClass(/\baccent-word\b/);
  });

  for (const width of testWidths) {
    test(`test_verify_blocks_follow_the_v1_1_gaps_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openVerifyPageAtWidth(page, width);

      const headingBox = await getBox(page, "h1");
      const leadTextBox = await getBox(page, leadTextSelector);
      const emailLabelBox = await getBox(
        page,
        "label[for='verification-email']",
      );
      const codeHintBox = await getBox(page, "#verification-code-hint");
      const submitBox = await getBox(page, "button[type='submit']");
      const resendBox = await getResendButtonBox(page, locale);

      // S-05 v1.1 design.html: 20px between the blocks of the card
      // (title, lead text, form), 16px in the form plus 4px above the
      // buttons (`pt-1`), and 10px between the two buttons.
      expect([
        getVerticalGap(headingBox, leadTextBox),
        getVerticalGap(leadTextBox, emailLabelBox),
        getVerticalGap(codeHintBox, submitBox),
        getVerticalGap(submitBox, resendBox),
      ]).toEqual([20, 20, 20, 10]);
    });
  }
}

test("test_verify_lead_text_is_muted_foreground", async ({ page }) => {
  await openVerifyPageAtWidth(page, 1440);

  // spec.md §2: the lead sentence is `text-body` in --muted-foreground.
  const leadText = page.locator(leadTextSelector);
  await expect(leadText).toHaveCSS(
    "color",
    await getTokenColour(page, "--muted-foreground"),
  );
  await expect(leadText).toHaveCSS("font-size", "14px");
});

test("test_empty_status_region_adds_no_space_above_the_form", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);

  // The status region is in the page before any resend, so a screen reader
  // announces the note when it is set (MEMORY D-314 P1 B). Empty, it has no
  // height and adds no space: the form starts 20px under the lead text.
  const statusRegion = page.locator(statusRegionSelector);
  await expect(statusRegion).toHaveCount(1);
  await expect(statusRegion).toBeEmpty();
  const statusRegionHeight = await statusRegion.evaluate(
    (element) => element.getBoundingClientRect().height,
  );
  expect(statusRegionHeight).toBe(0);
  const leadTextBox = await getBox(page, leadTextSelector);
  const emailLabelBox = await getBox(page, "label[for='verification-email']");
  expect(getVerticalGap(leadTextBox, emailLabelBox)).toBe(20);
});

test("test_code_input_is_200px_wide_mono_18px_with_wide_spacing", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);
  const codeInput = page.locator("#verification-code");

  // spec.md §2: at most 200px wide, Geist Mono 18px, 0.4 em letter
  // spacing, tabular numbers, 40px high with a mouse.
  const codeInputBox = await getBox(page, "#verification-code");
  expect(Math.round(codeInputBox.width)).toBe(200);
  expect(Math.round(codeInputBox.height)).toBe(40);
  await expect(codeInput).toHaveCSS("font-family", await getMonoFontFamily(page));
  await expect(codeInput).toHaveCSS("font-size", "18px");
  await expect(codeInput).toHaveCSS("letter-spacing", "7.2px");
  await expect(codeInput).toHaveCSS("font-variant-numeric", "tabular-nums");
  await expect(codeInput).toHaveAttribute("pattern", "[0-9]*");
});

test("test_verify_buttons_are_full_width_10px_apart_in_the_form", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);

  // spec.md §2: both buttons are in the form, stacked and full width.
  const formBox = await getBox(page, "form");
  const submitBox = await getBox(page, "button[type='submit']");
  const resendBox = await getResendButtonBox(page, "en");
  await expect(page.locator("form").getByRole("button")).toHaveCount(2);
  expect([Math.round(submitBox.width), Math.round(resendBox.width)]).toEqual([
    Math.round(formBox.width),
    Math.round(formBox.width),
  ]);
  expect(Math.round(submitBox.height)).toBe(44);
  expect(Math.round(resendBox.height)).toBe(36);
});

test("test_resend_moves_focus_to_code_field_and_announces_note", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);
  const statusRegion = page.locator(statusRegionSelector);
  await expect(statusRegion).toHaveCount(1);

  await sendCodeAgain(page);

  // The button waits, so the focus moves to the code field; the status
  // region announces the new code (DESIGN_HANDOFF §5 "Rules to come").
  await expect(page.locator("#verification-code")).toBeFocused();
  await expect(statusRegion).toHaveText(
    "If this email is waiting for a code, we sent a new one.",
  );
});

test("test_resend_note_sits_above_the_form_with_icon_and_tint", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);

  await sendCodeAgain(page);

  // spec.md §2: the note sits above the form, 20px under the lead text and
  // 20px above the form, with 10px corners, an info icon and 13px text in
  // --muted-foreground.
  const note = page.locator(`${statusRegionSelector} > div`);
  const leadTextBox = await getBox(page, leadTextSelector);
  const noteBox = await getBox(page, `${statusRegionSelector} > div`);
  const emailLabelBox = await getBox(page, "label[for='verification-email']");
  expect([
    getVerticalGap(leadTextBox, noteBox),
    getVerticalGap(noteBox, emailLabelBox),
  ]).toEqual([20, 20]);
  await expect(note).toHaveCSS("border-top-left-radius", "10px");
  await expect(note).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await expect(note.locator("svg[aria-hidden='true']")).toHaveCount(1);
  const noteText = note.locator("p");
  await expect(noteText).toHaveCSS("font-size", "13px");
  await expect(noteText).toHaveCSS(
    "color",
    await getTokenColour(page, "--muted-foreground"),
  );
});

test("test_countdown_label_is_13px_mono_with_tabular_numbers", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);

  await sendCodeAgain(page);

  // spec.md §2: in English the seconds label is Geist Mono 13px with
  // tabular numbers; the waiting button is disabled.
  const countdownButton = page.getByRole("button", {
    name: /^Send code again \(\d+ s\)$/,
  });
  await expect(countdownButton).toBeDisabled();
  const countdownLabel = countdownButton.locator("span");
  await expect(countdownLabel).toHaveCSS(
    "font-family",
    await getMonoFontFamily(page),
  );
  await expect(countdownLabel).toHaveCSS("font-size", "13px");
  await expect(countdownLabel).toHaveCSS("font-variant-numeric", "tabular-nums");
});

test("test_success_alert_takes_focus_with_accent_login_link", async ({
  page,
}) => {
  await mockVerifyRegistration(page);
  await openVerifyPageAtWidth(page, 1440);

  await submitValidCode(page);

  // spec.md §3: the success alert takes the focus; the login link has the
  // shared link look (design.html `link-accent`).
  const successAlert = page
    .locator("[data-slot='alert']")
    .filter({ hasText: "Email confirmed" });
  await expect(successAlert).toBeFocused();
  const loginLink = successAlert.getByRole("link", { name: "Log in" });
  await expect(loginLink).toHaveAttribute("href", "/login");
  expect(await getLinkLook(loginLink)).toEqual({
    colour: await getTokenColour(page, "--accent-text"),
    textDecorationLine: "underline",
    underlineOffset: "3px",
  });
});

test("test_verify_success_alert_is_a_focused_status", async ({ page }) => {
  await mockVerifyRegistration(page);
  await openVerifyPageAtWidth(page, 1440);

  await submitValidCode(page);

  // S-05 v1.2 spec.md §3: the success alert is a status, and it is the only
  // one of the card, because the region of the note goes away with the form.
  const successAlert = page
    .locator("[data-slot='alert']")
    .filter({ hasText: "Email confirmed" });
  await expect(successAlert).toHaveAttribute("role", "status");
  await expect(successAlert).toHaveAttribute("tabindex", "-1");
  await expect(successAlert).toBeFocused();
  await expect(
    page.locator("[data-slot='card']").getByRole("status"),
  ).toHaveCount(1);
});

for (const locale of endToEndLocales) {
  test(`test_code_digits_have_weight_400_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await openVerifyPageAtWidth(page, 1440);
    const codeInput = page.locator("#verification-code");

    await codeInput.fill(testCode);

    // S-05 v1.2 spec.md §2: Geist Mono has no weight 300.
    await expect(codeInput).toHaveValue(testCode);
    await expect(codeInput).toHaveCSS("font-weight", "400");
  });
}

test("test_wrong_code_shows_error_alert_without_moving_focus", async ({
  page,
}) => {
  await mockVerifyRegistrationError(page, 400, "invalid_verification_code");
  await openVerifyPageAtWidth(page, 1440);

  await submitValidCode(page);

  // spec.md §3: `role="alert"`; the focus stays where it was.
  const errorAlert = page
    .getByRole("alert")
    .filter({ hasText: "That did not work" });
  await expect(errorAlert).toContainText(
    "The code is not correct or has expired. Please request a new code.",
  );
  await expect(page.locator("button[type='submit']")).toBeFocused();
});

test("test_empty_submit_moves_focus_to_verify_error_summary", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);

  await page.locator("button[type='submit']").click();

  // spec.md §3: the summary takes the focus; its links go to the fields.
  const errorSummary = page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
  await expect(errorSummary).toBeFocused();
  await expect(errorSummary.getByRole("link")).toHaveCount(2);
});

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_verify_controls_are_44px_in_touch_mode", async ({ page }) => {
    await openVerifyPageAtWidth(page, 375);

    // At least 44px high on touch screens (DESIGN_HANDOFF §5, spec.md §2):
    // the two inputs and the two buttons.
    const touchHeights = await page
      .locator("form input, form button")
      .evaluateAll((elements) =>
        elements.map((element) =>
          Math.round(element.getBoundingClientRect().height),
        ),
      );
    expect(touchHeights).toEqual([44, 44, 44, 44]);
  });
});

for (const locale of endToEndLocales) {
  test(`test_verify_page_at_375px_has_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openVerifyPageAtWidth(page, 375);

    const axeViolations = await findAxeViolations(page);

    expect(axeViolations).toEqual([]);
  });

  test(`test_resend_note_state_has_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openVerifyPageAtWidth(page, 375);
    await sendCodeAgain(page, locale);

    const axeViolations = await findAxeViolations(page);

    expect(axeViolations).toEqual([]);
  });

  // A guard of built layout (DESIGN_HANDOFF §5).
  test(`test_verify_page_has_no_sideways_scroll_at_320px_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openVerifyPageAtWidth(page, 320);
    await page.locator("button[type='submit']").click();
    await expect(page.locator("[data-slot='alert']")).toBeVisible();

    await expectNoHorizontalScroll(page);
  });
}

/**
 * Give a short name of the focused element: its id, or its text.
 *
 * @param page - The Playwright page.
 * @returns The name of the focused element.
 */
async function getFocusedElementName(page: Page): Promise<string> {
  return page.evaluate(() => {
    const focusedElement = document.activeElement as HTMLElement;
    return focusedElement.id || (focusedElement.textContent ?? "");
  });
}

// The focus order after the email field (spec.md §3).
const focusNamesAfterEmail = [
  "verification-code",
  "Confirm email",
  "Send code again",
  "Impressum",
  "Datenschutz",
  "AGB",
];

test("test_tab_order_runs_through_verify_form_to_legal_links", async ({
  page,
}) => {
  await openVerifyPageAtWidth(page, 1440);
  await page.locator("#verification-email").focus();

  const focusedNames: string[] = [];
  for (
    let tabPressCount = 0;
    tabPressCount < focusNamesAfterEmail.length;
    tabPressCount += 1
  ) {
    await page.keyboard.press("Tab");
    focusedNames.push(await getFocusedElementName(page));
  }

  expect(focusedNames).toEqual(focusNamesAfterEmail);
});
