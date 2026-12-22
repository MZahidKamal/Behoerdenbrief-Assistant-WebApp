/**
 * E2E tests of S-06 Reset password v1.1 inside the auth frame
 * (DESIGN_HANDOFF §5, §7.3, §7.7; docs/design/S-06/v1.1/): both titles,
 * the request text, the spacing of the card and the forms, the Back to
 * login link, the submit buttons, the show/hide buttons, the request sent
 * and link does not work states with mocked services, the focus rules, the
 * touch sizes, the tab order and axe in both UI languages.
 */
import type { Locator, Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getLinkLook,
  getTokenColour,
  getVerticalGap,
} from "@/tests/e2e/support/layout-helpers";
import {
  holdRequestPasswordReset,
  mockRequestPasswordReset,
} from "@/tests/e2e/support/mock-api";
import {
  mockSupabaseRecoveryLinkCheck,
  refuseSupabaseRecoveryLinkCheck,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  homeLinkText,
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The four test widths of DESIGN_HANDOFF §9.
const testWidths = [375, 768, 1024, 1440];

// The texts the tests look for, in each UI language (DESIGN_HANDOFF §7.7).
const resetTexts = {
  en: {
    title: "Reset password",
    newPasswordTitle: "Set a new password",
    accentWord: "password",
    requestTextStart: "Enter the email of your account.",
  },
  bn: {
    title: "পাসওয়ার্ড রিসেট করুন",
    newPasswordTitle: "নতুন পাসওয়ার্ড সেট করুন",
    accentWord: "করুন",
    requestTextStart: "আপনার অ্যাকাউন্টের ইমেইল ঠিকানা লিখুন।",
  },
};

// A reset link as the reset email builds it (SCREENS S-06).
const resetLinkPath =
  "/reset-password?token_hash=invented-e2e-token-hash&type=recovery";

// An invented email.
const testEmail = "rahim@example.com";

/**
 * Give the request text in the UI language.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The paragraph locator.
 */
function getRequestText(page: Page, locale: EndToEndLocale = "en") {
  return page
    .locator("main p")
    .filter({ hasText: resetTexts[locale].requestTextStart });
}

/**
 * Give the Back to login link of the card.
 *
 * @param page - The Playwright page.
 * @returns The link locator.
 */
function getBackToLoginLink(page: Page) {
  return page.locator("main a[href='/login']");
}

/**
 * Give the position and size of a located element; it fails on its own
 * assert when the element has no box.
 *
 * @param locator - The element.
 * @param elementName - A name for the assert message.
 * @returns The box.
 */
async function getLocatorBox(locator: Locator, elementName: string) {
  const box = await locator.first().boundingBox();
  expect(box, `box of ${elementName}`).not.toBeNull();
  return box as NonNullable<typeof box>;
}

/**
 * Give the box of the element that holds a located element, for example
 * the paragraph around the Back to login link.
 *
 * @param locator - The element.
 * @returns The top and the height of its parent.
 */
async function getParentBox(locator: Locator) {
  return locator.first().evaluate((element) => {
    const parentBox = (
      element.parentElement as HTMLElement
    ).getBoundingClientRect();
    return { y: parentBox.y, height: parentBox.height };
  });
}

/**
 * Open the request step of the password reset at a width.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openRequestPageAtWidth(page: Page, width: number): Promise<void> {
  await openPageAtWidth(page, "/reset-password", width);
}

/**
 * Open the new password step: the link check answers with a session.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openNewPasswordPageAtWidth(
  page: Page,
  width: number,
): Promise<void> {
  await mockSupabaseRecoveryLinkCheck(page);
  await openPageAtWidth(page, resetLinkPath, width);
  await expect(page.locator("#new-password")).toBeVisible();
}

/**
 * Send a valid email; the service takes it (202).
 *
 * @param page - The Playwright page.
 */
async function sendResetRequest(page: Page): Promise<void> {
  await mockRequestPasswordReset(page);
  await page.locator("#password-reset-email").fill(testEmail);
  await page.locator("button[type='submit']").click();
  await expect(page.locator("[data-slot='alert']")).toBeVisible();
}

/**
 * Check that the title wraps its last word in the accent `<em>`.
 *
 * @param page - The Playwright page.
 * @param titleText - The whole title.
 * @param accentWord - The last word of the title.
 */
async function expectAccentTitle(
  page: Page,
  titleText: string,
  accentWord: string,
): Promise<void> {
  // The last word of the title key is the accent word; the heading stays
  // one text (DESIGN_HANDOFF §5 "Rules to come", spec.md §2).
  const heading = page.locator("h1");
  await expect(heading).toHaveText(titleText);
  const accentWords = heading.locator("em");
  await expect(accentWords).toHaveCount(1);
  await expect(accentWords).toHaveText(accentWord);
  await expect(accentWords).toHaveClass(/\baccent-word\b/);
}

for (const locale of endToEndLocales) {
  test(`test_reset_title_puts_last_word_in_accent_em_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openRequestPageAtWidth(page, 1440);

    await expectAccentTitle(
      page,
      resetTexts[locale].title,
      resetTexts[locale].accentWord,
    );
  });

  test(`test_new_password_title_puts_last_word_in_em_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openNewPasswordPageAtWidth(page, 1440);

    await expectAccentTitle(
      page,
      resetTexts[locale].newPasswordTitle,
      resetTexts[locale].accentWord,
    );
  });

  for (const width of testWidths) {
    test(`test_reset_request_blocks_are_20px_apart_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openRequestPageAtWidth(page, width);

      const headingBox = await getBox(page, "h1");
      const requestTextBox = await getLocatorBox(
        getRequestText(page, locale),
        "the request text",
      );
      const emailLabelBox = await getBox(
        page,
        "label[for='password-reset-email']",
      );
      const emailInputBox = await getBox(page, "#password-reset-email");
      const submitBox = await getBox(page, "button[type='submit']");
      const backLinkParagraphBox = await getParentBox(getBackToLoginLink(page));

      // S-06 v1.1 design.html: 20px between the blocks of the card (title,
      // text, form, link), 16px in the form plus 4px above the button.
      expect([
        getVerticalGap(headingBox, requestTextBox),
        getVerticalGap(requestTextBox, emailLabelBox),
        getVerticalGap(emailInputBox, submitBox),
        getVerticalGap(submitBox, backLinkParagraphBox),
      ]).toEqual([20, 20, 20, 20]);
    });
  }
}

for (const width of testWidths) {
  test(`test_new_password_blocks_follow_v1_1_gaps_at_${width}px`, async ({
    page,
  }) => {
    await openNewPasswordPageAtWidth(page, width);

    const headingBox = await getBox(page, "h1");
    const passwordLabelBox = await getBox(page, "label[for='new-password']");
    const passwordHintBox = await getBox(page, "#new-password-hint");
    const repeatLabelBox = await getBox(
      page,
      "label[for='new-password-repeat']",
    );
    const repeatInputBox = await getBox(page, "#new-password-repeat");
    const submitBox = await getBox(page, "button[type='submit']");

    // design.html: the form follows the title by 20px; 16px between the
    // fields; 16px plus 4px above the button.
    expect([
      getVerticalGap(headingBox, passwordLabelBox),
      getVerticalGap(passwordHintBox, repeatLabelBox),
      getVerticalGap(repeatInputBox, submitBox),
    ]).toEqual([20, 16, 20]);
  });
}

test("test_reset_request_text_is_muted_foreground", async ({ page }) => {
  await openRequestPageAtWidth(page, 1440);

  // spec.md §2 step 1: the sentence is `text-body` in --muted-foreground.
  const requestText = getRequestText(page);
  await expect(requestText).toHaveCSS(
    "color",
    await getTokenColour(page, "--muted-foreground"),
  );
  await expect(requestText).toHaveCSS("font-size", "14px");
});

test("test_reset_back_link_uses_accent_link_look", async ({ page }) => {
  await openRequestPageAtWidth(page, 1440);

  // spec.md §2 step 1: a 13px link in the shared link look (design.html
  // `link-accent`).
  const backLink = getBackToLoginLink(page);
  await expect(backLink).toHaveText("Back to login");
  await expect(backLink).toHaveCSS("font-size", "13px");
  expect(await getLinkLook(backLink)).toEqual({
    colour: await getTokenColour(page, "--accent-text"),
    textDecorationLine: "underline",
    underlineOffset: "3px",
  });
});

test("test_reset_submits_show_arrow_and_sweep", async ({ page }) => {
  // design.html: both submit buttons have the light sweep and the arrow
  // after the text.
  await openRequestPageAtWidth(page, 1440);
  const sendLinkButton = page.locator("button[type='submit']");
  await expect(sendLinkButton).toHaveClass(/\bbtn-sweep\b/);
  await expect(sendLinkButton.locator("svg[data-icon='inline-end']")).toHaveCount(
    1,
  );

  await openNewPasswordPageAtWidth(page, 1440);
  const saveButton = page.locator("button[type='submit']");
  await expect(saveButton).toHaveClass(/\bbtn-sweep\b/);
  await expect(saveButton.locator("svg[data-icon='inline-end']")).toHaveCount(1);
});

test("test_new_password_toggles_are_32px_with_aria_controls", async ({
  page,
}) => {
  await openNewPasswordPageAtWidth(page, 1440);

  // spec.md §2: 32px with a mouse; each button names its input; its label
  // says the action, so there is no aria-pressed (MEMORY D-312 P3).
  const toggleButtons = page.locator("form button[type='button']");
  await expect(toggleButtons).toHaveCount(2);
  const toggleFacts = await toggleButtons.evaluateAll((elements) =>
    elements.map((element) => {
      const toggleBox = element.getBoundingClientRect();
      return {
        controls: element.getAttribute("aria-controls"),
        hasPressed: element.hasAttribute("aria-pressed"),
        width: Math.round(toggleBox.width),
        height: Math.round(toggleBox.height),
      };
    }),
  );
  expect(toggleFacts).toEqual([
    { controls: "new-password", hasPressed: false, width: 32, height: 32 },
    {
      controls: "new-password-repeat",
      hasPressed: false,
      width: 32,
      height: 32,
    },
  ]);
});

test("test_link_alert_and_summary_are_16px_apart", async ({ page }) => {
  await refuseSupabaseRecoveryLinkCheck(page, 403);
  await openPageAtWidth(page, resetLinkPath, 1440);
  const linkAlert = page
    .getByRole("alert")
    .filter({ hasText: "This link does not work" });
  await expect(linkAlert).toBeVisible();

  await page.locator("button[type='submit']").click();

  // design.html: the alerts and the summary are one group, 16px apart, and
  // the group is 20px above the request text.
  const errorSummary = page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
  await expect(errorSummary).toBeFocused();
  const linkAlertBox = await getLocatorBox(linkAlert, "the link alert");
  const errorSummaryBox = await getLocatorBox(errorSummary, "the summary");
  const requestTextBox = await getLocatorBox(
    getRequestText(page),
    "the request text",
  );
  expect([
    getVerticalGap(linkAlertBox, errorSummaryBox),
    getVerticalGap(errorSummaryBox, requestTextBox),
  ]).toEqual([16, 20]);
});

test("test_request_sent_alert_takes_focus_with_back_link_below", async ({
  page,
}) => {
  await openRequestPageAtWidth(page, 1440);

  await sendResetRequest(page);

  // spec.md §3: the info alert takes the focus; the Back to login link
  // stays 20px below it (design.html).
  const requestSentAlert = page
    .locator("[data-slot='alert']")
    .filter({ hasText: "Check your email" });
  await expect(requestSentAlert).toBeFocused();
  await expect(page.locator("#password-reset-email")).toHaveCount(0);
  const requestSentAlertBox = await getLocatorBox(
    requestSentAlert,
    "the request sent alert",
  );
  const backLinkParagraphBox = await getParentBox(getBackToLoginLink(page));
  expect(getVerticalGap(requestSentAlertBox, backLinkParagraphBox)).toBe(20);
});

test("test_invalid_link_alert_does_not_move_focus", async ({ page }) => {
  await refuseSupabaseRecoveryLinkCheck(page, 403);
  await openPageAtWidth(page, resetLinkPath, 1440);

  // spec.md §3: `role="alert"`; the focus stays where it was.
  const linkAlert = page
    .getByRole("alert")
    .filter({ hasText: "This link does not work" });
  await expect(linkAlert).toContainText(
    "The link is wrong, already used or expired. Request a new link.",
  );
  await expect(page.locator("#password-reset-email")).toBeVisible();
  await expect(page.locator("body")).toBeFocused();
});

test("test_empty_submit_moves_focus_to_reset_error_summary", async ({
  page,
}) => {
  await openRequestPageAtWidth(page, 1440);

  await page.locator("button[type='submit']").click();

  // spec.md §3: the summary takes the focus; its link goes to the field.
  const errorSummary = page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
  await expect(errorSummary).toBeFocused();
  await expect(errorSummary.getByRole("link")).toHaveCount(1);
});

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_reset_controls_are_44px_in_touch_mode", async ({ page }) => {
    await openRequestPageAtWidth(page, 375);

    // At least 44px high on touch screens (DESIGN_HANDOFF §5, spec.md §2):
    // the email input, the button and the Back to login link.
    const requestHeights = await page
      .locator("main input, main button[type='submit'], main a[href='/login']")
      .evaluateAll((elements) =>
        elements.map((element) =>
          Math.round(element.getBoundingClientRect().height),
        ),
      );
    expect(requestHeights).toEqual([44, 44, 44]);

    // The two inputs, their show/hide buttons and the button.
    await openNewPasswordPageAtWidth(page, 375);
    const newPasswordHeights = await page
      .locator("form input, form button")
      .evaluateAll((elements) =>
        elements.map((element) =>
          Math.round(element.getBoundingClientRect().height),
        ),
      );
    expect(newPasswordHeights).toEqual([44, 44, 44, 44, 44]);
  });
});

for (const locale of endToEndLocales) {
  test(`test_reset_states_at_375px_have_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);

    await openRequestPageAtWidth(page, 375);
    const requestViolations = await findAxeViolations(page);
    await sendResetRequest(page);
    const requestSentViolations = await findAxeViolations(page);
    await openNewPasswordPageAtWidth(page, 375);
    const newPasswordViolations = await findAxeViolations(page);

    expect({
      requestViolations,
      requestSentViolations,
      newPasswordViolations,
    }).toEqual({
      requestViolations: [],
      requestSentViolations: [],
      newPasswordViolations: [],
    });
  });

  // A guard of built layout (DESIGN_HANDOFF §5).
  test(`test_reset_page_has_no_sideways_scroll_at_320px_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openRequestPageAtWidth(page, 320);
    await page.locator("button[type='submit']").click();
    await expect(page.locator("[data-slot='alert']")).toBeVisible();

    await expectNoHorizontalScroll(page);
  });
}

/**
 * Give a short name of the focused element: its id, its screen reader
 * name, or its text.
 *
 * @param page - The Playwright page.
 * @returns The name of the focused element.
 */
async function getFocusedElementName(page: Page): Promise<string> {
  return page.evaluate(() => {
    const focusedElement = document.activeElement as HTMLElement;
    return (
      focusedElement.id ||
      focusedElement.getAttribute("aria-label") ||
      (focusedElement.textContent ?? "")
    );
  });
}

// The focus order after the new password field (spec.md §3).
const focusNamesAfterNewPassword = [
  "Show new password",
  "new-password-repeat",
  "Show repeated password",
  "Save new password",
  "Impressum",
  "Datenschutz",
  "AGB",
];

test("test_tab_order_runs_through_new_password_form_to_legal_links", async ({
  page,
}) => {
  await openNewPasswordPageAtWidth(page, 1440);
  await page.locator("#new-password").focus();

  const focusedNames: string[] = [];
  for (
    let tabPressCount = 0;
    tabPressCount < focusNamesAfterNewPassword.length;
    tabPressCount += 1
  ) {
    await page.keyboard.press("Tab");
    focusedNames.push(await getFocusedElementName(page));
  }

  expect(focusedNames).toEqual(focusNamesAfterNewPassword);
});

test("test_reset_send_link_shows_spinner_after_text_while_busy", async ({
  page,
}) => {
  await holdRequestPasswordReset(page);
  await openRequestPageAtWidth(page, 1440);
  await page.locator("#password-reset-email").fill(testEmail);

  await page.locator("button[type='submit']").click();

  // The spinner comes last, after the text, and the arrow is gone
  // (MEMORY D-247).
  const sendLinkButton = page.locator("button[type='submit']");
  await expect(sendLinkButton).toHaveAttribute("aria-busy", "true");
  await expect(sendLinkButton.locator("svg")).toHaveCount(1);
  await expect(sendLinkButton.locator("svg").last()).toHaveClass(/animate-spin/);
});

test("test_request_sent_alert_has_role_status_and_tabindex_minus_1", async ({
  page,
}) => {
  await openRequestPageAtWidth(page, 1440);

  await sendResetRequest(page);

  // Design team answer G2: a status message that takes the focus but is
  // not a Tab stop.
  const requestSentAlert = page
    .locator("[data-slot='alert']")
    .filter({ hasText: "Check your email" });
  await expect(requestSentAlert).toHaveAttribute("role", "status");
  await expect(requestSentAlert).toHaveAttribute("tabindex", "-1");
  await expect(requestSentAlert).toBeFocused();
});

/**
 * Give the name and the run count of the light sweep of the submit button.
 *
 * @param page - The Playwright page.
 * @returns The animation name and iteration count of its `::after`.
 */
async function getSubmitSweep(page: Page) {
  return page.locator("button[type='submit']").evaluate((submitButton) => {
    const sweepStyle = getComputedStyle(submitButton, "::after");
    return {
      name: sweepStyle.animationName,
      iterationCount: sweepStyle.animationIterationCount,
    };
  });
}

test("test_reset_submit_sweeps_run_once", async ({ page }) => {
  await openRequestPageAtWidth(page, 1440);
  const sendLinkSweep = await getSubmitSweep(page);
  await openNewPasswordPageAtWidth(page, 1440);
  const saveSweep = await getSubmitSweep(page);

  // One sweep, so the loop ends before 5 s (DESIGN_HANDOFF §5).
  const sweepOnce = { name: "button-sweep", iterationCount: "1" };
  expect({ sendLinkSweep, saveSweep }).toEqual({
    sendLinkSweep: sweepOnce,
    saveSweep: sweepOnce,
  });
});

test("test_reduced_motion_stops_the_reset_submit_sweeps", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openRequestPageAtWidth(page, 1440);
  const sendLinkSweep = await getSubmitSweep(page);
  await openNewPasswordPageAtWidth(page, 1440);
  const saveSweep = await getSubmitSweep(page);

  expect([sendLinkSweep.name, saveSweep.name]).toEqual(["none", "none"]);
});

// The focus order of the request step, header first (spec.md §3).
const requestStepFocusNames = [
  homeLinkText,
  "Language: EN",
  "Theme: System",
  "password-reset-email",
  "Send link",
  "Back to login",
  "Impressum",
  "Datenschutz",
  "AGB",
];

test("test_reset_request_tab_order_has_a_focus_ring_on_each_stop", async ({
  page,
}) => {
  await openRequestPageAtWidth(page, 1440);

  const focusStops: { focusName: string; isRingVisible: boolean }[] = [];
  for (
    let tabPressCount = 0;
    tabPressCount < requestStepFocusNames.length;
    tabPressCount += 1
  ) {
    await page.keyboard.press("Tab");
    focusStops.push(
      await page.evaluate(() => {
        const focusedElement = document.activeElement as HTMLElement;
        const focusStyle = getComputedStyle(focusedElement);
        // Inputs show a border and the halo (box-shadow), every other
        // element a 2px outline (DESIGN_HANDOFF §5).
        const hasOutline =
          focusStyle.outlineStyle !== "none" &&
          focusStyle.outlineWidth !== "0px";
        return {
          focusName:
            focusedElement.getAttribute("aria-label") ??
            (focusedElement.id || (focusedElement.textContent ?? "")),
          isRingVisible: hasOutline || focusStyle.boxShadow !== "none",
        };
      }),
    );
  }

  expect(focusStops).toEqual(
    requestStepFocusNames.map((focusName) => ({
      focusName,
      isRingVisible: true,
    })),
  );
});

/**
 * Give the name of each title or button in the main area that is cut
 * sideways (its content is wider than its box).
 *
 * @param page - The Playwright page.
 * @returns The names of the cut elements; empty when nothing is cut.
 */
async function getCutElementNames(page: Page): Promise<string[]> {
  return page
    .locator("main h1, main button")
    .evaluateAll((elements) =>
      elements
        .filter((element) => element.scrollWidth > element.clientWidth)
        .map(
          (element) =>
            element.getAttribute("aria-label") ?? element.textContent ?? "",
        ),
    );
}

for (const locale of endToEndLocales) {
  test(`test_reset_titles_and_buttons_are_not_cut_at_375px_in_${locale}`, async ({
    page,
  }) => {
    // The light sweep slides its `::after` across the button and past its
    // edge, which adds to scrollWidth for a moment; with reduced motion it
    // stays hidden, so only real text can count as cut.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await setLocaleCookie(page, locale);

    await openRequestPageAtWidth(page, 375);
    const requestCutNames = await getCutElementNames(page);
    await openNewPasswordPageAtWidth(page, 375);
    const newPasswordCutNames = await getCutElementNames(page);

    expect({ requestCutNames, newPasswordCutNames }).toEqual({
      requestCutNames: [],
      newPasswordCutNames: [],
    });
  });
}

/**
 * Give how far the content of the card reaches past its right edge. The
 * card clips what does not fit, so a page scroll check alone would pass
 * with cut content.
 *
 * @param page - The Playwright page.
 * @returns The overflow in CSS pixels; 0 when everything fits.
 */
async function getCardOverflow(page: Page): Promise<number> {
  return page
    .locator("[data-slot='card']")
    .evaluate((card) => card.scrollWidth - card.clientWidth);
}

for (const width of testWidths) {
  test(`test_reset_steps_fit_without_sideways_scroll_at_${width}px`, async ({
    page,
  }) => {
    // The moving light of the button (btn-sweep) must not count as cut content.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openRequestPageAtWidth(page, width);
    await expectNoHorizontalScroll(page);
    const requestCardOverflow = await getCardOverflow(page);
    await openNewPasswordPageAtWidth(page, width);
    await expectNoHorizontalScroll(page);
    const newPasswordCardOverflow = await getCardOverflow(page);

    expect({ requestCardOverflow, newPasswordCardOverflow }).toEqual({
      requestCardOverflow: 0,
      newPasswordCardOverflow: 0,
    });
  });
}

/**
 * Give the vertical gaps from the title to a field and from the field to
 * the submit button.
 *
 * @param page - The Playwright page.
 * @param fieldSelector - The field between the title and the button.
 * @returns The two gaps in CSS pixels; below 0 means the boxes overlap.
 */
async function getTitleFieldButtonGaps(
  page: Page,
  fieldSelector: string,
): Promise<number[]> {
  const titleBox = await getBox(page, "h1");
  const fieldBox = await getBox(page, fieldSelector);
  const submitBox = await getBox(page, "button[type='submit']");
  return [
    getVerticalGap(titleBox, fieldBox),
    getVerticalGap(fieldBox, submitBox),
  ];
}

test("test_reset_steps_at_200_percent_zoom_have_no_scroll_or_overlap", async ({
  page,
}) => {
  // 200% zoom of a 1440x900 window lays the page out at 720x450 CSS px.
  await page.setViewportSize({ width: 720, height: 450 });

  await openHydratedPage(page, "/reset-password");
  await expectNoHorizontalScroll(page);
  const requestGaps = await getTitleFieldButtonGaps(
    page,
    "#password-reset-email",
  );
  await mockSupabaseRecoveryLinkCheck(page);
  await openHydratedPage(page, resetLinkPath);
  await expect(page.locator("#new-password")).toBeVisible();
  await expectNoHorizontalScroll(page);
  const newPasswordGaps = await getTitleFieldButtonGaps(page, "#new-password");

  const allGaps = [...requestGaps, ...newPasswordGaps];
  expect(allGaps.filter((gap) => gap < 0)).toEqual([]);
});

test("test_new_password_toggle_changes_label_and_input_type", async ({
  page,
}) => {
  await openNewPasswordPageAtWidth(page, 1440);
  const newPasswordInput = page.locator("#new-password");
  await expect(newPasswordInput).toHaveAttribute("type", "password");

  await page.getByRole("button", { name: "Show new password" }).click();

  // The input shows the text; the label now says the next action.
  await expect(newPasswordInput).toHaveAttribute("type", "text");
  await expect(
    page.getByRole("button", { name: "Hide new password" }),
  ).toHaveAttribute("aria-controls", "new-password");
});

test("test_password_mismatch_moves_focus_to_reset_error_summary", async ({
  page,
}) => {
  await openNewPasswordPageAtWidth(page, 1440);
  await page.locator("#new-password").fill("Invented-Password-12345");
  await page.locator("#new-password-repeat").fill("Invented-Password-54321");

  await page.locator("button[type='submit']").click();

  // The summary takes the focus; its one link goes to the repeated field.
  const errorSummary = page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
  await expect(errorSummary).toBeFocused();
  const summaryLinkTargets = await errorSummary
    .getByRole("link")
    .evaluateAll((links) => links.map((link) => link.getAttribute("href")));
  expect(summaryLinkTargets).toEqual(["#new-password-repeat"]);
});

test("test_link_problem_alert_has_no_tabindex", async ({ page }) => {
  await refuseSupabaseRecoveryLinkCheck(page, 403);
  await openPageAtWidth(page, resetLinkPath, 1440);

  // Design team answer G3: `role="alert"`, the focus stays, no tabindex.
  const linkAlert = page
    .getByRole("alert")
    .filter({ hasText: "This link does not work" });
  await expect(linkAlert).toBeVisible();
  await expect(linkAlert).not.toHaveAttribute("tabindex");
});
