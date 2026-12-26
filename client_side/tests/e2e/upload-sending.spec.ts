/**
 * E2E tests of sending a letter (T-239; SCREENS S-10; PRD U-09, B-07, B-09;
 * SECURITY §8, §12): the sent bytes, the progress, every error, the unknown
 * result, one letter for one click, the end of a session, and accessibility.
 */
import type { Page } from "@playwright/test";

import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import { startLettersServer } from "@/tests/e2e/support/letters-server";
import { mockSupabaseLogout } from "@/tests/e2e/support/mock-supabase-auth";
import { logInAsSecondUserInOtherTab } from "@/tests/e2e/support/other-tab";
import {
  drawPicture,
  expectColour,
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
const megabyte = 1024 * 1024;

// Three looks for the letter with 10 seconds of waiting, and some room.
const arrivalCheckTimeout = { timeout: 20_000 };

/** A button of the page by its name. */
function getButton(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true });
}

// Big enough that an upload waits in the middle when the server stops to
// read, and small enough for a busy computer.
const largeFileBytes = 4 * megabyte;

/** Build a PDF start with many empty bytes after it. */
function buildLargePdfFile(name: string): EndToEndFile {
  const file = buildPdfFile(name);
  return {
    ...file,
    buffer: Buffer.concat([file.buffer, Buffer.alloc(largeFileBytes)]),
  };
}

test("test_photo_is_sent_upright_and_without_its_metadata", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  // Red on the left, blue on the right. The mark says: turn it to the right,
  // so red must be at the top.
  const photo = buildPhotoWithMetadata(
    await drawPicture(page, "image/jpeg", [600, 400], [
      { colour: "rgb(220, 20, 20)", area: [0, 0, 300, 400] },
      { colour: "rgb(20, 20, 220)", area: [300, 0, 300, 400] },
    ]),
  );
  expect(photo.includes("Exif")).toBe(true);
  expect(photo.includes("Invented Street 5")).toBe(true);

  await chooseFiles(page, [
    { name: "Amina Rahman.jpg", mimeType: "image/jpeg", buffer: photo },
  ]);
  await expectListedFiles(page, ["Amina Rahman.jpg"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();

  const [sentFile] = server.uploads[0];
  expect(sentFile.name).toBe("page");
  expect(sentFile.type).toBe("image/jpeg");
  const sentBytes = Buffer.from(await sentFile.arrayBuffer());
  expect(sentBytes.includes("Exif")).toBe(false);
  expect(sentBytes.includes("Invented Street 5")).toBe(false);
  const { size, colours } = await readPicture(page, sentFile, [
    [200, 100],
    [200, 500],
  ]);
  expect(size).toEqual([400, 600]);
  expectColour(colours[0], [220, 20, 20]);
  expectColour(colours[1], [20, 20, 220]);
});

test("test_large_clear_png_gets_smaller_and_white_and_pdf_stays", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  const pdfFile = buildPdfFile("b.pdf");

  await chooseFiles(page, [
    {
      name: "a.png",
      mimeType: "image/png",
      buffer: await drawPicture(page, "image/png", [5000, 100], [
        { colour: "rgb(20, 20, 220)", area: [0, 0, 2500, 100] },
      ]),
    },
    pdfFile,
  ]);
  await expectListedFiles(page, ["a.png", "b.pdf"]);
  await getButton(page, "Move file 2 up").click();
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();

  const [sentPdf, sentPicture] = server.uploads[0];
  expect(Buffer.from(await sentPdf.arrayBuffer())).toEqual(pdfFile.buffer);
  expect(sentPdf.name).toBe("page");
  const { size, colours } = await readPicture(page, sentPicture, [
    [500, 40],
    [3500, 40],
  ]);
  expect(size).toEqual([4000, 80]);
  expectColour(colours[0], [20, 20, 220]);
  expectColour(colours[1], [255, 255, 255]);
});

