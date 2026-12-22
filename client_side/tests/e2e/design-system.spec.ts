/**
 * E2E tests of the design system in the browser: colours, radius and
 * focus halo of Design System v2.1 (docs/design/design-system/v2.1/
 * spec.md §5.1, §5.4, §5.6), the v2.1 type scale and fonts (§5.3)
 * (UI_DESIGN §3–§5, §9,
 * §12, §13; TASKS T-428): the token colours, focus rings, icons, type
 * sizes, buttons, inputs, checkbox, error alert, profile cards, the
 * language menu, the app name and the touch sizes, on real pages with
 * mocked services. The plain link look and the 44px header controls stay
 * in login-page.spec.ts, register-page.spec.ts and site-header.spec.ts.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import type { Locator, Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import { apiBaseUrl, mockGetOwnAccount } from "@/tests/e2e/support/mock-api";
import { fulfillJson } from "@/tests/e2e/support/mock-http";
import {
  mockSupabaseMfa,
  mockSupabasePasswordLoginRefusal,
  mockUserEmail,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  tallViewportHeight,
} from "@/tests/e2e/support/page-helpers";

// Colours as the browser reports them (Design System v2.1 spec.md §5.1,
// §5.6). They are fixed
// values, so a changed token fails the test.
const backgroundColour = "rgb(245, 246, 250)"; // --background #F5F6FA
const foregroundColour = "rgb(11, 18, 32)"; // --foreground #0B1220
const ringColour = "rgb(67, 56, 202)"; // --ring and --primary #4338CA
// The primary button gradient from --primary-highlight #3730A3 to
// --primary #4338CA (spec.md §3.4).
const primaryGradient =
  /^linear-gradient\(.*rgb\(55, 48, 163\).*rgb\(67, 56, 202\).*\)$/;
const destructiveColour = "rgb(180, 35, 24)"; // --destructive #B42318
// The 4px --focus-halo #CECCEF around a focused input: the last layer of
// the box-shadow list that Tailwind writes.
const focusHaloShadow = /, rgb\(206, 204, 239\) 0px 0px 0px 4px$/;
// Folder of the client app, so a test can compare a served file with the
// file in the repository.
const clientSideFolder = path.resolve(__dirname, "../..");

// A Bengali button text that is too long for one line at 375px.
const longBengaliButtonText =
  "আপনার অ্যাকাউন্টে নিরাপদে লগইন করুন এবং আপনার সব সরকারি চিঠি দেখুন";

/**
 * Open /profile as the invented, logged-in user with a mocked session
 * and a mocked `GET /api/v1/me`, and wait for the card titles.
 *
 * @param page - The Playwright page.
 * @param width - The window width in CSS pixels.
 */
async function openLoggedInProfile(page: Page, width: number): Promise<void> {
  await startLoggedIn(page);
  await mockGetOwnAccount(page);
  // The security card reads the 2FA state (MEMORY D-292).
  await mockSupabaseMfa(page);
  await openPageAtWidth(page, "/profile", width);
  await expect(page.getByRole("heading", { level: 2 }).first()).toBeVisible();
}

/**
 * Press the mouse button on the login submit button and keep it down.
 *
 * @param page - The Playwright page.
 * @returns The pressed button.
 */
async function pressLoginButtonDown(page: Page): Promise<Locator> {
  const loginButton = page.locator("button[type='submit']");
  const buttonBox = await loginButton.boundingBox();
  expect(buttonBox).not.toBeNull();
  const box = buttonBox as NonNullable<typeof buttonBox>;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  const isPressed = await loginButton.evaluate((button) =>
    button.matches(":active"),
  );
  expect(isPressed).toBe(true);
  return loginButton;
}

/**
 * Check the 2px --ring outline with 2px offset on a focused element
 * (UI_DESIGN §12).
 *
 * @param element - The element that should have the focus.
 */
async function expectFocusRingWithOffset(element: Locator): Promise<void> {
  await expect(element).toBeFocused();
  await expect(element).toHaveCSS("outline-style", "solid");
  await expect(element).toHaveCSS("outline-width", "2px");
  await expect(element).toHaveCSS("outline-color", ringColour);
  await expect(element).toHaveCSS("outline-offset", "2px");
}

test("test_page_uses_background_and_foreground_token_colours", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");

  const body = page.locator("body");

  await expect(body).toHaveCSS("background-color", backgroundColour);
  await expect(body).toHaveCSS("color", foregroundColour);
});

