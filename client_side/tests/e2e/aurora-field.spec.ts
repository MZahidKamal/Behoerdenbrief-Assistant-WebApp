/**
 * E2E tests of the aurora field (docs/design/site-header/v2.2/spec.md §2,
 * TASKS T-451): one decorative layer behind every page, one window high,
 * so it does not depend on the page length, and every text on it keeps the
 * contrast of DESIGN_HANDOFF §5.
 */
import type { Page } from "@playwright/test";

import { builtPages, openBuiltPage } from "@/tests/e2e/support/built-pages";
import { measureTextContrasts } from "@/tests/e2e/support/contrast-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { expectNoHorizontalScroll } from "@/tests/e2e/support/layout-helpers";
import {
  type EndToEndLocale,
  openHydratedPage,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";

const fieldSelector = "[data-slot='aurora-field']";
const themes = ["light", "dark"] as const;
const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

/**
 * Give the height of the field, of the page and of the window.
 *
 * @param page - The Playwright page.
 * @returns The three heights in CSS pixels.
 */
async function getFieldHeights(page: Page) {
  return page.evaluate((selector) => {
    const fieldBox = document.querySelector(selector)?.getBoundingClientRect();
    return {
      fieldTop: Math.round((fieldBox?.top ?? Number.NaN) + window.scrollY),
      fieldHeight: Math.round(fieldBox?.height ?? Number.NaN),
      pageHeight: document.documentElement.scrollHeight,
      windowHeight: window.innerHeight,
    };
  }, fieldSelector);
}

for (const builtPage of builtPages) {
  test(`test_${builtPage.name}_page_has_one_decorative_aurora_field`, async ({
    page,
  }) => {
    await builtPage.prepare?.(page);
    await openBuiltPage(page, builtPage);

    // Its own layer behind the page, hidden from screen readers, not
    // fixed, without motion, and no pointer lands on it.
    const auroraField = page.locator(fieldSelector);
    await expect(auroraField).toHaveCount(1);
    await expect(auroraField).toHaveAttribute("aria-hidden", "true");
    await expect(auroraField).toHaveCSS("position", "absolute");
    await expect(auroraField).toHaveCSS("z-index", "-1");
    await expect(auroraField).toHaveCSS("pointer-events", "none");
    await expect(auroraField).toHaveCSS("animation-name", "none");
    // The page itself is no clipping wrapper around the menus.
    await expect(page.locator("body")).toHaveCSS("overflow", "visible");
    await expect(page.locator("body")).toHaveCSS("isolation", "auto");
  });
}

test("test_aurora_field_covers_page_and_footer_when_page_is_short", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1200 });
  await openHydratedPage(page, "/verify-code");

  const heights = await getFieldHeights(page);

  expect(heights).toEqual({
    fieldTop: 0,
    fieldHeight: 1200,
    pageHeight: 1200,
    windowHeight: 1200,
  });
});

test("test_aurora_field_height_does_not_depend_on_page_length", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 500 });
  const fieldHeights: number[] = [];
  const pageHeights: number[] = [];
  for (const path of ["/login", "/register"]) {
    await openHydratedPage(page, path);
    const heights = await getFieldHeights(page);
    fieldHeights.push(heights.fieldHeight);
    pageHeights.push(heights.pageHeight);
  }

  // One window plus the part where it fades out (20 % of the window).
  expect(pageHeights[1]).toBeGreaterThan(pageHeights[0]);
  expect(fieldHeights).toEqual([600, 600]);
});

for (const width of [320, 640, 1440]) {
  test(`test_aurora_field_causes_no_extra_scroll_at_${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 700 });
    await openHydratedPage(page, "/register");

    // The page still ends with the footer.
    await expectNoHorizontalScroll(page);
    const footerBottom = await page
      .getByRole("contentinfo")
      .evaluate((footer) =>
        Math.round(footer.getBoundingClientRect().bottom + window.scrollY),
      );
    expect((await getFieldHeights(page)).pageHeight).toBe(footerBottom);
  });
}

// Three glows of site-header v2.2 design.html `aurora`, 55 % in the light
// theme and full in the dark theme.
for (const [theme, glowOpacity] of [
  ["light", "0.55"],
  ["dark", "1"],
] as const) {
  test(`test_aurora_glows_have_the_design_values_in_${theme}_theme`, async ({
    page,
  }) => {
    await storeThemeChoiceBeforeEveryLoad(page, theme);
    await openHydratedPage(page, "/login");
    await expect(page.locator(fieldSelector)).toHaveCount(1);

    const glowLook = await page.locator(fieldSelector).evaluate((field) => {
      const glowStyle = getComputedStyle(field, "::before");
      return {
        opacity: glowStyle.opacity,
        filter: glowStyle.filter,
        glowColours: Array.from(
          glowStyle.backgroundImage.matchAll(/rgba\([^)]*0\.\d+\)/g),
          ([glowColour]) => glowColour,
        ),
      };
    });

    expect(glowLook).toEqual({
      opacity: glowOpacity,
      filter: "blur(10px)",
      glowColours: [
        "rgba(245, 185, 74, 0.22)",
        "rgba(99, 102, 241, 0.42)",
        "rgba(56, 189, 248, 0.12)",
      ],
    });
  });
}

for (const builtPage of builtPages) {
  for (const theme of themes) {
    for (const locale of endToEndLocales) {
      test(`test_${builtPage.name}_texts_keep_contrast_in_${theme}_${locale}`, async ({
        page,
      }) => {
        await page.emulateMedia({ reducedMotion: "reduce" });
        await storeThemeChoiceBeforeEveryLoad(page, theme);
        await setLocaleCookie(page, locale);
        await builtPage.prepare?.(page);

        const lowContrastTexts = [];
        for (const viewportSize of [
          { width: 1440, height: 900 },
          { width: 375, height: 667 },
        ]) {
          await page.setViewportSize(viewportSize);
          await openBuiltPage(page, builtPage);
          const textContrasts = await measureTextContrasts(page);
          expect(textContrasts.length).toBeGreaterThan(0);
          lowContrastTexts.push(
            ...textContrasts
              .filter(({ ratio, requiredRatio }) => ratio < requiredRatio)
              .map((textContrast) => ({
                width: viewportSize.width,
                ...textContrast,
              })),
          );
        }

        expect(lowContrastTexts).toEqual([]);
      });
    }
  }
}
