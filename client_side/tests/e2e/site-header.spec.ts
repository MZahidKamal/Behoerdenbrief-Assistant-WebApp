/**
 * E2E tests of the site header, logged out on /login and logged in on
 * /dashboard with mocked services: sizes, colours, keyboard
 * order, the language menu, the saving look, the widths of UI_DESIGN
 * principle 6, reduced motion and the Bengali UI (UI_DESIGN §12–§14).
 */
import type { Locator, Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";

import {
  openHydratedPage,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";
import { mockGetOwnAccount } from "@/tests/e2e/support/mock-api";
import { startLoggedIn } from "@/tests/e2e/support/mock-supabase-auth";

// The widths of UI_DESIGN principle 6 and the side padding of the header
// content at each width (px-4, md:px-6, lg:px-8).
const headerWidths = [
  { width: 375, sidePadding: "16px" },
  { width: 768, sidePadding: "24px" },
  { width: 1024, sidePadding: "32px" },
  { width: 1440, sidePadding: "32px" },
];

/** The language switch trigger while the UI is English. */
function getEnglishTrigger(page: Page) {
  return page.getByRole("button", { name: "Language: EN" });
}

/**
 * Hold the Server Action request that saves the language until the test
 * lets it go, so the saving look stays on the page long enough to check.
 *
 * @param page - The Playwright page.
 * @returns A function that lets the held request go on.
 */
async function holdLanguageSaveRequest(page: Page): Promise<() => void> {
  let releaseRequest: () => void = () => undefined;
  const requestReleased = new Promise<void>((resolve) => {
    releaseRequest = resolve;
  });
  await page.route("**/login", async (route) => {
    const request = route.request();
    if (request.method() === "POST" && request.headers()["next-action"]) {
      await requestReleased;
    }
    await route.continue();
  });
  return releaseRequest;
}

/**
 * Open the language menu with the mouse and choose Bengali.
 *
 * @param page - The Playwright page.
 */
async function chooseBengaliWithMouse(page: Page): Promise<void> {
  await getEnglishTrigger(page).click();
  await page.getByRole("menuitemradio", { name: "বাংলা" }).click();
}

test("test_tab_order_starts_at_language_switch_then_login_fields", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const expectedTabOrder = [
    getEnglishTrigger(page),
    page.getByRole("button", { name: "Theme: System" }),
    page.getByLabel("Email", { exact: true }),
    page.getByLabel("Password", { exact: true }),
    page.getByRole("button", { name: "Show password" }),
    page.getByRole("button", { name: "Log in" }),
    page.getByRole("link", { name: "Forgot password?" }),
    page.getByRole("link", { name: "Create an account" }),
    page.getByRole("link", { name: "Confirm your email with a code" }),
  ];

  for (const expectedFocusedElement of expectedTabOrder) {
    await page.keyboard.press("Tab");
    await expect(expectedFocusedElement).toBeFocused();
  }
});

test("test_trigger_shows_focus_ring_when_reached_by_keyboard", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const trigger = getEnglishTrigger(page);

  await page.keyboard.press("Tab");

  await expect(trigger).toBeFocused();
  await expect(trigger).toHaveCSS("outline-style", "solid");
  await expect(trigger).toHaveCSS("outline-width", "2px");
});

test("test_escape_closes_menu_and_refocuses_trigger_after_keyboard_open", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const trigger = getEnglishTrigger(page);
  const menu = page.getByRole("menu");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(menu).toBeVisible();
  await expect(trigger).not.toBeFocused();

  await page.keyboard.press("Escape");

  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
});

test("test_escape_closes_menu_and_refocuses_trigger_after_mouse_open", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const trigger = getEnglishTrigger(page);
  const menu = page.getByRole("menu");
  await trigger.click();
  await expect(menu).toBeVisible();

  await page.keyboard.press("Escape");

  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
});

// A test-only style that makes the menu transitions 2s long, so a test
// can look at the menu while it is still closing.
const slowMenuTransitionStyle =
  '[data-slot="dropdown-menu-content"] { transition-duration: 2s !important; }';

