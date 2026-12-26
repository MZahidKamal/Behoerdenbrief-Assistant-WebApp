/**
 * E2E tests of editing the pages of a new letter (T-238; SCREENS S-10; PRD
 * U-05 to U-07; SECURITY §8, §12): the sent bytes of a rotated and cut
 * photo, a failed drawing, the dialog, dragging, replacing, the end of a
 * session, and accessibility.
 */
import type { Locator, Page } from "@playwright/test";

import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { startLettersServer } from "@/tests/e2e/support/letters-server";
import {
  logInAsSecondUserInOtherTab,
  logOutInOtherTab,
} from "@/tests/e2e/support/other-tab";
import {
  drawPicture,
  expectColour,
  readLargestColourValues,
  readPicture,
} from "@/tests/e2e/support/picture-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  buildPdfFile,
  buildPhotoFile,
  chooseFiles,
  expectListedFiles,
  openUploadPage,
  uploadTextsByLocale,
  type EndToEndFile,
} from "@/tests/e2e/support/upload-page";
import { buildPhotoWithMetadata } from "@/tests/support/photo-metadata";

const texts = uploadTextsByLocale.en;

const red = "rgb(220, 20, 20)";
const green = "rgb(20, 220, 20)";
const blue = "rgb(20, 20, 220)";
const yellow = "rgb(220, 220, 20)";

/** A button of the page by its name. */
function getButton(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

/** A slider of the dialog by its English name. */
function getSlider(page: Page, name: string) {
  return page.getByRole("slider", { name });
}

/**
 * Build a photo of a phone that was held on its side. In the file, red is at
 * the top left, green at the top right, blue at the bottom left and yellow
 * at the bottom right. Its mark says: turn it to the right.
 */
async function buildFourColourPhoto(page: Page): Promise<EndToEndFile> {
  const picture = await drawPicture(page, "image/jpeg", [600, 400], [
    { colour: red, area: [0, 0, 300, 200] },
    { colour: green, area: [300, 0, 300, 200] },
    { colour: blue, area: [0, 200, 300, 200] },
    { colour: yellow, area: [300, 200, 300, 200] },
  ]);
  return {
    name: "photo.jpg",
    mimeType: "image/jpeg",
    buffer: buildPhotoWithMetadata(picture),
  };
}

/** The addresses of all pictures of the list. */
async function getPictureUrls(page: Page): Promise<string[]> {
  return page
    .locator("ol img")
    .evaluateAll((pictures) =>
      pictures.map((picture) => (picture as HTMLImageElement).src),
    );
}

/** Count the object URLs that still have a file in the memory. */
async function countPicturesInMemory(
  page: Page,
  pictureUrls: string[],
): Promise<number> {
  return page.evaluate(async (urls) => {
    const results = await Promise.all(
      urls.map((url) =>
        fetch(url).then(
          () => 1,
          () => 0,
        ),
      ),
    );
    return results.reduce<number>((sum, result) => sum + result, 0);
  }, pictureUrls);
}

// The sessionStorage key with the released addresses, one in each line.
const releasedPicturesKey = "e2e-released-pictures";

/**
 * Record each `URL.revokeObjectURL` of the page. The record is in
 * sessionStorage, because it must stay when a new page loads in the tab.
 * Call it before the page opens.
 */
async function recordReleasedPictures(page: Page): Promise<void> {
  await page.addInitScript((storageKey) => {
    const originalRevoke = URL.revokeObjectURL.bind(URL);
    URL.revokeObjectURL = (url) => {
      const earlierUrls = sessionStorage.getItem(storageKey) ?? "";
      sessionStorage.setItem(storageKey, `${earlierUrls}${url}\n`);
      originalRevoke(url);
    };
  }, releasedPicturesKey);
}

/** Read the addresses that the page has released so far. */
async function readReleasedPictures(page: Page): Promise<string[]> {
  const record = await page.evaluate(
    (storageKey) => sessionStorage.getItem(storageKey) ?? "",
    releasedPicturesKey,
  );
  return record.split("\n").filter((url) => url !== "");
}

/** Give the middle of an element in the window. */
async function getMiddle(element: Locator): Promise<{ x: number; y: number }> {
  const box = await element.boundingBox();
  expect(box).not.toBeNull();
  const { x, y, width, height } = box as NonNullable<typeof box>;
  return { x: x + width / 2, y: y + height / 2 };
}

/** The handle of a file by its place. */
function getHandle(page: Page, index: number): Locator {
  return page.locator("[data-slot='letter-file-handle']").nth(index);
}

test("test_photo_with_mark_rotation_and_cut_arrives_right", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  await chooseFiles(page, [await buildFourColourPhoto(page)]);
  await expectListedFiles(page, ["photo.jpg"]);

  // Upright: blue and red at the top, yellow and green at the bottom. One
  // more turn: yellow and blue at the top, green and red at the bottom.
  await getButton(page, "Rotate file 1").click();
  await getButton(page, "Cut file 1").click();
  await getSlider(page, texts.cutLeftLabel).fill("50");
  await getButton(page, texts.applyButton).click();

  // The small picture shows the result: only the right half is left.
  const smallPicture = page.locator("ol img");
  await expect
    .poll(() =>
      smallPicture.evaluate((picture: HTMLImageElement) => [
        picture.naturalWidth,
        picture.naturalHeight,
      ]),
    )
    .toEqual([177, 240]);

  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();

  const [sentFile] = server.uploads[0];
  expect(sentFile.type).toBe("image/jpeg");
  const { size, colours } = await readPicture(page, sentFile, [
    [150, 100],
    [150, 300],
  ]);
  // 3 pixels at the cut line stay away, so no colour runs over it.
  expect(size).toEqual([297, 400]);
  expectColour(colours[0], [20, 20, 220]);
  expectColour(colours[1], [220, 20, 20]);
  // Yellow and green were in the removed half; both have 220 of green. The
  // colours of the sent half have 20.
  const [, largestGreen] = await readLargestColourValues(page, sentFile);
  expect(largestGreen).toBeLessThan(60);
  // The metadata, with a small picture of a camera, is gone too.
  const sentBytes = Buffer.from(await sentFile.arrayBuffer());
  expect(sentBytes.includes("Exif")).toBe(false);
});

