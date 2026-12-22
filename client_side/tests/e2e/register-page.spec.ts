/**
 * E2E tests of S-04 Register v2.1 inside the auth frame (DESIGN_HANDOFF
 * §7.3, §7.5; docs/design/S-04/v2.1/): the spacing of the card and the
 * form, the name row, the disclaimer block, the consents, the links, the
 * touch sizes, every register state with mocked services, and axe in both
 * UI languages. The card and the tagline at the four test widths stay in
 * login-page.spec.ts, because the auth frame is shared.
 */
import type { Page } from "@playwright/test";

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
  holdCreateRegistration,
  mockCreateRegistrationError,
} from "@/tests/e2e/support/mock-api";
import {
  holdSupabaseTokenRefresh,
  startWithExpiredSession,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  homeLinkText,
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

// A tall window, so the page never scrolls down and no scrollbar takes
// width from the layout.
const tallViewportHeight = 1600;

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The four test widths of DESIGN_HANDOFF §9.
const testWidths = [375, 768, 1024, 1440];

// From 768px first name and last name share one row (spec.md §3.2).
const nameRowWidths = [768, 1024, 1440];

// The selectors of the consent rows: the row holds the box and the label.
const disclaimerRowSelector =
  "div:has(> #registration-disclaimer-accepted-label)";
const privacyRowSelector =
  "div:has(> #registration-privacy-terms-accepted-label)";

// The labels of the two consents.
const consentLabelSelectors = [
  "#registration-disclaimer-accepted-label",
  "#registration-privacy-terms-accepted-label",
];

// The line height of the 13px text-small token (S-04 v2.2 spec.md §5).
const smallTextLineHeights = { en: "18px", bn: "21px" };

// The middle of the 20px checkbox under the middle of the first label line:
// the label has 1px above an 18px (Bengali 21px) line (S-04 v2.2
// design.html `pt-px text-small`), so 10 - (1 + 9) and 10 - (1 + 10.5).
const checkboxOffsets = { en: 0, bn: -1.5 };

// The visible disclaimer sentence with the German word, written out.
const legalAdviceSentences = {
  en: "It is not legal advice (no Rechtsberatung) and does not replace a lawyer or a counselling centre.",
  bn: "এটি আইনি পরামর্শ নয় (Rechtsberatung নয়), এবং এটি আইনজীবী বা পরামর্শ কেন্দ্রের বিকল্প নয়।",
};

// Each field of the register form: its label, the target of its error
// summary link, and the element that takes the focus.
const registerFields = [
  {
    fieldName: "email",
    fieldLabel: "Email",
    targetId: "registration-email",
    focusSelector: "#registration-email",
  },
  {
    fieldName: "firstName",
    fieldLabel: "First name",
    targetId: "registration-first-name",
    focusSelector: "#registration-first-name",
  },
  {
    fieldName: "lastName",
    fieldLabel: "Last name",
    targetId: "registration-last-name",
    focusSelector: "#registration-last-name",
  },
  {
    fieldName: "dateOfBirth",
    fieldLabel: "Date of birth",
    targetId: "registration-date-of-birth",
    focusSelector: "#registration-date-of-birth",
  },
  {
    fieldName: "password",
    fieldLabel: "Password",
    targetId: "registration-password",
    focusSelector: "#registration-password",
  },
  {
    fieldName: "disclaimerAccepted",
    fieldLabel: "I accept the disclaimer",
    targetId: "registration-disclaimer-accepted",
    focusSelector: "#registration-disclaimer-accepted",
  },
  {
    fieldName: "privacyTermsAccepted",
    fieldLabel: "I accept the privacy terms",
    targetId: "registration-privacy-terms-accepted",
    focusSelector: "#registration-privacy-terms-accepted",
  },
];

// The register states for the axe checks.
const registerStates = [
  "register_form",
  "disclaimer_open",
  "error_summary",
  "possible_existing_account",
  "reactivation_available",
  "general_error",
] as const;

type RegisterState = (typeof registerStates)[number];

// The API answer that brings each alert state.
const alertStateAnswers = {
  possible_existing_account: { status: 409, code: "possible_existing_account" },
  reactivation_available: { status: 409, code: "reactivation_available" },
  general_error: { status: 503, code: "service_unavailable" },
};

/**
 * Open the register page at a width, in a tall window.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openRegisterPageAtWidth(
  page: Page,
  width: number,
): Promise<void> {
  await page.setViewportSize({ width, height: tallViewportHeight });
  await openHydratedPage(page, "/register");
}

/**
 * Fill every field with valid invented data and give both consents.
 *
 * @param page - The Playwright page.
 */
async function fillValidRegisterForm(page: Page): Promise<void> {
  await page.locator("#registration-email").fill("rahim@example.test");
  await page.locator("#registration-first-name").fill("Rahim");
  await page.locator("#registration-last-name").fill("Uddin");
  await page.locator("#registration-date-of-birth").fill("14.05.1990");
  await page.locator("#registration-password").fill("a-long-passphrase-2026");
  await page.locator(registerFields[5].focusSelector).click();
  await page.locator(registerFields[6].focusSelector).click();
}

/**
 * Give the alert that holds the text.
 *
 * @param page - The Playwright page.
 * @param text - A text inside the alert.
 * @returns The alert locator.
 */
function getAlertWithText(page: Page, text: string) {
  return page.locator("[data-slot='alert']").filter({ hasText: text });
}

/** The error summary of the register form. */
function getErrorSummary(page: Page) {
  return page
    .getByRole("alert")
    .filter({ hasText: "Please fix the following:" });
}

/**
 * Bring the register page into a state, in any UI language.
 *
 * @param page - The Playwright page.
 * @param registerState - The state to show.
 */
async function showRegisterState(
  page: Page,
  registerState: RegisterState,
): Promise<void> {
  if (
    registerState === "possible_existing_account" ||
    registerState === "reactivation_available" ||
    registerState === "general_error"
  ) {
    const { status, code } = alertStateAnswers[registerState];
    await mockCreateRegistrationError(page, status, code);
  }
  await openHydratedPage(page, "/register");
  if (registerState === "disclaimer_open") {
    await page.locator("summary").click();
    await expect(page.locator("details")).toHaveAttribute("open", "");
  } else if (registerState === "error_summary") {
    await page.locator("button[type='submit']").click();
    await expect(page.locator("[data-slot='alert']")).toBeVisible();
  } else if (registerState !== "register_form") {
    await fillValidRegisterForm(page);
    await page.locator("button[type='submit']").click();
    await expect(page.locator("[data-slot='alert']")).toBeVisible();
  }
}

for (const locale of endToEndLocales) {
  for (const width of testWidths) {
    test(`test_register_blocks_follow_the_v2_1_gaps_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openRegisterPageAtWidth(page, width);

      const headingBox = await getBox(page, "h1");
      const emailLabelBox = await getBox(page, "#registration-email-label");
      const emailBox = await getBox(page, "#registration-email");
      const lastNameBox = await getBox(page, "#registration-last-name");
      const firstNameLabelBox = await getBox(
        page,
        "#registration-first-name-label",
      );
      const dateLabelBox = await getBox(
        page,
        "#registration-date-of-birth-label",
      );
      // A field with a hint ends with its hint, under the input (Design
      // System v2.1 spec.md §3.4 "Field structure").
      const dateHintBox = await getBox(page, "#registration-date-of-birth-hint");
      const passwordLabelBox = await getBox(
        page,
        "#registration-password-label",
      );
      const passwordHintBox = await getBox(page, "#registration-password-hint");
      const disclaimerRowBox = await getBox(page, disclaimerRowSelector);
      const privacyLinkBox = await getBox(page, "a[target='_blank']");
      const submitBox = await getBox(page, "button[type='submit']");
      const loginLineBox = await getBox(page, "form + p");

      // S-04 v2.1 design.html: 20px between the blocks of the card
      // (title, form, login line), 16px between the blocks of the form,
      // and 4px more above the consents (`pt-1`); the last name ends the
      // name row on every width.
      expect([
        getVerticalGap(headingBox, emailLabelBox),
        getVerticalGap(emailBox, firstNameLabelBox),
        getVerticalGap(lastNameBox, dateLabelBox),
        getVerticalGap(dateHintBox, passwordLabelBox),
        getVerticalGap(passwordHintBox, disclaimerRowBox),
        getVerticalGap(privacyLinkBox, submitBox),
        getVerticalGap(submitBox, loginLineBox),
      ]).toEqual([20, 16, 16, 16, 20, 16, 20]);
    });
  }
}

test("test_labels_sit_6px_above_their_text_fields", async ({ page }) => {
  await openRegisterPageAtWidth(page, 1440);

  // A label is always followed by its input; a hint never sits between
  // them (Design System v2.1 spec.md §3.4 "Field structure").
  const labelAndNextSelectors = [
    ["#registration-email-label", "#registration-email"],
    ["#registration-first-name-label", "#registration-first-name"],
    ["#registration-last-name-label", "#registration-last-name"],
    ["#registration-date-of-birth-label", "#registration-date-of-birth"],
    ["#registration-password-label", "#registration-password"],
  ];
  const labelGaps: number[] = [];
  for (const [labelSelector, nextSelector] of labelAndNextSelectors) {
    labelGaps.push(
      getVerticalGap(
        await getBox(page, labelSelector),
        await getBox(page, nextSelector),
      ),
    );
  }

  expect(labelGaps).toEqual(Array(5).fill(6));
});

test("test_date_of_birth_hint_is_16px_high_and_6px_under_its_input", async ({
  page,
}) => {
  await openRegisterPageAtWidth(page, 1440);

  const inputBox = await getBox(page, "#registration-date-of-birth");
  const hintBox = await getBox(page, "#registration-date-of-birth-hint");

  // Hint under the input: 12/16 px (Design System v2.1 spec.md §3.4
  // "Field structure"), 6px below the input.
  expect(Math.round(hintBox.height)).toBe(16);
  expect(getVerticalGap(inputBox, hintBox)).toBe(6);
  await expect(page.locator("#registration-date-of-birth-hint")).toHaveCSS(
    "font-size",
    "12px",
  );
});

test("test_consent_blocks_are_12px_apart_with_32px_indents", async ({ page }) => {
  await openRegisterPageAtWidth(page, 1440);

  const disclaimerRowBox = await getBox(page, disclaimerRowSelector);
  const detailsBox = await getBox(page, "details");
  const privacyRowBox = await getBox(page, privacyRowSelector);
  const privacyLinkBox = await getBox(page, "a[target='_blank']");

  // Each consent is a group with 6px inside; the two groups are 12px
  // apart; the disclaimer block and the link are indented 32px (S-04 v2.1
  // design.html `grid gap-3`, `grid gap-1.5`, `pl-8`).
  expect(getVerticalGap(disclaimerRowBox, detailsBox)).toBe(6);
  expect(getVerticalGap(detailsBox, privacyRowBox)).toBe(12);
  expect(getVerticalGap(privacyRowBox, privacyLinkBox)).toBe(6);
  expect(Math.round(detailsBox.x - disclaimerRowBox.x)).toBe(32);
  expect(Math.round(privacyLinkBox.x - privacyRowBox.x)).toBe(32);
});

for (const width of nameRowWidths) {
  test(`test_name_fields_share_one_row_16px_apart_at_${width}px`, async ({
    page,
  }) => {
    await openRegisterPageAtWidth(page, width);

    const firstNameBox = await getBox(page, "#registration-first-name");
    const lastNameBox = await getBox(page, "#registration-last-name");

    // Two equal columns with a 16px gap (spec.md §3.2).
    expect(Math.round(lastNameBox.y)).toBe(Math.round(firstNameBox.y));
    expect(
      Math.round(lastNameBox.x - (firstNameBox.x + firstNameBox.width)),
    ).toBe(16);
    expect(Math.round(lastNameBox.width)).toBe(Math.round(firstNameBox.width));
  });
}

test("test_name_fields_stack_16px_apart_at_375px", async ({ page }) => {
  await openRegisterPageAtWidth(page, 375);

  const firstNameBox = await getBox(page, "#registration-first-name");
  const lastNameLabelBox = await getBox(page, "#registration-last-name-label");

  // On phones every field has its own row (DESIGN_HANDOFF §5).
  expect(Math.round(lastNameLabelBox.x)).toBe(Math.round(firstNameBox.x));
  expect(getVerticalGap(firstNameBox, lastNameLabelBox)).toBe(16);
});

test("test_register_name_inputs_fit_at_768px_in_bengali", async ({ page }) => {
  await setLocaleCookie(page, "bn");
  await page.setViewportSize({ width: 768, height: tallViewportHeight });
  await openHydratedPage(page, "/register");

  // The two name fields share a row from 768px in the 400px card
  // (MEMORY D-290); each stays at least 150px wide. A guard of built
  // layout, moved from login-page.spec.ts.
  for (const inputId of ["registration-first-name", "registration-last-name"]) {
    const inputBox = await getBox(page, `#${inputId}`);
    expect(inputBox.width).toBeGreaterThanOrEqual(150);
  }
  await expectNoHorizontalScroll(page);
});

test("test_disclaimer_opens_with_turned_chevron_and_tinted_body", async ({
  page,
}) => {
  await openRegisterPageAtWidth(page, 1440);
  const chevron = page.locator("summary > svg");
  await expect(chevron).toHaveCount(1);
  await expect(chevron).toHaveCSS("rotate", "none");
  await expect(chevron).toHaveCSS("transition-duration", "0.2s");

  await page.locator("summary").click();

  // The chevron turns by 90°; the five paragraphs sit 8px under the
  // summary in a body with --foreground at 5 %, 8px apart, 13 / 18px in
  // --muted-foreground (S-04 v2.2 design.html `disc-body`).
  await expect(page.locator("details")).toHaveAttribute("open", "");
  await expect(chevron).toHaveCSS("rotate", "90deg");
  const disclaimerBox = page.locator("details > div");
  const tintedBackground = await page.evaluate(() => {
    const probeElement = document.createElement("div");
    probeElement.style.background =
      "color-mix(in srgb, var(--foreground) 5%, transparent)";
    document.body.append(probeElement);
    const backgroundColour = getComputedStyle(probeElement).backgroundColor;
    probeElement.remove();
    return backgroundColour;
  });
  await expect(disclaimerBox).toHaveCSS("background-color", tintedBackground);
  await expect(disclaimerBox).toHaveCSS("row-gap", "8px");
  const summaryBox = await getBox(page, "summary");
  const bodyBox = await getBox(page, "details > div");
  expect(getVerticalGap(summaryBox, bodyBox)).toBe(8);
  const disclaimerParagraphs = disclaimerBox.locator("p");
  await expect(disclaimerParagraphs).toHaveCount(5);
  await expect(disclaimerParagraphs.first()).toHaveCSS("font-size", "13px");
  await expect(disclaimerParagraphs.first()).toHaveCSS("line-height", "18px");
  await expect(disclaimerParagraphs.first()).toHaveCSS(
    "color",
    await getTokenColour(page, "--muted-foreground"),
  );
});

test("test_disclaimer_summary_is_accent_and_underlined_with_14px_chevron", async ({
  page,
}) => {
  await openRegisterPageAtWidth(page, 1440);
  const disclaimerSummary = page.locator("summary");

  // S-04 v2.1 design.html `disc-summary`: 13px in --accent-text,
  // underlined, at least 24px high with a mouse; the chevron is 14px.
  await expect(disclaimerSummary).toHaveCSS(
    "color",
    await getTokenColour(page, "--accent-text"),
  );
  await expect(disclaimerSummary).toHaveCSS("text-decoration-line", "underline");
  await expect(disclaimerSummary).toHaveCSS("font-size", "13px");
  await expect(disclaimerSummary).toHaveCSS("min-height", "24px");
  await expect(page.locator("summary > svg")).toHaveCSS("width", "14px");
});

test("test_disclaimer_closes_again_and_keeps_focus_on_summary", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const disclaimerSummary = page.locator("summary");
  await disclaimerSummary.focus();

  await page.keyboard.press("Enter");
  await expect(page.locator("details > :not(summary)")).toBeVisible();
  await page.keyboard.press("Enter");

  // Opening and closing keep the focus on the summary (spec.md §3.3).
  await expect(page.locator("details")).not.toHaveAttribute("open");
  await expect(page.locator("details > :not(summary)")).toBeHidden();
  await expect(disclaimerSummary).toBeFocused();
});

