/**
 * E2E tests of the site footer (docs/design/site-footer/v1.0/spec.md, TASKS
 * T-454): one footer at the end of every page, at the bottom of the window
 * on a short page and under the content on a long one, its layout at the
 * four widths, the link states, the touch sizes, the focus order, and the
 * year of the browser clock in Berlin.
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getTokenColour,
  getVerticalGap,
} from "@/tests/e2e/support/layout-helpers";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
  mockAdminAccessCheckByAssuranceLevel,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import {
  buildMockTotpFactor,
  holdSupabaseTokenRefresh,
  mockSupabaseMfa,
  startLoggedIn,
  startWithExpiredSession,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  type EndToEndLocale,
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const legalLinkNames = ["Impressum", "Datenschutz", "AGB"];

/** One page of the app: how to open it. */
type PageCase = {
  name: string;
  path: string;
  prepare?: (page: Page) => Promise<void>;
};

const pageCases: PageCase[] = [
  { name: "start", path: "/" },
  { name: "login", path: "/login" },
  { name: "register", path: "/register" },
  { name: "verify_code", path: "/verify-code" },
  { name: "reset_password", path: "/reset-password" },
  { name: "not_found", path: "/page-that-does-not-exist" },
  {
    name: "complete_profile",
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
    name: "dashboard",
    path: "/dashboard",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
  },
  {
    name: "profile",
    path: "/profile",
    prepare: async (page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
      await mockSupabaseMfa(page);
    },
  },
  {
    name: "admin_gate",
    path: "/admin/authorities",
    prepare: async (page) => {
      await startLoggedIn(page, { assuranceLevel: "aal1", factors: [] });
      await mockSupabaseMfa(page, []);
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAccessCheckByAssuranceLevel(page);
    },
  },
  {
    name: "admin_authorities",
    path: "/admin/authorities",
    prepare: async (page) => {
      await startLoggedIn(page, {
        assuranceLevel: "aal2",
        factors: [buildMockTotpFactor("verified")],
      });
      await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
      await mockAdminAuthorities(page, [buildMockAuthority(1)]);
    },
  },
];

/**
 * Give where the page, the main area and the footer end, in page pixels.
 *
 * @param page - The Playwright page.
 * @returns The edges and the height of the window.
 */
async function getPageEdges(page: Page) {
  return page.evaluate(() => {
    const mainBox = document.querySelector("main")?.getBoundingClientRect();
    const footerBox = document
      .querySelector("body > footer")
      ?.getBoundingClientRect();
    return {
      mainBottom: Math.round((mainBox?.bottom ?? Number.NaN) + window.scrollY),
      footerTop: Math.round((footerBox?.top ?? Number.NaN) + window.scrollY),
      footerBottom: Math.round(
        (footerBox?.bottom ?? Number.NaN) + window.scrollY,
      ),
      pageHeight: document.documentElement.scrollHeight,
      windowHeight: window.innerHeight,
    };
  });
}

for (const { name, path, prepare } of pageCases) {
  test(`test_${name}_page_ends_with_footer_last_in_tab_order`, async ({
    page,
  }) => {
    await prepare?.(page);
    await openHydratedPage(page, path);
    if (name !== "start") {
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    }

    // One footer, the last part of the page (spec.md §2).
    await expect(page.getByRole("contentinfo")).toHaveCount(1);
    const pageEdges = await getPageEdges(page);
    expect(pageEdges.footerTop).toBe(pageEdges.mainBottom);
    expect(pageEdges.footerBottom).toBe(pageEdges.pageHeight);

    // Its three links are the last focus stops of the page (spec.md §6).
    const lastFocusStops = await page.evaluate(() =>
      Array.from(
        document.querySelectorAll<HTMLElement>(
          "body a[href], body button, body input, body summary, body [tabindex='0']",
        ),
      )
        .filter((element) => element.checkVisibility())
        .slice(-3)
        .map((element) => element.textContent),
    );
    expect(lastFocusStops).toEqual(legalLinkNames);
  });
}

