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
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import { mockGetOwnAccount } from "@/tests/e2e/support/mock-api";
import {
  failFirstSessionRemoval,
  mockSupabaseLogout,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";

// The widths of UI_DESIGN principle 6 and the side padding of the header
// content at each width (px-4, md:px-6, lg:px-10; site-header v2.1
// spec.md §2).
const headerWidths = [
  { width: 375, sidePadding: "16px" },
  { width: 768, sidePadding: "24px" },
  { width: 1024, sidePadding: "40px" },
  { width: 1440, sidePadding: "40px" },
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

/**
 * The home link of the site header: the logo and the app name. It is found
 * by its place, not by its name, and also while an open menu hides the
 * header from screen readers.
 *
 * @param page - The Playwright page.
 * @returns The link.
 */
function getHomeLink(page: Page) {
  return page.locator("header a");
}

test("test_tab_order_starts_at_home_link_then_header_and_login_fields", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const expectedTabOrder = [
    getHomeLink(page),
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

  // The home link is the first Tab stop, the language switch the second.
  await page.keyboard.press("Tab");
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
  // The home link is the first Tab stop, the language switch the second.
  await page.keyboard.press("Tab");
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
  await expect(
    page.getByRole("banner").locator('p[lang="de"] > .sr-only'),
  ).toHaveText("Behördenbrief Assistant");
  await trigger.click();
  const bengaliItem = page.getByRole("menuitemradio", { name: "বাংলা" });
  await expect(bengaliItem).toBeChecked();
  await expect(bengaliItem).toHaveAttribute("lang", "bn");
});

// Colours as the browser reports them: the light `--accent` #E7E8ED, and
// no colour at all.
const accentBackgroundColour = "rgb(231, 232, 237)";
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

/** The visible copy of the app name (the read copy is sr-only). */
function getVisibleAppName(page: Page) {
  return page
    .getByRole("banner")
    .locator('p[lang="de"] > [aria-hidden="true"]');
}

test("test_app_name_is_19px_on_phone_and_23px_from_768px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await openHydratedPage(page, "/login");
  const visibleAppName = getVisibleAppName(page);

  // Site-header v2.1 spec.md §2: Instrument Serif 19px, 23px from 768px.
  await expect(visibleAppName).toHaveCSS("font-size", "19px");
  await expect(visibleAppName).toHaveCSS(
    "font-family",
    /Instrument Serif/,
  );
  await page.setViewportSize({ width: 768, height: 800 });

  await expect(visibleAppName).toHaveCSS("font-size", "23px");
});

test("test_app_name_stacks_on_two_lines_below_768px", async ({ page }) => {
  await page.setViewportSize({ width: 767, height: 800 });
  await openHydratedPage(page, "/login");
  const visibleAppName = getVisibleAppName(page);
  const firstWord = visibleAppName.locator("span");
  const accentWord = visibleAppName.locator("em");

  // Site-header v2.1 spec.md §2: two lines below 768px, one line from
  // 768px; "Assistant" is the italic accent word.
  await expect(accentWord).toHaveCSS("font-style", "italic");
  const stackedFirstBox = await firstWord.boundingBox();
  const stackedAccentBox = await accentWord.boundingBox();
  expect(stackedAccentBox?.y ?? 0).toBeGreaterThan(stackedFirstBox?.y ?? 0);
  await page.setViewportSize({ width: 768, height: 800 });
  await expect
    .poll(async () => (await accentWord.boundingBox())?.x ?? 0)
    .toBeGreaterThan(stackedAccentBox?.x ?? 0);
  const rowFirstBox = await firstWord.boundingBox();
  const rowAccentBox = await accentWord.boundingBox();
  expect(rowAccentBox?.x ?? 0).toBeGreaterThan(
    (rowFirstBox?.x ?? 0) + (rowFirstBox?.width ?? 0),
  );
});

test("test_logo_mark_is_32px_and_hidden_from_screen_readers", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await openHydratedPage(page, "/login");
  const header = page.getByRole("banner");
  const visibleLogoMark = header.locator("svg[data-logo-mark]:visible");
  const appName = header.locator('p[lang="de"]');

  // Logo v1.0 spec.md §4: 32px in the 64px header, decorative, 8px from
  // the app name (site-header v2.1 design.html: 10px from 768px).
  await expect(visibleLogoMark).toHaveCount(1);
  await expect(visibleLogoMark).toHaveAttribute("aria-hidden", "true");
  for (const { width, logoGap } of [
    { width: 375, logoGap: 8 },
    { width: 1440, logoGap: 10 },
  ]) {
    await page.setViewportSize({ width, height: 800 });
    const logoBox = await visibleLogoMark.boundingBox();
    const appNameBox = await appName.boundingBox();
    expect(logoBox?.width).toBe(32);
    expect(logoBox?.height).toBe(32);
    expect(
      (appNameBox?.x ?? 0) - (logoBox?.x ?? 0) - (logoBox?.width ?? 0),
    ).toBe(logoGap);
  }
});

