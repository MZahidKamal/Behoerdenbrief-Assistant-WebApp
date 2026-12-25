/**
 * E2E tests of the file list of the upload page (T-237; SCREENS S-10; PRD
 * U-01 to U-05, U-08, U-09, B-09; SECURITY §12): choose, drop, order and
 * remove files, the deletion at the end of a session, and accessibility.
 */
import { writeFile } from "node:fs/promises";

import type { Page } from "@playwright/test";

import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { buildOwnAccountResponse } from "@/tests/e2e/support/mock-api";
import {
  buildMockSupabaseSession,
  mockSupabaseLogout,
  mockSupabasePasswordLogin,
  mockUserEmail,
} from "@/tests/e2e/support/mock-supabase-auth";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  buildPdfFile,
  buildPhotoFile,
  chooseFiles,
  expectListedFiles,
  openUploadPage,
  uploadTextsByLocale,
} from "@/tests/e2e/support/upload-page";

const texts = uploadTextsByLocale.en;
const locales = ["en", "bn"] as const;

// A long name without a place to break the line.
const veryLongFileName = `${"Einkommensteuerbescheid".repeat(6)}.png`;

/** A button of the page by its English name. */
function getButton(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

/** The address of the first picture in the memory of the browser. */
async function getFirstPictureUrl(page: Page): Promise<string> {
  return (await page.locator("ol img").first().getAttribute("src")) ?? "";
}

/** Tell whether the browser still holds the file of an object URL. */
async function isFileInMemory(page: Page, pictureUrl: string): Promise<boolean> {
  return page.evaluate(
    (url) =>
      fetch(url).then(
        () => true,
        () => false,
      ),
    pictureUrl,
  );
}

test("test_chosen_files_show_pictures_and_can_be_ordered_and_removed", async ({
  page,
}) => {
  await openUploadPage(page);

  await chooseFiles(page, [buildPhotoFile("a.png"), buildPdfFile("b.pdf")]);
  await chooseFiles(page, [buildPhotoFile("c.png")]);
  await expectListedFiles(page, ["a.png", "b.pdf", "c.png"]);

  // The pictures are really drawn; the PDF has none.
  await expect(page.locator("ol img")).toHaveCount(2);
  await expect
    .poll(() =>
      page
        .locator("ol img")
        .evaluateAll((pictures) =>
          pictures.map((picture) => (picture as HTMLImageElement).naturalWidth),
        ),
    )
    .toEqual([30, 30]);

  await getButton(page, "Move file 3 up").click();
  await expectListedFiles(page, ["a.png", "c.png", "b.pdf"]);
  await expect(getButton(page, "Move file 2 up")).toBeFocused();
  await expect(page.locator("[data-slot='letter-list-status']")).toHaveText(
    "The file is now number 2 of 3.",
  );

  const removedPictureUrl = await getFirstPictureUrl(page);
  expect(await isFileInMemory(page, removedPictureUrl)).toBe(true);
  await getButton(page, "Remove file 1").click();
  await expectListedFiles(page, ["c.png", "b.pdf"]);
  await expect(getButton(page, "Remove file 1")).toBeFocused();
  expect(await isFileInMemory(page, removedPictureUrl)).toBe(false);

  // The same file can come back.
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["c.png", "b.pdf", "a.png"]);
});

test("test_file_with_wrong_name_is_judged_by_its_first_bytes", async ({
  page,
}) => {
  await openUploadPage(page);

  await chooseFiles(page, [
    { ...buildPhotoFile("photo.txt"), mimeType: "text/plain" },
    { name: "letter.jpg", mimeType: "image/jpeg", buffer: Buffer.from("no") },
    { name: "empty.png", mimeType: "image/png", buffer: Buffer.alloc(0) },
  ]);

  await expectListedFiles(page, ["photo.txt"]);
  await expect(page.getByRole("alert").getByRole("listitem")).toHaveText([
    `letter.jpg: ${texts.refusedUnsupportedType}`,
    `empty.png: ${texts.refusedEmpty}`,
  ]);
});

test("test_only_ten_files_fit_into_a_letter", async ({ page }) => {
  await openUploadPage(page);

  await chooseFiles(
    page,
    Array.from({ length: 11 }, (_, index) => buildPhotoFile(`${index + 1}.png`)),
  );

  await expect(page.locator("ol bdi")).toHaveCount(10);
  await expect(page.getByRole("alert").getByRole("listitem")).toHaveText([
    `11.png: ${texts.refusedTooManyFiles}`,
  ]);
});

