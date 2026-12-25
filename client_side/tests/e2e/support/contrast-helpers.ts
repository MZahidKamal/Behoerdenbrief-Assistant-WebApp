import type { Page } from "@playwright/test";

import { waitForAnimationsToEnd } from "@/tests/e2e/support/animation-helpers";

/** The contrast of one text against the worst pixel behind it. */
export type TextContrast = {
  text: string;
  /** The contrast ratio, rounded down to two digits. */
  ratio: number;
  /** 4.5, or 3 for large text (DESIGN_HANDOFF §5). */
  requiredRatio: number;
  /** The text colour and the worst background pixel, as rgb values. */
  textColour: string;
  backgroundColour: string;
  /** True when the text lies outside every card, menu and the header. */
  isOnPageBackground: boolean;
  /** True when the text is a part of the h1. */
  isInPageTitle: boolean;
};

/** One text of the page before its colour is hidden. */
type VisibleText = {
  text: string;
  colours: string[];
  requiredRatio: number;
  isOnPageBackground: boolean;
  isInPageTitle: boolean;
  boxes: { x: number; y: number; width: number; height: number }[];
};

// Hides every text and icon, so a screenshot shows only what lies behind.
const hideTextStyle = `
  *, *::before, *::after {
    color: transparent !important;
    -webkit-text-fill-color: transparent !important;
    text-decoration-color: transparent !important;
    caret-color: transparent !important;
    transition: none !important;
  }
  .accent-word, .text-accent-gradient { background-image: none !important; }
  svg { visibility: hidden !important; }
`;

/**
 * Give the visible texts of the page with their colours and line boxes.
 * Disabled controls, screen reader texts and texts hidden from screen
 * readers (decoration, the logo type) have no contrast rule.
 *
 * @param page - The Playwright page.
 * @returns The texts, in page order.
 */
async function getVisibleTexts(page: Page): Promise<VisibleText[]> {
  return page.evaluate(() => {
    const rootStyle = getComputedStyle(document.documentElement);
    const visibleTexts = [];
    const textWalker = document.createTreeWalker(
      document.body,
      NodeFilter.SHOW_TEXT,
    );
    for (
      let textNode = textWalker.nextNode();
      textNode !== null;
      textNode = textWalker.nextNode()
    ) {
      const element = textNode.parentElement;
      const text = textNode.textContent?.trim() ?? "";
      if (
        element === null ||
        text === "" ||
        !element.checkVisibility({ visibilityProperty: true }) ||
        element.closest(
          "script, style, [aria-hidden='true'], .sr-only, :disabled, [aria-disabled='true']",
        ) !== null
      ) {
        continue;
      }
      const textRange = document.createRange();
      textRange.selectNodeContents(textNode);
      const boxes = Array.from(textRange.getClientRects())
        .filter((box) => box.width > 1 && box.height > 1)
        .map((box) => ({
          x: box.x + window.scrollX,
          y: box.y + window.scrollY,
          width: box.width,
          height: box.height,
        }));
      if (boxes.length === 0) {
        continue;
      }
      // An accent word is a gradient between two tokens.
      const elementStyle = getComputedStyle(element);
      const isAccentWord = elementStyle.backgroundClip === "text";
      visibleTexts.push({
        text,
        colours: isAccentWord
          ? [
              rootStyle.getPropertyValue("--accent-text").trim(),
              rootStyle.getPropertyValue("--deadline").trim(),
            ]
          : [elementStyle.color],
        requiredRatio: Number.parseFloat(elementStyle.fontSize) >= 24 ? 3 : 4.5,
        isOnPageBackground:
          element.closest(
            "[data-slot='card'], [role='menu'], [data-slot='alert'], header, button",
          ) === null,
        isInPageTitle: element.closest("h1") !== null,
        boxes,
      });
    }
    return visibleTexts;
  });
}

/**
 * Measure the contrast of every visible text against the real pixels
 * behind it. The worst pixel counts, so the strongest point of a glow or a
 * dot is in the result.
 *
 * @param page - The Playwright page, in its final state.
 * @returns The contrast of each text.
 */
