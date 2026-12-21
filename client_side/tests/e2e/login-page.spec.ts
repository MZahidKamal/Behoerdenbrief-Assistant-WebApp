/**
 * E2E tests of S-03 Login v1.0 with the auth frame (DESIGN_HANDOFF §7.2,
 * §7.4; docs/design/S-03/v1.0/spec.md): the card and the info panel at the
 * four test widths, the numbered points, the legal links, every login
 * state, and axe in both UI languages. The error summary (focus and field
 * links) and axe on the empty form stay in login-error-summary.spec.ts and
 * accessibility.spec.ts.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getLinkLook,
  getTokenColour,
} from "@/tests/e2e/support/layout-helpers";
import { mockGetOwnAccountError } from "@/tests/e2e/support/mock-api";
import {
  holdSupabasePasswordLogin,
  holdSupabaseTokenRefresh,
  mockSupabaseLogout,
  mockSupabasePasswordLogin,
  mockSupabasePasswordLoginRefusal,
  mockUserEmail,
  startWithExpiredSession,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import bengaliMessages from "@/messages/bn.json";

// A tall window, so the page never scrolls down and no scrollbar takes
// width from the layout.
const tallViewportHeight = 1600;

const testPassword = "invented-e2e-passphrase";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The card width at each test width (spec.md §3.1): full width minus the
// 16px page padding on phones, at most 400px, 760px from 1024px and 800px
// from 1280px.
const cardWidthCases = [
  { width: 375, cardWidth: 343 },
  { width: 768, cardWidth: 400 },
  { width: 1024, cardWidth: 760 },
  { width: 1440, cardWidth: 800 },
];

// Below 1024px the info panel is a band above the form.
const bandPanelWidths = [375, 768];

// From 1024px the info panel is a column on the left.
const columnPanelCases = [
  { width: 1024, panelWidth: 320 },
  { width: 1440, panelWidth: 360 },
];

// The login states with an alert, for the axe checks.
const alertStates = [
  "wrong_login",
  "session_ended",
  "password_changed",
  "account_deleted",
] as const;

type AlertState = (typeof alertStates)[number];

/**
 * Open the login page at a width, in a tall window.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openLoginPageAtWidth(page: Page, width: number): Promise<void> {
  await page.setViewportSize({ width, height: tallViewportHeight });
  await openHydratedPage(page, "/login");
}

/**
 * Fill both fields and send the login form.
 *
 * @param page - The Playwright page.
 */
async function submitFilledLoginForm(page: Page): Promise<void> {
  await page.locator("#login-email").fill(mockUserEmail);
  await page.locator("#login-password").fill(testPassword);
  await page.locator("button[type='submit']").click();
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

/**
 * Bring the login page into a state with an alert, in any UI language.
 *
 * @param page - The Playwright page.
 * @param alertState - The state to show.
 */
async function showAlertState(
  page: Page,
  alertState: AlertState,
): Promise<void> {
  if (alertState === "wrong_login") {
    await mockSupabasePasswordLoginRefusal(page, 400);
    await openHydratedPage(page, "/login");
    await submitFilledLoginForm(page);
  } else {
    await openHydratedPage(page, `/login?reason=${alertState}`);
  }
  await expect(page.locator("[data-slot='alert']")).toBeVisible();
}

for (const { width, cardWidth } of cardWidthCases) {
  test(`test_auth_card_is_${cardWidth}px_wide_at_${width}px`, async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, width);

    const cardBox = await getBox(page, "[data-slot='card']");

    expect(cardBox.width).toBe(cardWidth);
    await expectNoHorizontalScroll(page);
  });
}

for (const width of bandPanelWidths) {
  test(`test_info_panel_is_a_band_above_the_form_at_${width}px`, async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, width);

    const cardBox = await getBox(page, "[data-slot='card']");
    const panelBox = await getBox(page, "[data-slot='midnight-panel']");
    const headingBox = await getBox(page, "h1");

    // The panel fills the card inside its 1px border, above the title.
    expect(panelBox.width).toBe(cardBox.width - 2);
    expect(panelBox.y + panelBox.height).toBeLessThanOrEqual(headingBox.y);
  });
}

