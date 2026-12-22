import type { Locator, Page } from "@playwright/test";

import { expect } from "@/tests/e2e/support/end-to-end-test";

/**
 * Give the position and size of an element; it fails on its own assert
 * when the element has no box.
 *
 * @param page - The Playwright page.
 * @param selector - The CSS selector of the element.
 * @returns The box of the element.
 */
export async function getBox(page: Page, selector: string) {
  const box = await page.locator(selector).first().boundingBox();
  expect(box, `box of ${selector}`).not.toBeNull();
  return box as NonNullable<typeof box>;
}

/**
 * Check that the page does not scroll sideways.
 *
 * @param page - The Playwright page.
 */
export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const scrollWidths = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidths.scrollWidth).toBeLessThanOrEqual(
    scrollWidths.clientWidth,
  );
}

/**
 * Give the elements whose content is wider than they are. A card hides
 * what does not fit, so the page does not scroll and only this check finds
 * the cut. The light band over a main button (btn-sweep) is wider than the
 * button: turn on reduced motion first.
 *
 * @param page - The Playwright page.
 * @param selector - The CSS selector of the elements to check.
 * @returns The start of the markup of each cut element.
 */
export async function getCutElements(
  page: Page,
  selector: string,
): Promise<string[]> {
  return page.locator(selector).evaluateAll((elements) =>
    elements
      .filter((element) => element.scrollWidth > element.clientWidth)
      .filter((element) => getComputedStyle(element).display !== "inline")
      .map((element) => element.outerHTML.slice(0, 120)),
  );
}

/**
 * Give the top edges of inputs, rounded to whole pixels; one value means
 * that they stand on one line.
 *
 * @param page - The Playwright page.
 * @param inputSelectors - The CSS selectors of the inputs.
 * @returns The different top edges.
 */
export async function getInputLineTops(
  page: Page,
  inputSelectors: string[],
): Promise<number[]> {
  const inputTops = new Set<number>();
  for (const inputSelector of inputSelectors) {
    inputTops.add(Math.round((await getBox(page, inputSelector)).y));
  }
  return [...inputTops];
}

/**
 * Give the computed colour of a colour token, for example "--primary", in
 * the rgb() form that getComputedStyle gives for a text colour.
 *
 * @param page - The Playwright page.
 * @param tokenName - The CSS variable of the token.
 * @returns The colour as getComputedStyle gives it.
 */
export async function getTokenColour(
  page: Page,
  tokenName: string,
): Promise<string> {
  return page.evaluate((cssVariableName) => {
    const probeElement = document.createElement("span");
    probeElement.style.color = `var(${cssVariableName})`;
    document.body.append(probeElement);
    const tokenColour = getComputedStyle(probeElement).color;
    probeElement.remove();
    return tokenColour;
  }, tokenName);
}

/**
 * Give the computed look of a link: its colour, its underline and the
 * underline offset.
 *
 * @param link - The link locator.
 * @returns The three computed values.
 */
export async function getLinkLook(link: Locator) {
  return link.evaluate((linkElement) => {
    const linkStyle = getComputedStyle(linkElement);
    return {
      colour: linkStyle.color,
      textDecorationLine: linkStyle.textDecorationLine,
      underlineOffset: linkStyle.textUnderlineOffset,
    };
  });
}

/**
 * Give the space between the bottom of one box and the top of the next,
 * rounded to whole pixels.
 *
 * @param upperBox - The box above.
 * @param lowerBox - The box below.
 * @returns The vertical space in CSS pixels.
 */
export function getVerticalGap(
  upperBox: { y: number; height: number },
  lowerBox: { y: number },
): number {
  return Math.round(lowerBox.y - (upperBox.y + upperBox.height));
}

/**
 * Give the computed font family of the mono font token `--font-mono`, as
 * getComputedStyle gives it for an element that uses it.
 *
 * @param page - The Playwright page.
 * @returns The computed font family.
 */
export async function getMonoFontFamily(page: Page): Promise<string> {
  return page.evaluate(() => {
    const probeElement = document.createElement("span");
    probeElement.style.fontFamily = "var(--font-mono)";
    document.body.append(probeElement);
    const monoFontFamily = getComputedStyle(probeElement).fontFamily;
    probeElement.remove();
    return monoFontFamily;
  });
}