test("test_disclaimer_chevron_has_no_transition_with_reduced_motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/register");

  const chevron = page.locator("summary > svg");

  // No motion with "reduce motion" (UI_DESIGN §13).
  await expect(chevron).toHaveCount(1);
  await expect(chevron).toHaveCSS("transition-property", "none");
});

test("test_empty_submit_moves_focus_to_register_error_summary", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");

  await page.locator("button[type='submit']").click();

  const errorSummary = getErrorSummary(page);
  await expect(errorSummary).toBeFocused();
  await expect(errorSummary.getByRole("link")).toHaveCount(
    registerFields.length,
  );
});

for (const { fieldName, fieldLabel, targetId, focusSelector } of registerFields) {
  test(`test_register_summary_link_moves_focus_to_${fieldName}`, async ({
    page,
  }) => {
    await openHydratedPage(page, "/register");
    await page.locator("button[type='submit']").click();
    const summaryLink = getErrorSummary(page)
      .getByRole("link")
      .filter({ hasText: `${fieldLabel}` });
    await expect(summaryLink).toHaveAttribute("href", `#${targetId}`);

    await summaryLink.press("Enter");

    await expect(page.locator(focusSelector)).toBeFocused();
  });
}

test("test_unchecked_consents_show_errors_indented_under_labels", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");

  await page.locator("button[type='submit']").click();

  // The error text starts 32px right of the box, under the label
  // (spec.md §3.2). A guard of built layout: T-431 keeps this indent.
  for (const consentId of [
    "registration-disclaimer-accepted",
    "registration-privacy-terms-accepted",
  ]) {
    const errorText = page.locator(`#${consentId}-error`);
    await expect(errorText).toHaveText("Please accept this to continue.");
    const rowBox = await getBox(page, `div:has(> #${consentId}-label)`);
    const textLeft = await errorText.evaluate((errorElement) => {
      const textRange = document.createRange();
      textRange.selectNodeContents(errorElement);
      return textRange.getBoundingClientRect().x;
    });
    expect(Math.round(textLeft - rowBox.x)).toBe(32);
  }
});

