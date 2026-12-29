/**
 * E2E tests of the navigation of the user area (SCREENS §2.1, UI_DESIGN
 * §7.2, TASKS T-458): a bar under the site header from 768px, a bar at the
 * bottom of the window below it. The tests check functions, places, focus
 * and texts; the look has its pictures in tests/visual/.
 */
import type { Locator, Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { builtPages, openBuiltPage } from "@/tests/e2e/support/built-pages";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
  mockGetSubscription,
} from "@/tests/e2e/support/mock-api";
import { mockLetterHistory } from "@/tests/e2e/support/mock-letter-history";
import {
  type EndToEndLocale,
  homeLinkText,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import { buildLetterListItem } from "@/tests/support/letter-list-item";

const navigationSelector = "[data-slot='user-navigation']";
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const adminAccount = buildOwnAccountResponse({ role: "admin" });

// The size of a small phone, so the pages are longer than the window.
const phoneSize = { width: 375, height: 667 };

// The item of a later task; its text is only an example of a usual length.
const laterItemTexts = { en: ["Reminders"], bn: ["রিমাইন্ডার"] };

/** The navigation landmark by its English name. */
function getNavigation(page: Page): Locator {
  return page.getByRole("navigation", { name: "Main navigation" });
}

/**
 * Open a user page in a phone window of the given size.
 *
 * @param page - The Playwright page.
 * @param path - The path to open.
 * @param size - The size of the window.
 */
async function openOnPhone(
  page: Page,
  path: string,
  size = phoneSize,
): Promise<void> {
  await openLoggedInPageAtWidth(page, path, size.width);
  await page.setViewportSize(size);
  await expect(page.locator(navigationSelector)).toBeVisible();
}

/**
 * Wait for the part of a user page that loads by its own request after the
 * account, so the page has its final height.
 *
 * @param page - The Playwright page, in English.
 * @param path - The path of the open page.
 */
async function expectFullPageContent(page: Page, path: string): Promise<void> {
  const lastLoadedParts: Record<string, Locator> = {
    "/dashboard": page.getByRole("progressbar"),
    "/profile": page.getByRole("button", { name: "Turn on 2FA" }),
    "/subscription": page.getByRole("region", {
      name: englishMessages.subscription.planTitle,
    }),
    "/upload": page.getByRole("region", {
      name: englishMessages.letterUpload.tipsTitle,
    }),
    "/letters": page.getByText("Page 1 of 1"),
  };
  await expect(lastLoadedParts[path]).toBeVisible();
}

/**
 * Tell whether a click in the middle of the bar would reach the bar.
 *
 * @param page - The Playwright page.
 * @returns True when the bar is on top and takes clicks.
 */
async function isBarOnTop(page: Page): Promise<boolean> {
  return page.locator(navigationSelector).evaluate((navigation) => {
    const { left, top, width, height } = navigation.getBoundingClientRect();
    const topElement = document.elementFromPoint(
      left + width / 2,
      top + height / 2,
    );
    return (
      navigation.contains(topElement) &&
      getComputedStyle(navigation).opacity === "1"
    );
  });
}

/**
 * Check that no text of the navigation is cut, no item leaves the window
 * and no two items overlap.
 *
 * @param page - The Playwright page.
 */
async function expectNavigationFits(page: Page): Promise<void> {
  await expectNoHorizontalScroll(page);
  expect(
    await getCutElements(
      page,
      `${navigationSelector}, ${navigationSelector} :is(ul, li, a, span)`,
    ),
  ).toEqual([]);
  const problems = await page
    .locator(`${navigationSelector} a`)
    .evaluateAll((links) => {
      const boxes = links.map((link) => link.getBoundingClientRect());
      return links.flatMap((link, index) => {
        const box = boxes[index];
        const textRange = document.createRange();
        textRange.selectNodeContents(link.querySelector("span") as Element);
        const textBox = textRange.getBoundingClientRect();
        const isTextInside =
          textBox.left >= box.left - 0.5 &&
          textBox.right <= box.right + 0.5 &&
          textBox.top >= box.top - 0.5 &&
          textBox.bottom <= box.bottom + 0.5;
        const isInWindow =
          box.left >= 0 && box.right <= document.documentElement.clientWidth;
        const isOverlapped = boxes.some(
          (otherBox, otherIndex) =>
            otherIndex !== index &&
            otherBox.left < box.right - 0.5 &&
            otherBox.right > box.left + 0.5 &&
            otherBox.top < box.bottom - 0.5 &&
            otherBox.bottom > box.top + 0.5,
        );
        return isTextInside && isInWindow && !isOverlapped
          ? []
          : [`${link.textContent}: ${JSON.stringify(box)}`];
      });
    });
  expect(problems).toEqual([]);
}

/**
 * Put the item of the later task into the list, so it has seven.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 */
async function addLaterItems(page: Page, locale: EndToEndLocale): Promise<void> {
  await page.locator(`${navigationSelector} ul`).evaluate((list, itemTexts) => {
    for (const itemText of itemTexts) {
      const newItem = list.children[1].cloneNode(true) as HTMLElement;
      (newItem.querySelector("span") as HTMLElement).textContent = itemText;
      list.append(newItem);
    }
  }, laterItemTexts[locale]);
  await expect(page.locator(`${navigationSelector} a`)).toHaveCount(7);
}

/**
 * Give the places of the bar, the footer and the window after a scroll to
 * the end of the page.
 *
 * @param page - The Playwright page.
 * @returns The edges in window pixels.
 */
async function getEdgesAtPageEnd(page: Page) {
  return page.evaluate((selector) => {
    window.scrollTo(0, document.documentElement.scrollHeight);
    const barBox = document.querySelector(selector)?.getBoundingClientRect();
    const footerBox = document
      .querySelector("body > footer")
      ?.getBoundingClientRect();
    return {
      barTop: barBox?.top ?? Number.NaN,
      barBottom: barBox?.bottom ?? Number.NaN,
      footerBottom: footerBox?.bottom ?? Number.NaN,
      windowHeight: window.innerHeight,
    };
  }, navigationSelector);
}

/**
 * Tell where the focus is and whether the bottom bar covers it. A text
 * field hides the bar, so nothing covers it.
 *
 * @param page - The Playwright page.
 * @returns The text or id of the focused element, and the check.
 */
async function getFocusState(page: Page) {
  return page.evaluate((selector) => {
    const focusedElement = document.activeElement as HTMLElement;
    const bar = document.querySelector(selector) as HTMLElement;
    const focusBox = focusedElement.getBoundingClientRect();
    const isBarShown = getComputedStyle(bar).opacity === "1";
    return {
      name: focusedElement.id || (focusedElement.textContent ?? "").trim(),
      isCovered:
        isBarShown &&
        !bar.contains(focusedElement) &&
        focusBox.bottom > bar.getBoundingClientRect().top,
      isInWindow: focusBox.bottom > 0 && focusBox.top < window.innerHeight,
    };
  }, navigationSelector);
}

for (const width of [1440, 375]) {
  test(`test_navigation_links_open_their_pages_at_${width}px`, async ({ page }) => {
    await mockLetterHistory(page, []);
    await openLoggedInPageAtWidth(page, "/dashboard", width);
    const navigation = getNavigation(page);
    // A mark on the element shows that it is never built again.
    await navigation.evaluate((element) => {
      element.dataset.testMark = "same element";
    });

    for (const { linkName, path, title } of [
      {
        linkName: "Letters",
        path: "/letters",
        title: englishMessages.letterHistory.title,
      },
      {
        linkName: "New letter",
        path: "/upload",
        title: englishMessages.letterUpload.title,
      },
      {
        linkName: "Subscription",
        path: "/subscription",
        title: englishMessages.subscription.title,
      },
      {
        linkName: "Profile",
        path: "/profile",
        title: englishMessages.profile.title,
      },
      {
        linkName: "Home",
        path: "/dashboard",
        title: englishMessages.dashboard.title,
      },
    ]) {
      await navigation.getByRole("link", { name: linkName }).click();

      await expect(page).toHaveURL(path);
      await expect(page).toHaveTitle(title);
      await expect(navigation.locator("[aria-current='page']")).toHaveText([
        linkName,
      ]);
      await expect(navigation).toHaveAttribute("data-test-mark", "same element");
    }
  });
}

test("test_admin_link_opens_admin_area_without_user_navigation", async ({
  page,
}) => {
  await mockAdminAuthorities(page, [buildMockAuthority(1)]);
  await openLoggedInPageAtWidth(page, "/dashboard", 1440, adminAccount);

  await getNavigation(page).getByRole("link", { name: "Admin" }).click();

  await expect(page).toHaveURL("/admin/authorities");
  await expect(
    page.getByRole("navigation", { name: "Admin navigation" }),
  ).toBeVisible();
  await expect(getNavigation(page)).toHaveCount(0);
});

test("test_navigation_has_no_admin_link_for_a_user", async ({ page }) => {
  await openLoggedInPageAtWidth(page, "/dashboard", 1440);

  await expect(getNavigation(page).getByRole("link")).toHaveText([
    "Home",
    "Letters",
    "New letter",
    "Subscription",
    "Profile",
  ]);
});

const pageNamesWithUserNavigation = [
  "dashboard",
  "letters",
  "profile",
  "reminder_settings",
  "subscription",
  "upload",
];

for (const builtPage of builtPages.filter(
  ({ name }) => !pageNamesWithUserNavigation.includes(name),
)) {
  test(`test_${builtPage.name}_page_has_no_user_navigation`, async ({ page }) => {
    await builtPage.prepare?.(page);
    await openBuiltPage(page, builtPage);

    await expect(page.getByRole("contentinfo")).toBeVisible();
    await expect(page.locator(navigationSelector)).toHaveCount(0);
  });
}

for (const width of [1440, 375]) {
  test(`test_tab_order_is_header_navigation_then_page_at_${width}px`, async ({
    page,
  }) => {
    await openLoggedInPageAtWidth(page, "/dashboard", width);
    await expect(getNavigation(page)).toBeVisible();

    const focusedTexts: string[] = [];
    for (let stop = 0; stop < 10; stop += 1) {
      await page.keyboard.press("Tab");
      focusedTexts.push(
        await page.evaluate(() => document.activeElement?.textContent ?? ""),
      );
    }

    expect(focusedTexts[0]).toBe(homeLinkText);
    // Stops 1 to 3 are Log out and the two switches of the header.
    expect(focusedTexts.slice(4)).toEqual([
      "Home",
      "Letters",
      "New letter",
      "Subscription",
      "Profile",
      "Profile", // the link card of the page
    ]);
  });
}

test("test_enter_on_focused_navigation_link_opens_its_page", async ({ page }) => {
  await openLoggedInPageAtWidth(page, "/dashboard", 1440);
  const subscriptionLink = getNavigation(page).getByRole("link", {
    name: "Subscription",
  });

  await subscriptionLink.focus();
  await page.keyboard.press("Enter");

  await expect(page).toHaveURL("/subscription");
  await expect(subscriptionLink).toBeFocused();
});

for (const locale of endToEndLocales) {
  for (const width of [320, 375, 768, 1024, 1440]) {
    test(`test_navigation_fits_with_6_and_7_items_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await setLocaleCookie(page, locale);
      await openLoggedInPageAtWidth(page, "/profile", width, adminAccount);
      const texts = messagesByLocale[locale].userNavigation;
      await expect(page.locator(`${navigationSelector} a`)).toHaveText([
        texts.homeLink,
        texts.lettersLink,
        texts.newLetterLink,
        texts.subscriptionLink,
        texts.profileLink,
        texts.adminLink,
      ]);

      await expectNavigationFits(page);
      await addLaterItems(page, locale);
      await expectNavigationFits(page);

      // Also with seven items the page ends above the bar.
      if (width < 768) {
        await expect
          .poll(async () => {
            const { barTop, footerBottom } = await getEdgesAtPageEnd(page);
            return footerBottom <= barTop + 0.5;
          })
          .toBe(true);
      }
    });
  }

  test(`test_seven_items_wrap_to_a_second_line_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    await openLoggedInPageAtWidth(page, "/profile", 375, adminAccount);
    await addLaterItems(page, locale);

    const linkTops = await page
      .locator(`${navigationSelector} a`)
      .evaluateAll((links) =>
        links.map((link) => Math.round(link.getBoundingClientRect().top)),
      );

    expect(new Set(linkTops).size).toBeGreaterThan(1);
  });
}

for (const width of [768, 1440]) {
  test(`test_bar_stands_under_header_and_scrolls_away_at_${width}px`, async ({
    page,
  }) => {
    await openLoggedInPageAtWidth(page, "/profile", width);
    const headerBox = await getBox(page, "header");
    const barBox = await getBox(page, navigationSelector);
    const titleBox = await getBox(page, "h1");
    const sheetBox = await getBox(page, "main section[aria-labelledby]");

    // Above the page and as wide as its content (MEMORY D-316).
    expect(barBox.y).toBeGreaterThanOrEqual(headerBox.y + headerBox.height);
    expect(barBox.y + barBox.height).toBeLessThanOrEqual(titleBox.y);
    expect(barBox.width).toBeCloseTo(sheetBox.width, 0);

    await page.setViewportSize({ width, height: 500 });
    await page.mouse.wheel(0, 300);
    await expect
      .poll(async () => (await getBox(page, navigationSelector)).y)
      .toBeCloseTo(barBox.y - 300, 0);
  });
}

test("test_bottom_bar_stays_at_window_bottom_with_icon_above_text", async ({
  page,
}) => {
  await openOnPhone(page, "/profile");

  for (const scrollPosition of [0, 400]) {
    await page.evaluate((top) => window.scrollTo(0, top), scrollPosition);
    const barBox = await getBox(page, navigationSelector);
    expect(Math.round(barBox.y + barBox.height)).toBe(phoneSize.height);
    expect(Math.round(barBox.x)).toBe(0);
  }

  const itemLayouts = await page
    .locator(`${navigationSelector} a`)
    .evaluateAll((links) =>
      links.map((link) => {
        const iconBox = (
          link.querySelector("svg") as Element
        ).getBoundingClientRect();
        const textBox = (
          link.querySelector("span") as Element
        ).getBoundingClientRect();
        const linkBox = link.getBoundingClientRect();
        return {
          isIconAboveText: iconBox.bottom <= textBox.top,
          isBigEnough: linkBox.height >= 44 && linkBox.width >= 44,
        };
      }),
    );
  expect(itemLayouts).toEqual(
    itemLayouts.map(() => ({ isIconAboveText: true, isBigEnough: true })),
  );
});

for (const path of [
  "/profile",
  "/subscription",
  "/dashboard",
  "/letters",
  "/upload",
]) {
  test(`test_end_of_page_shows_above_bottom_bar_on_${path.slice(1)}`, async ({
    page,
  }) => {
    await mockLetterHistory(page, [
      buildLetterListItem(1, { processing_status: "ready" }),
    ]);
    await openOnPhone(page, path, { width: 375, height: 500 });
    await expectFullPageContent(page, path);

    await expect
      .poll(async () => {
        const edges = await getEdgesAtPageEnd(page);
        return edges.footerBottom <= edges.barTop + 0.5;
      })
      .toBe(true);
    const edges = await getEdgesAtPageEnd(page);
    expect(edges.barBottom).toBeCloseTo(edges.windowHeight, 0);
    // The last link of the page takes a click there.
    const isLastLinkOnTop = await page
      .getByRole("contentinfo")
      .getByRole("link")
      .last()
      .evaluate((link) => {
        const { left, top, width, height } = link.getBoundingClientRect();
        return link.contains(
          document.elementFromPoint(left + width / 2, top + height / 2),
        );
      });
    expect(isLastLinkOnTop).toBe(true);
  });
}

test("test_focused_element_is_never_behind_bottom_bar", async ({ page }) => {
  await openOnPhone(page, "/profile");
  await page.getByRole("button", { name: "Edit personal data" }).press("Enter");
  await expect(page.locator("#personal-data-city")).toBeVisible();
  await page.evaluate(() => {
    (document.activeElement as HTMLElement).blur();
    window.scrollTo(0, 0);
  });

  for (const key of ["Tab", "Shift+Tab"]) {
    const coveredNames: string[] = [];
    const visitedNames = new Set<string>();
    for (let stop = 0; stop < 24; stop += 1) {
      await page.keyboard.press(key);
      // After the last link the focus leaves the page for one stop.
      if (
        await page.evaluate(() => document.activeElement === document.body)
      ) {
        continue;
      }
      const focusState = await getFocusState(page);
      visitedNames.add(focusState.name);
      if (focusState.isCovered || !focusState.isInWindow) {
        coveredNames.push(focusState.name);
      }
    }

    // The way goes through the form, not only through the header.
    expect(visitedNames).toContain("personal-data-city");
    expect(coveredNames).toEqual([]);
  }
});

test.describe("while a text field has the focus", () => {
  test("test_bottom_bar_goes_away_and_comes_back", async ({ page }) => {
    await openOnPhone(page, "/profile");
    await expectFullPageContent(page, "/profile");
    expect(await isBarOnTop(page)).toBe(true);
    const pageHeightBefore = await page.evaluate(
      () => document.documentElement.scrollHeight,
    );

    // The form opens with the focus in its first field.
    await page.getByRole("button", { name: "Change password" }).click();
    await expect(page.locator("input:focus")).toHaveCount(1);
    expect(await isBarOnTop(page)).toBe(false);
    await expect(page.locator(navigationSelector)).toHaveCSS("opacity", "0");

    await page.getByRole("button", { name: "Cancel" }).press("Enter");
    await expect(page.locator("input:focus")).toHaveCount(0);
    expect(await isBarOnTop(page)).toBe(true);
    // The page keeps its length, so nothing jumps.
    expect(
      await page.evaluate(() => document.documentElement.scrollHeight),
    ).toBe(pageHeightBefore);
  });

  test("test_navigation_stays_in_page_at_768px", async ({ page }) => {
    await openLoggedInPageAtWidth(page, "/profile", 768);

    await page.getByRole("button", { name: "Change password" }).click();

    await expect(page.locator("input:focus")).toHaveCount(1);
    await expect(page.locator(navigationSelector)).toHaveCSS("opacity", "1");
  });
});

/**
 * Open the personal data form, focus its last field and scroll so that the
 * Cancel button lies where the bottom bar comes back.
 *
 * @param page - The Playwright page.
 * @returns The middle of the Cancel button.
 */
async function placeCancelButtonUnderBar(page: Page) {
  await openOnPhone(page, "/profile");
  await page.getByRole("button", { name: "Edit personal data" }).press("Enter");
  await page.locator("#personal-data-city").focus();
  const cancelButton = page.getByRole("button", { name: "Cancel" });
  await cancelButton.evaluate((button) => {
    const { bottom } = button.getBoundingClientRect();
    window.scrollBy(0, bottom - (window.innerHeight - 8));
  });
  const cancelBox = await cancelButton.boundingBox();
  const barBox = await getBox(page, navigationSelector);
  expect(cancelBox).not.toBeNull();
  const box = cancelBox as NonNullable<typeof cancelBox>;
  const middle = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  expect(middle.y).toBeGreaterThan(barBox.y);
  return middle;
}

test("test_mouse_press_reaches_button_where_bar_comes_back", async ({ page }) => {
  const { x, y } = await placeCancelButtonUnderBar(page);

  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.up();

  await expect(page.locator("#personal-data-city")).toHaveCount(0);
  await expect(page).toHaveURL("/profile");
});

test.describe("touch mode", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("test_tap_reaches_button_where_bar_comes_back", async ({ page }) => {
    const { x, y } = await placeCancelButtonUnderBar(page);

    await page.touchscreen.tap(x, y);

    await expect(page.locator("#personal-data-city")).toHaveCount(0);
    await expect(page).toHaveURL("/profile");
  });

  test("test_navigation_links_are_44px_high_on_touch_at_768px", async ({
    page,
  }) => {
    await openLoggedInPageAtWidth(page, "/profile", 768);

    // evaluateAll does not wait, and the links come with the account.
    const links = page.locator(`${navigationSelector} a`);
    await expect(links).toHaveCount(5);
    const linkHeights = await links.evaluateAll((elements) =>
      elements.map((element) => element.getBoundingClientRect().height),
    );

    expect(Math.min(...linkHeights)).toBeGreaterThanOrEqual(44);
  });
});

