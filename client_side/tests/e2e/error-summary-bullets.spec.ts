/**
 * E2E tests of the bullets in the error summary (UI_DESIGN §11, MEMORY
 * K-83): the bullet stands beside the first line of its link, also when the
 * link wraps onto more lines. The register page shows short and wrapped
 * links together.
 */
import type { Locator, Page } from "@playwright/test";

import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  type EndToEndLocale,
  openPageAtWidth,
  setLocaleCookie,
} from "@/tests/e2e/support/page-helpers";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];

/** Where the bullet and the lines of one summary link are, in pixels. */
type BulletPosition = {
  lineCount: number;
  linkHeight: number;
  /** From the top of the first text line to the middle of the bullet. */
  bulletMiddleInFirstLine: number;
  firstLineHeight: number;
};

/**
 * Open the register page and submit the empty form.
 *
 * @param page - The Playwright page.
 * @param locale - The UI language.
 * @returns The entries of the error summary.
 */
async function openRegisterErrorSummary(
  page: Page,
  locale: EndToEndLocale,
): Promise<Locator> {
  await setLocaleCookie(page, locale);
  await openPageAtWidth(page, "/register", 375);
  await page.locator("form input").first().press("Enter");
  const summaryEntries = page.locator("main [data-slot='alert'] li");
  await expect(summaryEntries.first()).toBeVisible();
  return summaryEntries;
}

/**
 * Find the bullet of a summary entry in a picture of the space left of its
 * text. A bullet has no element, so only its pixels show where it is.
 *
 * @param page - The Playwright page.
 * @param summaryEntry - The list entry.
 * @returns The positions of the bullet and of the text lines.
 */
async function getBulletPosition(
  page: Page,
  summaryEntry: Locator,
): Promise<BulletPosition> {
  await summaryEntry.scrollIntoViewIfNeeded();
  const entryBox = await summaryEntry.boundingBox();
  expect(entryBox).not.toBeNull();
  const box = entryBox as NonNullable<typeof entryBox>;
  const picture = await page.screenshot({
    clip: { x: box.x - 17, y: box.y, width: 15, height: box.height },
  });

  const bulletMiddle = await page.evaluate(
    async ({ pictureText, pictureCssHeight }) => {
      const pictureBytes = Uint8Array.from(atob(pictureText), (character) =>
        character.charCodeAt(0),
      );
      const bitmap = await createImageBitmap(new Blob([pictureBytes]));
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      const context = canvas.getContext("2d") as OffscreenCanvasRenderingContext2D;
      context.drawImage(bitmap, 0, 0);
      const { data } = context.getImageData(0, 0, bitmap.width, bitmap.height);
      // A row belongs to the bullet when one of its pixels differs clearly
      // from the first pixel of the row, which is always background.
      const bulletRows: number[] = [];
      for (let row = 0; row < bitmap.height; row += 1) {
        const rowStart = row * bitmap.width * 4;
        for (let column = 1; column < bitmap.width; column += 1) {
          const pixelStart = rowStart + column * 4;
          const difference =
            Math.abs(data[pixelStart] - data[rowStart]) +
            Math.abs(data[pixelStart + 1] - data[rowStart + 1]) +
            Math.abs(data[pixelStart + 2] - data[rowStart + 2]);
          if (difference > 120) {
            bulletRows.push(row);
            break;
          }
        }
      }
      const middleRow =
        (bulletRows[0] + bulletRows[bulletRows.length - 1] + 1) / 2;
      return middleRow * (pictureCssHeight / bitmap.height);
    },
    {
      pictureText: picture.toString("base64"),
      pictureCssHeight: box.height,
    },
  );

  return summaryEntry.locator("a").evaluate(
    (link, { entryTop, middle }) => {
      const textRange = document.createRange();
      textRange.selectNodeContents(link);
      const textBoxes = Array.from(textRange.getClientRects());
      const lineTops = new Set(textBoxes.map(({ top }) => Math.round(top)));
      const linkBox = link.getBoundingClientRect();
      return {
        lineCount: lineTops.size,
        linkHeight: linkBox.height,
        bulletMiddleInFirstLine: entryTop + middle - linkBox.top,
        firstLineHeight: Number.parseFloat(getComputedStyle(link).lineHeight),
      };
    },
    { entryTop: box.y, middle: bulletMiddle },
  );
}