test("test_submit_arrow_gives_way_to_spinner_after_text_while_busy", async ({
  page,
}) => {
  await holdCreateRegistration(page);
  await openHydratedPage(page, "/register");
  const submitButton = page.locator("button[type='submit']");

  // Idle: the arrow after the text (spec.md §3.2).
  await expect(submitButton.locator("svg")).toHaveCount(1);
  await expect(submitButton.locator("svg").last()).toHaveAttribute(
    "data-icon",
    "inline-end",
  );

  await fillValidRegisterForm(page);
  await submitButton.click();

  // Busy: only the spinner, after the text (MEMORY D-247).
  await expect(submitButton).toHaveAttribute("aria-busy", "true");
  await expect(submitButton).toHaveText("Create account");
  await expect(submitButton.locator("svg")).toHaveCount(1);
  await expect(submitButton.locator("svg").last()).toHaveClass(/animate-spin/);
});

test("test_reduced_motion_stops_the_register_submit_spinner", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await holdCreateRegistration(page);
  await openHydratedPage(page, "/register");
  await fillValidRegisterForm(page);

  await page.locator("button[type='submit']").click();

  // button.tsx gives the spinner motion-reduce:animate-none (UI_DESIGN §13).
  const spinner = page.locator("button[type='submit'] svg.animate-spin");
  await expect(spinner).toBeVisible();
  await expect(spinner).toHaveCSS("animation-name", "none");
});