test("test_photo_that_cannot_be_drawn_is_not_sent_until_it_can", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  await chooseFiles(page, [
    buildPdfFile("a.pdf"),
    await buildFourColourPhoto(page),
  ]);
  await expectListedFiles(page, ["a.pdf", "photo.jpg"]);
  await getButton(page, "Cut file 2").click();
  await getSlider(page, texts.cutTopLabel).fill("50");
  await getButton(page, texts.applyButton).click();

  // The browser has no memory for the picture any more.
  await page.evaluate(() => {
    const { toBlob } = HTMLCanvasElement.prototype;
    HTMLCanvasElement.prototype.toBlob = (callback) => callback(null);
    Object.assign(window, {
      repairCanvas: () => {
        HTMLCanvasElement.prototype.toBlob = toBlob;
      },
    });
  });
  await getButton(page, texts.sendButton).click();

  await expect(page.locator("main").getByRole("alert")).toHaveText(
    `${texts.problemTitle}File 2: ${texts.pictureDrawingFailedText}`,
  );
  await expect(
    page
      .locator("ol > li")
      .filter({ has: page.locator("[data-slot='letter-file-error']") })
      .locator("bdi"),
  ).toHaveText(["photo.jpg"]);
  await expectListedFiles(page, ["a.pdf", "photo.jpg"]);
  expect(server.startedUploadCount).toBe(0);

  await page.evaluate(() => {
    (window as unknown as { repairCanvas: () => void }).repairCanvas();
  });
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();
  // Upright 400 x 600, without the upper half.
  const { size } = await readPicture(page, server.uploads[0][1], []);
  expect(size).toEqual([400, 297]);
});