test("test_progress_shows_and_the_page_is_locked_until_the_end", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.readLimit = 2 * megabyte;
  server.isAnswerHeld = true;
  await chooseFiles(page, [
    buildLargePdfFile("a.pdf"),
    buildLargePdfFile("b.pdf"),
  ]);
  await expectListedFiles(page, ["a.pdf", "b.pdf"]);

  await getButton(page, texts.sendButton).click();
  const progressBar = page.getByRole("progressbar");
  await expect(progressBar).toBeVisible();
  await expect(progressBar).not.toHaveAttribute("aria-valuenow", "0");
  expect(
    Number(await progressBar.getAttribute("aria-valuenow")),
  ).toBeLessThan(100);
  await expect(page.getByText(texts.sendingStatus)).toBeVisible();
  for (const name of [
    texts.chooseFilesButton,
    "Remove file 1",
    "Move file 1 down",
  ]) {
    await expect(getButton(page, name)).toBeDisabled();
  }
  await expect(getButton(page, texts.stopButton)).toBeVisible();

  server.readTheRest();
  await expect(page.getByText(texts.waitingStatus)).toBeVisible();
  await expect(getButton(page, texts.stopButton)).toHaveCount(0);

  // The browser asks before the tab is closed.
  const closingQuestion = page.waitForEvent("dialog");
  const closing = page.close({ runBeforeUnload: true });
  const dialog = await closingQuestion;
  expect(dialog.type()).toBe("beforeunload");
  await dialog.dismiss();
  await closing;

  server.giveAnswer();
  await expect(page.getByText("Letter number: V-2026-000002")).toBeVisible();
  expect(server.uploads).toHaveLength(1);
  const sentSize = buildLargePdfFile("a.pdf").buffer.length;
  expect(server.uploads[0].map(({ size }) => size)).toEqual([
    sentSize,
    sentSize,
  ]);
});

test("test_double_click_sends_one_letter", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);

  await getButton(page, texts.sendButton).dblclick();

  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();
  expect(server.startedUploadCount).toBe(1);
});

test("test_stopped_upload_can_be_sent_again", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.readLimit = megabyte;
  await chooseFiles(page, [
    buildLargePdfFile("a.pdf"),
    buildLargePdfFile("b.pdf"),
  ]);
  await expectListedFiles(page, ["a.pdf", "b.pdf"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByRole("progressbar")).toBeVisible();

  await getButton(page, texts.stopButton).click();
  await expect(page.getByText(texts.checkingAfterStopStatus)).toBeVisible();
  await expect(page.getByText(texts.notArrivedTitle)).toBeVisible(
    arrivalCheckTimeout,
  );
  expect(server.uploads).toHaveLength(0);

  server.readLimit = Number.POSITIVE_INFINITY;
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.arrivedTitle)).toBeVisible();
  expect(server.uploads).toHaveLength(1);
});

test("test_other_page_during_the_upload_makes_no_second_letter", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.isAnswerHeld = true;
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.waitingStatus)).toBeVisible();

  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page).toHaveURL("/dashboard");
  await page.getByRole("link", { name: "New letter" }).click();
  await expect(getButton(page, texts.sendButton)).toHaveAttribute(
    "aria-busy",
    "true",
  );

  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page).toHaveURL("/dashboard");
  server.giveAnswer();
  await page.getByRole("link", { name: "New letter" }).click();
  await expect(page.getByText("Letter number: V-2026-000002")).toBeVisible();
  expect(server.startedUploadCount).toBe(1);

  await getButton(page, texts.nextLetterButton).click();
  await expect(page.getByText(texts.emptyListText)).toBeVisible();
});

for (const [code, status, filePosition] of [
  ["file_too_large", 413, 1],
  ["unsupported_file_type", 415, 1],
  ["invalid_pdf", 422, 1],
  ["too_many_pages", 422, 1],
] as const) {
  test(`test_${code}_marks_the_right_file_also_after_moving`, async ({
    page,
  }) => {
    await openUploadPage(page);
    const server = await startLettersServer(page);
    server.behaviour = { kind: "refuse", status, code, filePosition };
    await chooseFiles(page, [buildPhotoFile("a.png"), buildPdfFile("b.pdf")]);
    await expectListedFiles(page, ["a.png", "b.pdf"]);

    await getButton(page, texts.sendButton).click();

    const markedItem = page
      .locator("ol > li")
      .filter({ has: page.locator("[data-slot='letter-file-error']") });
    await expect(markedItem.locator("bdi")).toHaveText(["b.pdf"]);
    await expect(markedItem).toContainText(englishMessages.errors[code]);
    await getButton(page, "Move file 2 up").click();
    await expectListedFiles(page, ["b.pdf", "a.png"]);
    await expect(markedItem.locator("bdi")).toHaveText(["b.pdf"]);

    await getButton(page, "Remove file 1").click();
    await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
    server.behaviour = { kind: "accept" };
    await getButton(page, texts.sendButton).click();
    await expect(page.getByText(texts.arrivedTitle)).toBeVisible();
  });
}