test("test_button_and_link_show_2px_ring_with_2px_offset_on_keyboard_focus", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  await page.getByLabel("Password", { exact: true }).focus();

  // Password field, then "Show password", then "Log in", then the first
  // help link (site-header.spec.ts checks this tab order).
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expectFocusRingWithOffset(page.getByRole("button", { name: "Log in" }));
  await page.keyboard.press("Tab");

  await expectFocusRingWithOffset(
    page.getByRole("link", { name: "Forgot password?" }),
  );
});

test("test_favicon_and_app_icons_serve_the_logo_files", async ({ page }) => {
  await openHydratedPage(page, "/login");

  const iconLinks = await page.evaluate(() =>
    Array.from(
      document.querySelectorAll(
        "link[rel='icon'], link[rel='apple-touch-icon']",
      ),
    ).map((iconLink) => ({
      rel: iconLink.getAttribute("rel"),
      type: iconLink.getAttribute("type"),
      href: iconLink.getAttribute("href") ?? "",
    })),
  );

  // The SVG favicon, the ICO favicon and the Apple touch icon of logo
  // v1.0 (TASKS T-438), each served unchanged from its file in app/.
  const iconLinkKinds = iconLinks
    .map(({ rel, type }) => `${rel} ${type}`)
    .sort();
  expect(iconLinkKinds).toEqual([
    "apple-touch-icon image/png",
    "icon image/svg+xml",
    "icon image/x-icon",
  ]);
  const appFileByPathname: Record<string, string> = {
    "/icon.svg": "app/icon.svg",
    "/favicon.ico": "app/favicon.ico",
    "/apple-icon.png": "app/apple-icon.png",
  };
  for (const { href } of iconLinks) {
    const iconResponse = await page.request.get(href);
    expect(iconResponse.status(), href).toBe(200);
    const appFile = appFileByPathname[new URL(href, page.url()).pathname];
    expect(appFile, href).toBeDefined();
    const appFileBytes = readFileSync(path.join(clientSideFolder, appFile));
    expect((await iconResponse.body()).equals(appFileBytes), href).toBe(true);
  }

  // Every manifest icon is served from its file in public/.
  const manifestHref =
    (await page.locator("link[rel='manifest']").getAttribute("href")) ?? "";
  const manifestResponse = await page.request.get(manifestHref);
  expect(manifestResponse.status()).toBe(200);
  const manifestIcons: { src: string }[] =
    (await manifestResponse.json()).icons ?? [];
  expect(manifestIcons).toHaveLength(3);
  for (const { src } of manifestIcons) {
    const iconResponse = await page.request.get(src);
    expect(iconResponse.status(), src).toBe(200);
    expect(iconResponse.headers()["content-type"], src).toBe("image/png");
    const publicFileBytes = readFileSync(
      path.join(clientSideFolder, "public", src),
    );
    expect((await iconResponse.body()).equals(publicFileBytes), src).toBe(true);
  }
});

test("test_h1_is_32px_on_phone_and_40px_from_768px", async ({ page }) => {
  await openPageAtWidth(page, "/login", 375);
  const heading = page.locator("h1");

  // spec.md §5.3: Instrument Serif 400, 32/36px, then 40/44px.
  await expect(heading).toHaveCSS("font-size", "32px");
  await expect(heading).toHaveCSS("line-height", "36px");
  await expect(heading).toHaveCSS("font-weight", "400");
  await page.setViewportSize({ width: 768, height: tallViewportHeight });

  await expect(heading).toHaveCSS("font-size", "40px");
  await expect(heading).toHaveCSS("line-height", "44px");
});

test("test_h2_is_22px_on_phone_and_26px_from_768px", async ({ page }) => {
  await openLoggedInProfile(page, 375);
  const heading = page.getByRole("heading", { level: 2 }).first();

  // spec.md §5.3: 22/26px, then 26/30px.
  await expect(heading).toHaveCSS("font-size", "22px");
  await expect(heading).toHaveCSS("line-height", "26px");
  await page.setViewportSize({ width: 768, height: tallViewportHeight });

  await expect(heading).toHaveCSS("font-size", "26px");
  await expect(heading).toHaveCSS("line-height", "30px");
});

