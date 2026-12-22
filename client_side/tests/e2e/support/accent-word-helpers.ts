import type { Page } from "@playwright/test";

/** What the gradient of one accent word leaves out. */
export type AccentWordPaint = {
  word: string;
  /** Pixels that the word has in a plain colour. */
  inkPixels: number;
  /** Ink pixels that are empty with the gradient. */
  cutPixels: number;
  /** How far the cut parts reach outside the box, in pixels. */
  above: number;
  below: number;
  left: number;
  right: number;
};

// Around the word, so also a high sign outside its box is in the picture.
const clipMargin = 40;

// Only the measured word on white. The gradient becomes black: its place
// and its size stay, and a missing pixel is easy to see.
const measureStyle = `
  html, body { background: #fff !important; }
  *, *::before, *::after {
    visibility: hidden !important;
    transition: none !important;
    animation: none !important;
  }
  [data-measured-word] { visibility: visible !important; }
  [data-measured-word="gradient"] {
    background-image: linear-gradient(#000, #000) !important;
  }
  [data-measured-word="plain"] {
    background-image: none !important;
    color: #000 !important;
  }
`;

/**
 * Compare each visible accent word of the page, painted by its gradient,
 * with the same word in a plain text colour, on the real pixels. The
 * gradient is painted only inside the box of the word, so a sign that is
 * higher than the box is cut off.
 *
 * @param page - The Playwright page, in its final state.
 * @returns One result for each accent word, in page order.
 */
export async function measureAccentWordPaint(
  page: Page,
): Promise<AccentWordPaint[]> {
  await page.evaluate(() => document.fonts.ready);
  const styleElement = await page.addStyleTag({ content: measureStyle });
  const results: AccentWordPaint[] = [];
  for (const accentWord of await page.locator(".accent-word").all()) {
    const box = await accentWord.boundingBox();
    if (box === null || box.width === 0) {
      continue;
    }
    const pageOffset = await page.evaluate(() => [window.scrollX, window.scrollY]);
    const clip = {
      x: Math.max(0, Math.floor(box.x + pageOffset[0]) - clipMargin),
      y: Math.max(0, Math.floor(box.y + pageOffset[1]) - clipMargin),
      width: Math.ceil(box.width) + 2 * clipMargin,
      height: Math.ceil(box.height) + 2 * clipMargin,
    };
    const pictures: string[] = [];
    for (const paint of ["plain", "gradient"]) {
      await accentWord.evaluate((element, paintName) => {
        element.setAttribute("data-measured-word", paintName);
      }, paint);
      const picture = await page.screenshot({ fullPage: true, clip, scale: "css" });
      pictures.push(picture.toString("base64"));
    }
    const paintResult = await accentWord.evaluate(
      async (element, { pictures, boxTop, boxBottom, boxLeft, boxRight }) => {
        const [plainPicture, gradientPicture] = pictures;
        element.removeAttribute("data-measured-word");
        const readPixels = async (pictureBase64: string) => {
          const bytes = Uint8Array.from(atob(pictureBase64), (byte) =>
            byte.charCodeAt(0),
          );
          const picture = await createImageBitmap(new Blob([bytes]));
          const canvas = document.createElement("canvas");
          canvas.width = picture.width;
          canvas.height = picture.height;
          const context = canvas.getContext("2d") as CanvasRenderingContext2D;
          context.drawImage(picture, 0, 0);
          return context.getImageData(0, 0, picture.width, picture.height);
        };
        const plain = await readPixels(plainPicture);
        const gradient = await readPixels(gradientPicture);
        const result = {
          word: element.textContent,
          inkPixels: 0,
          cutPixels: 0,
          above: 0,
          below: 0,
          left: 0,
          right: 0,
        };
        // Ink is darker than the middle grey; a cut pixel is nearly white.
        for (let index = 0; index < plain.data.length; index += 4) {
          if (plain.data[index + 1] >= 128) {
            continue;
          }
          result.inkPixels += 1;
          if (gradient.data[index + 1] > 230) {
            const row = Math.floor(index / 4 / plain.width);
            const column = (index / 4) % plain.width;
            result.cutPixels += 1;
            result.above = Math.max(result.above, Math.ceil(boxTop - row));
            result.below = Math.max(result.below, Math.ceil(row + 1 - boxBottom));
            result.left = Math.max(result.left, Math.ceil(boxLeft - column));
            result.right = Math.max(result.right, Math.ceil(column + 1 - boxRight));
          }
        }
        return result;
      },
      {
        pictures,
        // The box of the word inside the pictures.
        boxTop: box.y + pageOffset[1] - clip.y,
        boxBottom: box.y + pageOffset[1] - clip.y + box.height,
        boxLeft: box.x + pageOffset[0] - clip.x,
        boxRight: box.x + pageOffset[0] - clip.x + box.width,
      },
    );
    results.push(paintResult);
  }
  await styleElement.evaluate((element) => {
    element.parentNode?.removeChild(element);
  });
  return results;
}