test("test_checking_login_on_register_shows_only_loading_text", async ({
  page,
}) => {
  await startWithExpiredSession(page);
  await holdSupabaseTokenRefresh(page);
  const refreshRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      request.url().endsWith("/token?grant_type=refresh_token"),
  );

  await page.goto("/register");
  await refreshRequest;

  // Only the loading text, without the card (spec.md §3.2).
  await expect(
    page.getByRole("status").filter({ hasText: "Checking your login" }),
  ).toBeVisible();
  await expect(page.locator("[data-slot='card']")).toHaveCount(0);
  await expect(page.locator("form")).toHaveCount(0);
});

test("test_possible_existing_account_alert_takes_focus_with_two_links", async ({
  page,
}) => {
  await showRegisterState(page, "possible_existing_account");

  const infoAlert = getAlertWithText(page, "You may already have an account");
  await expect(infoAlert).toBeFocused();
  await expect(
    infoAlert.getByRole("link", { name: "Log in" }),
  ).toHaveAttribute("href", "/login");
  await expect(
    infoAlert.getByRole("link", { name: "Reset password" }),
  ).toHaveAttribute("href", "/reset-password");
});

test("test_existing_account_links_use_the_accent_link_look", async ({
  page,
}) => {
  await showRegisterState(page, "possible_existing_account");
  const accentTextColour = await getTokenColour(page, "--accent-text");
  const alertLinks = getAlertWithText(
    page,
    "You may already have an account",
  ).getByRole("link");
  await expect(alertLinks).toHaveCount(2);

  // The shared link look in the 13px text-small of the alert (S-04 v2.1
  // design.html `link-accent`, `text-small`).
  for (const alertLink of await alertLinks.all()) {
    expect(await getLinkLook(alertLink)).toEqual({
      colour: accentTextColour,
      textDecorationLine: "underline",
      underlineOffset: "3px",
    });
    await expect(alertLink).toHaveCSS("font-size", "13px");
  }
});