for (const { width, panelWidth } of columnPanelCases) {
  test(`test_info_panel_is_a_${panelWidth}px_column_at_${width}px`, async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, width);

    const panelBox = await getBox(page, "[data-slot='midnight-panel']");
    const headingBox = await getBox(page, "h1");

    // The panel is on the left of the form, next to the title.
    expect(panelBox.width).toBe(panelWidth);
    expect(panelBox.x + panelBox.width).toBeLessThanOrEqual(headingBox.x);
    expect(panelBox.y).toBeLessThan(headingBox.y);
  });
}

test("test_point_texts_and_numbers_are_13px_at_375px", async ({ page }) => {
  await openLoginPageAtWidth(page, 375);

  const pointFontSizes = await page
    .locator("ol li > span")
    .evaluateAll((pointParts) =>
      pointParts.map((pointPart) => getComputedStyle(pointPart).fontSize),
    );

  // Numbers and texts, three of each, in text-small 13px (Design System
  // v2.1 spec.md §5.3; MEMORY D-298).
  expect(pointFontSizes).toEqual(Array(6).fill("13px"));
  await expect(page.locator("ol li > span").first()).toHaveText("01");
});

// The tagline is 17px below 1024px and 24px from 1024px; in Bengali its
// line height is at least 1.6 of the size (DESIGN_HANDOFF §5).
for (const [width, fontSize] of [
  [375, 17],
  [1440, 24],
] as const) {
  test(`test_bengali_tagline_line_height_is_at_least_1_6_at_${width}px`, async ({
    page,
  }) => {
    await setLocaleCookie(page, "bn");
    await openLoginPageAtWidth(page, width);

    const taglineSizes = await page
      .getByText(bengaliMessages.authLayout.tagline)
      .evaluate((tagline) => {
        const taglineStyle = getComputedStyle(tagline);
        return {
          fontSize: Number.parseFloat(taglineStyle.fontSize),
          lineHeight: Number.parseFloat(taglineStyle.lineHeight),
        };
      });

    expect(taglineSizes.fontSize).toBe(fontSize);
    expect(taglineSizes.lineHeight / taglineSizes.fontSize).toBeGreaterThanOrEqual(1.6);
  });
}

test("test_legal_links_are_centred_under_the_card", async ({ page }) => {
  await openLoginPageAtWidth(page, 1440);

  const cardBox = await getBox(page, "[data-slot='card']");
  const legalLinks = page
    .getByRole("navigation", { name: "Legal pages" })
    .getByRole("link");
  await expect(legalLinks).toHaveCount(3);
  const firstLinkBox = await legalLinks.first().boundingBox();
  const lastLinkBox = await legalLinks.last().boundingBox();
  expect(firstLinkBox).not.toBeNull();
  expect(lastLinkBox).not.toBeNull();

  const linksLeft = (firstLinkBox as NonNullable<typeof firstLinkBox>).x;
  const lastBox = lastLinkBox as NonNullable<typeof lastLinkBox>;
  const linksCentre = (linksLeft + lastBox.x + lastBox.width) / 2;
  const cardCentre = cardBox.x + cardBox.width / 2;
  expect(Math.abs(linksCentre - cardCentre)).toBeLessThanOrEqual(1);
  expect(lastBox.y).toBeGreaterThan(cardBox.y + cardBox.height);
});

test("test_wrong_login_shows_general_error_without_moving_focus", async ({
  page,
}) => {
  await mockSupabasePasswordLoginRefusal(page, 400);
  await openHydratedPage(page, "/login");

  await submitFilledLoginForm(page);

  const loginErrorAlert = getAlertWithText(page, "Login failed");
  await expect(loginErrorAlert).toContainText(
    "The email or the password is wrong.",
  );
  // The focus stays on the button, as today (spec.md §3.3, MEMORY D-290).
  await expect(page.locator("button[type='submit']")).toBeFocused();
});

test("test_session_ended_reason_shows_info_alert_with_focus", async ({
  page,
}) => {
  await openHydratedPage(page, "/login?reason=session_ended");

  const sessionEndedAlert = getAlertWithText(page, "Please log in again");
  await expect(sessionEndedAlert).toContainText("Your session has ended.");
  await expect(sessionEndedAlert).toBeFocused();
});