test("test_logo_mark_is_still_when_reduced_motion_is_set", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");
  const header = page.getByRole("banner");

  // Logo v1.0 spec.md §3: SVG animation cannot be stopped by CSS, so the
  // still mark shows in place of the moving one.
  await expect(header.locator('svg[data-logo-mark="still"]')).toBeVisible();
  await expect(header.locator('svg[data-logo-mark="once"]')).toBeHidden();
});

test("test_logo_mark_plays_once_when_motion_is_allowed", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openHydratedPage(page, "/login");
  const header = page.getByRole("banner");
  const onceLogoMark = header.locator('svg[data-logo-mark="once"]');

  // Logo v1.0 spec.md §3 and §4: the header plays the "once" motion and
  // never the loop; every animation keeps its end state.
  await expect(onceLogoMark).toBeVisible();
  await expect(header.locator('svg[data-logo-mark="still"]')).toBeHidden();
  const animationSettings = await onceLogoMark.evaluate((logoMarkElement) =>
    [
      ...Array.from(logoMarkElement.getElementsByTagName("animate")),
      ...Array.from(logoMarkElement.getElementsByTagName("animateTransform")),
    ].map((animationElement) => ({
      fill: animationElement.getAttribute("fill"),
      repeats:
        animationElement.hasAttribute("repeatCount") ||
        animationElement.hasAttribute("repeatDur"),
    })),
  );
  expect(animationSettings.length).toBeGreaterThan(0);
  for (const animationSetting of animationSettings) {
    expect(animationSetting).toEqual({ fill: "freeze", repeats: false });
  }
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

      // The German name stacks but is never cut, ends left of the
      // controls, and the header keeps its 64px (site-header v2.1).
      const header = page.getByRole("banner");
      const appName = header.locator('p[lang="de"]');
      await expect(appName.locator(".sr-only")).toHaveText(
        "Behördenbrief Assistant",
      );
      const isAppNameCut = await appName.evaluate(
        (element) => element.scrollWidth > element.clientWidth,
      );
      expect(isAppNameCut).toBe(false);
      const appNameBox = await appName.boundingBox();
      const controlsBox = await header
        .locator(":scope > div > div")
        .last()
        .boundingBox();
      expect(
        (appNameBox?.x ?? 0) + (appNameBox?.width ?? 0),
      ).toBeLessThanOrEqual(controlsBox?.x ?? 0);
      const headerBox = await header.boundingBox();
      expect(headerBox?.height).toBe(64);
    });
  }

  test(`test_logout_button_is_32px_icon_square_below_768px_when_${locale}`, async ({
    page,
  }) => {
    await openPhoneHeader(page, locale, true);

    // Only the icon shows; the label is screen-reader text (sr-only) and
    // stays the accessible name; a 32px header control (site-header v2.1
    // spec.md §2).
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

test("test_logout_label_is_shown_again_from_768px", async ({ page }) => {
  await page.setViewportSize({ width: 767, height: 800 });

  await openLoggedInDashboard(page);

  // Site-header v2.1 spec.md §2: icon only below 768px (TASKS T-439
  // replaces the 640px of MEMORY D-299), the label again from 768px.
  const logoutButton = getLogoutButton(page);
  await expect(logoutButton.locator("span")).toHaveCSS("position", "absolute");
  await page.setViewportSize({ width: 768, height: 800 });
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

  // Site-header v2.1 spec.md §2: every header control is a ghost button
  // with the --accent hover.
  await expect(logoutButton).toHaveCSS(
    "background-color",
    accentBackgroundColour,
  );
  await trigger.hover();
  await expect(trigger).toHaveCSS("background-color", accentBackgroundColour);
});

test("test_language_switch_shows_only_flag_below_768px", async ({ page }) => {
  await page.setViewportSize({ width: 767, height: 800 });
  await openHydratedPage(page, "/login");
  const trigger = getEnglishTrigger(page);

  // Site-header v2.1 spec.md §2: below 768px the flag and the chevron;
  // the short code stays in the accessible name.
  await expect(trigger.getByText("EN", { exact: true })).toBeHidden();
  await expect(trigger.locator("svg")).toHaveCount(2);
  await page.setViewportSize({ width: 768, height: 800 });
  await expect(trigger.getByText("EN", { exact: true })).toBeVisible();
});

test("test_header_controls_have_no_border", async ({ page }) => {
  await openLoggedInDashboard(page);

  // Site-header v2.1 spec.md §2 (TASKS T-439 over MEMORY D-304 Q2 B):
  // borderless ghost controls; the 1px border stays transparent.
  for (const headerControl of [
    getLogoutButton(page),
    getEnglishTrigger(page),
    page.getByRole("button", { name: /^Theme/ }),
  ]) {
    await expect(headerControl).toHaveCSS(
      "border-top-color",
      transparentBackgroundColour,
    );
  }
});

test("test_header_menu_uses_popover_background", async ({ page }) => {
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await openHydratedPage(page, "/login");

  await getEnglishTrigger(page).click();

  // Site-header v2.1 spec.md §2 (MEMORY D-305 Q3): the dark --popover
  // #141C3A; light --popover and --card are both white, dark --card is
  // #121A36.
  await expect(page.getByRole("menu")).toHaveCSS(
    "background-color",
    "rgb(20, 28, 58)",
  );
});

test("test_header_has_glass_background_and_hairline_element_below", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const header = page.getByRole("banner");

  // Site-header v2.1 spec.md §2: the light --glass bar with a 1px
  // hairline under it, in place of the --card bar with its border.
  await expect(header).toHaveCSS(
    "background-color",
    "rgba(255, 255, 255, 0.72)",
  );
  await expect(header).toHaveCSS("border-bottom-width", "0px");
  // The hairline is its own element after the header, outside the
  // blurred bar, so it renders the same on every load (TASKS T-439).
  const headerAfterContent = await header.evaluate(
    (headerElement) => getComputedStyle(headerElement, "::after").content,
  );
  expect(headerAfterContent).toBe("none");
  const hairline = page.locator('[data-slot="site-header-hairline"]');
  await expect(hairline).toHaveAttribute("aria-hidden", "true");
  const headerBox = await header.boundingBox();
  const hairlineBox = await hairline.boundingBox();
  expect(hairlineBox?.y).toBe((headerBox?.y ?? 0) + (headerBox?.height ?? 0));
  expect(hairlineBox?.height).toBe(1);
  expect(hairlineBox?.width).toBe(headerBox?.width);
});

for (const { width, sidePadding } of headerWidths) {
  test(`test_header_alert_and_main_share_edges_at_${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    await failFirstSessionRemoval(page);
    await startLoggedIn(page);
    await mockSupabaseLogout(page);
    await mockGetOwnAccount(page);
    await openHydratedPage(page, "/dashboard");
    await getLogoutButton(page).click();
    const logoutErrorAlert = page
      .getByRole("alert")
      .filter({ hasText: "Logout failed. Please try again." });
    await expect(logoutErrorAlert).toBeVisible();

    // Site-header v2.1 spec.md §2 and TASKS T-439: the header content,
    // the logout alert row and the main area are one column up to 1180px
    // with the same side padding.
    const headerContent = page.getByRole("banner").locator(":scope > div");
    const alertRow = logoutErrorAlert.locator("xpath=..");
    const mainArea = page.locator("main#main-content");
    const headerContentBox = await headerContent.boundingBox();
    expect(headerContentBox?.width).toBe(Math.min(width, 1180));
    for (const pageColumn of [alertRow, mainArea]) {
      const pageColumnBox = await pageColumn.boundingBox();
      expect(pageColumnBox?.x).toBe(headerContentBox?.x);
      expect(pageColumnBox?.width).toBe(headerContentBox?.width);
      await expect(pageColumn).toHaveCSS("padding-left", sidePadding);
    }
  });
}

test("test_tab_order_reaches_logout_then_language_switch_when_logged_in", async ({
  page,
}) => {
  await openLoggedInDashboard(page);
  const expectedTabOrder = [
    getHomeLink(page),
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

// The home link (site-header v2.2 spec.md §3, TASKS T-453).

test("test_home_link_opens_dashboard_when_logged_in", async ({ page }) => {
  await openLoggedInPageAtWidth(page, "/profile", 1440);
  await expect(getLogoutButton(page)).toBeVisible();
  const homeLink = getHomeLink(page);

  // The target itself is checked first: "/" would also end on /dashboard,
  // because the start page sends a logged-in user on.
  await expect(homeLink).toHaveAttribute("href", "/dashboard");
  await homeLink.click();

  await expect(page).toHaveURL(/\/dashboard$/);
});

test("test_home_link_opens_start_page_when_logged_out", async ({ page }) => {
  await openHydratedPage(page, "/login");
  const homeLink = getHomeLink(page);

  await expect(homeLink).toHaveAttribute("href", "/");
  await homeLink.click();

  await expect(page).toHaveURL((url) => url.pathname === "/");
});

test("test_home_link_has_aria_current_on_dashboard_when_logged_in", async ({
  page,
}) => {
  await openLoggedInDashboard(page);

  await expect(getHomeLink(page)).toHaveAttribute("aria-current", "page");
});

test("test_home_link_has_aria_current_on_start_page_when_logged_out", async ({
  page,
}) => {
  await openHydratedPage(page, "/");

  await expect(getHomeLink(page)).toHaveAttribute("aria-current", "page");
});

test("test_home_link_has_no_aria_current_on_login_page", async ({ page }) => {
  await openHydratedPage(page, "/login");

  await expect(getHomeLink(page)).toBeVisible();
  await expect(getHomeLink(page)).not.toHaveAttribute("aria-current");
});

test("test_home_link_has_the_app_name_as_accessible_name", async ({ page }) => {
  await openHydratedPage(page, "/login");
  const homeLink = getHomeLink(page);

  // The name comes from the sr-only copy alone: the logo and the visible
  // copy are hidden from screen readers.
  await expect(homeLink).toHaveAccessibleName("Behördenbrief Assistant");
  await expect(homeLink.locator("svg:not([aria-hidden='true'])")).toHaveCount(0);
  await expect(homeLink.locator("p[lang='de']")).toHaveCount(1);
});

test("test_home_link_shows_2px_ring_with_2px_offset_on_keyboard_focus", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const homeLink = getHomeLink(page);

  await page.keyboard.press("Tab");

  await expect(homeLink).toBeFocused();
  await expect(homeLink).toHaveCSS("outline-style", "solid");
  await expect(homeLink).toHaveCSS("outline-width", "2px");
  await expect(homeLink).toHaveCSS("outline-offset", "2px");
  // The light --ring #4338CA.
  await expect(homeLink).toHaveCSS("outline-color", "rgb(67, 56, 202)");
  await expect(homeLink).toHaveCSS("border-top-left-radius", "10px");
});

test("test_home_link_does_not_change_its_look_on_hover", async ({ page }) => {
  await openHydratedPage(page, "/login");
  const homeLink = getHomeLink(page);
  await expect(homeLink).toBeVisible();
  const readLook = () =>
    homeLink.evaluate((linkElement) => {
      const linkStyle = getComputedStyle(linkElement);
      return {
        backgroundColor: linkStyle.backgroundColor,
        color: linkStyle.color,
        opacity: linkStyle.opacity,
        scale: linkStyle.scale,
        textDecorationLine: linkStyle.textDecorationLine,
      };
    });
  const lookAtRest = await readLook();

  await homeLink.hover();

  await expect(homeLink).toHaveCSS("cursor", "pointer");
  expect(await readLook()).toEqual(lookAtRest);
  expect(lookAtRest.backgroundColor).toBe(transparentBackgroundColour);
  expect(lookAtRest.textDecorationLine).toBe("none");
});

/**
 * Give the middle of an element, for a mouse click at that place whatever
 * lies on top of it.
 *
 * @param element - The element; it must be visible.
 * @returns The x and y of its middle.
 */
async function getMiddle(element: Locator): Promise<{ x: number; y: number }> {
  await expect(element).toBeVisible();
  const elementBox = await element.boundingBox();
  return {
    x: (elementBox?.x ?? 0) + (elementBox?.width ?? 0) / 2,
    y: (elementBox?.y ?? 0) + (elementBox?.height ?? 0) / 2,
  };
}

/**
 * Press the mouse button down on the home link and keep it down.
 *
 * @param page - The Playwright page.
 * @returns The pressed link.
 */
async function pressHomeLinkDown(page: Page): Promise<Locator> {
  const homeLink = getHomeLink(page);
  const linkMiddle = await getMiddle(homeLink);
  await page.mouse.move(linkMiddle.x, linkMiddle.y);
  await page.mouse.down();
  expect(
    await homeLink.evaluate((linkElement) => linkElement.matches(":active")),
  ).toBe(true);
  return homeLink;
}

test("test_home_link_shrinks_when_pressed_and_motion_is_allowed", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openHydratedPage(page, "/login");

  const homeLink = await pressHomeLinkDown(page);

  await expect(homeLink).toHaveCSS("scale", "0.98");
  await expect(homeLink).toHaveCSS("transition-duration", "0.15s");
  await page.mouse.up();
});

test("test_home_link_does_not_shrink_when_pressed_with_reduced_motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");

  const homeLink = await pressHomeLinkDown(page);

  await expect(homeLink).toHaveCSS("scale", "none");
  await expect(homeLink).toHaveCSS("transition-property", "none");
  await page.mouse.up();
});

test("test_home_link_is_40px_high_with_a_mouse", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 800 });
  await openHydratedPage(page, "/login");
  const homeLink = getHomeLink(page);
  await expect(homeLink).toBeVisible();

  // The 32px logo and 4px above and below; `tap-target` acts only on touch
  // screens, so it changes neither the height nor the display here.
  const homeLinkBox = await homeLink.boundingBox();
  expect(homeLinkBox?.height).toBe(40);
  await expect(homeLink).toHaveCSS("min-height", "auto");
  await expect(homeLink).toHaveCSS("display", "flex");
});

for (const { width, sidePadding } of headerWidths) {
  test(`test_logo_and_app_name_keep_their_place_at_${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    await openHydratedPage(page, "/login");
    const header = page.getByRole("banner");

    // The place of site-header v2.1: the logo starts at the side padding,
    // the name follows after 8px (10px from 768px), and both sit in the
    // middle of the 64px bar. The padding of the link does not move them.
    const headerContentBox = await header.locator(":scope > div").boundingBox();
    const logoBox = await header
      .locator("svg[data-logo-mark]:visible")
      .boundingBox();
    const appNameBox = await header.locator('p[lang="de"]').boundingBox();
    const logoStart = (headerContentBox?.x ?? 0) + Number.parseFloat(sidePadding);
    const logoGap = width < 768 ? 8 : 10;
    expect(logoBox?.x).toBe(logoStart);
    expect(appNameBox?.x).toBe(logoStart + 32 + logoGap);
    for (const elementBox of [logoBox, appNameBox]) {
      expect((elementBox?.y ?? 0) + (elementBox?.height ?? 0) / 2).toBeCloseTo(
        32,
        1,
      );
    }
  });
}

for (const locale of ["en", "bn"] as const) {
  for (const isLoggedIn of [false, true]) {
    const loginState = isLoggedIn ? "logged_in" : "logged_out";

    test(`test_header_has_no_sideways_scroll_at_375px_when_${locale}_and_${loginState}`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await openPhoneHeader(page, locale, isLoggedIn);

      await expectNoHorizontalScroll(page);
    });

    test(`test_header_fits_at_200_percent_zoom_when_${locale}_and_${loginState}`, async ({
      page,
    }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await openPhoneHeader(page, locale, isLoggedIn);

      // A 1440 x 900 window at 200 % zoom has 720 x 450 CSS pixels.
      await page.setViewportSize({ width: 720, height: 450 });

      await expectNoHorizontalScroll(page);
      const header = page.getByRole("banner");
      const headerBox = await header.boundingBox();
      const appNameBox = await header.locator('p[lang="de"]').boundingBox();
      const controlsBox = await header
        .locator(":scope > div > div")
        .last()
        .boundingBox();
      expect(headerBox?.height).toBe(64);
      expect(
        (appNameBox?.x ?? 0) + (appNameBox?.width ?? 0),
      ).toBeLessThanOrEqual(controlsBox?.x ?? 0);
      expect(
        (controlsBox?.x ?? 0) + (controlsBox?.width ?? 0),
      ).toBeLessThanOrEqual(720 - 16);
    });
  }
}