// The three ways that close a menu (Design System v2.2 spec.md §3.6
// item 1): Escape, a choice and a click outside.
const menuCloseWays: {
  name: string;
  closeMenu: (page: Page) => Promise<void>;
}[] = [
  { name: "escape", closeMenu: (page) => page.keyboard.press("Escape") },
  {
    name: "choice",
    closeMenu: (page) =>
      page.getByRole("menuitemradio", { name: "English" }).click(),
  },
  { name: "outside_click", closeMenu: (page) => page.mouse.click(4, 400) },
];

for (const menuCloseWay of menuCloseWays) {
  test(`test_menu_returns_focus_to_trigger_while_closing_by_${menuCloseWay.name}`, async ({
    page,
  }) => {
    await openHydratedPage(page, "/login");
    await page.addStyleTag({ content: slowMenuTransitionStyle });
    const trigger = getEnglishTrigger(page);
    await trigger.click();
    const menu = page.getByRole("menu");
    await expect(menu).toBeVisible();
    await waitForAnimationsToEnd(menu);

    await menuCloseWay.closeMenu(page);

    // spec.md §3.6 item 1: the focus is back on the trigger at once, while
    // the menu still plays its close animation (data-ending-style).
    const closeState = await trigger.evaluate((triggerElement) => {
      const menuElement = document.querySelector(
        '[data-slot="dropdown-menu-content"]',
      );
      return {
        isMenuClosing: menuElement?.hasAttribute("data-ending-style") ?? false,
        isTriggerFocused: document.activeElement === triggerElement,
      };
    });
    expect(closeState.isMenuClosing).toBe(true);
    expect(closeState.isTriggerFocused).toBe(true);
  });
}

test("test_outside_click_on_an_input_focuses_the_trigger_not_the_input", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  await page.addStyleTag({ content: slowMenuTransitionStyle });
  await getEnglishTrigger(page).click();
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  await waitForAnimationsToEnd(menu);
  const emailInput = page.getByLabel("Email", { exact: true });

  // The click outside lands on the email field.
  const emailInputBox = await emailInput.boundingBox();
  await page.mouse.click(
    (emailInputBox?.x ?? 0) + 20,
    (emailInputBox?.y ?? 0) + (emailInputBox?.height ?? 0) / 2,
  );

  // MEMORY D-307: the menu is modal (Base UI default), so the click only
  // closes the menu and does not reach the field; nothing has the focus
  // after the click, so the trigger takes it.
  await expect(getEnglishTrigger(page)).toBeFocused();
  await expect(emailInput).not.toBeFocused();
});

test("test_closing_menu_moves_up_4px_and_fades_out", async ({ page }) => {
  await openHydratedPage(page, "/login");
  await page.addStyleTag({ content: slowMenuTransitionStyle });
  await getEnglishTrigger(page).click();
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  await waitForAnimationsToEnd(menu);

  await page.keyboard.press("Escape");

  // design.html `menu-out`: the close ends 4px higher and transparent,
  // with --ease-exit; the end values come from the running transitions.
  const closingMenu = page.locator('[data-slot="dropdown-menu-content"]');
  const closingTransitions = await closingMenu.evaluate((menuElement) => ({
    timingFunction: getComputedStyle(menuElement).transitionTimingFunction,
    endValues: menuElement.getAnimations().map((animation) => {
      const keyframes = (animation.effect as KeyframeEffect).getKeyframes();
      return keyframes[keyframes.length - 1];
    }),
  }));
  expect(closingTransitions.timingFunction).toBe("cubic-bezier(0.4, 0, 1, 1)");
  expect(closingTransitions.endValues).toEqual(
    expect.arrayContaining([
      expect.objectContaining({ translate: "0px -4px" }),
      expect.objectContaining({ opacity: "0" }),
    ]),
  );
});