/**
 * Give the bullet positions of every entry of the summary.
 *
 * @param page - The Playwright page.
 * @param summaryEntries - The list entries.
 * @returns The positions, in the order of the list.
 */
async function getBulletPositions(
  page: Page,
  summaryEntries: Locator,
): Promise<BulletPosition[]> {
  const bulletPositions: BulletPosition[] = [];
  for (const summaryEntry of await summaryEntries.all()) {
    bulletPositions.push(await getBulletPosition(page, summaryEntry));
  }
  return bulletPositions;
}

for (const locale of endToEndLocales) {
  test(`test_summary_bullet_stands_beside_first_line_in_${locale}`, async ({
    page,
  }) => {
    const summaryEntries = await openRegisterErrorSummary(page, locale);

    const bulletPositions = await getBulletPositions(page, summaryEntries);

    // The page shows both kinds of link, or the test proves nothing.
    const shortLinks = bulletPositions.filter(({ lineCount }) => lineCount === 1);
    const wrappedLinks = bulletPositions.filter(({ lineCount }) => lineCount > 1);
    expect(shortLinks.length).toBeGreaterThan(0);
    expect(wrappedLinks.length).toBeGreaterThan(0);
    // In a wrapped link the bullet is as high as in a link with one line.
    const shortLinkMiddle = shortLinks[0].bulletMiddleInFirstLine;
    expect(shortLinkMiddle).toBeLessThan(shortLinks[0].firstLineHeight);
    for (const { bulletMiddleInFirstLine } of bulletPositions) {
      expect(
        Math.abs(bulletMiddleInFirstLine - shortLinkMiddle),
      ).toBeLessThanOrEqual(1);
    }
  });

  test(`test_summary_links_keep_24px_lines_and_2px_gap_in_${locale}`, async ({
    page,
  }) => {
    const summaryEntries = await openRegisterErrorSummary(page, locale);

    const linkBoxes = await summaryEntries.locator("a").evaluateAll((links) =>
      links.map((link) => {
        const { top, bottom, height } = link.getBoundingClientRect();
        return { top, bottom, height };
      }),
    );

    // Every link is a whole number of 24px lines, 2px apart.
    expect(linkBoxes.map(({ height }) => height % 24)).toEqual(
      linkBoxes.map(() => 0),
    );
    const linkGaps = linkBoxes
      .slice(1)
      .map(({ top }, index) => Math.round(top - linkBoxes[index].bottom));
    expect(linkGaps).toEqual(linkGaps.map(() => 2));
  });
}

test.describe("touch mode", () => {
  test.use({ hasTouch: true, isMobile: true });

  for (const locale of endToEndLocales) {
    test(`test_summary_links_are_44px_high_on_touch_in_${locale}`, async ({
      page,
    }) => {
      const summaryEntries = await openRegisterErrorSummary(page, locale);

      const bulletPositions = await getBulletPositions(page, summaryEntries);

      const shortLinkMiddle = bulletPositions.find(
        ({ lineCount }) => lineCount === 1,
      )?.bulletMiddleInFirstLine;
      expect(shortLinkMiddle).toBeDefined();
      for (const { linkHeight, bulletMiddleInFirstLine } of bulletPositions) {
        expect(linkHeight).toBeGreaterThanOrEqual(44);
        expect(
          Math.abs(bulletMiddleInFirstLine - Number(shortLinkMiddle)),
        ).toBeLessThanOrEqual(1);
      }
    });
  }
});