test("test_deleted_account_alert_takes_focus_with_32px_reactivate_link", async ({
  page,
}) => {
  await showRegisterState(page, "reactivation_available");

  const infoAlert = getAlertWithText(page, "A deleted account exists");
  await expect(infoAlert).toBeFocused();
  const reactivateLink = infoAlert.getByRole("link", {
    name: "Reactivate account",
  });
  await expect(reactivateLink).toHaveAttribute("href", "/reactivate");
  // A secondary button at size sm: 32px with a mouse (Design System v2.1
  // spec.md §3.4 "Sizes").
  const reactivateBox = await reactivateLink.boundingBox();
  expect(reactivateBox).not.toBeNull();
  expect(
    Math.round((reactivateBox as NonNullable<typeof reactivateBox>).height),
  ).toBe(32);
  await expect(reactivateLink).toHaveCSS(
    "background-color",
    await getTokenColour(page, "--secondary"),
  );
});

for (const accountAlertState of [
  "possible_existing_account",
  "reactivation_available",
] as const) {
  test(`test_${accountAlertState}_alert_is_a_focused_status`, async ({ page }) => {
    await showRegisterState(page, accountAlertState);

    // A focused info alert is a status (MEMORY D-316 Q1).
    const accountAlert = page.locator("[data-slot='alert']");
    await expect(accountAlert).toHaveAttribute("role", "status");
    await expect(accountAlert).toHaveAttribute("tabindex", "-1");
    await expect(accountAlert).toBeFocused();
  });
}