test("test_footer_sits_at_window_bottom_when_page_is_short", async ({ page }) => {
  await openPageAtWidth(page, "/verify-code", 1440);

  const pageEdges = await getPageEdges(page);

  expect(pageEdges.footerBottom).toBe(pageEdges.windowHeight);
  expect(pageEdges.pageHeight).toBe(pageEdges.windowHeight);
});

test("test_footer_never_covers_content_when_page_is_long", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 600 });
  await openHydratedPage(page, "/register");

  const pageEdges = await getPageEdges(page);

  // The page is longer than the window and ends with the footer.
  expect(pageEdges.pageHeight).toBeGreaterThan(pageEdges.windowHeight);
  expect(pageEdges.footerTop).toBe(pageEdges.mainBottom);
  expect(pageEdges.footerBottom).toBe(pageEdges.pageHeight);
});

// From 768px one row, below two rows (spec.md §3); the padding of the
// header: 16 / 24 / 40px (spec.md §2).
for (const { width, sidePadding, isOneRow } of [
  { width: 1440, sidePadding: 130 + 40, isOneRow: true },
  { width: 1024, sidePadding: 40, isOneRow: true },
  { width: 768, sidePadding: 24, isOneRow: true },
  { width: 375, sidePadding: 16, isOneRow: false },
]) {
  test(`test_footer_layout_follows_the_design_at_${width}px`, async ({ page }) => {
    await openPageAtWidth(page, "/login", width);

    const footerBox = await getBox(page, "footer");
    const markBox = await getBox(page, "footer svg");
    const copyrightBox = await getBox(
      page,
      "[data-slot='site-footer-copyright']",
    );
    const listBox = await getBox(page, "footer ul");
    const lastLinkBox = await getBox(page, "footer li:last-child a");

    expect(markBox.x).toBeCloseTo(sidePadding, 0);
    expect(copyrightBox.x - (markBox.x + markBox.width)).toBeCloseTo(8, 0);
    if (isOneRow) {
      // The links end at the right edge, centred on the same line.
      expect(lastLinkBox.x + lastLinkBox.width).toBeCloseTo(
        width - sidePadding,
        0,
      );
      expect(markBox.y + markBox.height / 2).toBeCloseTo(
        listBox.y + listBox.height / 2,
        0,
      );
      expect(Math.round(markBox.y - footerBox.y)).toBe(28);
    } else {
      // The links sit 12px under the copyright line, both on the left.
      const firstLinkBox = await getBox(page, "footer li:first-child a");
      expect(firstLinkBox.x).toBeCloseTo(sidePadding, 0);
      expect(getVerticalGap(markBox, listBox)).toBe(12);
      expect(Math.round(markBox.y - footerBox.y)).toBe(24);
    }
  });
}

test("test_footer_text_and_links_have_the_design_look", async ({ page }) => {
  await openHydratedPage(page, "/login");
  const subtleForegroundColour = await getTokenColour(
    page,
    "--subtle-foreground",
  );

  const copyrightLine = page.locator("[data-slot='site-footer-copyright']");
  await expect(copyrightLine).toHaveCSS("font-size", "13px");
  await expect(copyrightLine).toHaveCSS("line-height", "18px");
  await expect(copyrightLine).toHaveCSS("font-weight", "400");
  await expect(copyrightLine).toHaveCSS("color", subtleForegroundColour);
  const firstLink = page.getByRole("contentinfo").getByRole("link").first();
  await expect(firstLink).toHaveCSS("font-size", "13px");
  await expect(firstLink).toHaveCSS("color", subtleForegroundColour);
  // At rest the underline is there but clear, so it can fade in.
  await expect(firstLink).toHaveCSS("text-decoration-color", "rgba(0, 0, 0, 0)");
});

