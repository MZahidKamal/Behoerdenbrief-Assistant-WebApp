/**
 * E2E tests of S-03 Login v2.1 with the auth frame (DESIGN_HANDOFF §7.2,
 * §7.4; docs/design/S-03/v2.1/spec.md): the glass card, the tagline and
 * the points at the four test widths, the accent words, the orbit rings,
 * the light sweep, touch sizes, the legal links, every login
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
  homeLinkText,
  openHydratedPage,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";

// A tall window, so the page never scrolls down and no scrollbar takes
// width from the layout.
const tallViewportHeight = 1600;

const testPassword = "invented-e2e-passphrase";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

// The glass card width at each test width (S-03 v2.1 spec.md §2): full
// width minus the 16px page padding on phones, at most 480px below
// 1024px, and from 1024px the .9fr column of the 1.1fr .9fr grid with its
// 56px gap (content up to 1180px, 40px padding).
const cardWidthCases = [
  { width: 375, cardWidth: 343 },
  { width: 768, cardWidth: 480 },
  { width: 1024, cardWidth: 399.6 },
  { width: 1440, cardWidth: 469.8 },
];

// Below 1024px the tagline and the points sit above the card.
const stackedIntroWidths = [375, 768];

// From 1024px the tagline and the points are the left column.
const columnIntroWidths = [1024, 1440];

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
  test(`test_auth_card_width_at_${width}px_follows_the_design_grid`, async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, width);

    const cardBox = await getBox(page, "[data-slot='card']");

    // The fr columns give parts of a pixel.
    expect(cardBox.width).toBeCloseTo(cardWidth, 0);
    await expectNoHorizontalScroll(page);
  });
}

for (const width of columnIntroWidths) {
  test(`test_tagline_and_points_sit_left_of_the_card_at_${width}px`, async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, width);

    const cardBox = await getBox(page, "[data-slot='card']");
    const taglineBox = await getBox(page, "[data-slot='auth-tagline']");
    const pointsBox = await getBox(page, "[data-slot='auth-points']");

    // The left column of the grid, outside the card (spec.md §2).
    for (const introPartBox of [taglineBox, pointsBox]) {
      expect(introPartBox.x + introPartBox.width).toBeLessThanOrEqual(cardBox.x);
    }
    expect(taglineBox.y + taglineBox.height).toBeLessThanOrEqual(pointsBox.y);
  });
}

for (const width of stackedIntroWidths) {
  test(`test_tagline_and_points_sit_above_the_card_at_${width}px`, async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, width);

    const cardBox = await getBox(page, "[data-slot='card']");
    const pointsBox = await getBox(page, "[data-slot='auth-points']");

    // One column: the tagline and the points first, then the card.
    expect(pointsBox.y + pointsBox.height).toBeLessThanOrEqual(cardBox.y);
    expect(pointsBox.x).toBeCloseTo(cardBox.x, 0);
  });
}

test("test_points_share_one_wrapping_row_at_768px", async ({ page }) => {
  await openLoginPageAtWidth(page, 768);

  const pointsList = page.locator("[data-slot='auth-points']");
  const pointTops = await pointsList
    .locator("> li")
    .evaluateAll((pointItems) =>
      pointItems.map((pointItem) =>
        Math.round(pointItem.getBoundingClientRect().y),
      ),
    );

  // Below 1024px the points wrap in one row (spec.md §2): the first two
  // fit next to each other in the 480px column.
  await expect(pointsList).toHaveCSS("display", "flex");
  await expect(pointsList).toHaveCSS("flex-wrap", "wrap");
  expect(pointTops).toHaveLength(3);
  expect(pointTops[1]).toBe(pointTops[0]);
});

test("test_orbit_rings_are_hidden_at_375px", async ({ page }) => {
  await openLoginPageAtWidth(page, 375);

  const orbitRings = page.locator("[data-slot='orbit-rings']");

  await expect(orbitRings).toHaveCount(1);
  await expect(orbitRings).toBeHidden();
});

test("test_orbit_rings_are_shown_at_768px", async ({ page }) => {
  await openLoginPageAtWidth(page, 768);

  const orbitRings = page.locator("[data-slot='orbit-rings']");

  // Five rings from 768px, decoration only (spec.md §2).
  await expect(orbitRings).toBeVisible();
  await expect(orbitRings.locator("circle")).toHaveCount(5);
});

test("test_point_numbers_are_11px_mono_and_texts_14px_at_375px", async ({
  page,
}) => {
  await openLoginPageAtWidth(page, 375);

  const pointParts = page.locator("[data-slot='auth-points'] > li > span");
  const pointLooks = await pointParts.evaluateAll((pointSpans) => {
    // A probe with the class font-mono gives the Geist Mono family as the
    // browser writes it.
    const probeElement = document.createElement("span");
    probeElement.className = "font-mono";
    document.body.append(probeElement);
    const monoFontFamily = getComputedStyle(probeElement).fontFamily;
    probeElement.remove();
    return pointSpans.map((pointSpan) => ({
      fontSize: getComputedStyle(pointSpan).fontSize,
      isMono: getComputedStyle(pointSpan).fontFamily === monoFontFamily,
    }));
  });

  // Numbers in Geist Mono 11px, texts 14px (spec.md §2, design.html).
  const numberLook = { fontSize: "11px", isMono: true };
  const textLook = { fontSize: "14px", isMono: false };
  expect(pointLooks).toEqual([
    numberLook,
    textLook,
    numberLook,
    textLook,
    numberLook,
    textLook,
  ]);
  await expect(pointParts.first()).toHaveText("01");
});

// The tagline is text-display: in Bengali 32/52px below 768px and 46/74px
// from 768px, so its line height is at least 1.6 (DESIGN_HANDOFF §5).
for (const [width, fontSize] of [
  [375, 32],
  [1440, 46],
] as const) {
  test(`test_bengali_tagline_line_height_is_at_least_1_6_at_${width}px`, async ({
    page,
  }) => {
    await setLocaleCookie(page, "bn");
    await openLoginPageAtWidth(page, width);

    const taglineSizes = await page
      .locator("[data-slot='auth-tagline']")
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

// The accent words of DESIGN_HANDOFF §7.2 and §7.4: the last word of the
// title and the text after the comma of the tagline.
const accentWordCases = [
  {
    locale: "en",
    titleText: "Log in",
    titleAccentText: "in",
    taglineAccentText: "in Bengali.",
  },
  {
    locale: "bn",
    titleText: "লগইন করুন",
    titleAccentText: "করুন",
    taglineAccentText: "বাংলায়।",
  },
] as const;

for (const {
  locale,
  titleText,
  titleAccentText,
  taglineAccentText,
} of accentWordCases) {
  test(`test_title_and_tagline_accent_words_are_italic_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoginPageAtWidth(page, 1440);

    const titleAccent = page.locator("h1 em");
    const taglineAccent = page.locator("[data-slot='auth-tagline'] em");

    // The title stays one text for screen readers.
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(titleText);
    await expect(titleAccent).toHaveText(titleAccentText);
    await expect(taglineAccent).toHaveText(taglineAccentText);
    await expect(titleAccent).toHaveCSS("font-style", "italic");
    await expect(taglineAccent).toHaveCSS("font-style", "italic");
  });
}

test("test_legal_links_are_centred_on_the_page_under_the_card", async ({
  page,
}) => {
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
  // Centred under the whole grid, not under the card (design.html).
  expect(Math.abs(linksCentre - 1440 / 2)).toBeLessThanOrEqual(1);
  expect(lastBox.y).toBeGreaterThan(cardBox.y + cardBox.height);
});

test("test_legal_links_are_german_caption_links_without_underline", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const subtleForegroundColour = await getTokenColour(
    page,
    "--subtle-foreground",
  );

  const legalLinkLooks = await page
    .getByRole("navigation", { name: "Legal pages" })
    .getByRole("link")
    .evaluateAll((legalLinks) =>
      legalLinks.map((legalLink) => {
        const legalLinkStyle = getComputedStyle(legalLink);
        return {
          lang: legalLink.getAttribute("lang"),
          fontSize: legalLinkStyle.fontSize,
          colour: legalLinkStyle.color,
          textDecorationLine: legalLinkStyle.textDecorationLine,
        };
      }),
    );

  // 12px --subtle-foreground, underlined only on hover, German in both UI
  // languages (spec.md §2).
  expect(legalLinkLooks).toEqual(
    Array(3).fill({
      lang: "de",
      fontSize: "12px",
      colour: subtleForegroundColour,
      textDecorationLine: "none",
    }),
  );
});

test("test_auth_card_uses_the_glass_fill_in_light_and_dark_theme", async ({
  page,
}) => {
  const cardFills: string[] = [];
  const glassColours: string[] = [];

  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await openHydratedPage(page, "/login");
    cardFills.push(
      await page
        .locator("[data-slot='card']")
        .evaluate((card) => getComputedStyle(card).backgroundColor),
    );
    glassColours.push(await getTokenColour(page, "--glass"));
  }

  // The glass card of spec.md §2 in both themes.
  expect(cardFills).toEqual(glassColours);
  expect(glassColours[0]).not.toBe(glassColours[1]);
});

for (const locale of endToEndLocales) {
  test(`test_auth_card_has_no_cut_text_at_375px_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openLoginPageAtWidth(page, 375);

    // The card clips what does not fit, so a page scroll check alone would
    // pass with cut text.
    const cardWidths = await page
      .locator("[data-slot='card']")
      .evaluate((card) => ({
        scrollWidth: card.scrollWidth,
        clientWidth: card.clientWidth,
      }));

    expect(cardWidths.scrollWidth).toBeLessThanOrEqual(cardWidths.clientWidth);
  });
}

test("test_forgot_and_register_links_share_the_first_row_at_1440px", async ({
  page,
}) => {
  await openLoginPageAtWidth(page, 1440);

  const helpLinkTops = [];
  for (const helpLinkName of [
    "Forgot password?",
    "Create an account",
    "Confirm your email with a code",
  ]) {
    const helpLinkBox = await page
      .getByRole("link", { name: helpLinkName })
      .boundingBox();
    expect(helpLinkBox, helpLinkName).not.toBeNull();
    helpLinkTops.push(
      Math.round((helpLinkBox as NonNullable<typeof helpLinkBox>).y),
    );
  }

  // Row 1: forgot password and the register prompt; row 2: the email
  // code link (spec.md §2).
  expect(helpLinkTops[1]).toBe(helpLinkTops[0]);
  expect(helpLinkTops[2]).toBeGreaterThan(helpLinkTops[0]);
});

test("test_show_password_button_is_32px_with_a_mouse", async ({ page }) => {
  await openHydratedPage(page, "/login");

  const showPasswordBox = await page
    .getByRole("button", { name: "Show password" })
    .boundingBox();

  expect(showPasswordBox).not.toBeNull();
  const box = showPasswordBox as NonNullable<typeof showPasswordBox>;
  expect([box.width, box.height]).toEqual([32, 32]);
});

test("test_submit_button_light_sweep_runs_once", async ({ page }) => {
  await openHydratedPage(page, "/login");

  const sweepAnimation = await page
    .locator("button[type='submit']")
    .evaluate((submitButton) => {
      const sweepStyle = getComputedStyle(submitButton, "::after");
      return {
        name: sweepStyle.animationName,
        iterationCount: sweepStyle.animationIterationCount,
      };
    });

  // One sweep, so the loop ends before 5 s (DESIGN_HANDOFF §5).
  expect(sweepAnimation).toEqual({
    name: "button-sweep",
    iterationCount: "1",
  });
});

test("test_reduced_motion_stops_the_submit_light_sweep", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");

  const sweepAnimationName = await page
    .locator("button[type='submit']")
    .evaluate(
      (submitButton) =>
        getComputedStyle(submitButton, "::after").animationName,
    );

  expect(sweepAnimationName).toBe("none");
});

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_help_and_legal_links_are_44px_high_in_touch_mode", async ({
    page,
  }) => {
    await openLoginPageAtWidth(page, 375);

    const linkSizes = [];
    for (const linkName of [
      "Forgot password?",
      "Create an account",
      "Confirm your email with a code",
      "Impressum",
      "Datenschutz",
      "AGB",
    ]) {
      const linkBox = await page.getByRole("link", { name: linkName }).boundingBox();
      expect(linkBox, linkName).not.toBeNull();
      const box = linkBox as NonNullable<typeof linkBox>;
      linkSizes.push({
        linkName,
        isTallEnough: Math.round(box.height) >= 44,
        isWideEnough: Math.round(box.width) >= 44,
      });
    }

    // At least 44 × 44px on touch screens (DESIGN_HANDOFF §5).
    expect(linkSizes).toEqual(
      linkSizes.map(({ linkName }) => ({
        linkName,
        isTallEnough: true,
        isWideEnough: true,
      })),
    );
  });

  test("test_show_password_button_is_44px_in_touch_mode", async ({ page }) => {
    await openLoginPageAtWidth(page, 375);

    const showPasswordBox = await page
      .getByRole("button", { name: "Show password" })
      .boundingBox();

    expect(showPasswordBox).not.toBeNull();
    const box = showPasswordBox as NonNullable<typeof showPasswordBox>;
    expect([box.width, box.height]).toEqual([44, 44]);
  });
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

for (const alertState of alertStates.filter((state) => state !== "wrong_login")) {
  test(`test_${alertState}_alert_is_a_focused_status`, async ({ page }) => {
    await showAlertState(page, alertState);

    // A focused info or success alert is a status (MEMORY D-316 Q1).
    const reasonAlert = page.locator("[data-slot='alert']");
    await expect(reasonAlert).toHaveAttribute("role", "status");
    await expect(reasonAlert).toHaveAttribute("tabindex", "-1");
    await expect(reasonAlert).toBeFocused();
  });
}

test("test_wrong_login_alert_has_alert_role_and_never_takes_focus", async ({
  page,
}) => {
  await showAlertState(page, "wrong_login");

  // The error alert cannot take the focus (MEMORY D-312 P2, D-316 Q2).
  const loginErrorAlert = page.locator("[data-slot='alert']");
  await expect(loginErrorAlert).toHaveAttribute("role", "alert");
  await expect(loginErrorAlert).not.toHaveAttribute("tabindex");
  await expect(page.locator("button[type='submit']")).toBeFocused();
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

// test_tab_order_starts_at_home_link_then_header_and_login_fields in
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
    homeLinkText,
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