test("test_edit_after_a_failed_try_sends_the_new_version", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.behaviour = {
    kind: "refuse",
    status: 503,
    code: "service_unavailable",
  };
  await chooseFiles(page, [await buildFourColourPhoto(page)]);
  await expectListedFiles(page, ["photo.jpg"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();

  await getButton(page, "Rotate file 1").click();
  server.behaviour = { kind: "accept" };
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();

  const sizes = await Promise.all(
    server.uploads.map(async ([file]) => {
      return (await readPicture(page, file, [])).size;
    }),
  );
  expect(sizes).toEqual([
    [400, 600],
    [600, 400],
  ]);
});

test("test_dialog_works_with_the_keyboard_only", async ({ page }) => {
  await openUploadPage(page);
  await chooseFiles(page, [await buildFourColourPhoto(page)]);
  await expectListedFiles(page, ["photo.jpg"]);

  await getButton(page, "Cut file 1").focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Cut file 1" });
  await expect(getSlider(page, texts.cutTopLabel)).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(getSlider(page, texts.cutTopLabel)).toHaveValue("2");
  await page.keyboard.press("Tab");
  await expect(getSlider(page, texts.cutRightLabel)).toBeFocused();
  // Escape changes nothing and goes back to the button.
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(getButton(page, "Cut file 1")).toBeFocused();

  await page.keyboard.press("Enter");
  await expect(getSlider(page, texts.cutTopLabel)).toHaveValue("0");
  await expect(getSlider(page, texts.cutTopLabel)).toBeFocused();
  await page.keyboard.press("End");
  await expect(getSlider(page, texts.cutTopLabel)).toHaveValue("90");
  // The focus never leaves the dialog: four sliders and three buttons.
  for (const button of [
    texts.applyButton,
    texts.resetButton,
    texts.cancelButton,
  ]) {
    await getButton(page, button).focus();
    await page.keyboard.press("Tab");
    await expect(dialog.locator(":focus")).toHaveCount(1);
  }
  await getButton(page, texts.applyButton).focus();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(getButton(page, "Cut file 1")).toBeFocused();
  await expect(page.locator("[data-slot='letter-list-status']")).toHaveText(
    "File 1 was cut.",
  );
});

test("test_corner_can_be_dragged_with_the_mouse", async ({ page }) => {
  await openUploadPage(page);
  await chooseFiles(page, [await buildFourColourPhoto(page)]);
  await expectListedFiles(page, ["photo.jpg"]);
  await getButton(page, "Cut file 1").click();
  const frame = page.locator("[data-slot='cut-frame']");
  // Upright, the photo is 400 wide and 600 high.
  await expect
    .poll(async () => {
      const box = await frame.boundingBox();
      return Math.round(((box?.width ?? 0) / (box?.height ?? 1)) * 100);
    })
    .toBe(67);

  const frameBox = await frame.boundingBox();
  const corner = await getMiddle(
    page.locator("[data-slot='cut-corner-bottom-right']"),
  );
  await page.mouse.move(corner.x, corner.y);
  await page.mouse.down();
  await page.mouse.move(
    corner.x - (frameBox?.width ?? 0) * 0.25,
    corner.y - (frameBox?.height ?? 0) * 0.4,
    { steps: 5 },
  );
  await page.mouse.up();

  await expect(getSlider(page, texts.cutRightLabel)).toHaveValue("25");
  await expect(getSlider(page, texts.cutBottomLabel)).toHaveValue("40");
  await expect(getSlider(page, texts.cutTopLabel)).toHaveValue("0");
});

test("test_file_can_be_dragged_with_the_mouse_and_escape_cancels", async ({
  page,
}) => {
  await openUploadPage(page);
  await chooseFiles(page, ["a.png", "b.png", "c.png"].map(buildPhotoFile));
  await expectListedFiles(page, ["a.png", "b.png", "c.png"]);

  async function dragFirstFileToTheEnd(): Promise<void> {
    await getHandle(page, 0).scrollIntoViewIfNeeded();
    const start = await getMiddle(getHandle(page, 0));
    const end = await getMiddle(getHandle(page, 2));
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(end.x, end.y + 20, { steps: 8 });
    await expect(page.locator("[data-slot='letter-drop-line']")).toBeVisible();
  }

  await dragFirstFileToTheEnd();
  await page.keyboard.press("Escape");
  await expect(page.locator("[data-dragged]")).toHaveCount(0);
  await page.mouse.up();
  await expectListedFiles(page, ["a.png", "b.png", "c.png"]);

  await dragFirstFileToTheEnd();
  await page.mouse.up();
  await expectListedFiles(page, ["b.png", "c.png", "a.png"]);
  await expect(page.locator("[data-slot='letter-list-status']")).toHaveText(
    "The file is now number 3 of 3.",
  );

  // A drag of the small picture is no dropped file.
  const picture = await getMiddle(page.locator("ol img").first());
  const dropZone = await getMiddle(
    page.locator("[data-slot='letter-drop-zone']"),
  );
  await page.mouse.move(picture.x, picture.y);
  await page.mouse.down();
  await page.mouse.move(dropZone.x, dropZone.y, { steps: 8 });
  await page.mouse.up();
  await expectListedFiles(page, ["b.png", "c.png", "a.png"]);
  await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
});

test.describe("touch mode", () => {
  test.use({ hasTouch: true, isMobile: true });

  /** Move one finger over the screen in small steps. */
  async function moveFinger(
    page: Page,
    start: { x: number; y: number },
    end: { x: number; y: number },
  ): Promise<void> {
    const browserSession = await page.context().newCDPSession(page);
    const stepCount = 10;
    for (let step = 0; step <= stepCount; step += 1) {
      await browserSession.send("Input.dispatchTouchEvent", {
        type: step === 0 ? "touchStart" : "touchMove",
        touchPoints: [
          {
            x: start.x + ((end.x - start.x) * step) / stepCount,
            y: start.y + ((end.y - start.y) * step) / stepCount,
          },
        ],
      });
      await page.waitForTimeout(20);
    }
    await browserSession.send("Input.dispatchTouchEvent", {
      type: "touchEnd",
      touchPoints: [],
    });
  }

  test("test_finger_drags_the_handle_and_scrolls_beside_it", async ({
    page,
  }) => {
    await openUploadPage(page, { width: 375 });
    await chooseFiles(page, ["a.png", "b.png", "c.png"].map(buildPhotoFile));
    await expectListedFiles(page, ["a.png", "b.png", "c.png"]);

    await getHandle(page, 1).evaluate((handle) => {
      handle.scrollIntoView({ block: "center", behavior: "instant" });
    });
    const scrollBefore = await page.evaluate(() => window.scrollY);
    const secondHandle = await getMiddle(getHandle(page, 1));
    const firstHandle = await getMiddle(getHandle(page, 0));
    await moveFinger(page, secondHandle, {
      x: firstHandle.x,
      y: firstHandle.y - 20,
    });
    await expectListedFiles(page, ["b.png", "a.png", "c.png"]);

    // Beside the handle, the same finger scrolls the page.
    const name = await getMiddle(page.locator("ol bdi").nth(1));
    const scrollStart = await page.evaluate(() => window.scrollY);
    expect(Math.abs(scrollStart - scrollBefore)).toBeLessThan(200);
    await moveFinger(page, name, { x: name.x, y: name.y - 150 });
    await expect
      .poll(() => page.evaluate(() => window.scrollY))
      .toBeGreaterThan(scrollStart + 50);
    await expectListedFiles(page, ["b.png", "a.png", "c.png"]);
  });

  test("test_finger_drags_a_corner_of_the_frame", async ({ page }) => {
    await openUploadPage(page, { width: 375 });
    await chooseFiles(page, [await buildFourColourPhoto(page)]);
    await expectListedFiles(page, ["photo.jpg"]);
    await getButton(page, "Cut file 1").tap();
    const frame = page.locator("[data-slot='cut-frame']");
    await expect
      .poll(async () => (await frame.boundingBox())?.height ?? 0)
      .toBeGreaterThan(200);

    const corner = page.locator("[data-slot='cut-corner-top-left']");
    const cornerBox = await corner.boundingBox();
    expect(cornerBox?.width).toBeGreaterThanOrEqual(44);
    expect(cornerBox?.height).toBeGreaterThanOrEqual(44);
    const frameBox = await frame.boundingBox();
    const start = await getMiddle(corner);
    await moveFinger(page, start, {
      x: start.x + (frameBox?.width ?? 0) * 0.5,
      y: start.y + (frameBox?.height ?? 0) * 0.2,
    });

    await expect(getSlider(page, texts.cutLeftLabel)).toHaveValue("50");
    await expect(getSlider(page, texts.cutTopLabel)).toHaveValue("20");
  });

  test("test_take_again_opens_the_camera_and_starts_without_edit", async ({
    page,
  }) => {
    await openUploadPage(page, { width: 375 });
    const server = await startLettersServer(page);
    await chooseFiles(page, [
      await buildFourColourPhoto(page),
      buildPdfFile("b.pdf"),
    ]);
    await expectListedFiles(page, ["photo.jpg", "b.pdf"]);
    await expect(getButton(page, "Take again: file 2")).toHaveCount(0);
    await getButton(page, "Rotate file 1").tap();

    const cameraWindow = page.waitForEvent("filechooser");
    await getButton(page, "Take again: file 1").tap();
    const cameraField = await cameraWindow;
    expect(await cameraField.element().getAttribute("capture")).toBe(
      "environment",
    );
    expect(cameraField.isMultiple()).toBe(false);
    const newPhoto = await drawPicture(page, "image/jpeg", [300, 200], [
      { colour: blue, area: [0, 0, 300, 200] },
    ]);
    await cameraField.setFiles([
      { name: "new.jpg", mimeType: "image/jpeg", buffer: newPhoto },
    ]);
    await expectListedFiles(page, ["new.jpg", "b.pdf"]);

    await getButton(page, texts.sendButton).tap();
    await expect(page.getByText(texts.arrivedTitle)).toBeVisible();
    const { size } = await readPicture(page, server.uploads[0][0], []);
    expect(size).toEqual([300, 200]);
  });
});

test("test_every_entry_can_get_another_file_and_a_wrong_one_changes_nothing", async ({
  page,
}) => {
  await openUploadPage(page);
  await chooseFiles(page, [buildPhotoFile("a.png"), buildPdfFile("b.pdf")]);
  await expectListedFiles(page, ["a.png", "b.pdf"]);

  async function chooseAnotherFile(file: EndToEndFile): Promise<void> {
    const fileWindow = page.waitForEvent("filechooser");
    await getButton(page, "Choose another file: file 2").click();
    await (await fileWindow).setFiles([file]);
  }

  await chooseAnotherFile({
    name: "wrong.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("no"),
  });
  await expect(page.locator("main").getByRole("alert")).toHaveText(
    `${texts.replaceRefusedText} ${texts.refusedUnsupportedType}`,
  );
  await expectListedFiles(page, ["a.png", "b.pdf"]);

  await chooseAnotherFile(buildPhotoFile("c.png"));
  await expectListedFiles(page, ["a.png", "c.png"]);
  await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
  await expect(getButton(page, "Rotate file 2")).toBeEnabled();
});

test("test_nothing_can_be_edited_while_the_letter_is_on_its_way", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.isAnswerHeld = true;
  await chooseFiles(page, [buildPhotoFile("a.png"), buildPhotoFile("b.png")]);
  await expectListedFiles(page, ["a.png", "b.png"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.waitingStatus)).toBeVisible();

  for (const button of await page.locator("ol button").all()) {
    await expect(button).toBeDisabled();
  }
  const start = await getMiddle(getHandle(page, 0));
  const end = await getMiddle(getHandle(page, 1));
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(end.x, end.y + 20, { steps: 5 });
  await expect(page.locator("[data-dragged]")).toHaveCount(0);
  await page.mouse.up();
  await expectListedFiles(page, ["a.png", "b.png"]);
  server.giveAnswer();
});

