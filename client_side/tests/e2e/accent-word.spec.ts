/**
 * E2E tests of the accent word in Bengali (MEMORY D-324): its gradient is
 * painted only inside the box of the word, and a vowel sign can be higher
 * than that box. The tests compare the real pixels with the same word in a
 * plain colour. They run over every built page, so a new title with a high
 * sign is tested too.
 */
import type { Page } from "@playwright/test";

import { measureAccentWordPaint } from "@/tests/e2e/support/accent-word-helpers";
import { type BuiltPage, builtPages } from "@/tests/e2e/support/built-pages";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import { mockSupabaseRecoveryLinkCheck } from "@/tests/e2e/support/mock-supabase-auth";
import {
  openPageAtWidth,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";

const pageWidths = [375, 768, 1024, 1440];

// The start page has no title (MEMORY K-84), and the admin pages keep their
// basic look; they have no accent word.
const pageNamesWithoutAccentWord = [
  "start",
  "admin_authorities",
  "admin_sources",
  "admin_users",
  "admin_billing",
  "admin_mcp_tokens",
  "admin_audit_log",
];

const pagesWithAccentWord: BuiltPage[] = [
  ...builtPages.filter(({ name }) => !pageNamesWithoutAccentWord.includes(name)),
  {
    // The second title of the reset page.
    name: "new_password",
    path: "/reset-password?token_hash=invented-e2e-token-hash&type=recovery",
    prepare: mockSupabaseRecoveryLinkCheck,
  },
];

// Words with high, wide and deep signs that no title has today.
const wordsWithTallSigns = ["স্ফূর্তি", "র্ত্রীঁ", "ঊর্ধ্বমুখী", "চিঁড়ে", "সমৃদ্ধি"];

/**
 * Give the place of every accent word, of its title and of the page end.
 *
 * @param page - The Playwright page.
 * @returns The places in CSS pixels.
 */
async function getTitleLayout(page: Page) {
  return page.evaluate(() => ({
    pageHeight: document.documentElement.scrollHeight,
    titles: Array.from(document.querySelectorAll(".accent-word"), (word) => {
      const titleBox = (word.parentElement as Element).getBoundingClientRect();
      const textRange = document.createRange();
      textRange.selectNodeContents(word);
      const textBox = textRange.getBoundingClientRect();
      return {
        titleTop: titleBox.top,
        titleHeight: titleBox.height,
        textTop: textBox.top,
        textLeft: textBox.left,
        textHeight: textBox.height,
      };
    }),
  }));
}

for (const { name, path, prepare } of pagesWithAccentWord) {
  test(`test_bengali_accent_word_is_painted_whole_on_${name}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await setLocaleCookie(page, "bn");
    await prepare?.(page);

    for (const width of pageWidths) {
      await openPageAtWidth(page, path, width);
      await expect(page.locator("h1 .accent-word")).toBeVisible();

      const accentWordPaints = await measureAccentWordPaint(page);
      expect(accentWordPaints.length).toBeGreaterThan(0);
      for (const accentWordPaint of accentWordPaints) {
        expect(accentWordPaint.inkPixels).toBeGreaterThan(100);
        expect(accentWordPaint).toMatchObject({ cutPixels: 0 });
      }

      // The room for the sign moves nothing: the page is the same without it.
      const titleLayout = await getTitleLayout(page);
      await page.addStyleTag({
        content: ".accent-word { padding-block: 0 !important; }",
      });
      expect(await getTitleLayout(page)).toEqual(titleLayout);
    }
  });
}

test("test_bengali_accent_word_has_room_for_tall_signs", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await setLocaleCookie(page, "bn");

  for (const width of [375, 1440]) {
    await openPageAtWidth(page, "/login", width);
    for (const word of wordsWithTallSigns) {
      await page.locator("h1 .accent-word").evaluate((element, titleWord) => {
        element.textContent = titleWord;
      }, word);

      // A slanted letter can also lean out at the left by a pixel; the
      // padding is only for what is above and below.
      const accentWordPaints = await measureAccentWordPaint(page);
      expect(accentWordPaints.filter((paint) => paint.word === word)).toMatchObject([
        { word, above: 0, below: 0 },
      ]);
    }
  }
});