for (const { name, size } of [
  // 1280 x 1024px at 400 % zoom, and a phone on its side.
  { name: "zoomed_window", size: { width: 320, height: 256 } },
  { name: "phone_on_its_side", size: { width: 667, height: 375 } },
]) {
  test(`test_navigation_stands_in_the_page_in_a_${name}`, async ({ page }) => {
    await openOnPhone(page, "/profile", size);

    await expect(page.locator(navigationSelector)).toHaveCSS("position", "static");
    const barBox = await getBox(page, navigationSelector);
    const titleBox = await getBox(page, "h1");
    expect(barBox.y + barBox.height).toBeLessThanOrEqual(titleBox.y);
    await expect(page.locator("body")).toHaveCSS("padding-bottom", "0px");
    await expectNavigationFits(page);
  });
}

test("test_navigation_stays_above_read_only_banner", async ({ page }) => {
  await openLoggedInPageAtWidth(
    page,
    "/dashboard",
    1440,
    buildOwnAccountResponse({ is_read_only: true }),
  );
  const banner = page.getByRole("region", {
    name: englishMessages.readOnlyBanner.regionLabel,
  });
  await expect(banner).toBeVisible();

  await expect(getNavigation(page)).toBeVisible();
  const barBox = await getBox(page, navigationSelector);
  const bannerBox = await banner.boundingBox();
  expect(barBox.y + barBox.height).toBeLessThanOrEqual(bannerBox?.y ?? 0);
});

