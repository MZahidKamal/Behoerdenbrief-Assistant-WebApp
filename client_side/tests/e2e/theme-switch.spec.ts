/**
 * E2E tests of the theme switch on the production build (TASKS T-437,
 * Design System v2.1 spec.md §3.1, §3.2): both themes on every built
 * page, the script before the first paint, the menu by keyboard, reduce
 * motion and the touch size.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  buildOwnAccountResponse,
  mockAdminAccessCheck,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  mockSupabaseMfa,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import { openHydratedPage } from "@/tests/e2e/support/page-helpers";
import {
  findFramesWithoutDarkTheme,
  readFrameClassNames,
  sampleHtmlClassInEveryFrame,
  storeThemeChoiceBeforeEveryLoad,
  themeScriptPath,
  waitForHydrationAndThirtyFrames,
} from "@/tests/e2e/support/theme-helpers";

// One built page: its name in the test name, its path, and what it needs
// before it opens (a mocked login and account for the user pages).
type ThemePageCase = {
  pageName: string;
  path: string;
  prepare?: (page: Page) => Promise<void>;
};

const themePageCases: ThemePageCase[] = [
  { pageName: "login", path: "/login" },
  { pageName: "register", path: "/register" },
  { pageName: "verify_code", path: "/verify-code" },
  { pageName: "reset_password", path: "/reset-password" },
  { pageName: "not_found", path: "/page-that-does-not-exist" },
  {
    pageName: "dashboard",
    path: "/dashboard",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
  },
  {
    pageName: "profile",
    path: "/profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
      // The security card reads the 2FA state (MEMORY D-292).
      await mockSupabaseMfa(page);
    },
  },
  {
    // A verified account without an address (UserRouteGuard).
    pageName: "complete_profile",
    path: "/complete-profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(
        page,
        buildOwnAccountResponse({
          account_status: "verified",
          is_profile_complete: false,
          address: null,
        }),
      );
    },
  },
  {
    // An admin with a verified factor at aal2 (MEMORY D-293).
    pageName: "admin",
    path: "/admin",
    prepare: async (page) => {
      await startLoggedIn(page, {
        assuranceLevel: "aal2",
        factors: [buildMockTotpFactor("verified")],
      });
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAccessCheck(page);
    },
  },
];

for (const theme of ["light", "dark"] as const) {
  for (const pageCase of themePageCases) {
    test(`test_${pageCase.pageName}_has_no_axe_violations_in_${theme}_theme`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await pageCase.prepare?.(page);
      await openHydratedPage(page, pageCase.path);
      await page.waitForLoadState("networkidle");
      await expect(page.locator("html")).toHaveClass(
        new RegExp(`\\b${theme}\\b`),
      );

      // WCAG 2.2 AA contrast in both themes (DESIGN_HANDOFF §5).
      const axeViolations = await findAxeViolations(page);
      expect(axeViolations).toEqual([]);
    });
  }
}

test("test_open_theme_menu_has_no_axe_violations_in_dark_theme", async ({
  page,
}) => {
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Theme: Dark" }).click();
  await expect(page.getByRole("menu")).toBeVisible();

  const axeViolations = await findAxeViolations(page);
  expect(axeViolations).toEqual([]);
});

test("test_theme_script_tag_is_in_the_head_of_the_built_page", async ({
  request,
}) => {
  const loginPageResponse = await request.get("/login");
  const loginPageHtml = await loginPageResponse.text();

  // One tag without async or defer inside <head>: the parser runs it
  // before any visible content.
  const themeScriptTags =
    loginPageHtml.match(/<script[^>]*src="\/theme-preference\.js"[^>]*>/g) ??
    [];
  expect(themeScriptTags).toHaveLength(1);
  const themeScriptTag = themeScriptTags[0] ?? "";
  expect(themeScriptTag).not.toMatch(/\s(async|defer)\b/);
  const themeScriptTagIndex = loginPageHtml.indexOf(themeScriptTag);
  expect(themeScriptTagIndex).toBeGreaterThan(loginPageHtml.indexOf("<head"));
  expect(themeScriptTagIndex).toBeLessThan(loginPageHtml.indexOf("</head>"));
});

test("test_theme_script_is_served_with_max_age_0_for_updates", async ({
  page,
}) => {
  const themeScriptResponsePromise = page.waitForResponse(
    (response) => new URL(response.url()).pathname === themeScriptPath,
  );
  await page.goto("/login");
  const themeScriptResponse = await themeScriptResponsePromise;

  // Same origin, and the browser asks again on every load, so a changed
  // file reaches the user at once. The service worker keeps no cache
  // (MEMORY D-149).
  expect(themeScriptResponse.status()).toBe(200);
  expect(new URL(themeScriptResponse.url()).origin).toBe(
    new URL(page.url()).origin,
  );
  expect(themeScriptResponse.headers()["cache-control"]).toMatch(
    /max-age=0/,
  );
});

test("test_stored_dark_choice_is_painted_in_the_first_built_frame", async ({
  page,
}) => {
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await sampleHtmlClassInEveryFrame(page);

  await page.goto("/login");
  await waitForHydrationAndThirtyFrames(page);

  const frameClassNames = await readFrameClassNames(page);
  expect(frameClassNames[0]?.split(" ")).toContain("dark");
});

test("test_reload_with_dark_choice_paints_no_light_frame", async ({
  page,
}) => {
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await sampleHtmlClassInEveryFrame(page);
  await page.goto("/login");
  await waitForHydrationAndThirtyFrames(page);

  await page.reload();
  await waitForHydrationAndThirtyFrames(page);

  // No theme flash on reload (TASKS T-437).
  const frameClassNames = await readFrameClassNames(page);
  expect(findFramesWithoutDarkTheme(frameClassNames)).toEqual([]);
});

test("test_system_theme_follows_the_browser_colour_scheme", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await openHydratedPage(page, "/login");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  // A change of the system setting while the page is open.
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveClass(/\blight\b/);
  await expect(
    page.getByRole("button", { name: "Theme: System" }),
  ).toBeVisible();
});

test("test_chosen_theme_stays_after_reload_and_on_the_next_page", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Theme: System" }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  await openHydratedPage(page, "/login");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(page.getByRole("button", { name: "Theme: Dark" })).toBeVisible();

  await openHydratedPage(page, "/register");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
});

test("test_theme_menu_works_by_keyboard_and_returns_the_focus", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const themeTrigger = page.getByRole("button", { name: "Theme: System" });

  // Focus order: the theme switch comes right after the language switch
  // (spec.md §3.2).
  await page.getByRole("button", { name: "Language: EN" }).focus();
  await page.keyboard.press("Tab");
  await expect(themeTrigger).toBeFocused();

  // Opening focuses the checked item, not the first one (MEMORY K-75,
  // spec.md §3.2); arrows move between items; a choice closes the menu
  // and returns the focus.
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("menuitemradio", { name: "System" }),
  ).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(page.getByRole("menuitemradio", { name: "Dark" })).toBeFocused();
  await page.keyboard.press("Enter");

  await expect(page.getByRole("menu")).toBeHidden();
  await expect(page.getByRole("button", { name: "Theme: Dark" })).toBeFocused();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
});

test("test_arrow_down_after_mouse_open_goes_to_item_after_checked", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Theme: System" }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  // A mouse open focuses the checked item (MEMORY K-75), so the arrow
  // key moves on from it, not from the first item.
  await page.getByRole("button", { name: "Theme: Dark" }).click();
  await expect(page.getByRole("menuitemradio", { name: "Dark" })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(
    page.getByRole("menuitemradio", { name: "System" }),
  ).toBeFocused();
});

test("test_theme_menu_has_no_motion_with_reduced_motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Theme: System" }).click();
  const themeMenu = page.getByRole("menu");
  await expect(themeMenu).toBeVisible();

  // Every transition and animation of the menu is at most 0.01 ms
  // (DESIGN_HANDOFF §5).
  const menuDurations = await themeMenu.evaluate((menuElement) => {
    const menuStyle = getComputedStyle(menuElement);
    return `${menuStyle.transitionDuration},${menuStyle.animationDuration}`
      .split(",")
      .map((duration) => Number.parseFloat(duration));
  });
  expect(Math.max(...menuDurations)).toBeLessThanOrEqual(0.00001);
});

test("test_theme_menu_closes_without_animation_with_reduced_motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHydratedPage(page, "/login");
  const themeTrigger = page.getByRole("button", { name: "Theme: System" });
  await themeTrigger.click();
  await expect(page.getByRole("menu")).toBeVisible();

  await page.keyboard.press("Escape");

  // Design System v2.2 spec.md §3.6 item 1: with "reduce motion" the menu
  // closes without animation, so it is gone two frames later.
  const isMenuGone = await page.evaluate(async () => {
    await new Promise((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(resolve));
    });
    return (
      document.querySelector('[data-slot="dropdown-menu-content"]') === null
    );
  });
  expect(isMenuGone).toBe(true);
  await expect(themeTrigger).toBeFocused();
});

test("test_hovered_menu_item_uses_dark_accent_in_dark_theme", async ({
  page,
}) => {
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await openHydratedPage(page, "/login");
  await page.getByRole("button", { name: "Theme: Dark" }).click();
  const lightItem = page.getByRole("menuitemradio", { name: "Light" });
  await expect(lightItem).toBeVisible();

  await lightItem.hover();

  // Design System v2.2 spec.md §5.6: dark --accent #242B44 (--foreground
  // at 10 %), the hover of menu items.
  await expect(lightItem).toHaveCSS("background-color", "rgb(36, 43, 68)");
});

test("test_midnight_panel_stays_dark_navy_in_both_themes", async ({
  page,
}) => {
  await openHydratedPage(page, "/login");
  const midnightPanel = page.locator('[data-slot="midnight-panel"]');
  const readBackground = (element: Element) =>
    getComputedStyle(element).backgroundColor;
  const panelBackgroundInLightTheme = await midnightPanel.evaluate(
    readBackground,
  );
  const pageBackgroundInLightTheme = await page
    .locator("body")
    .evaluate(readBackground);

  await page.getByRole("button", { name: "Theme: System" }).click();
  await page.getByRole("menuitemradio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  const panelBackgroundInDarkTheme = await midnightPanel.evaluate(
    readBackground,
  );

  // The panel has the class "dark" (MEMORY D-297 Q2 A).
  expect(panelBackgroundInDarkTheme).toBe(panelBackgroundInLightTheme);
  expect(panelBackgroundInLightTheme).not.toBe(pageBackgroundInLightTheme);
});

test("test_theme_trigger_is_32px_square_with_a_mouse", async ({ page }) => {
  await openHydratedPage(page, "/login");

  // Site header v2.0 spec.md §2: a 32px header control.
  const triggerBox = await page
    .getByRole("button", { name: "Theme: System" })
    .boundingBox();
  expect([triggerBox?.width, triggerBox?.height]).toEqual([32, 32]);
});

test.describe("touch mode", () => {
  // A touch screen: (pointer: coarse) matches (mock-probes.spec.ts).
  test.use({ hasTouch: true, isMobile: true });

  test("test_theme_trigger_is_44px_square_in_touch_mode", async ({ page }) => {
    await openHydratedPage(page, "/login");

    // 44px touch targets (DESIGN_HANDOFF §5).
    const triggerBox = await page
      .getByRole("button", { name: "Theme: System" })
      .boundingBox();
    expect([triggerBox?.width, triggerBox?.height]).toEqual([44, 44]);
  });
});