/**
 * Choose two photos, turn the first one twice and open its dialog.
 *
 * @returns The addresses of all pictures that the page has made.
 */
async function openDialogAfterTwoRotations(page: Page): Promise<string[]> {
  await openUploadPage(page);
  await chooseFiles(page, [
    await buildFourColourPhoto(page),
    buildPhotoFile("b.png"),
  ]);
  await expectListedFiles(page, ["photo.jpg", "b.png"]);
  const wholePictureUrls = await getPictureUrls(page);
  await getButton(page, "Rotate file 1").click();
  await expect
    .poll(async () => (await getPictureUrls(page))[0])
    .not.toBe(wholePictureUrls[0]);
  const pictureUrls = [...wholePictureUrls, (await getPictureUrls(page))[0]];
  expect(await countPicturesInMemory(page, pictureUrls)).toBe(3);

  // The next small picture releases the one before.
  await getButton(page, "Rotate file 1").click();
  await expect.poll(() => countPicturesInMemory(page, pictureUrls)).toBe(2);
  pictureUrls.push((await getPictureUrls(page))[0]);

  await getButton(page, "Cut file 1").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  return pictureUrls;
}

test("test_logout_closes_the_dialog_and_removes_all_pictures", async ({
  page,
}) => {
  await recordReleasedPictures(page);
  const pictureUrls = await openDialogAfterTwoRotations(page);
  expect(await readReleasedPictures(page)).not.toEqual(
    expect.arrayContaining(pictureUrls),
  );

  await logOutInOtherTab(page);

  // The login page is a new page, and there every old address is dead. So
  // the record shows that the app released the pictures before.
  await expect(page).toHaveURL(/\/login\?/);
  expect(await readReleasedPictures(page)).toEqual(
    expect.arrayContaining(pictureUrls),
  );
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await page.content()).not.toContain("photo.jpg");
});