/**
 * Open the language menu with the mouse and wait until it stands still.
 *
 * @param page - The Playwright page.
 */
async function openLanguageMenu(page: Page): Promise<void> {
  await page.locator("header").getByLabel("Language: EN").click();
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  await waitForAnimationsToEnd(menu);
}

// While a menu is open, a click on the header only closes the menu: the
// control under the click gets neither the focus nor the click (Design
// System v2.3, MEMORY D-307, TASKS T-453). The place of the control is
// read before the menu opens, and the mouse clicks at that place.

test("test_click_on_home_link_with_open_menu_only_closes_the_menu", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const linkMiddle = await getMiddle(getHomeLink(page));
  await openLanguageMenu(page);

  await page.mouse.click(linkMiddle.x, linkMiddle.y);

  await expect(getEnglishTrigger(page)).toBeFocused();
  await expect(page.getByRole("menu")).toBeHidden();
  await expect(page).toHaveURL(/\/login$/);
});

test("test_click_on_logout_with_open_menu_sends_no_logout_request", async ({
  page,
}) => {
  const logoutRequestUrls: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/auth/v1/logout")) {
      logoutRequestUrls.push(request.url());
    }
  });
  await mockSupabaseLogout(page);
  await openLoggedInDashboard(page);
  const logoutMiddle = await getMiddle(getLogoutButton(page));
  await openLanguageMenu(page);

  await page.mouse.click(logoutMiddle.x, logoutMiddle.y);

  await expect(getEnglishTrigger(page)).toBeFocused();
  await expect(page.getByRole("menu")).toBeHidden();
  await expect(getLogoutButton(page)).toBeVisible();
  await expect(page).toHaveURL(/\/dashboard$/);
  expect(logoutRequestUrls).toEqual([]);
});