test("test_everything_works_with_the_keyboard_only", async ({ page }) => {
  await openUploadPage(page);
  const chooseButton = getButton(page, texts.chooseFilesButton);

  // The wait starts some steps before Enter: the browser needs a moment
  // until it reports file windows to the test.
  const fileWindow = page.waitForEvent("filechooser");
  // From the last link of the menu, the next stop is the button.
  await page.getByRole("link", { name: "Profile" }).focus();
  await page.keyboard.press("Tab");
  await expect(chooseButton).toBeFocused();
  await page.keyboard.press("Enter");
  await (await fileWindow).setFiles([
    buildPhotoFile("a.png"),
    buildPhotoFile("b.png"),
  ]);
  await expectListedFiles(page, ["a.png", "b.png"]);

  // "Up" of the first file is off, so its next stop is "down".
  await page.keyboard.press("Tab");
  await expect(getButton(page, "Move file 1 down")).toBeFocused();
  await page.keyboard.press("Enter");
  await expectListedFiles(page, ["b.png", "a.png"]);
  await expect(getButton(page, "Move file 2 up")).toBeFocused();

  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expectListedFiles(page, ["b.png"]);
  await page.keyboard.press("Enter");
  await expectListedFiles(page, []);
  await expect(
    page.getByRole("heading", { name: "Files (0 of 10)" }),
  ).toBeFocused();
});

test("test_file_dropped_on_zone_is_added_and_beside_it_never_opens", async ({
  page,
}, testInfo) => {
  await openUploadPage(page);
  const filePath = testInfo.outputPath("dropped.png");
  await writeFile(filePath, buildPhotoFile("dropped.png").buffer);
  const browserSession = await page.context().newCDPSession(page);

  // A real drop of the browser, so an unguarded one would open the file.
  async function dropFileAt(selector: string) {
    const box = await page.locator(selector).boundingBox();
    const position = {
      x: Math.round((box?.x ?? 0) + (box?.width ?? 0) / 2),
      y: Math.round((box?.y ?? 0) + 6),
    };
    for (const type of ["dragEnter", "dragOver", "drop"] as const) {
      await browserSession.send("Input.dispatchDragEvent", {
        type,
        ...position,
        data: { items: [], files: [filePath], dragOperationsMask: 1 },
      });
    }
  }

  await dropFileAt("h1");
  await expectListedFiles(page, []);
  await expect(page).toHaveURL("/upload");
  expect(page.context().pages()).toHaveLength(1);

  await dropFileAt("[data-slot='letter-drop-zone']");
  await expectListedFiles(page, ["dropped.png"]);
  await expect(page).toHaveURL("/upload");
});

test.describe("touch mode", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("test_take_a_photo_shows_only_on_touch_screens", async ({ page }) => {
    await openUploadPage(page, { width: 375 });
    const photoButton = getButton(page, texts.takePhotoButton);

    await expect(photoButton).toBeVisible();
    await expect(page.getByText(texts.dropText)).toBeHidden();
    const buttonBox = await photoButton.boundingBox();
    expect(buttonBox?.height ?? 0).toBeGreaterThanOrEqual(44);

    const fileWindow = page.waitForEvent("filechooser");
    await photoButton.tap();
    await (await fileWindow).setFiles([buildPhotoFile("camera.png")]);
    await expectListedFiles(page, ["camera.png"]);
  });
});

test("test_take_a_photo_is_hidden_with_a_mouse", async ({ page }) => {
  await openUploadPage(page);

  await expect(getButton(page, texts.takePhotoButton)).toHaveCount(0);
  await expect(page.getByText(texts.dropText)).toBeVisible();
});

test("test_read_only_account_sees_reason_and_cannot_add_files", async ({
  page,
}) => {
  await openUploadPage(page, {
    ownAccount: buildOwnAccountResponse({ is_read_only: true }),
  });

  await expect(getButton(page, texts.chooseFilesButton)).toBeDisabled();
  const banner = page.getByRole("region", {
    name: englishMessages.readOnlyBanner.regionLabel,
  });
  await expect(banner).toContainText(englishMessages.readOnlyBanner.text);
  await banner.getByRole("link").click();
  await expect(page).toHaveURL("/subscription");
});