for (const [code, status, title, text, hasPlanLink] of [
  [
    "transaction_limit_reached",
    403,
    texts.limitTitle,
    englishMessages.errors.transaction_limit_reached,
    true,
  ],
  [
    "account_read_only",
    403,
    texts.problemTitle,
    englishMessages.errors.account_read_only,
    true,
  ],
  ["rate_limited", 429, texts.problemTitle, texts.uploadRunningText, false],
  [
    "request_timeout",
    400,
    texts.problemTitle,
    englishMessages.errors.request_timeout,
    false,
  ],
  [
    "service_unavailable",
    503,
    texts.problemTitle,
    englishMessages.errors.service_unavailable,
    false,
  ],
] as const) {
  test(`test_${code}_shows_the_reason_and_keeps_the_pages`, async ({ page }) => {
    await openUploadPage(page);
    const server = await startLettersServer(page);
    server.behaviour = { kind: "refuse", status, code };
    await chooseFiles(page, [buildPhotoFile("a.png"), buildPdfFile("b.pdf")]);
    await expectListedFiles(page, ["a.png", "b.pdf"]);

    await getButton(page, texts.sendButton).click();

    const alert = page.locator("main").getByRole("alert");
    await expect(alert).toContainText(title);
    await expect(alert).toContainText(text);
    await expectListedFiles(page, ["a.png", "b.pdf"]);
    await expect(getButton(page, texts.sendButton)).toBeEnabled();
    await expect(alert.getByRole("link")).toHaveCount(hasPlanLink ? 1 : 0);
    if (hasPlanLink) {
      await alert.getByRole("link").click();
      await expect(page).toHaveURL("/subscription");
    }
  });
}

test("test_lost_answer_of_a_saved_letter_is_a_success", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.behaviour = { kind: "loseAnswer", isLetterSaved: true };
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);

  await getButton(page, texts.sendButton).click();

  await expect(page.getByText(texts.checkingStatus)).toBeVisible();
  await expect(page.getByText("Letter number: V-2026-000002")).toBeVisible(
    arrivalCheckTimeout,
  );
  expect(server.startedUploadCount).toBe(1);
});

test("test_upload_that_the_browser_repeats_makes_one_letter", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  // The refused upload leaves a used connection. Only there the browser sends
  // a request again by itself.
  server.isConnectionKept = true;
  server.behaviour = {
    kind: "refuse",
    status: 503,
    code: "service_unavailable",
  };
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();
  expect(server.startedUploadCount).toBe(1);

  // The server saves the letter, and the connection is cut before the answer.
  server.behaviour = { kind: "loseAnswer", isLetterSaved: true };
  await getButton(page, texts.sendButton).click();

  // The page never hears of the cut: the second request gets the answer.
  await expect(page.getByText("Letter number: V-2026-000002")).toBeVisible();
  expect(server.startedUploadCount).toBe(3);
  expect(server.getLetterCount()).toBe(2);
  expect(server.uploadKeys[0]).toBeTruthy();
  expect(new Set(server.uploadKeys).size).toBe(1);
});

test("test_lost_letter_can_be_sent_again_after_the_check", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.behaviour = { kind: "loseAnswer", isLetterSaved: false };
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);

  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.checkingStatus)).toBeVisible();
  await expect(getButton(page, texts.sendButton)).toHaveAttribute(
    "aria-busy",
    "true",
  );
  await expect(page.getByText(texts.notArrivedText)).toBeVisible(
    arrivalCheckTimeout,
  );
  await expectListedFiles(page, ["a.png"]);

  server.behaviour = { kind: "accept" };
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText("Letter number: V-2026-000002")).toBeVisible();
  // The same key: a first letter that comes late would be the same one.
  expect(server.uploadKeys).toHaveLength(2);
  expect(new Set(server.uploadKeys).size).toBe(1);
});

test("test_failed_check_says_not_known_and_can_check_again", async ({
  page,
}) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.behaviour = { kind: "loseAnswer", isLetterSaved: true };
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.checkingStatus)).toBeVisible();
  server.isListBroken = true;

  await expect(page.getByText(texts.arrivalUnknownTitle)).toBeVisible(
    arrivalCheckTimeout,
  );
  await expect(getButton(page, texts.sendButton)).toBeDisabled();
  await expect(getButton(page, texts.checkAgainButton)).toBeFocused();

  server.isListBroken = false;
  await page.keyboard.press("Enter");
  await expect(page.getByText("Letter number: V-2026-000002")).toBeVisible();
  expect(server.startedUploadCount).toBe(1);
});