test("test_general_api_error_shows_error_alert_without_moving_focus", async ({
  page,
}) => {
  await showRegisterState(page, "general_error");

  const errorAlert = page
    .getByRole("alert")
    .filter({ hasText: "Registration failed" });
  await expect(errorAlert).toContainText(
    "The service is not available right now. Please try again later.",
  );
  // The focus stays where it was before the click: on the last checkbox
  // (spec.md §3.3; MEMORY K-86).
  await expect(page.locator(registerFields[6].focusSelector)).toBeFocused();
});

test("test_privacy_link_opens_new_tab_with_external_link_icon", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");

  const privacyLink = page.getByRole("link", {
    name: "Read the privacy terms (opens in a new tab)",
  });

  await expect(privacyLink).toHaveAttribute("href", "/legal/datenschutz");
  await expect(privacyLink).toHaveAttribute("target", "_blank");
  await expect(privacyLink).toHaveAttribute("rel", "noopener noreferrer");
  // The external-link icon, 13px, after the text (S-04 v2.1 spec.md §2).
  const linkIcon = privacyLink.locator("svg");
  await expect(linkIcon).toHaveCount(1);
  await expect(linkIcon).toHaveAttribute("aria-hidden", "true");
  await expect(linkIcon).toHaveCSS("width", "13px");
  const iconIsLast = await privacyLink.evaluate(
    (linkElement) => linkElement.lastElementChild?.tagName === "svg",
  );
  expect(iconIsLast).toBe(true);
});

for (const locale of endToEndLocales) {
  test(`test_consent_labels_are_text_small_at_weight_400_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openHydratedPage(page, "/register");

    // S-04 v2.2 spec.md §2 "Checkbox": the Design System label.
    for (const labelSelector of consentLabelSelectors) {
      const consentLabel = page.locator(labelSelector);
      await expect(consentLabel).toHaveCSS("font-size", "13px");
      await expect(consentLabel).toHaveCSS(
        "line-height",
        smallTextLineHeights[locale],
      );
      await expect(consentLabel).toHaveCSS("font-weight", "400");
    }
  });

  test(`test_open_disclaimer_is_text_small_at_weight_300_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await showRegisterState(page, "disclaimer_open");

    // S-04 v2.2 spec.md §2 "Disclosure": all five sentences.
    const disclaimerParagraphs = page.locator("details > div > p");
    await expect(disclaimerParagraphs).toHaveCount(5);
    for (const disclaimerParagraph of await disclaimerParagraphs.all()) {
      await expect(disclaimerParagraph).toBeVisible();
      await expect(disclaimerParagraph).toHaveCSS("font-size", "13px");
      await expect(disclaimerParagraph).toHaveCSS(
        "line-height",
        smallTextLineHeights[locale],
      );
      await expect(disclaimerParagraph).toHaveCSS("font-weight", "300");
    }
  });

  test(`test_consent_checkboxes_line_up_with_first_label_line_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openHydratedPage(page, "/register");

    for (const labelSelector of consentLabelSelectors) {
      // The middle of the box minus the middle of the first label line, as
      // in S-04 v2.2 design.html.
      await expect
        .poll(() =>
          page.locator(labelSelector).evaluate((label) => {
            const checkbox = label.parentElement?.querySelector(
              "[role='checkbox']",
            ) as HTMLElement;
            const checkboxBox = checkbox.getBoundingClientRect();
            const labelStyle = getComputedStyle(label);
            const firstLineMiddle =
              label.getBoundingClientRect().top +
              parseFloat(labelStyle.paddingTop) +
              parseFloat(labelStyle.lineHeight) / 2;
            const checkboxMiddle = checkboxBox.top + checkboxBox.height / 2;
            return Math.round((checkboxMiddle - firstLineMiddle) * 10) / 10;
          }),
        )
        .toBeCloseTo(checkboxOffsets[locale], 1);
    }
  });

  test(`test_rechtsberatung_is_marked_as_german_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await showRegisterState(page, "disclaimer_open");

    // S-04 v2.2 spec.md §2: only the German word is marked; the sentence
    // reads as before, character by character.
    await expect(page.locator("details > div > p").nth(1)).toHaveJSProperty(
      "textContent",
      legalAdviceSentences[locale],
    );
    const germanTexts = page.locator("details [lang='de']");
    await expect(germanTexts).toHaveCount(1);
    await expect(germanTexts).toHaveJSProperty("textContent", "Rechtsberatung");
  });
}

