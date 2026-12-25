/**
 * E2E tests of the fonts (TASKS T-460, MEMORY K-114): the built app serves
 * its own font files, preloads only the files of the first view, and loads
 * the others only when a text needs them.
 */
import { createHash } from "node:crypto";

import { builtPages, openBuiltPage } from "@/tests/e2e/support/built-pages";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { setLocaleCookie } from "@/tests/e2e/support/page-helpers";

// The first 16 characters of the SHA-256 of each file that every page
// preloads (docs/UI_DESIGN.md §16).
const preloadedFileHashes = [
  "58a6b173d5ca1dec", // Geist latin-ext
  "60c06664b5a95c7d", // Instrument Serif latin
  "6ee678c33f388dd7", // Instrument Serif italic latin
  "9b6f5ff45b278c74", // Geist latin
  "a04fc7ed18a80371", // Instrument Serif italic latin-ext
  "a8c4bd7cd7073180", // Instrument Serif latin-ext
  "d8cebde0595ce46c", // Noto Sans Bengali bengali
];

// Files that a page loads later, only for a text that needs them.
const laterFileHashes = [
  "5f3d6ad60f29d6cb", // Geist Mono latin
  "f0c28b95ce37f2ca", // Tiro Bangla italic bengali
];

for (const locale of ["en", "bn"] as const) {
  for (const builtPage of builtPages) {
    test(`test_${builtPage.name}_page_loads_only_own_font_files_in_${locale}`, async ({
      page,
      baseURL,
    }) => {
      const fontUrls = new Set<string>();
      page.on("request", (request) => {
        if (request.resourceType() === "font") {
          fontUrls.add(request.url());
        }
      });
      await setLocaleCookie(page, locale);
      await builtPage.prepare?.(page);
      await openBuiltPage(page, builtPage);
      await page.evaluate(() => document.fonts.ready);

      // The 404 page gets its links a moment after the title.
      const preloadLinks = page.locator('link[rel="preload"][as="font"]');
      await expect(preloadLinks).toHaveCount(preloadedFileHashes.length);
      const preloadedUrls = await preloadLinks.evaluateAll((links) =>
        links.map((link) => (link as HTMLLinkElement).href),
      );
      const hashByUrl = new Map<string, string>();
      for (const url of new Set([...fontUrls, ...preloadedUrls])) {
        expect(new URL(url).origin).toBe(baseURL);
        const body = await (await page.request.get(url)).body();
        const hash = createHash("sha256").update(body).digest("hex");
        hashByUrl.set(url, hash.slice(0, 16));
      }

      expect(preloadedUrls.map((url) => hashByUrl.get(url)).sort()).toEqual(
        preloadedFileHashes,
      );
      for (const url of fontUrls) {
        expect([...preloadedFileHashes, ...laterFileHashes]).toContain(
          hashByUrl.get(url),
        );
      }
    });
  }
}

test("test_font_variables_name_each_font_and_its_fallback", async ({ page }) => {
  await page.goto("/login");

  const fonts = await page.evaluate(() => {
    const htmlStyle = getComputedStyle(document.documentElement);
    return {
      variables: [
        "--font-geist",
        "--font-geist-mono",
        "--font-instrument-serif",
        "--font-noto-sans-bengali",
        "--font-tiro-bangla",
      ].map((name) =>
        htmlStyle.getPropertyValue(name).trim().replaceAll(/["']/g, ""),
      ),
      declaredFamilies: Array.from(document.fonts, (face) =>
        face.family.replaceAll(/["']/g, ""),
      ),
    };
  });

  expect(fonts.variables).toEqual([
    "geist, Geist Fallback",
    "geistMono, Geist Mono Fallback",
    "instrumentSerif, Instrument Serif Fallback",
    "notoSansBengali, Noto Sans Bengali Fallback",
    "tiroBangla, Tiro Bangla Fallback",
  ]);
  // Every name in a variable has at least one font rule behind it.
  for (const name of fonts.variables.flatMap((value) => value.split(", "))) {
    expect(fonts.declaredFamilies).toContain(name);
  }
  // One rule per weight and subset, and five fallback fonts.
  expect(fonts.declaredFamilies).toHaveLength(53);
});