test("test_click_on_theme_switch_with_open_menu_only_closes_the_menu", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const themeTrigger = page.getByRole("button", { name: "Theme: System" });
  const themeTriggerMiddle = await getMiddle(themeTrigger);
  await openLanguageMenu(page);

  await page.mouse.click(themeTriggerMiddle.x, themeTriggerMiddle.y);

  await expect(getEnglishTrigger(page)).toBeFocused();
  await expect(page.getByRole("menu")).toBeHidden();
  await expect(themeTrigger).toHaveAttribute("aria-expanded", "false");
});

test("test_click_on_the_trigger_of_an_open_menu_closes_its_menu", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const triggerMiddle = await getMiddle(getEnglishTrigger(page));
  await openLanguageMenu(page);

  await page.mouse.click(triggerMiddle.x, triggerMiddle.y);

  await expect(page.getByRole("menu")).toBeHidden();
  await expect(getEnglishTrigger(page)).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  await expect(getEnglishTrigger(page)).toBeFocused();
});

test("test_open_menu_trigger_takes_clicks_and_the_other_switch_does_not", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const triggerMiddle = await getMiddle(getEnglishTrigger(page));
  const themeTriggerMiddle = await getMiddle(getThemeTrigger(page));
  await openLanguageMenu(page);

  // What a press at each place reaches while the language menu is open:
  // its own trigger still takes it (with its hover look, as on main); the
  // rest of the header lets it through to the click blocker of the menu.
  const pressTargets = await getEnglishTrigger(page).evaluate(
    (triggerElement, places) => {
      const elementAtTrigger = document.elementFromPoint(
        places.trigger.x,
        places.trigger.y,
      );
      const elementAtThemeTrigger = document.elementFromPoint(
        places.themeTrigger.x,
        places.themeTrigger.y,
      );
      return {
        isTriggerHit:
          elementAtTrigger !== null && triggerElement.contains(elementAtTrigger),
        isHeaderHitAtThemeTrigger: elementAtThemeTrigger?.closest("header") != null,
      };
    },
    { trigger: triggerMiddle, themeTrigger: themeTriggerMiddle },
  );
  expect(pressTargets).toEqual({
    isTriggerHit: true,
    isHeaderHitAtThemeTrigger: false,
  });
});