test("test_footer_bengali_line_height_is_at_least_1_6", async ({ page }) => {
  await setLocaleCookie(page, "bn");
  await openHydratedPage(page, "/login");

  const copyrightLine = page.locator("[data-slot='site-footer-copyright']");

  // 13/21px (DESIGN_HANDOFF §3.3).
  await expect(copyrightLine).toHaveCSS("line-height", "21px");
});

test("test_footer_link_shows_hover_and_focus_state", async ({ page }) => {
  await openHydratedPage(page, "/login");
  const foregroundColour = await getTokenColour(page, "--foreground");
  const firstLink = page.getByRole("contentinfo").getByRole("link").first();

  // Hover: --foreground with an underline in the text colour (spec.md §4).
  await firstLink.hover();
  await expect(firstLink).toHaveCSS("color", foregroundColour);
  await expect(firstLink).toHaveCSS("text-decoration-color", foregroundColour);
  await expect(firstLink).toHaveCSS("text-underline-offset", "3px");

  // Focus with the keyboard: the 2px ring with 2px space.
  await page
    .getByRole("link", { name: "Confirm your email with a code" })
    .focus();
  await page.keyboard.press("Tab");
  await expect(firstLink).toBeFocused();
  await expect(firstLink).toHaveCSS("outline-width", "2px");
  await expect(firstLink).toHaveCSS("outline-offset", "2px");
});

test.describe("touch mode", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("test_footer_links_are_at_least_44px_in_touch_mode", async ({ page }) => {
    await openPageAtWidth(page, "/verify-code", 375);

    const linkSizes = await page
      .getByRole("contentinfo")
      .getByRole("link")
      .evaluateAll((footerLinks) =>
        footerLinks.map((footerLink) => {
          const linkBox = footerLink.getBoundingClientRect();
          return Math.round(Math.min(linkBox.width, linkBox.height)) >= 44;
        }),
      );

    expect(linkSizes).toEqual([true, true, true]);
  });
});

for (const locale of endToEndLocales) {
  // 1280px at 200 % zoom leaves 640 CSS pixels (DESIGN_HANDOFF §5).
  for (const width of [320, 640]) {
    test(`test_footer_causes_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openPageAtWidth(page, "/verify-code", width);

      await expectNoHorizontalScroll(page);
      const pageEdges = await getPageEdges(page);
      expect(pageEdges.footerTop).toBe(pageEdges.mainBottom);
      expect(pageEdges.pageHeight).toBe(pageEdges.windowHeight);
    });
  }

  test(`test_footer_has_no_axe_violations_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await openHydratedPage(page, "/verify-code");

    expect(await findAxeViolations(page)).toEqual([]);
  });

  test(`test_footer_year_follows_browser_clock_in_berlin_in_${locale}`, async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("console", (message) => {
      // The legal pages are not built, so their prefetch answers 404.
      if (message.type() === "error" && !message.text().includes("404")) {
        consoleErrors.push(message.text());
      }
    });
    page.on("pageerror", (error) => consoleErrors.push(error.message));
    // 00:00 on 1 January 2031 in Berlin, still 2030 in UTC.
    await page.clock.setFixedTime(new Date("2030-12-31T23:00:00Z"));
    await setLocaleCookie(page, locale);

    await openHydratedPage(page, "/verify-code");

    // Western digits, no thousands separator, and no hydration warning.
    await expect(
      page.locator("[data-slot='site-footer-copyright']"),
    ).toContainText("© 2031 Behördenbrief Assistant.");
    expect(consoleErrors).toEqual([]);
  });
}

test("test_footer_shows_while_the_login_is_checked", async ({ page }) => {
  await startWithExpiredSession(page);
  await holdSupabaseTokenRefresh(page);

  await page.goto("/login");

  await expect(
    page.getByRole("status").filter({ hasText: "Checking your login" }),
  ).toBeVisible();
  await expect(page.getByRole("contentinfo")).toBeVisible();
});
