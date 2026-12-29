/**
 * E2E tests of the section "My data" on the profile page (T-351; SCREENS
 * S-13; PRD H-06, B-09; MEMORY D-371, D-372): start, wait and download with
 * the real bytes, a storage error, a stop, a logout and leaving the page
 * during a download, many parts, the keyboard, axe and small widths. Supabase
 * Auth and the API are mocked.
 */
import { readFile } from "node:fs/promises";

import type { Page } from "@playwright/test";

import type { DataExport } from "@/features/profile/data-export-display";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import {
  apiBaseUrl,
  buildOwnAccountResponse,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import { fulfillFile, fulfillJson } from "@/tests/e2e/support/mock-http";
import {
  mockSupabaseLogout,
  mockSupabaseMfa,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import {
  buildDataExport,
  buildReadyDataExport,
  dataExportsPath,
} from "@/tests/support/data-export";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const profilePath = "/profile";
const downloadsUrl = `${apiBaseUrl}/api/v1/downloads/`;

// Bytes that are no valid text, so a wrong conversion changes them.
const fileBytes = Buffer.from([0x50, 0x4b, 0x03, 0x04, 0x00, 0xff, 0xfe, 0x80]);

/** What the mocked API knows and what the page asked for. */
type MockDataExports = {
  items: DataExport[];
  /** The part numbers of the token requests, in order. */
  tokenPartNumbers: number[];
  /** The headers of the file requests, in order. */
  fileRequestHeaders: Array<Record<string, string>>;
  /** How the next file request ends. */
  fileAnswer: "file" | "storage error" | "held";
  /** Let the held file requests end with the file. */
  releaseFiles: () => void;
};

/** Build a ready export whose parts have the size of the invented file. */
function buildSmallExport(partCount: number): DataExport {
  const dataExport = buildReadyDataExport(partCount);
  return {
    ...dataExport,
    parts: dataExport.parts.map((part) => ({
      ...part,
      size_bytes: fileBytes.length,
    })),
  };
}

/** Log in as a read-only user and answer the export requests. */
async function prepareExports(
  page: Page,
  items: DataExport[],
): Promise<MockDataExports> {
  let releaseFiles = () => {};
  const release = new Promise<void>((resolve) => {
    releaseFiles = resolve;
  });
  const state: MockDataExports = {
    items,
    tokenPartNumbers: [],
    fileRequestHeaders: [],
    fileAnswer: "file",
    releaseFiles,
  };
  await startLoggedIn(page);
  await mockSupabaseMfa(page);
  await mockGetOwnAccount(page, buildOwnAccountResponse({ is_read_only: true }));
  await page.route(`${apiBaseUrl}${dataExportsPath}`, async (route) => {
    if (route.request().method() === "POST") {
      const openExport = buildDataExport({
        id: "33333333-3333-4333-8333-333333333333",
      });
      state.items = [openExport, ...state.items];
      await fulfillJson(route, 202, openExport);
      return;
    }
    await fulfillJson(route, 200, { items: state.items });
  });
  await page.route(
    `${apiBaseUrl}${dataExportsPath}/*/download-token`,
    async (route) => {
      if (route.request().method() === "POST") {
        state.tokenPartNumbers.push(route.request().postDataJSON().part_number);
      }
      await fulfillJson(route, 200, {
        download_url: `/api/v1/downloads/invented-token-${state.tokenPartNumbers.length}`,
        expires_at: "2026-12-30T00:00:00Z",
      });
    },
  );
  await page.route(`${downloadsUrl}*`, async (route) => {
    state.fileRequestHeaders.push(await route.request().allHeaders());
    if (state.fileAnswer === "storage error") {
      await fulfillJson(route, 503, {
        type: "about:blank",
        title: "Service unavailable",
        status: 503,
        detail: "Invented E2E error detail.",
        code: "service_unavailable",
      });
      return;
    }
    if (state.fileAnswer === "held") {
      await release;
      // The page has stopped the request by now, so the answer may fail.
      await fulfillFile(route, fileBytes).catch(() => undefined);
      return;
    }
    await fulfillFile(route, fileBytes);
  });
  return state;
}

/** Count the saved files of a page from now on. */
function countSavedFiles(page: Page): () => number {
  let savedFileCount = 0;
  page.on("download", () => {
    savedFileCount += 1;
  });
  return () => savedFileCount;
}

/** Give the section by its title. */
const getSection = (page: Page, locale: EndToEndLocale = "en") =>
  page.getByRole("region", {
    name: messagesByLocale[locale].dataExport.title,
    exact: true,
  });

/** Give the download buttons of the parts. */
const getPartButtons = (page: Page) => page.locator("[id^='data-export-part-']");

/** Click a button and give the saved file. */
async function saveFile(page: Page, click: () => Promise<void>) {
  const [download] = await Promise.all([page.waitForEvent("download"), click()]);
  return {
    name: download.suggestedFilename(),
    bytes: await readFile(await download.path()),
  };
}

for (const locale of endToEndLocales) {
  const texts = messagesByLocale[locale].dataExport;

  test(`test_export_starts_polls_and_downloads_every_part_in_${locale}`, async ({
    page,
  }) => {
    await setLocaleCookie(page, locale);
    const state = await prepareExports(page, []);
    await openHydratedPage(page, profilePath);
    const section = getSection(page, locale);
    const startButton = section.getByRole("button", {
      name: texts.startButton,
      exact: true,
    });

    // With the keyboard; the focus stays on the button while it waits.
    await expect(startButton).toBeEnabled();
    await startButton.focus();
    await page.keyboard.press("Enter");
    await expect(section.getByText(texts.preparingText)).toBeVisible();
    await expect(startButton).toBeDisabled();
    await expect(startButton).toBeFocused();

    // The next poll finds the files; no reload is needed.
    state.items = [buildSmallExport(2)];
    await expect(getPartButtons(page)).toHaveCount(2);
    await expect(section.getByText("06.01.2027, 09:05")).toBeVisible();
    await expect(startButton).toBeEnabled();

    for (const partNumber of [1, 2]) {
      const partButton = getPartButtons(page).nth(partNumber - 1);
      const savedFile = await saveFile(page, () => partButton.press("Enter"));
      expect(savedFile.name).toBe(
        `behoerdenbrief-data-2026-12-30-part-${partNumber}-of-2.zip`,
      );
      expect(savedFile.bytes.equals(fileBytes)).toBe(true);
      await expect(
        section.getByText(texts.savedMark, { exact: true }),
      ).toHaveCount(partNumber);
      await expect(partButton).toBeFocused();
    }

    expect(state.tokenPartNumbers).toEqual([1, 2]);
    for (const headers of state.fileRequestHeaders) {
      expect(headers).not.toHaveProperty("authorization");
      expect(headers).not.toHaveProperty("cookie");
    }
    await expect(page).toHaveURL(profilePath);
    const storedTexts = await page.evaluate(() =>
      JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    );
    expect(storedTexts).not.toContain("invented-token");
  });

  test(`test_sixty_parts_show_after_one_click_in_${locale}`, async ({ page }) => {
    await setLocaleCookie(page, locale);
    const state = await prepareExports(page, [buildSmallExport(60)]);
    await openPageAtWidth(page, profilePath, 375);
    await expect(getPartButtons(page)).toHaveCount(10);

    await getSection(page, locale)
      .getByRole("button", { name: texts.showAllButton.replace("{count}", "60") })
      .press("Enter");

    await expect(getPartButtons(page)).toHaveCount(60);
    await expect(getPartButtons(page).nth(10)).toBeFocused();
    await saveFile(page, () => getPartButtons(page).nth(59).click());
    expect(state.tokenPartNumbers).toEqual([60]);
    await expectNoHorizontalScroll(page);
    expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
  });

  test(`test_both_buttons_are_free_of_the_bottom_bar_on_a_phone_in_${locale}`, async ({
    page,
  }) => {
    // The visual baselines at 375 px show the bar over this section. A normal
    // click fails when another element covers the button, so never use force.
    await setLocaleCookie(page, locale);
    const state = await prepareExports(page, []);
    await page.setViewportSize({ width: 375, height: 667 });
    await openHydratedPage(page, profilePath);
    const section = getSection(page, locale);

    await section
      .getByRole("button", { name: texts.startButton, exact: true })
      .click();
    await expect(section.getByText(texts.preparingText)).toBeVisible();

    state.items = [buildSmallExport(2)];
    await expect(getPartButtons(page)).toHaveCount(2);
    await saveFile(page, () => getPartButtons(page).nth(1).click());
    expect(state.tokenPartNumbers).toEqual([2]);
  });

  for (const themeChoice of ["light", "dark"] as const) {
    test(`test_export_states_have_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
      page,
    }) => {
      await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
      await setLocaleCookie(page, locale);
      // An open and a ready export, a saved part, an error and a running one.
      const state = await prepareExports(page, [
        buildDataExport(),
        buildSmallExport(3),
      ]);
      await openPageAtWidth(page, profilePath, 375);
      await saveFile(page, () => getPartButtons(page).nth(0).click());
      state.fileAnswer = "storage error";
      await getPartButtons(page).nth(1).click();
      await expect(getSection(page, locale).getByRole("alert")).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);

      state.fileAnswer = "held";
      await getPartButtons(page).nth(2).click();
      await expect(
        page.getByRole("button", { name: texts.cancelButton }),
      ).toBeVisible();
      expect(await findAxeViolations(page)).toEqual([]);
      await expectNoHorizontalScroll(page);
      expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
    });
  }
}

test("test_storage_error_keeps_the_page_and_a_new_try_works", async ({ page }) => {
  const state = await prepareExports(page, [buildSmallExport(2)]);
  const getSavedFileCount = countSavedFiles(page);
  state.fileAnswer = "storage error";
  await openHydratedPage(page, profilePath);

  await getPartButtons(page).nth(1).click();

  await expect(
    getSection(page).getByText(englishMessages.errors.service_unavailable),
  ).toBeVisible();
  await expect(page).toHaveURL(profilePath);
  expect(getSavedFileCount()).toBe(0);

  state.fileAnswer = "file";
  await saveFile(page, () => getPartButtons(page).nth(1).click());
  await expect(getSection(page).getByRole("alert")).toHaveCount(0);
  // A new try has its own token.
  expect(state.tokenPartNumbers).toEqual([2, 2]);
});

test("test_cancel_stops_the_download_and_keeps_the_focus", async ({ page }) => {
  const state = await prepareExports(page, [buildSmallExport(2)]);
  const getSavedFileCount = countSavedFiles(page);
  state.fileAnswer = "held";
  await openHydratedPage(page, profilePath);

  await getPartButtons(page).nth(0).press("Enter");
  await expect.poll(() => state.fileRequestHeaders.length).toBe(1);
  await expect(getPartButtons(page).nth(1)).toBeDisabled();
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("button", { name: englishMessages.dataExport.cancelButton }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(getPartButtons(page).nth(0)).toBeFocused();
  await expect(getPartButtons(page).nth(1)).toBeEnabled();
  await expect(getSection(page).getByRole("alert")).toHaveCount(0);

  // The file of the stopped download never comes; the next one does.
  state.releaseFiles();
  state.fileAnswer = "file";
  const savedFile = await saveFile(page, () => getPartButtons(page).nth(1).click());
  expect(savedFile.name).toContain("part-2-of-2");
  expect(getSavedFileCount()).toBe(1);
});

test("test_logout_during_a_download_saves_nothing", async ({ page }) => {
  await mockSupabaseLogout(page);
  const state = await prepareExports(page, [buildSmallExport(1)]);
  const getSavedFileCount = countSavedFiles(page);
  state.fileAnswer = "held";
  await openHydratedPage(page, profilePath);
  await getPartButtons(page).click();
  await expect.poll(() => state.fileRequestHeaders.length).toBe(1);

  await page
    .getByRole("button", { name: englishMessages.logout.button, exact: true })
    .click();
  state.releaseFiles();

  await expect(page).toHaveURL(/\/login$/);
  expect(getSavedFileCount()).toBe(0);
});

test("test_leaving_the_page_stops_the_download", async ({ page }) => {
  const state = await prepareExports(page, [buildSmallExport(2)]);
  const getSavedFileCount = countSavedFiles(page);
  state.fileAnswer = "held";
  await openHydratedPage(page, profilePath);
  await getPartButtons(page).nth(0).click();
  await expect.poll(() => state.fileRequestHeaders.length).toBe(1);

  // Next.js keeps the page hidden with its state, so it comes back later.
  await page
    .getByRole("navigation")
    .getByRole("link", { name: englishMessages.userNavigation.homeLink, exact: true })
    .click();
  await expect(page).toHaveURL("/dashboard");
  state.releaseFiles();
  await page.goBack();

  await expect(getPartButtons(page).nth(0)).toBeEnabled();
  await expect(getSection(page).getByRole("alert")).toHaveCount(0);
  expect(getSavedFileCount()).toBe(0);
  state.fileAnswer = "file";
  await saveFile(page, () => getPartButtons(page).nth(0).click());
  expect(getSavedFileCount()).toBe(1);
});
