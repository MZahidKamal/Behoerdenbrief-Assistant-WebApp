/**
 * Development server checks of the theme script (TASKS T-437, MEMORY
 * D-297 Q12). React's Strict Mode remount and its development warnings
 * exist only in `next dev`; run these checks by hand with
 * playwright.development.config.ts.
 */
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  findFramesWithoutDarkTheme,
  readFrameClassNames,
  sampleHtmlClassInEveryFrame,
  storeThemeChoiceBeforeEveryLoad,
  themeScriptPath,
  waitForHydrationAndThirtyFrames,
} from "@/tests/e2e/support/theme-helpers";

test("test_theme_script_tag_blocks_and_comes_before_visible_content", async ({
  request,
}) => {
  // Act
  const loginPageResponse = await request.get("/login");
  const loginPageHtml = await loginPageResponse.text();

  // Assert: exactly one tag, without async or defer, inside <head>, so
  // the parser runs it before any visible content.
  const themeScriptTags =
    loginPageHtml.match(/<script[^>]*src="\/theme-preference\.js"[^>]*>/g) ??
    [];
  expect(themeScriptTags).toHaveLength(1);
  const themeScriptTag = themeScriptTags[0] ?? "";
  expect(themeScriptTag).not.toMatch(/\s(async|defer)\b/);
  const themeScriptTagIndex = loginPageHtml.indexOf(themeScriptTag);
  expect(themeScriptTagIndex).toBeGreaterThan(loginPageHtml.indexOf("<head"));
  expect(themeScriptTagIndex).toBeLessThan(loginPageHtml.indexOf("</head>"));
});

test("test_theme_script_file_answers_200_from_the_same_origin", async ({
  page,
}) => {
  // Arrange
  const themeScriptResponsePromise = page.waitForResponse(
    (response) => new URL(response.url()).pathname === themeScriptPath,
  );

  // Act
  await page.goto("/login");
  const themeScriptResponse = await themeScriptResponsePromise;

  // Assert
  expect(themeScriptResponse.status()).toBe(200);
  expect(new URL(themeScriptResponse.url()).origin).toBe(
    new URL(page.url()).origin,
  );
  expect(themeScriptResponse.headers()["content-type"]).toMatch(/javascript/);
});

test("test_stored_dark_choice_sets_dark_class_before_the_first_paint", async ({
  page,
}) => {
  // Arrange
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await sampleHtmlClassInEveryFrame(page);

  // Act
  await page.goto("/login");
  await waitForHydrationAndThirtyFrames(page);

  // Assert: the first painted frame already has the dark class.
  const frameClassNames = await readFrameClassNames(page);
  expect(frameClassNames[0]?.split(" ")).toContain("dark");
});

test("test_reload_with_dark_choice_shows_no_light_frame", async ({ page }) => {
  // Arrange
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await sampleHtmlClassInEveryFrame(page);
  await page.goto("/login");
  await waitForHydrationAndThirtyFrames(page);

  // Act
  await page.reload();
  await waitForHydrationAndThirtyFrames(page);

  // Assert: every frame painted after the reload, hydration and the
  // Strict Mode remount included, has the dark class and never light.
  const frameClassNames = await readFrameClassNames(page);
  expect(findFramesWithoutDarkTheme(frameClassNames)).toEqual([]);
});

test("test_dark_class_stays_after_the_strict_mode_remount", async ({
  page,
}) => {
  // Arrange
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await sampleHtmlClassInEveryFrame(page);

  // Act
  await page.goto("/login");
  await waitForHydrationAndThirtyFrames(page);

  // Assert: the dark class is back after React reset <html> to the JSX
  // classes, and the JSX classes (fonts, layout) are still there.
  const htmlClassNames = (
    (await page.locator("html").getAttribute("class")) ?? ""
  ).split(" ");
  expect(htmlClassNames).toContain("dark");
  expect(htmlClassNames).not.toContain("light");
  expect(htmlClassNames).toContain("antialiased");
  expect(
    await page.evaluate(() => document.documentElement.style.colorScheme),
  ).toBe("dark");
});

test("test_development_console_shows_no_error_while_loading", async ({
  page,
}) => {
  // Arrange: a stored dark choice makes <html> differ from the server
  // HTML, so a missing suppressHydrationWarning would log an error too.
  const consoleErrorTexts: string[] = [];
  page.on("console", (consoleMessage) => {
    if (consoleMessage.type() === "error") {
      consoleErrorTexts.push(consoleMessage.text());
    }
  });
  page.on("pageerror", (pageError) => {
    consoleErrorTexts.push(pageError.message);
  });
  await storeThemeChoiceBeforeEveryLoad(page, "dark");
  await sampleHtmlClassInEveryFrame(page);

  // Act
  await page.goto("/login");
  await waitForHydrationAndThirtyFrames(page);

  // Assert: no React warning about a script tag and no other error.
  expect(consoleErrorTexts).toEqual([]);
});