test("test_logout_during_the_upload_stops_it", async ({ page }) => {
  await mockSupabaseLogout(page);
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.readLimit = megabyte;
  await chooseFiles(page, [
    buildLargePdfFile("a.pdf"),
    buildLargePdfFile("b.pdf"),
  ]);
  await expectListedFiles(page, ["a.pdf", "b.pdf"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByRole("progressbar")).toBeVisible();

  // No question of the browser may hold the logout.
  let hasQuestion = false;
  page.on("dialog", (dialog) => {
    hasQuestion = true;
    void dialog.accept();
  });
  await getButton(page, "Log out").click();
  await expect(page).toHaveURL(/\/login/);
  server.readTheRest();

  expect(hasQuestion).toBe(false);
  expect(server.uploads).toHaveLength(0);
});

test("test_second_user_never_sees_the_upload_of_the_first", async ({ page }) => {
  await openUploadPage(page);
  const server = await startLettersServer(page);
  server.isAnswerHeld = true;
  await chooseFiles(page, [buildPhotoFile("first-user.png")]);
  await expectListedFiles(page, ["first-user.png"]);
  await getButton(page, texts.sendButton).click();
  await expect(page.getByText(texts.waitingStatus)).toBeVisible();

  await logInAsSecondUserInOtherTab(page);

  await expect(page.getByText(texts.emptyListText)).toBeVisible();
  server.giveAnswer();
  await expectListedFiles(page, []);
  await expect(page.getByText(texts.waitingStatus)).toHaveCount(0);
  await expect(page.getByText(texts.arrivedTitle)).toHaveCount(0);
  await expect(getButton(page, texts.sendButton)).toBeDisabled();
});

test("test_letter_can_be_sent_with_the_keyboard_only", async ({ page }) => {
  await openUploadPage(page);
  await startLettersServer(page);
  await chooseFiles(page, [buildPhotoFile("a.png")]);
  await expectListedFiles(page, ["a.png"]);

  // The last button of the file.
  await getButton(page, "Choose another file: file 1").focus();
  await page.keyboard.press("Tab");
  await expect(getButton(page, texts.sendButton)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("heading", { name: texts.arrivedTitle }),
  ).toBeFocused();

  await page.keyboard.press("Tab");
  await expect(getButton(page, texts.nextLetterButton)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("heading", { name: texts.addTitle }),
  ).toBeFocused();
});

for (const locale of ["en", "bn"] as const) {
  for (const theme of ["light", "dark"] as const) {
    test(`test_every_step_fits_and_has_no_axe_issue_in_${theme}_${locale}`, async ({
      page,
    }) => {
      // Many looks at the page, each one in five widths.
      test.slow();
      const localeTexts = uploadTextsByLocale[locale];
      await storeThemeChoiceBeforeEveryLoad(page, theme);
      await openUploadPage(page, { locale });
      const server = await startLettersServer(page);

      async function checkStep(): Promise<void> {
        expect(await findAxeViolations(page)).toEqual([]);
        for (const width of [320, 375, 768, 1024, 1440]) {
          await page.setViewportSize({ width, height: 900 });
          await expectNoHorizontalScroll(page);
          expect(
            await getCutElements(
              page,
              "main :is(section, li, button, p, a):not(.sr-only *)",
            ),
          ).toEqual([]);
        }
      }

      await chooseFiles(
        page,
        [
          buildLargePdfFile("a.pdf"),
          buildLargePdfFile("b.pdf"),
        ],
        locale,
      );
      await expectListedFiles(page, ["a.pdf", "b.pdf"]);

      // The progress with the stop button.
      server.readLimit = 2 * megabyte;
      server.behaviour = {
        kind: "refuse",
        status: 422,
        code: "invalid_pdf",
        filePosition: 1,
      };
      await getButton(page, localeTexts.sendButton).click();
      await expect(page.getByRole("progressbar")).toBeVisible();
      await checkStep();
      server.readTheRest();

      // The marked file.
      await expect(page.locator("[data-slot='letter-file-error']")).toBeVisible();
      await checkStep();
      server.readLimit = Number.POSITIVE_INFINITY;

      // The message with the link to the plans.
      server.behaviour = {
        kind: "refuse",
        status: 403,
        code: "transaction_limit_reached",
      };
      await getButton(page, localeTexts.sendButton).click();
      await expect(page.getByText(localeTexts.limitTitle)).toBeVisible();
      await checkStep();

      // The unknown result, and then the letter that has arrived.
      server.behaviour = { kind: "loseAnswer", isLetterSaved: true };
      await getButton(page, localeTexts.sendButton).click();
      await expect(page.getByText(localeTexts.checkingStatus)).toBeVisible();
      server.isListBroken = true;
      await expect(page.getByText(localeTexts.arrivalUnknownTitle)).toBeVisible(
        arrivalCheckTimeout,
      );
      await checkStep();
      server.isListBroken = false;
      await getButton(page, localeTexts.checkAgainButton).click();
      await expect(page.getByText(localeTexts.arrivedTitle)).toBeVisible();
      await checkStep();
    });
  }
}