for (const width of [375, 768]) {
  test(`test_h3_token_is_16px_with_22px_line_height_at_${width}px`, async ({
    page,
  }) => {
    await openPageAtWidth(page, "/login", width);

    // No page uses text-h3 yet, so a probe element reads the h3 tokens of
    // app/globals.css and is removed again.
    const headingThreeSize = await page.evaluate(() => {
      const probeElement = document.createElement("div");
      probeElement.style.fontSize = "var(--type-h3-size)";
      probeElement.style.lineHeight = "var(--type-h3-line-height)";
      document.body.append(probeElement);
      const probeStyle = getComputedStyle(probeElement);
      const size = {
        fontSize: probeStyle.fontSize,
        lineHeight: probeStyle.lineHeight,
      };
      probeElement.remove();
      return size;
    });

    expect(headingThreeSize).toEqual({ fontSize: "16px", lineHeight: "22px" });
  });
}

for (const { pageName, path } of [
  { pageName: "login", path: "/login" },
  { pageName: "register", path: "/register" },
]) {
  test(`test_bengali_${pageName}_title_is_not_cut_at_375px`, async ({
    page,
  }) => {
    await setLocaleCookie(page, "bn");

    await openPageAtWidth(page, path, 375);

    // One full 42px line of the Bengali phone h1 (26/42px, spec.md §5.3,
    // MEMORY D-297 Q3), with nothing cut on any side (DESIGN_HANDOFF
    // §3.6: Bengali vowel signs need the line height).
    const heading = page.locator("h1");
    const headingBox = await heading.boundingBox();
    expect(Math.round(headingBox?.height ?? 0)).toBe(42);
    await expect(heading).toHaveCSS("line-height", "42px");
    // Below, the text itself is measured: the empty padding of the accent
    // word may reach out of the title (MEMORY D-324).
    const headingOverflow = await heading.evaluate((headingElement) => {
      const textRange = document.createRange();
      const textBottoms: number[] = [];
      const textWalker = document.createTreeWalker(
        headingElement,
        NodeFilter.SHOW_TEXT,
      );
      while (textWalker.nextNode()) {
        textRange.selectNodeContents(textWalker.currentNode);
        textBottoms.push(textRange.getBoundingClientRect().bottom);
      }
      return {
        isCutSideways: headingElement.scrollWidth > headingElement.clientWidth,
        isCutBelow:
          Math.max(...textBottoms) >
          headingElement.getBoundingClientRect().bottom + 0.5,
      };
    });
    expect(headingOverflow).toEqual({ isCutSideways: false, isCutBelow: false });
  });
}

test("test_auth_main_button_is_44px_high_with_10px_corners_and_15px_text", async ({
  page,
}) => {
  await openPageAtWidth(page, "/login", 1440);

  const loginButton = page.locator("button[type='submit']");

  // Size lg, the full-width main button on auth pages (spec.md §3.5), with
  // the 15px weight 400 button text (spec.md §5.3).
  const buttonBox = await loginButton.boundingBox();
  expect(buttonBox?.height).toBe(44);
  await expect(loginButton).toHaveCSS("border-top-left-radius", "10px");
  await expect(loginButton).toHaveCSS("font-size", "15px");
  await expect(loginButton).toHaveCSS("font-weight", "400");
});

test("test_default_button_is_36px_high_with_15px_text", async ({ page }) => {
  await openLoggedInProfile(page, 1440);

  const editButton = page.getByRole("button", { name: "Edit personal data" });

  // Size default (spec.md §3.4 "Sizes", §5.3).
  const buttonBox = await editButton.boundingBox();
  expect(buttonBox?.height).toBe(36);
  await expect(editButton).toHaveCSS("font-size", "15px");
});

test("test_show_password_button_is_32px_and_centred_in_the_field", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");

  const passwordField = page.getByLabel("Password", { exact: true });
  const showButton = page.getByRole("button", { name: "Show password" });

  // S-03 v2.1 spec.md §2: 32 × 32px with a mouse; the button stays in the
  // middle of the 40px field.
  const fieldBox = await passwordField.boundingBox();
  const buttonBox = await showButton.boundingBox();
  expect([buttonBox?.width, buttonBox?.height]).toEqual([32, 32]);
  const fieldMiddle = (fieldBox?.y ?? 0) + (fieldBox?.height ?? 0) / 2;
  const buttonMiddle = (buttonBox?.y ?? 0) + (buttonBox?.height ?? 0) / 2;
  expect(buttonMiddle).toBeCloseTo(fieldMiddle, 1);
});

