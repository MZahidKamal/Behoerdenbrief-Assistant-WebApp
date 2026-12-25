/**
 * Shared steps of the E2E tests of the upload page (SCREENS S-10).
 */
import type { Page } from "@playwright/test";

import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { expect } from "@/tests/e2e/support/end-to-end-test";
import { openLoggedInPageAtWidth } from "@/tests/e2e/support/logged-in-page";
import {
  buildOwnAccountResponse,
  type OwnAccountResponse,
} from "@/tests/e2e/support/mock-api";
import {
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { buildOneColourPicture } from "@/tests/support/picture-files";

/** The texts of the upload page in both languages. */
export const uploadTextsByLocale = {
  en: englishMessages.letterUpload,
  bn: bengaliMessages.letterUpload,
};

/** A file as Playwright gives it to a file field. */
export type EndToEndFile = { name: string; mimeType: string; buffer: Buffer };

/**
 * Build a small blue PNG with this name.
 *
 * @param name - The file name.
 * @returns The file.
 */
export function buildPhotoFile(name: string): EndToEndFile {
  return {
    name,
    mimeType: "image/png",
    buffer: buildOneColourPicture([30, 60, 200, 255]),
  };
}

/**
 * Build a file that only starts like a PDF.
 *
 * @param name - The file name.
 * @returns The file.
 */
export function buildPdfFile(name: string): EndToEndFile {
  return {
    name,
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7\ninvented"),
  };
}

/**
 * Open the upload page as the invented user.
 *
 * @param page - The Playwright page.
 * @param options - The width, the language and the account.
 */
export async function openUploadPage(
  page: Page,
  {
    width = 1280,
    locale = "en",
    ownAccount = buildOwnAccountResponse(),
  }: {
    width?: number;
    locale?: EndToEndLocale;
    ownAccount?: OwnAccountResponse;
  } = {},
): Promise<void> {
  await setLocaleCookie(page, locale);
  await openLoggedInPageAtWidth(page, "/upload", width, ownAccount);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    uploadTextsByLocale[locale].title,
  );
}

/**
 * Choose files through the file window of "Choose files".
 *
 * @param page - The Playwright page.
 * @param files - The files.
 * @param locale - The UI language.
 */
export async function chooseFiles(
  page: Page,
  files: EndToEndFile[],
  locale: EndToEndLocale = "en",
): Promise<void> {
  const fileWindow = page.waitForEvent("filechooser");
  await page
    .getByRole("button", {
      name: uploadTextsByLocale[locale].chooseFilesButton,
      // In Bengali, "Choose another file" ends with the same words.
      exact: true,
    })
    .click();
  await (await fileWindow).setFiles(files);
}

/**
 * Check the names in the list, in their order. It waits for them.
 *
 * @param page - The Playwright page.
 * @param names - The expected names.
 */
export async function expectListedFiles(
  page: Page,
  names: string[],
): Promise<void> {
  await expect(page.locator("ol bdi")).toHaveText(names);
}
