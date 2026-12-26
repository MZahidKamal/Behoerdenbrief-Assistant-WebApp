import type { Page } from "@playwright/test";

/** A UI language of the app, as the language cookie stores it. */
export type EndToEndLocale = "en" | "bn";

/**
 * Open a page and wait until React has hydrated every button on it.
 * Before hydration a click or a key press reaches only the server HTML
 * and does nothing, so a test that acts too early would be flaky.
 * React marks each hydrated element with a `__reactProps$...` property.
 *
 * `/login` and `/register` first show only "Checking your login …", while
 * the header already has hydrated buttons. There the wait also needs the
 * form, or a test could measure the page without its content. A test that
 * holds the login status opens these pages with `page.goto`.
 *
 * @param page - The Playwright page.
 * @param path - The path to open, for example "/login".
 */
export async function openHydratedPage(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await page.waitForFunction(() => {
    const isFormMissing =
      ["/login", "/register"].includes(window.location.pathname) &&
      document.querySelector("main form") === null;
    const buttons = Array.from(document.querySelectorAll("button"));
    return (
      !isFormMissing &&
      buttons.length > 0 &&
      buttons.every((button) =>
        Object.keys(button).some((key) => key.startsWith("__reactProps$")),
      )
    );
  });
}

/**
 * Set the language cookie NEXT_LOCALE before a page opens, as the
 * language switch would (MEMORY D-136).
 *
 * @param page - The Playwright page.
 * @param locale - The UI language to set.
 */
export async function setLocaleCookie(
  page: Page,
  locale: EndToEndLocale,
): Promise<void> {
  await page.context().addCookies([
    { name: "NEXT_LOCALE", value: locale, domain: "127.0.0.1", path: "/" },
  ]);
}

// A tall window, so the page never scrolls down and no scrollbar takes
// width from the layout.
export const tallViewportHeight = 1600;

/**
 * The whole text of the home link in the site header, the first Tab stop
 * of every page: the screen reader copy of the app name, then the two
 * visible words, which are hidden from screen readers.
 */
export const homeLinkText = "Behördenbrief AssistantBehördenbriefAssistant";

/**
 * Open a page at a width, in a tall window.
 *
 * @param page - The Playwright page.
 * @param path - The path to open.
 * @param width - The window width in CSS pixels.
 */
export async function openPageAtWidth(
  page: Page,
  path: string,
  width: number,
): Promise<void> {
  await page.setViewportSize({ width, height: tallViewportHeight });
  await openHydratedPage(page, path);
}

/**
 * Put a text into one field, copy it and paste it over the content of
 * another field, with the keyboard only, so the browser applies its own
 * paste rules such as `maxlength`.
 *
 * @param page - The Playwright page.
 * @param sourceSelector - The field to copy from; it keeps the text.
 * @param targetSelector - The field to paste into.
 * @param text - The text to paste.
 */
export async function pasteTextIntoField(
  page: Page,
  sourceSelector: string,
  targetSelector: string,
  text: string,
): Promise<void> {
  await page.locator(sourceSelector).fill(text);
  await page.locator(sourceSelector).press("ControlOrMeta+a");
  await page.locator(sourceSelector).press("ControlOrMeta+c");
  await page.locator(targetSelector).press("ControlOrMeta+a");
  await page.locator(targetSelector).press("ControlOrMeta+v");
}