test("test_bengali_button_text_wraps_without_cut_at_375px", async ({
  page,
}) => {
  // The moving light of the button (btn-sweep) would count as cut content.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await setLocaleCookie(page, "bn");
  await openPageAtWidth(page, "/login", 375);
  const loginButton = page.locator("button[type='submit']");

  // No real Bengali button is long enough to wrap (probe in T-428), so the
  // test puts a long text into the real login button.
  await loginButton.evaluate((button, longText) => {
    const textWalker = document.createTreeWalker(button, NodeFilter.SHOW_TEXT);
    const firstTextNode = textWalker.nextNode();
    if (firstTextNode !== null) {
      firstTextNode.textContent = longText;
    }
  }, longBengaliButtonText);

  // The text wraps to more lines inside the button and is never cut
  // (DESIGN_HANDOFF §3.6).
  await expect(loginButton).toContainText(longBengaliButtonText);
  const buttonBox = await loginButton.boundingBox();
  expect(buttonBox?.height ?? 0).toBeGreaterThan(44);
  const isTextCut = await loginButton.evaluate(
    (button) => button.scrollWidth > button.clientWidth,
  );
  expect(isTextCut).toBe(false);
  await expectNoHorizontalScroll(page);
});

test("test_primary_button_shows_gradient_and_turns_flat_while_pressed", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  await expect(page.locator("button[type='submit']")).toHaveCSS(
    "background-image",
    primaryGradient,
  );

  const loginButton = await pressLoginButtonDown(page);

  // Pressed: flat --primary without the gradient (spec.md §3.4).
  await expect(loginButton).toHaveCSS("background-image", "none");
  await expect(loginButton).toHaveCSS("background-color", ringColour);
  await page.mouse.up();
});

test("test_hovered_primary_button_lifts_1px_when_motion_is_allowed", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openHydratedPage(page, "/login");
  const loginButton = page.locator("button[type='submit']");
  const restingTop = (await loginButton.boundingBox())?.y ?? 0;

  await loginButton.hover();

  // Hover lift 1px (spec.md §3.2).
  await expect
    .poll(async () => ((await loginButton.boundingBox())?.y ?? 0) - restingTop)
    .toBe(-1);
});

test("test_hovered_primary_button_does_not_lift_with_reduced_motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");
  const loginButton = page.locator("button[type='submit']");
  const restingTop = (await loginButton.boundingBox())?.y ?? 0;

  await loginButton.hover();
  await expect
    .poll(() => loginButton.evaluate((button) => button.matches(":hover")))
    .toBe(true);

  // No motion at all with "reduce motion" (DESIGN_HANDOFF §5).
  const hoveredTop = (await loginButton.boundingBox())?.y ?? 0;
  expect(hoveredTop - restingTop).toBe(0);
});

test("test_pressed_button_shrinks_when_motion_is_allowed", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openHydratedPage(page, "/login");

  const loginButton = await pressLoginButtonDown(page);

  await expect(loginButton).toHaveCSS("scale", "0.98");
  await page.mouse.up();
});

test("test_pressed_button_does_not_shrink_with_reduced_motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");

  const loginButton = await pressLoginButtonDown(page);

  // motion-reduce:active:scale-100 in button.tsx (UI_DESIGN §13).
  await expect(loginButton).toHaveCSS("scale", "1");
  await page.mouse.up();
});

test("test_focused_input_shows_1px_accent_border_and_4px_halo", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const emailInput = page.locator("#login-email");

  // The email field gets the focus by keyboard (Shift+Tab from the
  // password field), so :focus-visible applies; the test no longer
  // depends on how many header controls come first (TASKS T-437).
  await page.locator("#login-password").focus();
  await page.keyboard.press("Shift+Tab");

  // Inputs show a 1px --accent-text border (#4338CA, the same value as
  // --ring) and the halo instead of the outline (design.html `.inp.focus`,
  // MEMORY D-247).
  await expect(emailInput).toBeFocused();
  await expect(emailInput).toHaveCSS("border-top-width", "1px");
  await expect(emailInput).toHaveCSS("border-top-color", ringColour);
  await expect(emailInput).toHaveCSS("box-shadow", focusHaloShadow);
  await expect(emailInput).toHaveCSS("outline-style", "none");
});