function getThemeTrigger(page: Page) {
  return page.locator("header").getByLabel("Theme: System");
}

// The header controls that lie next to an open language menu, each on a
// page where its click would be seen: what it does on a normal click.
const controlsNextToOpenMenu: {
  name: string;
  openPage: (page: Page) => Promise<void>;
  getControl: (page: Page) => Locator;
  expectNormalClickWorked: (page: Page, logoutUrls: string[]) => Promise<void>;
}[] = [
  {
    name: "home_link",
    openPage: (page) => openHydratedPage(page, "/login"),
    getControl: getHomeLink,
    expectNormalClickWorked: async (page) => {
      await expect(page).toHaveURL(/:\d+\/$/);
    },
  },
  {
    name: "logout_button",
    openPage: async (page) => {
      await mockSupabaseLogout(page);
      await openLoggedInDashboard(page);
    },
    getControl: getLogoutButton,
    expectNormalClickWorked: async (_page, logoutUrls) => {
      await expect.poll(() => logoutUrls.length).toBe(1);
    },
  },
  {
    name: "theme_switch",
    openPage: (page) => openHydratedPage(page, "/login"),
    getControl: getThemeTrigger,
    expectNormalClickWorked: async (page) => {
      await expect(getThemeTrigger(page)).toHaveAttribute(
        "aria-expanded",
        "true",
      );
    },
  },
];