export async function measureTextContrasts(page: Page): Promise<TextContrast[]> {
  // A menu that still fades in has pale colours (MEMORY K-104).
  await waitForAnimationsToEnd(page.locator("html"));
  // Without this a colour fades back in after the hiding style is removed,
  // and the next measurement on the same page reads a see-through colour.
  // The bottom bar of the user area covers a part of the window until the
  // page is scrolled, and a full-page picture shows it at that place. It
  // stands in the page here, so its texts and all texts of the page count.
  await page.addStyleTag({
    content: `
      *, *::before, *::after { transition: none !important; }
      .user-navigation { position: static !important; }
    `,
  });
  // The fonts and the layout must be final before the boxes are read.
  await page.evaluate(async () => {
    await document.fonts.ready;
    for (let frame = 0; frame < 2; frame += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  const visibleTexts = await getVisibleTexts(page);
  const styleElement = await page.addStyleTag({ content: hideTextStyle });
  const screenshot = await page.screenshot({
    fullPage: true,
    animations: "disabled",
    scale: "css",
  });
  await styleElement.evaluate((element) => {
    element.parentNode?.removeChild(element);
  });

  return page.evaluate(
    async ({ texts, screenshotBase64 }) => {
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d", {
        willReadFrequently: true,
      }) as CanvasRenderingContext2D;

      // The browser turns every CSS colour form into rgb values.
      canvas.width = 1;
      canvas.height = 1;
      const readColour = (colour: string) => {
        context.clearRect(0, 0, 1, 1);
        context.fillStyle = colour;
        context.fillRect(0, 0, 1, 1);
        return Array.from(context.getImageData(0, 0, 1, 1).data);
      };
      const textColours = texts.map(({ colours }) => colours.map(readColour));

      const screenshotBytes = Uint8Array.from(atob(screenshotBase64), (byte) =>
        byte.charCodeAt(0),
      );
      const picture = await createImageBitmap(new Blob([screenshotBytes]));
      canvas.width = picture.width;
      canvas.height = picture.height;
      context.drawImage(picture, 0, 0);

      // Relative luminance and contrast ratio of WCAG 2.2.
      const getLuminance = (rgb: number[]) => {
        const [red, green, blue] = rgb.map((channel) => {
          const share = channel / 255;
          return share <= 0.04045
            ? share / 12.92
            : ((share + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
      };
      const getRatio = (first: number[], second: number[]) => {
        const luminances = [getLuminance(first), getLuminance(second)];
        return (
          (Math.max(...luminances) + 0.05) / (Math.min(...luminances) + 0.05)
        );
      };

      return texts.map((visibleText, textIndex) => {
        let worst = { ratio: 21, textColour: "", backgroundColour: "" };
        for (const box of visibleText.boxes) {
          const pixels = context.getImageData(
            Math.floor(box.x),
            Math.floor(box.y),
            Math.max(1, Math.ceil(box.width)),
            Math.max(1, Math.ceil(box.height)),
          ).data;
          const checkedPixels = new Set<number>();
          for (let index = 0; index < pixels.length; index += 4) {
            const pixelKey =
              (pixels[index] << 16) |
              (pixels[index + 1] << 8) |
              pixels[index + 2];
            if (pixels[index + 3] === 0 || checkedPixels.has(pixelKey)) {
              continue;
            }
            checkedPixels.add(pixelKey);
            const background = [
              pixels[index],
              pixels[index + 1],
              pixels[index + 2],
            ];
            for (const [red, green, blue, alpha] of textColours[textIndex]) {
              // A see-through text colour lies over the pixel.
              const drawnColour = [red, green, blue].map(
                (channel, channelIndex) =>
                  (channel * alpha + background[channelIndex] * (255 - alpha)) /
                  255,
              );
              const ratio = getRatio(drawnColour, background);
              if (ratio < worst.ratio) {
                worst = {
                  ratio,
                  textColour: `rgb(${drawnColour.map(Math.round).join(" ")})`,
                  backgroundColour: `rgb(${background.join(" ")})`,
                };
              }
            }
          }
        }
        return {
          text: visibleText.text,
          requiredRatio: visibleText.requiredRatio,
          isOnPageBackground: visibleText.isOnPageBackground,
          isInPageTitle: visibleText.isInPageTitle,
          ...worst,
          ratio: Math.floor(worst.ratio * 100) / 100,
        };
      });
    },
    { texts: visibleTexts, screenshotBase64: screenshot.toString("base64") },
  );
}

/**
 * Compare the texts of the page head with the texts that the contrast test
 * measures directly on the page, so a head text cannot drop out of it.
 *
 * @param page - The Playwright page, in its final state.
 * @returns The head texts, and those that are not measured on the page.
 */
export async function comparePageHeadWithPageTexts(
  page: Page,
): Promise<{ headTexts: string[]; missingTexts: string[] }> {
  const pageTexts = (await measureTextContrasts(page))
    .filter(({ isOnPageBackground }) => isOnPageBackground)
    .map(({ text }) => text)
    .join(" ");
  const headTexts = await page
    .locator("[data-slot='page-head'] h1, [data-slot='page-head'] p")
    .evaluateAll((elements) =>
      elements.flatMap((element) => {
        const textWalker = document.createTreeWalker(
          element,
          NodeFilter.SHOW_TEXT,
        );
        const texts: string[] = [];
        while (textWalker.nextNode()) {
          const text = textWalker.currentNode.textContent?.trim() ?? "";
          if (text !== "") {
            texts.push(text);
          }
        }
        return texts;
      }),
    );
  return {
    headTexts,
    missingTexts: headTexts.filter((text) => !pageTexts.includes(text)),
  };
}