test("test_password_changed_reason_shows_success_alert_with_focus", async ({
  page,
}) => {
  await openHydratedPage(page, "/login?reason=password_changed");

  const passwordChangedAlert = getAlertWithText(page, "Password changed");
  await expect(passwordChangedAlert).toContainText(
    "Log in with your new password.",
  );
  await expect(passwordChangedAlert).toBeFocused();
});

test("test_account_deleted_reason_shows_reactivate_link_with_focus", async ({
  page,
}) => {
  await openHydratedPage(page, "/login?reason=account_deleted");

  const accountDeletedAlert = getAlertWithText(
    page,
    "This account has been deleted",
  );
  await expect(accountDeletedAlert).toBeFocused();
  await expect(
    accountDeletedAlert.getByRole("link", { name: "Reactivate account" }),
  ).toHaveAttribute("href", "/reactivate");
});

test("test_account_deleted_api_answer_shows_reactivate_info", async ({
  page,
}) => {
  await mockSupabasePasswordLogin(page);
  await mockGetOwnAccountError(page, 403, "account_deleted");
  await mockSupabaseLogout(page);
  await openHydratedPage(page, "/login");

  await submitFilledLoginForm(page);

  const accountDeletedAlert = getAlertWithText(
    page,
    "This account has been deleted",
  );
  await expect(accountDeletedAlert).toBeFocused();
  await expect(
    accountDeletedAlert.getByRole("link", { name: "Reactivate account" }),
  ).toHaveAttribute("href", "/reactivate");
});

test("test_busy_submit_button_shows_spinner_after_text", async ({ page }) => {
  await holdSupabasePasswordLogin(page);
  await openHydratedPage(page, "/login");

  await submitFilledLoginForm(page);

  const submitButton = page.locator("button[type='submit']");
  await expect(submitButton).toHaveAttribute("aria-busy", "true");
  await expect(submitButton).toHaveText("Log in");
  // The spinner comes last, after the text, and the arrow is gone
  // (MEMORY D-247).
  await expect(submitButton.locator("svg")).toHaveCount(1);
  await expect(submitButton.locator("svg").last()).toHaveClass(/animate-spin/);
});

test("test_checking_login_shows_only_centred_loading_text", async ({
  page,
}) => {
  await startWithExpiredSession(page);
  await holdSupabaseTokenRefresh(page);
  await page.setViewportSize({ width: 1440, height: tallViewportHeight });
  const refreshRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      request.url().endsWith("/token?grant_type=refresh_token"),
  );

  await page.goto("/login");
  await refreshRequest;

  const loadingText = page
    .getByRole("status")
    .filter({ hasText: "Checking your login" });
  await expect(loadingText).toBeVisible();
  // No card and no legal links while the login is checked.
  await expect(page.locator("[data-slot='card']")).toHaveCount(0);
  await expect(
    page.getByRole("navigation", { name: "Legal pages" }),
  ).toHaveCount(0);
  const loadingBox = await loadingText.boundingBox();
  expect(loadingBox).not.toBeNull();
  const box = loadingBox as NonNullable<typeof loadingBox>;
  // The text keeps its own width; a full-width line would be centred too,
  // with its text on the left.
  expect(box.width).toBeLessThan(600);
  expect(Math.abs(box.x + box.width / 2 - 1440 / 2)).toBeLessThanOrEqual(1);
});

for (const locale of endToEndLocales) {
  for (const alertState of alertStates) {
    test(`test_${alertState}_state_has_no_axe_violations_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await showAlertState(page, alertState);

      const axeViolations = await findAxeViolations(page);

      expect(axeViolations).toEqual([]);
    });
  }

  test(`test_login_page_at_375px_has_no_axe_violations_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoginPageAtWidth(page, 375);

    const axeViolations = await findAxeViolations(page);

    expect(axeViolations).toEqual([]);
  });
}

for (const locale of endToEndLocales) {
  // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
  test(`test_login_page_has_no_sideways_scroll_at_200_percent_zoom_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoginPageAtWidth(page, 640);

    await expectNoHorizontalScroll(page);
  });

  test(`test_login_page_has_no_sideways_scroll_at_320px_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoginPageAtWidth(page, 320);

    await expectNoHorizontalScroll(page);
  });
}