test("test_invalid_input_with_focus_shows_2px_red_border_and_focus_halo", async ({
  page,
}) => {
  // The 4px halo of --destructive at 14 %, as the browser writes a
  // color-mix() with transparent (design.html `.inp.err`).
  const destructiveHaloShadow =
    /(rgba\(180, 35, 24, 0\.14\)|color\(srgb [\d.]+ [\d.]+ [\d.]+ \/ 0\.14\)) 0px 0px 0px 4px$/;
  // With focus: a 1px inner --destructive ring on the 1px border (2px in
  // all) and the normal 4px --focus-halo (design.html `.inp.err.focus`).
  const focusedErrorShadow =
    /rgb\(180, 35, 24\) 0px 0px 0px 1px inset, rgb\(206, 204, 239\) 0px 0px 0px 4px$/;
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Log in" }).click();
  const emailInput = page.locator("#login-email");
  await expect(emailInput).toHaveAttribute("aria-invalid", "true");
  await expect(emailInput).not.toBeFocused();
  await expect(emailInput).toHaveCSS("border-top-width", "1px");
  await expect(emailInput).toHaveCSS("border-top-color", destructiveColour);
  await expect(emailInput).toHaveCSS("box-shadow", destructiveHaloShadow);

  // The error summary link moves the focus to the field.
  await page
    .getByRole("alert")
    .getByRole("link", { name: /^Email: / })
    .press("Enter");

  await expect(emailInput).toBeFocused();
  // The focus comes from the summary link; it must still be :focus-visible.
  const isFocusVisible = await emailInput.evaluate((element) =>
    element.matches(":focus-visible"),
  );
  expect(isFocusVisible).toBe(true);
  // Design System v2.2 spec.md §3.6 item 6: the colour still says "error",
  // the halo says "focus".
  await expect(emailInput).toHaveCSS("border-top-width", "1px");
  await expect(emailInput).toHaveCSS("border-top-color", destructiveColour);
  await expect(emailInput).toHaveCSS("box-shadow", focusedErrorShadow);
});

test("test_resend_countdown_button_text_stays_subtle_foreground", async ({
  page,
}) => {
  // The backend takes the resend request (202), so the countdown starts.
  await page.route(
    (url) => url.href === `${apiBaseUrl}/api/v1/registrations/verification-code`,
    async (route) => {
      await fulfillJson(route, 202, {});
    },
  );
  await openHydratedPage(page, "/verify-code");
  await page.getByLabel("Email", { exact: true }).fill("rahim@example.com");

  await page.getByRole("button", { name: "Send code again" }).click();

  // S-05 v1.1 spec.md §2: the waiting button keeps --subtle-foreground
  // #5B6478 on --muted, not the --disabled-foreground of Design System
  // v2.2 (MEMORY D-305 Q9).
  const countdownButton = page.getByRole("button", {
    name: /^Send code again \(\d+ s\)$/,
  });
  await expect(countdownButton).toBeDisabled();
  await expect(countdownButton).toHaveCSS("color", "rgb(91, 100, 120)");
});

test("test_checkbox_has_6px_corners_and_2px_red_border_on_error", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const checkbox = page.locator("#registration-disclaimer-accepted");
  await expect(checkbox).toHaveCSS("border-top-left-radius", "6px");

  await page.locator("button[type='submit']").click();

  await expect(checkbox).toHaveAttribute("aria-invalid", "true");
  await expect(checkbox).toHaveCSS("border-top-width", "2px");
  await expect(checkbox).toHaveCSS("border-top-color", destructiveColour);
});

test("test_input_text_is_16px_on_phones_and_14px_light_from_768px", async ({
  page,
}) => {
  const emailInput = page.locator("#login-email");
  await page.setViewportSize({ width: 375, height: 800 });
  await openHydratedPage(page, "/login");

  // 16px below 768px, so phones do not zoom in on focus.
  await expect(emailInput).toHaveCSS("font-size", "16px");

  await page.setViewportSize({ width: 1440, height: 900 });

  // design.html `.inp`: 14px light text with tabular numbers.
  await expect(emailInput).toHaveCSS("font-size", "14px");
  await expect(emailInput).toHaveCSS("font-weight", "300");
  await expect(emailInput).toHaveCSS("font-variant-numeric", "tabular-nums");
});

test("test_hovered_input_border_turns_muted_foreground", async ({ page }) => {
  await openHydratedPage(page, "/login");
  const emailInput = page.locator("#login-email");

  await emailInput.hover();

  // design.html `.inp.hover`: --muted-foreground #4A5368.
  await expect(emailInput).toHaveCSS("border-top-color", "rgb(74, 83, 104)");
});

test("test_label_is_13px_muted_with_21px_line_in_bengali", async ({ page }) => {
  await setLocaleCookie(page, "bn");
  await openHydratedPage(page, "/login");
  const emailLabel = page.locator("label[for='login-email']");

  // design.html `.lab`: 13px at weight 400 in --muted-foreground #4A5368;
  // Bengali keeps the 21px token line, at least 1.6 (DESIGN_HANDOFF §5).
  await expect(emailLabel).toHaveCSS("font-size", "13px");
  await expect(emailLabel).toHaveCSS("line-height", "21px");
  await expect(emailLabel).toHaveCSS("font-weight", "400");
  await expect(emailLabel).toHaveCSS("color", "rgb(74, 83, 104)");
});

