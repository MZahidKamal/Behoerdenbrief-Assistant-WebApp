import type { Page } from "@playwright/test";

/**
 * Helpers for the theme checks (TASKS T-437), used by the build specs in
 * tests/e2e/ and the development server spec in tests/e2e-development/.
 *
 * Paint checks sample the <html> class in every animation frame from the
 * start of the document: a requestAnimationFrame callback runs right
 * before the browser paints, so the first sample is the first paint.
 */

/** Path of the script that sets the theme before the first paint. */
export const themeScriptPath = "/theme-preference.js";

// The <html> class of every sampled frame, stored on window.
type WindowWithThemeFrameRecord = Window & {
  themeFrameRecord?: { frameClassNames: string[] };
};

/**
 * Stores a theme choice in the browser before any page script runs, on
 * every load of the page.
 *
 * @param page - The Playwright page.
 * @param themeChoice - The stored value, for example "dark".
 */
export async function storeThemeChoiceBeforeEveryLoad(
  page: Page,
  themeChoice: string,
): Promise<void> {
  await page.addInitScript((storedThemeChoice) => {
    window.localStorage.setItem("theme", storedThemeChoice);
  }, themeChoice);
}

/**
 * Samples the <html> class in every animation frame from the start of
 * the document, for up to 600 frames.
 *
 * @param page - The Playwright page.
 */
export async function sampleHtmlClassInEveryFrame(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const themeFrameRecord: { frameClassNames: string[] } = {
      frameClassNames: [],
    };
    (
      window as Window & { themeFrameRecord?: typeof themeFrameRecord }
    ).themeFrameRecord = themeFrameRecord;
    const sampleFrame = () => {
      themeFrameRecord.frameClassNames.push(
        document.documentElement?.className ?? "",
      );
      if (themeFrameRecord.frameClassNames.length < 600) {
        requestAnimationFrame(sampleFrame);
      }
    };
    requestAnimationFrame(sampleFrame);
  });
}

/**
 * Waits until React has hydrated the document and 30 more frames have
 * been painted, so a Strict Mode remount in development is over.
 *
 * @param page - The Playwright page.
 */
export async function waitForHydrationAndThirtyFrames(
  page: Page,
): Promise<void> {
  await page.waitForFunction(() =>
    Object.keys(document.documentElement).some((propertyName) =>
      propertyName.startsWith("__reactFiber"),
    ),
  );
  const framesAtHydration = await page.evaluate(
    () =>
      (window as WindowWithThemeFrameRecord).themeFrameRecord?.frameClassNames
        .length ?? 0,
  );
  await page.waitForFunction(
    (framesBefore) =>
      ((window as WindowWithThemeFrameRecord).themeFrameRecord?.frameClassNames
        .length ?? 0) >=
      framesBefore + 30,
    framesAtHydration,
  );
}

/**
 * Reads the sampled <html> classes.
 *
 * @param page - The Playwright page.
 * @returns The class of every sampled frame, first frame first.
 */
export async function readFrameClassNames(page: Page): Promise<string[]> {
  return page.evaluate(
    () =>
      (window as WindowWithThemeFrameRecord).themeFrameRecord
        ?.frameClassNames ?? [],
  );
}

/**
 * Lists the sampled frames that were not painted in the dark theme.
 *
 * @param frameClassNames - The class of every sampled frame.
 * @returns The classes of the frames without "dark" or with "light".
 */
export function findFramesWithoutDarkTheme(
  frameClassNames: string[],
): string[] {
  return frameClassNames.filter(
    (frameClassName) =>
      !frameClassName.split(" ").includes("dark") ||
      frameClassName.split(" ").includes("light"),
  );
}