test("test_consent_checkbox_is_20px_with_44px_click_area_beside_label", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const checkbox = page.locator(registerFields[5].focusSelector);
  const checkboxBox = await getBox(page, registerFields[5].focusSelector);
  const labelBox = await getBox(page, "#registration-disclaimer-accepted-label");

  // A 20px box at the top of the label box (the label has the 1px, S-04
  // v2.1 design.html `pt-px`), 12px left of the label.
  expect(Math.round(checkboxBox.width)).toBe(20);
  expect(Math.round(checkboxBox.height)).toBe(20);
  expect(Math.round(checkboxBox.y - labelBox.y)).toBe(0);
  expect(Math.round(labelBox.x - (checkboxBox.x + checkboxBox.width))).toBe(12);

  // The click area reaches 12px around the box (44px in all).
  await page.mouse.click(
    checkboxBox.x - 10,
    checkboxBox.y + checkboxBox.height / 2,
  );
  await expect(checkbox).toHaveAttribute("aria-checked", "true");
});

test("test_consent_checkbox_is_a_button_that_toggles_without_submitting", async ({
  page,
}) => {
  const registrationRequestMethods: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/api/v1/registrations")) {
      registrationRequestMethods.push(request.method());
    }
  });
  await openHydratedPage(page, "/register");
  const checkbox = page.locator(registerFields[5].focusSelector);

  // A native button of type "button" carries the id, so it never sends
  // the form (MEMORY D-291).
  await expect(checkbox).toHaveJSProperty("tagName", "BUTTON");
  await expect(checkbox).toHaveAttribute("type", "button");

  await checkbox.click();
  await expect(checkbox).toHaveAttribute("aria-checked", "true");
  await page.keyboard.press("Space");
  await expect(checkbox).toHaveAttribute("aria-checked", "false");
  await page.locator("#registration-disclaimer-accepted-label").click();
  await expect(checkbox).toHaveAttribute("aria-checked", "true");

  expect(registrationRequestMethods).toEqual([]);
});

test("test_register_plain_links_are_accent_with_3px_underline_offset", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const accentTextColour = await getTokenColour(page, "--accent-text");

  const plainLinkLooks = [
    await getLinkLook(page.locator("a[target='_blank']")),
    await getLinkLook(page.locator("form + p a")),
  ];

  // The shared link look of the plain links (Design System v2.1 spec.md
  // §3.4 "Link").
  expect(plainLinkLooks).toEqual(
    Array(2).fill({
      colour: accentTextColour,
      textDecorationLine: "underline",
      underlineOffset: "3px",
    }),
  );
});

test("test_register_login_line_is_muted_with_an_accent_link", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const loginLine = page.locator("form + p");

  // S-04 v2.1 design.html: 13px in --muted-foreground, the link in the
  // shared link look.
  await expect(loginLine).toHaveCSS(
    "color",
    await getTokenColour(page, "--muted-foreground"),
  );
  await expect(loginLine).toHaveCSS("font-size", "13px");
  expect(await getLinkLook(loginLine.locator("a"))).toEqual({
    colour: await getTokenColour(page, "--accent-text"),
    textDecorationLine: "underline",
    underlineOffset: "3px",
  });
});

test("test_register_show_password_button_is_32px_with_a_mouse", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");

  // As in S-03 v2.1: 32px with a mouse (MEMORY D-312 P5).
  const showPasswordBox = await getBox(
    page,
    "button[aria-controls='registration-password']",
  );
  expect(Math.round(showPasswordBox.width)).toBe(32);
  expect(Math.round(showPasswordBox.height)).toBe(32);
});

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_register_controls_are_44px_in_touch_mode", async ({ page }) => {
    await openRegisterPageAtWidth(page, 375);

    // At least 44 × 44px on touch screens (DESIGN_HANDOFF §5): the
    // show/hide button, the disclaimer summary, the privacy link and the
    // log-in link.
    const touchSizes = await page
      .locator(
        [
          "button[aria-controls='registration-password']",
          "summary",
          "a[target='_blank']",
          "form + p a",
        ].join(", "),
      )
      .evaluateAll((elements) =>
        elements.map((element) => {
          const elementBox = element.getBoundingClientRect();
          return {
            width: Math.round(elementBox.width),
            height: Math.round(elementBox.height),
          };
        }),
      );
    expect(touchSizes).toHaveLength(4);
    for (const touchSize of touchSizes) {
      expect(touchSize.width).toBeGreaterThanOrEqual(44);
      expect(touchSize.height).toBeGreaterThanOrEqual(44);
    }

    // The two links of the "you may already have an account" alert.
    await showRegisterState(page, "possible_existing_account");
    const alertLinkSizes = await getAlertWithText(
      page,
      "You may already have an account",
    )
      .getByRole("link")
      .evaluateAll((links) =>
        links.map((link) => {
          const linkBox = link.getBoundingClientRect();
          return {
            width: Math.round(linkBox.width),
            height: Math.round(linkBox.height),
          };
        }),
      );
    expect(alertLinkSizes).toHaveLength(2);
    for (const alertLinkSize of alertLinkSizes) {
      expect(alertLinkSize.width).toBeGreaterThanOrEqual(44);
      expect(alertLinkSize.height).toBeGreaterThanOrEqual(44);
    }
  });
});