test("test_checked_checkbox_shows_gradient_with_primary_border", async ({
  page,
}) => {
  await openHydratedPage(page, "/register");
  const checkbox = page.locator("#registration-disclaimer-accepted");

  await checkbox.click();

  // design.html `.cb.on`: the primary gradient with a --primary border.
  await expect(checkbox).toHaveAttribute("aria-checked", "true");
  await expect(checkbox).toHaveCSS("background-image", primaryGradient);
  await expect(checkbox).toHaveCSS("border-top-color", ringColour);
});

/**
 * Send a wrong password on /login, so the login error alert shows.
 *
 * @param page - The Playwright page.
 * @returns The login error alert.
 */
async function showLoginErrorAlert(page: Page): Promise<Locator> {
  await mockSupabasePasswordLoginRefusal(page, 400);
  await openHydratedPage(page, "/login");
  await page.locator("#login-email").fill(mockUserEmail);
  await page.locator("#login-password").fill("invented-e2e-passphrase");

  await page.locator("button[type='submit']").click();

  const loginErrorAlert = page
    .locator("[data-slot='alert']")
    .filter({ has: page.locator("[data-slot='alert-description']") });
  await expect(loginErrorAlert).toBeVisible();
  return loginErrorAlert;
}

/**
 * Expect every text line of an alert (title, text, list items and links)
 * to be at least 1.6 times its font size (DESIGN_HANDOFF §5, Bengali).
 *
 * @param alertElement - The alert.
 */
async function expectLineHeightsAtLeast16(alertElement: Locator): Promise<void> {
  const lineHeightRatios = await alertElement.evaluate((element) =>
    Array.from(
      element.querySelectorAll(
        "[data-slot='alert-title'], [data-slot='alert-description'], li, a",
      ),
    ).map((textElement) => {
      const textStyle = getComputedStyle(textElement);
      return parseFloat(textStyle.lineHeight) / parseFloat(textStyle.fontSize);
    }),
  );
  expect(lineHeightRatios.length).toBeGreaterThan(0);
  for (const lineHeightRatio of lineHeightRatios) {
    expect(lineHeightRatio).toBeGreaterThanOrEqual(1.6);
  }
}

test("test_login_error_alert_has_tinted_fill_ring_and_muted_text", async ({
  page,
}) => {
  const loginErrorAlert = await showLoginErrorAlert(page);

  // design.html `.alert`: 10px corners, no border, the red 10 % fill and a
  // 1px inner ring at 28 %; a 13px title at 500 in red, muted text.
  await expect(loginErrorAlert).toHaveCSS("border-top-left-radius", "10px");
  await expect(loginErrorAlert).toHaveCSS("border-top-width", "0px");
  await expect(loginErrorAlert).toHaveCSS("color", destructiveColour);
  await expect(loginErrorAlert).toHaveCSS("background-color", /\/ 0\.1\)$/);
  await expect(loginErrorAlert).toHaveCSS(
    "box-shadow",
    /\/ 0\.28\) 0px 0px 0px 1px inset$/,
  );
  const alertTitle = loginErrorAlert.locator("[data-slot='alert-title']");
  await expect(alertTitle).toHaveCSS("font-size", "13px");
  await expect(alertTitle).toHaveCSS("font-weight", "500");
  await expect(alertTitle).toHaveCSS("color", destructiveColour);
  await expect(
    loginErrorAlert.locator("[data-slot='alert-description']"),
  ).toHaveCSS("color", "rgb(74, 83, 104)"); // --muted-foreground #4A5368
});

test("test_bengali_alert_and_error_summary_lines_are_at_least_1_6", async ({
  page,
}) => {
  await setLocaleCookie(page, "bn");

  const loginErrorAlert = await showLoginErrorAlert(page);
  await expectLineHeightsAtLeast16(loginErrorAlert);
  await page.locator("#login-email").fill("");
  await page.locator("#login-password").fill("");
  await page.locator("button[type='submit']").click();

  const errorSummary = page.locator("[data-slot='alert'][tabindex='-1']");
  await expect(errorSummary).toBeFocused();
  await expectLineHeightsAtLeast16(errorSummary);
});