test("test_files_stay_on_page_change_but_never_in_browser_storage", async ({
  page,
}) => {
  await openUploadPage(page);
  await chooseFiles(page, [buildPhotoFile("secret-name.png")]);
  await expectListedFiles(page, ["secret-name.png"]);

  const storedTexts = await page.evaluate(async () => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
    cookies: document.cookie,
    databases: (await indexedDB.databases()).map(({ name }) => name),
  }));
  expect(JSON.stringify(storedTexts)).not.toContain("secret-name");
  expect(storedTexts.databases).toEqual([]);

  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page).toHaveURL("/dashboard");
  await page.getByRole("link", { name: "New letter" }).click();
  await expectListedFiles(page, ["secret-name.png"]);
});

test("test_second_user_never_sees_files_of_a_page_that_was_left", async ({
  page,
}) => {
  await openUploadPage(page);
  await chooseFiles(page, [buildPhotoFile("first-user.png")]);
  await expectListedFiles(page, ["first-user.png"]);
  const pictureUrl = await getFirstPictureUrl(page);

  // The user leaves the page; Next.js keeps it hidden with its state.
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page).toHaveURL("/dashboard");
  expect(await isFileInMemory(page, pictureUrl)).toBe(true);

  // Another tab logs in as another user. auth-js tells it to this tab
  // exactly like this, and this tab is not loaded again.
  const secondSession = buildMockSupabaseSession();
  secondSession.user.id = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d";
  await page.evaluate((session) => {
    const channelName = "sb-127-auth-token";
    localStorage.setItem(channelName, JSON.stringify(session));
    Object.assign(window, { isSamePageLoad: true });
    new BroadcastChannel(channelName).postMessage({
      event: "SIGNED_IN",
      session,
    });
  }, secondSession);

  await expect.poll(() => isFileInMemory(page, pictureUrl)).toBe(false);
  expect(await page.content()).not.toContain("first-user");
  await page.getByRole("link", { name: "New letter" }).click();
  await expect(page.getByText(texts.emptyListText)).toBeVisible();
  await expectListedFiles(page, []);
  expect(
    await page.evaluate(() => Object.hasOwn(window, "isSamePageLoad")),
  ).toBe(true);
});

test("test_logout_and_new_login_show_an_empty_list", async ({ page }) => {
  await mockSupabaseLogout(page);
  await mockSupabasePasswordLogin(page);
  await openUploadPage(page);
  await chooseFiles(page, [buildPhotoFile("first-user.png")]);
  await expectListedFiles(page, ["first-user.png"]);

  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Email", { exact: true }).fill(mockUserEmail);
  await page
    .getByLabel("Password", { exact: true })
    .fill("invented-e2e-password");
  await page.getByRole("button", { name: "Log in" }).click();
  await page.getByRole("link", { name: "New letter" }).click();

  await expect(page.getByText(texts.emptyListText)).toBeVisible();
  await expectListedFiles(page, []);
});

for (const locale of locales) {
  const localeTexts = uploadTextsByLocale[locale];

  test(`test_upload_page_fits_every_width_in_${locale}`, async ({ page }) => {
    await openUploadPage(page, { locale });
    await chooseFiles(
      page,
      [
        buildPhotoFile(veryLongFileName),
        buildPdfFile("b.pdf"),
        { ...buildPhotoFile(`wrong-${veryLongFileName}`), buffer: Buffer.from("no") },
      ],
      locale,
    );
    await expectListedFiles(page, [veryLongFileName, "b.pdf"]);
    await expect(page.getByText(localeTexts.refusedTitle)).toBeVisible();

    for (const width of [320, 375, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await expectNoHorizontalScroll(page);
      // The status region is only for screen readers and has no size. In the
      // box of the refused files the box itself is checked, not its list
      // items: the Linux browser can report one pixel more for a very long
      // name, and the box has room for it.
      expect(
        await getCutElements(
          page,
          "main :is(section, li, button, p, [role='alert'])" +
            ":not([role='status'] *, [role='alert'] li)",
        ),
      ).toEqual([]);
    }
  });

  for (const theme of ["light", "dark"] as const) {
    test(`test_upload_page_has_no_axe_issue_in_${theme}_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await openUploadPage(page, { locale });
      expect(await findAxeViolations(page)).toEqual([]);

      await chooseFiles(
        page,
        [
          buildPhotoFile("a.png"),
          buildPdfFile("b.pdf"),
          { ...buildPhotoFile("wrong.png"), buffer: Buffer.from("no") },
        ],
        locale,
      );
      await expectListedFiles(page, ["a.png", "b.pdf"]);
      await expect(page.getByText(localeTexts.refusedTitle)).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
    });
  }
}