for (const locale of endToEndLocales) {
  for (const registerState of registerStates) {
    test(`test_${registerState}_state_has_no_axe_violations_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await showRegisterState(page, registerState);

      const axeViolations = await findAxeViolations(page);

      expect(axeViolations).toEqual([]);
    });
  }

  test(`test_register_page_at_375px_has_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openRegisterPageAtWidth(page, 375);

    const axeViolations = await findAxeViolations(page);

    expect(axeViolations).toEqual([]);
  });

  // The two scroll tests are guards of built layout (DESIGN_HANDOFF §5).
  test(`test_open_register_form_has_no_sideways_scroll_at_320px_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openRegisterPageAtWidth(page, 320);
    await page.locator("summary").click();
    await page.locator("button[type='submit']").click();
    await expect(page.locator("[data-slot='alert']")).toBeVisible();

    await expectNoHorizontalScroll(page);
  });

  // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
  test(`test_register_page_has_no_sideways_scroll_at_200_percent_zoom_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openRegisterPageAtWidth(page, 640);
    await page.locator("summary").click();

    await expectNoHorizontalScroll(page);
  });
}

/**
 * Give a short name of the focused element: its label id, its
 * aria-label, its id, or its text.
 *
 * @param page - The Playwright page.
 * @returns The name of the focused element.
 */
async function getFocusedElementName(page: Page): Promise<string> {
  return page.evaluate(() => {
    const focusedElement = document.activeElement as HTMLElement;
    return (
      focusedElement.getAttribute("aria-labelledby") ??
      focusedElement.getAttribute("aria-label") ??
      (focusedElement.id || (focusedElement.textContent ?? ""))
    );
  });
}

// The focus order of the form after the email field (spec.md §3.3).
const formFocusNamesAfterEmail = [
  "registration-first-name",
  "registration-last-name",
  "registration-date-of-birth",
  "registration-password",
  "Show password",
  "registration-disclaimer-accepted-label",
  "Read the disclaimer",
  "registration-privacy-terms-accepted-label",
  "Read the privacy terms (opens in a new tab)",
  "Create account",
  "Log in",
  "Impressum",
  "Datenschutz",
  "AGB",
];

test("test_tab_order_runs_through_register_form_to_legal_links", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  await page.locator("#registration-email").focus();

  const focusedNames: string[] = [];
  for (
    let tabPressCount = 0;
    tabPressCount < formFocusNamesAfterEmail.length;
    tabPressCount += 1
  ) {
    await page.keyboard.press("Tab");
    focusedNames.push(await getFocusedElementName(page));
  }

  expect(focusedNames).toEqual(formFocusNamesAfterEmail);
});

test("test_register_focus_rings_are_visible_from_header_to_legal_links", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const expectedFocusNames = [
    homeLinkText,
    "Language: EN",
    "Theme: System",
    "registration-email",
    ...formFocusNamesAfterEmail,
  ];

  const focusRings: { focusName: string; isRingVisible: boolean }[] = [];
  for (
    let tabPressCount = 0;
    tabPressCount < expectedFocusNames.length;
    tabPressCount += 1
  ) {
    await page.keyboard.press("Tab");
    const focusName = await getFocusedElementName(page);
    const isRingVisible = await page.evaluate(() => {
      const focusStyle = getComputedStyle(document.activeElement as Element);
      // Inputs show a border and the halo (box-shadow), every other
      // element a 2px outline (DESIGN_HANDOFF §5).
      const hasOutline =
        focusStyle.outlineStyle !== "none" && focusStyle.outlineWidth !== "0px";
      return hasOutline || focusStyle.boxShadow !== "none";
    });
    focusRings.push({ focusName, isRingVisible });
  }

  expect(focusRings).toEqual(
    expectedFocusNames.map((focusName) => ({ focusName, isRingVisible: true })),
  );
});