test("test_error_summary_has_45_percent_ring_and_red_underlined_links", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");

  await page.locator("button[type='submit']").click();

  // design.html, error summary: no border, a 1px inner ring at 45 %; red
  // links underlined at 45 % with a 3px offset.
  const errorSummary = page.locator("[data-slot='alert'][tabindex='-1']");
  await expect(errorSummary).toBeFocused();
  await expect(errorSummary).toHaveCSS("border-top-width", "0px");
  await expect(errorSummary).toHaveCSS(
    "box-shadow",
    /\/ 0\.45\) 0px 0px 0px 1px inset$/,
  );
  const summaryLinks = errorSummary.getByRole("link");
  await expect(summaryLinks).toHaveCount(2);
  for (const summaryLink of await summaryLinks.all()) {
    await expect(summaryLink).toHaveCSS("color", destructiveColour);
    await expect(summaryLink).toHaveCSS("text-decoration-line", "underline");
    await expect(summaryLink).toHaveCSS("text-decoration-color", /\/ 0\.45\)$/);
    await expect(summaryLink).toHaveCSS("text-underline-offset", "3px");
  }
});

test("test_profile_sheet_is_one_glass_card_with_14px_corners", async ({ page }) => {
  await openLoggedInProfile(page, 1440);

  // One sheet instead of single cards (S-13 v2.3 spec.md §2). A section
  // brings its own padding, so the line between two goes edge to edge.
  const profileSheet = page.locator("[data-slot='card'][data-variant='glass']");
  await expect(profileSheet).toHaveCount(1);
  await expect(profileSheet).toHaveCSS("border-top-left-radius", "14px");
  await expect(profileSheet).toHaveCSS("padding", "0px");
  await expect(profileSheet).toHaveCSS("backdrop-filter", "blur(18px) saturate(1.4)");
  const firstSection = profileSheet.locator("section").first();
  await expect(firstSection).toHaveCSS("padding", "40px");
});

test("test_profile_card_texts_are_14px_with_20px_line_height", async ({
  page,
}) => {
  await openLoggedInProfile(page, 1440);

  // The text under the h2 of the personal data and the security card:
  // text-body, Geist 300 14/20px (spec.md §5.3).
  const cardTexts = page.locator("[data-slot='card'] h2 + p");

  await expect(cardTexts).toHaveCount(2);
  for (const cardText of await cardTexts.all()) {
    await expect(cardText).toHaveCSS("font-size", "14px");
    await expect(cardText).toHaveCSS("line-height", "20px");
    await expect(cardText).toHaveCSS("font-weight", "300");
  }
});

// Bengali sizes on the built profile page as [size, line height] in px
// (spec.md §5.3; MEMORY D-297 Q3): h1 in text-display, the first card h2
// and the body text under it.
for (const { width, headingOne, headingTwo } of [
  { width: 375, headingOne: [32, 52], headingTwo: [20, 32] },
  { width: 1440, headingOne: [46, 74], headingTwo: [22, 36] },
]) {
  test(`test_bengali_profile_type_has_line_height_of_1_6_at_${width}px`, async ({
    page,
  }) => {
    await setLocaleCookie(page, "bn");
    await openLoggedInProfile(page, width);

    const typeSizes = await page.evaluate(() => {
      const readSizeAndLineHeight = (selector: string) => {
        const element = document.querySelector(selector);
        const elementStyle = element ? getComputedStyle(element) : null;
        return [
          Number.parseFloat(elementStyle?.fontSize ?? ""),
          Number.parseFloat(elementStyle?.lineHeight ?? ""),
        ];
      };
      return {
        headingOne: readSizeAndLineHeight("h1"),
        headingTwo: readSizeAndLineHeight("[data-slot='card'] h2"),
        bodyText: readSizeAndLineHeight("[data-slot='card'] h2 + p"),
      };
    });

    expect(typeSizes).toEqual({ headingOne, headingTwo, bodyText: [14, 23] });
    // Bengali text never below line height 1.6 (DESIGN_HANDOFF §5).
    for (const [size, lineHeight] of Object.values(typeSizes)) {
      expect(lineHeight / size).toBeGreaterThanOrEqual(1.6);
    }
  });
}

/**
 * Read the font family of the first element that the locator finds, and
 * the font family of a probe element that uses only the given value, so
 * both come in the same form from the browser.
 *
 * @param locator - The element to read.
 * @param fontFamilyValue - A font-family value, for example
 *   "var(--font-instrument-serif)".
 * @returns Both font families as the browser computes them.
 */