/**
 * Collect the URLs of all logout requests of a page.
 *
 * @param page - The Playwright page.
 * @returns The list; it grows with each logout request.
 */
function collectLogoutUrls(page: Page): string[] {
  const logoutUrls: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/auth/v1/logout")) {
      logoutUrls.push(request.url());
    }
  });
  return logoutUrls;
}

/**
 * Write each step of a press into `data-press-order` of <html>, in the
 * order in which the browser reports it: the pointer events with the place
 * they reach ("control" for a header link or button, else "page"), and
 * "menu-closed" when the language trigger is no longer expanded.
 *
 * @param page - The Playwright page, with the language menu open.
 */
async function recordPressOrder(page: Page): Promise<void> {
  await getEnglishTrigger(page).evaluate((triggerElement) => {
    const steps: string[] = [];
    const addStep = (step: string) => {
      steps.push(step);
      document.documentElement.dataset.pressOrder = steps.join(" ");
    };
    for (const eventName of ["pointerdown", "pointerup", "touchend", "click"]) {
      window.addEventListener(
        eventName,
        (event) => {
          const isOnControl =
            event.target instanceof Element &&
            event.target.closest("header a, header button") !== null;
          addStep(`${eventName}:${isOnControl ? "control" : "page"}`);
        },
        { capture: true },
      );
    }
    new MutationObserver(() => {
      if (triggerElement.getAttribute("aria-expanded") === "false") {
        addStep("menu-closed");
      }
    }).observe(triggerElement, { attributeFilter: ["aria-expanded"] });
  });
}