test("test_language_menu_items_are_2px_apart", async ({ page }) => {
  await openHydratedPage(page, "/login");
  await getEnglishTrigger(page).click();
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  await waitForAnimationsToEnd(menu);

  // spec.md §7 (v2.2): menu items are 2px apart.
  const englishItemBox = await page
    .getByRole("menuitemradio", { name: "English" })
    .boundingBox();
  const bengaliItemBox = await page
    .getByRole("menuitemradio", { name: "বাংলা" })
    .boundingBox();
  const englishItemBottom = (englishItemBox?.y ?? 0) + (englishItemBox?.height ?? 0);
  expect((bengaliItemBox?.y ?? 0) - englishItemBottom).toBe(2);
});

test("test_trigger_shows_saving_look_while_language_choice_is_saved", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const releaseRequest = await holdLanguageSaveRequest(page);
  const trigger = getEnglishTrigger(page);

  await chooseBengaliWithMouse(page);

  // Saving: busy, still enabled and focused, muted text, spinner instead
  // of the chevron (MEMORY D-247).
  await expect(trigger).toHaveAttribute("aria-busy", "true");
  await expect(trigger).toBeEnabled();
  await expect(trigger).toBeFocused();
  await expect(trigger).toHaveClass(/\btext-muted-foreground\b/);
  await expect(trigger.locator("svg.animate-spin")).toBeVisible();
  releaseRequest();
  const bengaliTrigger = page.getByRole("button", { name: "ভাষা: বাং" });
  await expect(bengaliTrigger).toBeVisible();
  await expect(bengaliTrigger).not.toHaveAttribute("aria-busy");
  await expect(page.locator("html")).toHaveAttribute("lang", "bn");
});

