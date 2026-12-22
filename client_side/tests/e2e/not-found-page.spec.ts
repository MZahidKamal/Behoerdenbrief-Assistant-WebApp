/**
 * E2E tests of the 404 page (S-25 v2.1 spec.md; TASKS T-447): the answer
 * and the texts, the link target in each login state, the decorative
 * picture for screen readers and the keyboard, its layout at every width,
 * and its motion, which comes to rest within 5 seconds (DESIGN_HANDOFF §5).
 */
import type { Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getBox,
  getVerticalGap,
} from "@/tests/e2e/support/layout-helpers";
import {
  buildOwnAccountResponse,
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
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const unknownPath = "/page-that-does-not-exist";
const pictureSelector = "[data-slot='lost-letter-picture']";
const startPageLinkSelector = "main a";

/**
 * Give every animation inside the picture, as the browser lists them.
 *
 * @param page - The Playwright page.
 * @returns The name, the end time and the number of runs of each one.
 */
async function getPictureAnimations(page: Page) {
  return page.locator(pictureSelector).evaluate((picture) =>
    picture.getAnimations({ subtree: true }).map((animation) => {
      const timing = animation.effect?.getComputedTiming();
      return {
        name: (animation as CSSAnimation).animationName,
        endTime: Number(timing?.endTime),
        runs: timing?.iterations,
      };
    }),
  );
}

for (const locale of endToEndLocales) {
  const texts = messagesByLocale[locale].notFound;

  test(`test_unknown_url_answers_404_with_full_title_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);

    // Below /admin and /profile too: no guard and no other layout.
    for (const path of [
      unknownPath,
      "/admin/page-that-does-not-exist",
      "/profile/page-that-does-not-exist",
    ]) {
      const response = await page.goto(path);

      expect(response?.status()).toBe(404);
      await expect(page).toHaveTitle(texts.title);
      await expect(page).toHaveURL(new RegExp(`${path}$`));
      // One text for a screen reader; only its last word is the accent word.
      const title = page.getByRole("heading", {
        level: 1,
        name: texts.title,
        exact: true,
      });
      await expect(title).toBeVisible();
      await expect(title.locator("em")).toHaveText(
        texts.title.split(" ").at(-1) as string,
      );
      await expect(page.getByRole("navigation")).toHaveCount(1);
    }
  });

  test(`test_not_found_picture_is_only_decoration_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    await openHydratedPage(page, unknownPath);

    // A screen reader finds the title, the text and the link, nothing else.
    await expect(page.locator("main")).toMatchAriaSnapshot(`
      - main:
        - /children: equal
        - heading "${texts.title}" [level=1]:
          - emphasis: ${texts.title.split(" ").at(-1) as string}
        - paragraph: ${texts.text}
        - link "${texts.startPageLink}"
    `);
    await expect(page.locator(pictureSelector)).toHaveAttribute(
      "aria-hidden",
      "true",
    );
    await expect(page.locator(`${pictureSelector} svg`)).toHaveAttribute(
      "focusable",
      "false",
    );
    await expect(page.locator("main span", { hasText: /^404$/ })).toHaveAttribute(
      "aria-hidden",
      "true",
    );

    // The keyboard goes from the link straight to the footer.
    await page.locator(startPageLinkSelector).focus();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("contentinfo").getByRole("link").first()).toBeFocused();
    expect(await findAxeViolations(page)).toEqual([]);

    // Every gradient of the page has its own id, and every use finds one.
    const gradientIds = await page.evaluate(() => {
      const ids = Array.from(
        document.querySelectorAll("svg [id]"),
        ({ id }) => id,
      );
      const usedIds = Array.from(
        document.body.innerHTML.matchAll(/url\((?:&quot;|")?#([^)"&]+)/g),
        ([, id]) => id,
      );
      return { ids, missingIds: usedIds.filter((id) => !ids.includes(id)) };
    });
    expect(new Set(gradientIds.ids).size).toBe(gradientIds.ids.length);
    expect(gradientIds.missingIds).toEqual([]);
  });

  test(`test_not_found_layout_fits_every_width_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);

    for (const { width, pictureHeight } of [
      { width: 320, pictureHeight: 320 },
      { width: 375, pictureHeight: 320 },
      { width: 768, pictureHeight: 440 },
      { width: 1024, pictureHeight: 540 },
      { width: 1440, pictureHeight: 540 },
    ]) {
      await openPageAtWidth(page, unknownPath, width);
      await expectNoHorizontalScroll(page);

      // The picture is under the text, and beside it from 1024px.
      const pictureBox = await getBox(page, pictureSelector);
      const linkBox = await getBox(page, startPageLinkSelector);
      const titleBox = await getBox(page, "main h1");
      expect(pictureBox.height).toBe(pictureHeight);
      if (width < 1024) {
        expect(getVerticalGap(linkBox, pictureBox)).toBe(40);
      } else {
        expect(pictureBox.x).toBeGreaterThanOrEqual(titleBox.x + titleBox.width + 48);
        expect(pictureBox.y).toBeLessThan(titleBox.y);
      }

      // The primary button at size lg with the light sweep, 28px under the
      // text, full width on phones.
      await expect(page.locator(startPageLinkSelector)).toHaveClass(/\bbtn-sweep\b/);
      expect(getVerticalGap(await getBox(page, "main p"), linkBox)).toBe(28);
      expect(linkBox.height).toBe(44);
      if (width < 768) {
        expect(linkBox.width).toBe(width - 32);
      } else {
        expect(linkBox.width).toBeLessThan(300);
      }
    }
  });
}

// Where the link leads in each login state (DESIGN_HANDOFF §5, S-25).
for (const { name, prepare, target } of [
  { name: "logged_out", prepare: async () => {}, target: "/login" },
  {
    name: "loading_session",
    prepare: async (page: Page) => {
      await startWithExpiredSession(page);
      await holdSupabaseTokenRefresh(page);
    },
    target: "/login",
  },
  {
    name: "code_session",
    prepare: async (page: Page) => {
      const factors = [buildMockTotpFactor("verified")];
      await startLoggedIn(page, { assuranceLevel: "aal1", factors });
      await mockSupabaseMfa(page, factors);
    },
    target: "/login",
  },
  {
    name: "logged_in",
    prepare: async (page: Page) => {
      await startLoggedIn(page);
      await mockGetOwnAccount(page, buildOwnAccountResponse());
    },
    target: "/dashboard",
  },
]) {
  test(`test_not_found_link_leads_to_the_right_page_when_${name}`, async ({
    page,
  }) => {
    await prepare(page);
    await openHydratedPage(page, unknownPath);

    const startPageLink = page.locator(startPageLinkSelector);
    await expect(startPageLink).toHaveAttribute("href", target);
    await startPageLink.press("Enter");
    await expect(page).toHaveURL(new RegExp(`${target}$`));
  });
}

test("test_not_found_picture_comes_to_rest_within_five_seconds", async ({
  page,
}) => {
  await page.goto(unknownPath);

  // On a busy machine the page can load longer than the motion takes, so the
  // motion starts again here.
  const stopStyle = await page.addStyleTag({
    content: `${pictureSelector} *, ${pictureSelector} *::before, ${pictureSelector} *::after { animation: none !important; }`,
  });
  expect(await getPictureAnimations(page)).toEqual([]);
  await stopStyle.evaluate((element) => {
    element.parentNode?.removeChild(element);
  });

  // Three points and the letter, one run each, over after 5 s at the latest.
  const animations = await getPictureAnimations(page);
  expect(animations).toHaveLength(4);
  for (const { endTime, runs } of animations) {
    expect(runs).toBe(1);
    expect(endTime).toBeLessThanOrEqual(5000);
  }

  // At the end nothing moves, and every part is back at its own place.
  const endPositions = await page
    .locator(pictureSelector)
    .evaluate(async (picture) => {
      const pictureAnimations = picture.getAnimations({ subtree: true });
      // A point is a pseudo-element of its ring.
      const movedParts = pictureAnimations.map(({ effect }) => {
        const { target, pseudoElement } = effect as KeyframeEffect;
        return { element: target as Element, pseudoElement };
      });
      await Promise.all(pictureAnimations.map(({ finished }) => finished));
      return movedParts.map(({ element, pseudoElement }) => {
        const { rotate, translate } = getComputedStyle(element, pseudoElement);
        return `${rotate} ${translate}`;
      });
    });
  expect(await getPictureAnimations(page)).toEqual([]);
  expect(new Set(endPositions)).toEqual(new Set(["none none"]));
});

for (const theme of ["light", "dark"] as const) {
  test(`test_not_found_picture_never_moves_with_reduced_motion_${theme}`, async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await storeThemeChoiceBeforeEveryLoad(page, theme);

    await page.goto(unknownPath);

    await expect(page.locator(pictureSelector)).toBeVisible();
    expect(await getPictureAnimations(page)).toEqual([]);
    // The letter has the card colour of the theme.
    await expect(page.locator(`${pictureSelector} rect`)).toHaveCSS(
      "fill",
      theme === "light" ? "rgb(255, 255, 255)" : "rgb(18, 26, 54)",
    );
  });
}