test("test_reduced_motion_stops_the_submit_spinner", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await holdSupabasePasswordLogin(page);
  await openHydratedPage(page, "/login");

  await submitFilledLoginForm(page);

  // button.tsx gives the spinner motion-reduce:animate-none (UI_DESIGN §13).
  const spinner = page.locator("button[type='submit'] svg.animate-spin");
  await expect(spinner).toBeVisible();
  await expect(spinner).toHaveCSS("animation-name", "none");
});

// test_tab_order_starts_at_language_switch_then_login_fields in
// site-header.spec.ts covers the header and the form; this test goes on
// from the last form link to the legal links.
test("test_tab_order_runs_from_form_links_to_legal_links", async ({ page }) => {
  await openHydratedPage(page, "/login");
  await page
    .getByRole("link", { name: "Confirm your email with a code" })
    .focus();

  const focusedTexts: string[] = [];
  for (let tabPressCount = 0; tabPressCount < 3; tabPressCount += 1) {
    await page.keyboard.press("Tab");
    focusedTexts.push(
      await page.evaluate(() => document.activeElement?.textContent ?? ""),
    );
  }

  expect(focusedTexts).toEqual(["Impressum", "Datenschutz", "AGB"]);
});

test("test_focus_rings_are_visible_on_form_and_legal_links", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const expectedFocusNames = [
    "Language: EN",
    "Theme: System",
    "login-email",
    "login-password",
    "Show password",
    "Log in",
    "Forgot password?",
    "Create an account",
    "Confirm your email with a code",
    "Impressum",
    "Datenschutz",
    "AGB",
  ];

  const focusRings: { focusName: string; isRingVisible: boolean }[] = [];
  for (
    let tabPressCount = 0;
    tabPressCount < expectedFocusNames.length;
    tabPressCount += 1
  ) {
    await page.keyboard.press("Tab");
    focusRings.push(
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

  expect(focusRings).toEqual(
    expectedFocusNames.map((focusName) => ({ focusName, isRingVisible: true })),
  );
});

test("test_login_help_links_are_accent_with_3px_underline_offset", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const accentTextColour = await getTokenColour(page, "--accent-text");
  const helpLinkNames = [
    "Forgot password?",
    "Create an account",
    "Confirm your email with a code",
  ];

  const helpLinkLooks = [];
  for (const helpLinkName of helpLinkNames) {
    helpLinkLooks.push(
      await getLinkLook(page.getByRole("link", { name: helpLinkName })),
    );
  }

  // The shared link look of the plain links (Design System v2.1 spec.md
  // §3.4 "Link").
  expect(helpLinkLooks).toEqual(
    helpLinkNames.map(() => ({
      colour: accentTextColour,
      textDecorationLine: "underline",
      underlineOffset: "3px",
    })),
  );
});

test("test_hovered_link_shows_full_underline_in_its_own_colour", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const registerLink = page.getByRole("link", { name: "Create an account" });
  const accentTextColour = await getTokenColour(page, "--accent-text");

  await registerLink.hover();

  // Design System v2.2 spec.md §3.6 item 4: hover shows the full underline
  // in the link colour; the colour stays --accent-text.
  await expect(registerLink).toHaveCSS("color", accentTextColour);
  await expect(registerLink).toHaveCSS("text-decoration-color", accentTextColour);
});

test("test_pressed_show_password_button_uses_foreground_at_10_percent", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const showPasswordButton = page.getByRole("button", { name: "Show password" });
  // A probe with the class bg-foreground/10 gives the colour as the
  // browser writes it.
  const expectedPressedColour = await page.evaluate(() => {
    const probeElement = document.createElement("div");
    probeElement.className = "bg-foreground/10";
    document.body.append(probeElement);
    const probeColour = getComputedStyle(probeElement).backgroundColor;
    probeElement.remove();
    return probeColour;
  });

  await showPasswordButton.hover();
  await page.mouse.down();

  // Design System v2.2 spec.md §3.6 item 3: a pressed ghost button is
  // --foreground at 10 %.
  await expect(showPasswordButton).toHaveCSS(
    "background-color",
    expectedPressedColour,
  );
  await page.mouse.up();
});