test("test_navigation_stays_while_page_shows_an_error", async ({ page }) => {
  await mockGetSubscription(page, { status: 429, code: "rate_limited" });
  await openLoggedInPageAtWidth(page, "/subscription", 1440);
  await expect(
    page.getByText(englishMessages.subscription.loadErrorTitle),
  ).toBeVisible();

  await expect(getNavigation(page)).toBeVisible();
});

for (const theme of ["light", "dark"] as const) {
  for (const locale of endToEndLocales) {
    test(`test_navigation_has_no_axe_violations_${theme}_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await setLocaleCookie(page, locale);
      for (const width of [1440, 375]) {
        await openLoggedInPageAtWidth(page, "/profile", width, adminAccount);
        await expect(page.locator(navigationSelector)).toBeVisible();

        expect(await findAxeViolations(page)).toEqual([]);
      }
    });
  }
}

test.describe("safe areas of a phone", () => {
  /**
   * Give the window invented safe areas, as on a phone without a home
   * button.
   *
   * @param page - The Playwright page.
   * @param insets - The insets in CSS pixels.
   */
  async function setSafeAreas(
    page: Page,
    insets: { left?: number; right?: number; bottom?: number },
  ): Promise<void> {
    const developerTools = await page.context().newCDPSession(page);
    await developerTools.send("Emulation.setSafeAreaInsetsOverride", { insets });
  }

  test("test_bottom_bar_keeps_links_above_the_safe_area", async ({ page }) => {
    await openOnPhone(page, "/profile");
    await setSafeAreas(page, { bottom: 34 });

    // The bar reaches the edge of the window, its links do not.
    await expect
      .poll(async () => {
        const linkBox = await getBox(page, `${navigationSelector} a`);
        return linkBox.y + linkBox.height;
      })
      .toBeLessThanOrEqual(phoneSize.height - 34);
    const barBox = await getBox(page, navigationSelector);
    expect(Math.round(barBox.y + barBox.height)).toBe(phoneSize.height);
    await expect
      .poll(async () => {
        const { barTop, footerBottom } = await getEdgesAtPageEnd(page);
        return footerBottom <= barTop + 0.5;
      })
      .toBe(true);
  });

  test("test_page_without_bar_stays_inside_the_safe_areas", async ({ page }) => {
    await page.setViewportSize({ width: 667, height: 375 });
    await page.goto("/verify-code");
    await setSafeAreas(page, { left: 47, right: 47, bottom: 21 });

    await expect
      .poll(async () => (await getBox(page, "header")).x)
      .toBeGreaterThanOrEqual(47);
    const footerBox = await getBox(page, "body > footer");
    expect(footerBox.x + footerBox.width).toBeLessThanOrEqual(667 - 47);
    const spaceUnderFooter = await page.evaluate(
      () =>
        document.documentElement.scrollHeight -
        window.scrollY -
        (
          document.querySelector("body > footer") as Element
        ).getBoundingClientRect().bottom,
    );
    expect(spaceUnderFooter).toBeCloseTo(21, 0);
  });
});