test("test_second_user_closes_the_dialog_and_removes_all_pictures", async ({
  page,
}) => {
  const pictureUrls = await openDialogAfterTwoRotations(page);

  await logInAsSecondUserInOtherTab(page);

  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect.poll(() => countPicturesInMemory(page, pictureUrls)).toBe(0);
  expect(await page.content()).not.toContain("photo.jpg");
});

for (const locale of ["en", "bn"] as const) {
  for (const theme of ["light", "dark"] as const) {
    test(`test_editing_fits_and_has_no_axe_issue_in_${theme}_${locale}`, async ({
      page,
    }) => {
      // Two looks at the page, each one in five widths.
      test.slow();
      const localeTexts = uploadTextsByLocale[locale];
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await openUploadPage(page, { locale });
      await chooseFiles(
        page,
        [await buildFourColourPhoto(page), buildPdfFile("b.pdf")],
        locale,
      );
      await expectListedFiles(page, ["photo.jpg", "b.pdf"]);
      const cutButton = getButton(
        page,
        localeTexts.cutButtonLabel.replace("{number}", "1"),
      );
      await expect(cutButton).toBeVisible();

      expect(await findAxeViolations(page)).toEqual([]);
      for (const width of [320, 375, 768, 1024, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        await expectNoHorizontalScroll(page);
        expect(
          await getCutElements(
            page,
            "main :is(section, li, button, p):not(.sr-only *)",
          ),
        ).toEqual([]);
      }

      // The dialog, also in a low window.
      await cutButton.click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
      for (const [width, height] of [
        [320, 900],
        [375, 900],
        [768, 900],
        [1024, 900],
        [1440, 900],
        [320, 400],
        [900, 320],
      ]) {
        await page.setViewportSize({ width, height });
        await expectNoHorizontalScroll(page);
        expect(
          await getCutElements(
            page,
            "[data-slot='modal-dialog'], [data-slot='modal-dialog'] " +
              ":is(h2, p, label, button, input):not(.sr-only *)",
          ),
        ).toEqual([]);
        const box = await dialog.boundingBox();
        expect(box?.x).toBeGreaterThanOrEqual(0);
        expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(width);
        // The first and the last part can be reached.
        const cancelButton = getButton(page, localeTexts.cancelButton);
        await cancelButton.scrollIntoViewIfNeeded();
        await expect(cancelButton).toBeInViewport({ ratio: 1 });
        const title = dialog.getByRole("heading");
        await title.scrollIntoViewIfNeeded();
        await expect(title).toBeInViewport({ ratio: 1 });
      }
    });
  }
}