for (const { width, sidePadding } of headerWidths) {
  test(`test_header_is_64px_high_without_horizontal_scroll_at_${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });

    await openHydratedPage(page, "/login");

    // Site header v2.0 spec.md §2: a 64px bar.
    const header = page.getByRole("banner");
    const headerBox = await header.boundingBox();
    expect(headerBox?.height).toBe(64);
    await expect(header.locator(":scope > div")).toHaveCSS(
      "padding-left",
      sidePadding,
    );
    const pageScrollWidth = await page.evaluate(
      () => document.documentElement.scrollWidth,
    );
    expect(pageScrollWidth).toBeLessThanOrEqual(width);
    const triggerBox = await getEnglishTrigger(page).boundingBox();
    expect((triggerBox?.x ?? width) + (triggerBox?.width ?? 0)).toBeLessThanOrEqual(
      width,
    );
  });
}

test("test_chevron_turns_with_transition_when_motion_is_allowed", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openHydratedPage(page, "/login");
  const trigger = getEnglishTrigger(page);
  const chevron = trigger.locator("svg").last();

  await trigger.click();

  await expect(chevron).toHaveCSS("rotate", "180deg");
  await expect(chevron).not.toHaveCSS("transition-property", "none");
});

test("test_chevron_turns_without_transition_when_reduced_motion_is_set", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");
  const trigger = getEnglishTrigger(page);
  const chevron = trigger.locator("svg").last();

  await trigger.click();

  await expect(chevron).toHaveCSS("rotate", "180deg");
  await expect(chevron).toHaveCSS("transition-property", "none");
});

test("test_spinner_spins_while_saving_when_motion_is_allowed", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openHydratedPage(page, "/login");
  const releaseRequest = await holdLanguageSaveRequest(page);

  await chooseBengaliWithMouse(page);

  const spinner = getEnglishTrigger(page).locator("svg.animate-spin");
  await expect(spinner).toBeVisible();
  await expect(spinner).toHaveCSS("animation-name", "spin");
  releaseRequest();
});

test("test_spinner_does_not_spin_when_reduced_motion_is_set", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");
  const releaseRequest = await holdLanguageSaveRequest(page);

  await chooseBengaliWithMouse(page);

  const spinner = getEnglishTrigger(page).locator("svg.animate-spin");
  await expect(spinner).toBeVisible();
  await expect(spinner).toHaveCSS("animation-name", "none");
  releaseRequest();
});

test("test_header_shows_bengali_labels_when_locale_cookie_is_bn", async ({
  page,
}) => {
  await setLocaleCookie(page, "bn");

  await openHydratedPage(page, "/login");

  await expect(page.locator("html")).toHaveAttribute("lang", "bn");
  const trigger = page.getByRole("button", { name: "ভাষা: বাং" });
  await expect(trigger).toHaveText("বাং");
  await expect(page.getByRole("banner").locator('p[lang="de"]')).toHaveText(
    "Behördenbrief Assistant",
  );
  await trigger.click();
  const bengaliItem = page.getByRole("menuitemradio", { name: "বাংলা" });
  await expect(bengaliItem).toBeChecked();
  await expect(bengaliItem).toHaveAttribute("lang", "bn");
});

// Colours as the browser reports them: `--accent` #E7E8ED and the light
// `--card-glass` (white at 75 %) of Design System v2.1, and no background
// at all.
const accentBackgroundColour = "rgb(231, 232, 237)";
const cardGlassBackgroundColour = "rgba(255, 255, 255, 0.75)";
const transparentBackgroundColour = "rgba(0, 0, 0, 0)";

/**
 * Wait until every animation in an element has ended. The menu scales
 * in when it opens, so its size is final only after that.
 *
 * @param element - The element, for example the open menu.
 */
async function waitForAnimationsToEnd(element: Locator): Promise<void> {
  await element.evaluate((domElement) =>
    Promise.all(
      domElement
        .getAnimations({ subtree: true })
        .map((animation) => animation.finished),
    ).then(() => undefined),
  );
}

/** The Logout button of the site header. */
function getLogoutButton(page: Page) {
  return page.getByRole("button", { name: "Log out" });
}

/**
 * Open /dashboard as the invented, logged-in user with a mocked session
 * and a mocked `GET /api/v1/me`, and wait for the Logout button.
 *
 * @param page - The Playwright page.
 */
async function openLoggedInDashboard(page: Page): Promise<void> {
  await startLoggedIn(page);
  await mockGetOwnAccount(page);
  await openHydratedPage(page, "/dashboard");
  await expect(getLogoutButton(page)).toBeVisible();
}

test("test_language_switch_is_32px_high_with_10px_corners", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");

  const trigger = getEnglishTrigger(page);

  // A 32px header control (Design System v2.1 spec.md §3.4).
  const triggerBox = await trigger.boundingBox();
  expect(triggerBox?.height).toBe(32);
  await expect(trigger).toHaveCSS("border-top-left-radius", "10px");
});

test("test_language_menu_is_at_least_220px_wide_with_36px_items", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");

  await getEnglishTrigger(page).click();

  // Site header design.html: a 220px menu with 36px items.
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  await waitForAnimationsToEnd(menu);
  const menuBox = await menu.boundingBox();
  expect(menuBox?.width ?? 0).toBeGreaterThanOrEqual(220);
  for (const itemName of ["English", "বাংলা"]) {
    const item = page.getByRole("menuitemradio", { name: itemName });
    const itemBox = await item.boundingBox();
    expect(itemBox?.height).toBe(36);
  }
});

test("test_language_menu_shows_the_eyebrow_label", async ({ page }) => {
  await openHydratedPage(page, "/login");

  await getEnglishTrigger(page).click();

  // Site header design.html `menu-label`: mono 11px upper case above the
  // items, hidden from screen readers.
  const menuLabel = page
    .getByRole("menu")
    .locator('[data-slot="dropdown-menu-label"]');
  await expect(menuLabel).toHaveText("Language");
  await expect(menuLabel).toHaveAttribute("aria-hidden", "true");
  await expect(menuLabel).toHaveCSS("font-size", "11px");
  await expect(menuLabel).toHaveCSS("text-transform", "uppercase");
});

test("test_mouse_open_focuses_the_checked_language_item_in_bengali", async ({
  page,
}) => {
  await setLocaleCookie(page, "bn");
  await openHydratedPage(page, "/login");

  await page.getByRole("button", { name: "ভাষা: বাং" }).click();

  // MEMORY K-75: the checked item (the second one) gets the focus.
  await expect(page.getByRole("menuitemradio", { name: "বাংলা" })).toBeFocused();
});

test("test_chosen_language_item_has_primary_16_percent_and_check", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");

  await getEnglishTrigger(page).click();

  // Site header design.html: the chosen item is --primary at 16 %, also
  // while it is highlighted.
  const primarySixteenPercentColour = await page.evaluate(() => {
    const probeElement = document.createElement("span");
    probeElement.style.backgroundColor =
      "color-mix(in oklab, var(--color-primary) 16%, transparent)";
    document.body.append(probeElement);
    const probeColour = getComputedStyle(probeElement).backgroundColor;
    probeElement.remove();
    return probeColour;
  });
  const englishItem = page.getByRole("menuitemradio", { name: "English" });
  const bengaliItem = page.getByRole("menuitemradio", { name: "বাংলা" });
  await expect(englishItem).toBeChecked();
  await expect(englishItem).toHaveCSS(
    "background-color",
    primarySixteenPercentColour,
  );
  await expect(englishItem).not.toHaveCSS(
    "background-color",
    accentBackgroundColour,
  );
  await expect(bengaliItem).not.toBeChecked();
  await expect(bengaliItem).toHaveCSS(
    "background-color",
    transparentBackgroundColour,
  );
});

test("test_app_name_is_15px_on_phone_and_16px_from_768px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await openHydratedPage(page, "/login");
  const appName = page.getByRole("banner").locator('p[lang="de"]');

  await expect(appName).toHaveCSS("font-size", "15px");
  await page.setViewportSize({ width: 768, height: 800 });

  await expect(appName).toHaveCSS("font-size", "16px");
});

// The Logout label in each UI language (key logout.button).
const logoutLabels = { en: "Log out", bn: "লগআউট করুন" } as const;

/**
 * Open the page of the given login state at 375px in the given UI
 * language; logged in, wait for the Logout button.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @param isLoggedIn - Whether a user is logged in.
 */
async function openPhoneHeader(
  page: Page,
  locale: "en" | "bn",
  isLoggedIn: boolean,
): Promise<void> {
  await page.setViewportSize({ width: 375, height: 800 });
  await setLocaleCookie(page, locale);
  if (!isLoggedIn) {
    await openHydratedPage(page, "/login");
    return;
  }
  await startLoggedIn(page);
  await mockGetOwnAccount(page);
  await openHydratedPage(page, "/dashboard");
  await expect(
    page.getByRole("button", { name: logoutLabels[locale] }),
  ).toBeVisible();
}

for (const locale of ["en", "bn"] as const) {
  for (const isLoggedIn of [false, true]) {
    const loginState = isLoggedIn ? "logged_in" : "logged_out";
    test(`test_app_name_is_not_cut_at_375px_when_${locale}_and_${loginState}`, async ({
      page,
    }) => {
      await openPhoneHeader(page, locale, isLoggedIn);

      // The German name may wrap but is never cut, ends left of the
      // controls, and the header keeps its 64px (site header v2.0).
      const header = page.getByRole("banner");
      const appName = header.locator('p[lang="de"]');
      await expect(appName).toHaveText("Behördenbrief Assistant");
      const isAppNameCut = await appName.evaluate(
        (element) => element.scrollWidth > element.clientWidth,
      );
      expect(isAppNameCut).toBe(false);
      const appNameBox = await appName.boundingBox();
      const controlsBox = await appName
        .locator("xpath=following-sibling::div")
        .boundingBox();
      expect(
        (appNameBox?.x ?? 0) + (appNameBox?.width ?? 0),
      ).toBeLessThanOrEqual(controlsBox?.x ?? 0);
      const headerBox = await header.boundingBox();
      expect(headerBox?.height).toBe(64);
    });
  }

  test(`test_logout_button_is_32px_icon_square_below_640px_when_${locale}`, async ({
    page,
  }) => {
    await openPhoneHeader(page, locale, true);

    // Only the icon shows; the label is screen-reader text (sr-only) and
    // stays the accessible name (MEMORY D-299); a 32px header control
    // (site header v2.0).
    const logoutButton = page.getByRole("button", {
      name: logoutLabels[locale],
    });
    const logoutBox = await logoutButton.boundingBox();
    expect(logoutBox?.width).toBe(32);
    expect(logoutBox?.height).toBe(32);
    await expect(logoutButton.locator("svg")).toBeVisible();
    await expect(logoutButton.locator("span")).toHaveCSS(
      "position",
      "absolute",
    );
  });
}

test("test_logout_label_is_shown_again_from_640px", async ({ page }) => {
  await page.setViewportSize({ width: 640, height: 800 });

  await openLoggedInDashboard(page);

  const logoutButton = getLogoutButton(page);
  await expect(logoutButton.locator("span")).toHaveCSS("position", "static");
  await expect(logoutButton.locator("span")).toHaveText("Log out");
  const logoutBox = await logoutButton.boundingBox();
  expect(logoutBox?.width ?? 0).toBeGreaterThan(36);
});

test("test_logout_button_comes_before_language_switch", async ({ page }) => {
  await openLoggedInDashboard(page);

  const logoutBox = await getLogoutButton(page).boundingBox();
  const triggerBox = await getEnglishTrigger(page).boundingBox();

  expect(logoutBox?.x ?? 0).toBeLessThan(triggerBox?.x ?? 0);
});

test("test_header_controls_change_colour_on_hover", async ({ page }) => {
  await openLoggedInDashboard(page);
  const logoutButton = getLogoutButton(page);
  const trigger = getEnglishTrigger(page);
  await expect(logoutButton).toHaveCSS(
    "background-color",
    transparentBackgroundColour,
  );
  await expect(trigger).toHaveCSS(
    "background-color",
    transparentBackgroundColour,
  );

  await logoutButton.hover();

  // Ghost hover --accent, outline hover --card-glass (Design System v2.1
  // spec.md §3.4).
  await expect(logoutButton).toHaveCSS(
    "background-color",
    accentBackgroundColour,
  );
  await trigger.hover();
  await expect(trigger).toHaveCSS(
    "background-color",
    cardGlassBackgroundColour,
  );
});

test("test_tab_order_reaches_logout_then_language_switch_when_logged_in", async ({
  page,
}) => {
  await openLoggedInDashboard(page);
  const expectedTabOrder = [
    getLogoutButton(page),
    getEnglishTrigger(page),
    page.getByRole("button", { name: "Theme: System" }),
    page.getByRole("link", { name: "Profile" }),
  ];

  for (const expectedFocusedElement of expectedTabOrder) {
    await page.keyboard.press("Tab");
    await expect(expectedFocusedElement).toBeFocused();
  }
});

test("test_escape_refocuses_trigger_after_profile_link_had_focus", async ({
  page,
}) => {
  await openLoggedInDashboard(page);
  const profileLink = page.getByRole("link", { name: "Profile" });
  const trigger = getEnglishTrigger(page);
  const menu = page.getByRole("menu");
  await profileLink.focus();
  await expect(profileLink).toBeFocused();
  await trigger.click();
  await expect(menu).toBeVisible();

  await page.keyboard.press("Escape");

  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
});

test.describe("touch mode", () => {
  // A touch screen: the CSS query (pointer: coarse) matches (proved in
  // mock-probes.spec.ts), so the pointer-coarse: sizes apply.
  test.use({ hasTouch: true, isMobile: true });

  test("test_header_controls_are_44px_high_in_touch_mode", async ({
    page,
  }) => {
    await openLoggedInDashboard(page);
    const trigger = getEnglishTrigger(page);

    await trigger.click();
    await waitForAnimationsToEnd(page.getByRole("menu"));

    const logoutBox = await getLogoutButton(page).boundingBox();
    const triggerBox = await trigger.boundingBox();
    expect(logoutBox?.height).toBe(44);
    expect(triggerBox?.height).toBe(44);
    for (const itemName of ["English", "বাংলা"]) {
      const item = page.getByRole("menuitemradio", { name: itemName });
      const itemBox = await item.boundingBox();
      expect(itemBox?.height).toBe(44);
    }
  });

  test("test_logout_button_is_44px_square_below_640px_in_touch_mode", async ({
    page,
  }) => {
    await openPhoneHeader(page, "en", true);

    const logoutBox = await getLogoutButton(page).boundingBox();
    expect(logoutBox?.width).toBe(44);
    expect(logoutBox?.height).toBe(44);
  });
});