/**
 * Expect that a press beside the open language menu only closed the menu.
 *
 * @param page - The Playwright page.
 * @param pathBefore - The path of the page before the press.
 * @param logoutUrls - The logout requests of the page so far.
 */
async function expectPressOnlyClosedTheMenu(
  page: Page,
  pathBefore: string,
  logoutUrls: string[],
): Promise<void> {
  await expect(getEnglishTrigger(page)).toBeFocused();
  await expect(page.getByRole("menu")).toHaveCount(0);
  expect(new URL(page.url()).pathname).toBe(pathBefore);
  expect(logoutUrls).toEqual([]);
}

for (const headerControl of controlsNextToOpenMenu) {
  test(`test_slow_press_on_${headerControl.name}_with_open_menu_only_closes_it`, async ({
    page,
  }) => {
    const logoutUrls = collectLogoutUrls(page);
    await headerControl.openPage(page);
    const pathBefore = new URL(page.url()).pathname;
    const controlMiddle = await getMiddle(headerControl.getControl(page));
    await openLanguageMenu(page);
    await recordPressOrder(page);

    // A person holds the button longer than the menu needs to close, so
    // the button is released when the header takes clicks again.
    await page.mouse.move(controlMiddle.x, controlMiddle.y);
    await page.mouse.down();
    await expect(getEnglishTrigger(page)).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    await page.mouse.up();

    await expect(page.locator("html")).toHaveAttribute(
      "data-press-order",
      /pointerup/,
    );
    await expect(page.locator("html")).not.toHaveAttribute(
      "data-press-order",
      /click:control/,
    );
    await expectPressOnlyClosedTheMenu(page, pathBefore, logoutUrls);
  });

  test(`test_click_on_${headerControl.name}_works_after_the_menu_closed`, async ({
    page,
  }) => {
    const logoutUrls = collectLogoutUrls(page);
    await headerControl.openPage(page);
    const controlMiddle = await getMiddle(headerControl.getControl(page));
    await openLanguageMenu(page);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toHaveCount(0);

    await page.mouse.click(controlMiddle.x, controlMiddle.y);

    await headerControl.expectNormalClickWorked(page, logoutUrls);
  });
}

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

  for (const width of [375, 1024]) {
    test(`test_home_link_is_44px_high_in_touch_mode_at_${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 800 });
      await openHydratedPage(page, "/login");
      const homeLink = getHomeLink(page);
      await expect(homeLink).toBeVisible();

      // At least 44px; on phones the two-line name already makes it 44px,
      // from 768px the touch rule does. It stays inside the 64px bar.
      const homeLinkBox = await homeLink.boundingBox();
      expect(homeLinkBox?.height ?? 0).toBeGreaterThanOrEqual(44);
      expect(homeLinkBox?.height ?? 0).toBeLessThan(46);
      const headerBox = await page.getByRole("banner").boundingBox();
      expect(headerBox?.height).toBe(64);
    });
  }

  test("test_tap_far_outside_an_open_menu_focuses_its_trigger", async ({
    page,
  }) => {
    await openHydratedPage(page, "/login");
    const triggerMiddle = await getMiddle(getEnglishTrigger(page));
    await page.touchscreen.tap(triggerMiddle.x, triggerMiddle.y);
    await waitForAnimationsToEnd(page.getByRole("menu"));

    // On touch the browser sends mousedown only after pointerup; the menu
    // closes on that mousedown, and the trigger must still get the focus.
    await page.touchscreen.tap(4, 400);

    await expect(getEnglishTrigger(page)).toBeFocused();
    await expect(page.getByRole("menu")).toHaveCount(0);
  });

  for (const headerControl of controlsNextToOpenMenu) {
    test(`test_tap_on_${headerControl.name}_with_open_menu_only_closes_the_menu`, async ({
      page,
    }) => {
      const logoutUrls = collectLogoutUrls(page);
      await headerControl.openPage(page);
      const pathBefore = new URL(page.url()).pathname;
      const controlMiddle = await getMiddle(headerControl.getControl(page));
      const triggerMiddle = await getMiddle(getEnglishTrigger(page));
      await page.touchscreen.tap(triggerMiddle.x, triggerMiddle.y);
      await waitForAnimationsToEnd(page.getByRole("menu"));
      await recordPressOrder(page);

      await page.touchscreen.tap(controlMiddle.x, controlMiddle.y);

      // The browser sends the click of a tap only after the finger is
      // lifted, when the menu is already closed.
      await expect(page.locator("html")).toHaveAttribute(
        "data-press-order",
        /menu-closed.* click:/,
      );
      await expect(page.locator("html")).not.toHaveAttribute(
        "data-press-order",
        /click:control/,
      );
      await expectPressOnlyClosedTheMenu(page, pathBefore, logoutUrls);
    });

    test(`test_tap_on_${headerControl.name}_works_after_the_menu_closed`, async ({
      page,
    }) => {
      const logoutUrls = collectLogoutUrls(page);
      await headerControl.openPage(page);
      const controlMiddle = await getMiddle(headerControl.getControl(page));
      await openLanguageMenu(page);
      await page.keyboard.press("Escape");
      await expect(page.getByRole("menu")).toHaveCount(0);

      await page.touchscreen.tap(controlMiddle.x, controlMiddle.y);

      await headerControl.expectNormalClickWorked(page, logoutUrls);
    });
  }

  test("test_logout_button_is_44px_square_below_768px_in_touch_mode", async ({
    page,
  }) => {
    await openPhoneHeader(page, "en", true);

    const logoutBox = await getLogoutButton(page).boundingBox();
    expect(logoutBox?.width).toBe(44);
    expect(logoutBox?.height).toBe(44);
  });
});