async function readFontFamilies(
  locator: Locator,
  fontFamilyValue: string,
): Promise<{ elementFamily: string; expectedFamily: string }> {
  return locator.first().evaluate((element, probeFontFamily) => {
    const probeElement = document.createElement("span");
    probeElement.style.fontFamily = probeFontFamily;
    document.body.append(probeElement);
    const expectedFamily = getComputedStyle(probeElement).fontFamily;
    probeElement.remove();
    return { elementFamily: getComputedStyle(element).fontFamily, expectedFamily };
  }, fontFamilyValue);
}

test("test_english_title_uses_the_instrument_serif_font", async ({ page }) => {
  await openPageAtWidth(page, "/login", 1440);

  const { elementFamily, expectedFamily } = await readFontFamilies(
    page.locator("h1"),
    "var(--font-instrument-serif)",
  );

  // The title stack starts with Instrument Serif (spec.md §5.3).
  expect(elementFamily.slice(0, expectedFamily.length)).toBe(expectedFamily);
});

test("test_bengali_title_uses_the_noto_sans_bengali_stack", async ({ page }) => {
  await setLocaleCookie(page, "bn");
  await openPageAtWidth(page, "/login", 1440);

  const { elementFamily, expectedFamily } = await readFontFamilies(
    page.locator("h1"),
    "var(--font-geist), var(--font-noto-sans-bengali)",
  );

  // Bengali titles use the sans stack, so Noto Sans Bengali draws the
  // Bengali letters, not a serif (MEMORY D-298).
  expect(elementFamily.slice(0, expectedFamily.length)).toBe(expectedFamily);
});

test("test_bengali_title_accent_word_uses_tiro_bangla", async ({ page }) => {
  await setLocaleCookie(page, "bn");
  await openPageAtWidth(page, "/login", 375);

  // No title has an accent word yet, so a probe <em> goes into the h1.
  await page.locator("h1").evaluate((headingElement) => {
    const accentWord = document.createElement("em");
    accentWord.id = "accent-word-probe";
    accentWord.textContent = "চিঠি";
    headingElement.append(accentWord);
  });
  const { elementFamily, expectedFamily } = await readFontFamilies(
    page.locator("#accent-word-probe"),
    "var(--font-tiro-bangla)",
  );

  // spec.md §5.3: in Bengali the accent word uses Tiro Bangla Italic.
  expect(elementFamily.slice(0, expectedFamily.length)).toBe(expectedFamily);
});

for (const width of [375, 1440]) {
  test(`test_language_menu_ends_at_trigger_end_at_${width}px`, async ({
    page,
  }) => {
    // No open animation, so the menu box is final at once.
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openPageAtWidth(page, "/login", width);
    const trigger = page.getByRole("button", { name: "Language: EN" });

    await trigger.click();

    // The right edge of the menu meets the right edge of the trigger
    // (LanguageSwitch align="end").
    const menu = page.getByRole("menu");
    await expect(menu).toBeVisible();
    await expect
      .poll(async () => {
        const menuBox = await menu.boundingBox();
        const triggerBox = await trigger.boundingBox();
        const menuEnd = (menuBox?.x ?? 0) + (menuBox?.width ?? 0);
        const triggerEnd = (triggerBox?.x ?? 0) + (triggerBox?.width ?? 0);
        return Math.abs(menuEnd - triggerEnd);
      })
      .toBeLessThanOrEqual(1);
  });
}

for (const { width, letterSpacing } of [
  { width: 375, letterSpacing: "-0.38px" },
  { width: 768, letterSpacing: "-0.46px" },
]) {
  test(`test_app_name_letter_spacing_is_minus_0_02em_at_${width}px`, async ({
    page,
  }) => {
    await openPageAtWidth(page, "/login", width);

    const visibleAppName = page
      .getByRole("banner")
      .locator('p[lang="de"] > [aria-hidden="true"]');

    // Site-header v2.1 design.html: -0.02em of the 19px phone size and of
    // the 23px size from 768px.
    await expect(visibleAppName).toHaveCSS("letter-spacing", letterSpacing);
  });
}

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_button_input_and_icon_button_are_44px_in_touch_mode", async ({
    page,
  }) => {
    await openHydratedPage(page, "/login");

    const touchHeights = [];
    for (const touchTarget of [
      page.getByRole("button", { name: "Log in" }),
      page.locator("#login-email"),
      page.getByRole("button", { name: "Show password" }),
    ]) {
      const targetBox = await touchTarget.boundingBox();
      touchHeights.push(targetBox?.height);
    }

    // 44px touch targets (UI_DESIGN §12).
    expect(touchHeights).toEqual([44, 44, 44]);
  });
});
