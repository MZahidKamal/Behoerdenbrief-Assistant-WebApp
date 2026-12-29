/**
 * E2E tests of the admin source page (T-199 to T-201; SCREENS S-18; PRD
 * AD-02 to AD-05; MEMORY D-326): the list with its filters, pages and
 * polling, the three forms, "Index again", "Delete" and the settings card
 * with the requests that the browser really sends, every server error at its
 * place, the focus, axe in both themes and four widths.
 * Supabase Auth and the API are mocked; the source mock keeps its state like
 * API_DESIGN §5.3.
 */
import type { Page, Request } from "@playwright/test";

import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import { findAxeViolations } from "@/tests/e2e/support/axe-helpers";
import { expect, test } from "@/tests/e2e/support/end-to-end-test";
import {
  expectNoHorizontalScroll,
  getCutElements,
} from "@/tests/e2e/support/layout-helpers";
import {
  buildMockAuthority,
  mockAdminAuthorities,
} from "@/tests/e2e/support/mock-admin-authorities";
import {
  buildOwnAccountResponse,
  mockGetOwnAccount,
} from "@/tests/e2e/support/mock-api";
import { mockApplicationSettings } from "@/tests/e2e/support/mock-application-settings";
import {
  buildMockKnowledgeSource,
  mockKnowledgeSources,
} from "@/tests/e2e/support/mock-knowledge-sources";
import {
  buildMockTotpFactor,
  startLoggedIn,
} from "@/tests/e2e/support/mock-supabase-auth";
import {
  openHydratedPage,
  openPageAtWidth,
  setLocaleCookie,
  type EndToEndLocale,
} from "@/tests/e2e/support/page-helpers";
import { storeThemeChoiceBeforeEveryLoad } from "@/tests/e2e/support/theme-helpers";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const endToEndLocales: EndToEndLocale[] = ["en", "bn"];
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

const adminSourcesPath = "/admin/sources";

const longGermanTitle =
  "Rindfleischetikettierungsüberwachungsaufgabenübertragungsgesetzverordnungsbekanntmachung " +
  "zu den Beitragssätzen der gesetzlichen Krankenversicherung im Kalenderjahr 2026";
const longAddress = `https://www.krankenkasse.example/${"sehr-langer-pfad/".repeat(20)}?${"x".repeat(200)}`;

const techniker = buildMockAuthority(1, {
  display_name: "Techniker Krankenkasse (TK)",
});
const jobcenter = buildMockAuthority(2, {
  display_name: "Jobcenter Frankfurt am Main",
  is_active: false,
});

const urlSource = buildMockKnowledgeSource(1, { title: "Beitragssätze" });
const textSource = buildMockKnowledgeSource(2, {
  authority_id: jobcenter.id,
  source_type: "text",
  title: "Hinweise zum Bescheid",
  source_url: null,
  text_content: "Der Bescheid gilt ab Januar.",
  next_crawl_at: null,
});
const pdfSource = buildMockKnowledgeSource(3, {
  source_type: "pdf",
  title: "Merkblatt",
  source_url: null,
  indexing_status: "failed",
  error_code: "no_text_layer",
  chunk_count: 0,
  last_indexed_at: null,
  next_crawl_at: null,
});

const crowdedSource = buildMockKnowledgeSource(4, {
  title: longGermanTitle,
  source_url: longAddress,
  indexing_status: "processing",
  page_count: 5000,
  empty_page_count: 4999,
  skipped_document_count: 10,
});
const crowdedSources = [
  crowdedSource,
  pdfSource,
  textSource,
  { ...urlSource, indexing_status: "pending" as const },
];

/** The states of the page that are checked for axe and for the width. */
const pageStates = [
  "list",
  "create-url",
  "create-text",
  "create-pdf",
  "edit",
  "file",
  "delete",
  // The last one: it has no Cancel button that leads back to the list.
  "settings-error",
] as const;
type PageState = (typeof pageStates)[number];

const pdfFile = {
  name: "mein-privater-name.pdf",
  mimeType: "application/pdf",
  buffer: Buffer.from("%PDF-1.7 invented content"),
};

/** The ids of the fields in the forms. */
const fieldSelectors = {
  authority: "#knowledge-source-authority",
  title: "#knowledge-source-title",
  address: "#knowledge-source-address",
  text: "#knowledge-source-text",
  file: "#knowledge-source-file",
};
const authorityFilterSelector = "#knowledge-source-filter-authority";
const statusFilterSelector = "#knowledge-source-filter-status";
const intervalSelector = "#recrawl-interval-days";

/** Log in an admin at `aal2` and mock the authorities and the sources. */
async function prepareAdmin(
  page: Page,
  locale: EndToEndLocale,
  sources: KnowledgeSource[],
) {
  await startLoggedIn(page, {
    assuranceLevel: "aal2",
    factors: [buildMockTotpFactor("verified")],
  });
  await mockGetOwnAccount(page, buildOwnAccountResponse({ role: "admin" }));
  const authorityMock = await mockAdminAuthorities(page, [techniker, jobcenter]);
  const sourceMock = await mockKnowledgeSources(page, sources);
  const settingsMock = await mockApplicationSettings(page);
  await setLocaleCookie(page, locale);
  return { authorityMock, sourceMock, settingsMock };
}

/** Give the h2 heading of one source card. */
const getCardHeading = (page: Page, title: string) =>
  page.getByRole("heading", { level: 2, name: title, exact: true });

/** Give the h2 headings of all source cards, not that of the settings card. */
const getAllCardHeadings = (page: Page) =>
  page.getByRole("listitem").getByRole("heading", { level: 2 });

/** Give the card of one source. */
const getCard = (page: Page, title: string) =>
  page.getByRole("listitem").filter({ has: getCardHeading(page, title) });

/** Give the Edit button of one source by its id. */
const getEditButton = (page: Page, source: KnowledgeSource) =>
  page.locator(`#knowledge-source-edit-${source.id}`);

/** Give the Replace file button of one source by its id. */
const getReplaceFileButton = (page: Page, source: KnowledgeSource) =>
  page.locator(`#knowledge-source-replace-file-${source.id}`);

/** Give the Index again button of one source by its id. */
const getReindexButton = (page: Page, source: KnowledgeSource) =>
  page.locator(`#knowledge-source-reindex-${source.id}`);

/** Give the Delete button of one source by its id. */
const getDeleteButton = (page: Page, source: KnowledgeSource) =>
  page.locator(`#knowledge-source-delete-${source.id}`);

/** Build many sources, so the list has several pages. */
const buildManySources = (count: number) =>
  Array.from({ length: count }, (_value, index) =>
    buildMockKnowledgeSource(100 + index),
  );

for (const locale of endToEndLocales) {
  const messages = messagesByLocale[locale];
  const texts = messages.adminKnowledgeSources;

  /** Give a button by its visible text. */
  const getButton = (page: Page, name: string) =>
    page.getByRole("button", { name, exact: true });

  /** Give the error summary of the open form. */
  const getErrorSummary = (page: Page) =>
    page.getByRole("alert").filter({ hasText: texts.errorSummaryTitle });

  /** Give the text of a "Page 1 of 3" status. */
  const getPageText = (pageNumber: number, pageCount: number) =>
    texts.pageText
      .replace("{page}", String(pageNumber))
      .replace("{pageCount}", String(pageCount));

  test(`test_sources_navigation_link_opens_the_list_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      urlSource,
      pdfSource,
    ]);
    const releaseList = sourceMock.holdNext("GET");
    await openHydratedPage(page, "/admin/authorities");
    await page
      .getByRole("link", { name: messages.adminNavigation.knowledgeSourcesLink })
      .click();

    await expect(page.getByText(texts.loadingText)).toBeVisible();
    releaseList();
    const urlCard = getCard(page, urlSource.title);
    await expect(urlCard.getByRole("definition")).toHaveText([
      techniker.display_name,
      texts.typeUrl,
      texts.statusIndexed,
      "12",
      "18.12.2026",
      "17.01.2027",
      urlSource.source_url as string,
    ]);
    await expect(getCardHeading(page, urlSource.title)).toHaveAttribute(
      "lang",
      "de",
    );
    const pdfCard = getCard(page, pdfSource.title);
    await expect(pdfCard.getByText(texts.statusFailed)).toBeVisible();
    await expect(pdfCard.getByText(messages.errors.no_text_layer)).toBeVisible();
  });

  test(`test_sources_say_what_was_not_read_in_${locale}`, async ({ page }) => {
    const partlyReadSource = buildMockKnowledgeSource(5, {
      page_count: 12,
      empty_page_count: 3,
      skipped_document_count: 2,
    });
    const infectedSource: KnowledgeSource = {
      ...pdfSource,
      error_code: "malware_detected",
    };
    const unreadableSource = buildMockKnowledgeSource(6, {
      indexing_status: "failed",
      error_code: "pdf_not_readable",
    });
    await prepareAdmin(page, locale, [
      partlyReadSource,
      infectedSource,
      unreadableSource,
      urlSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);

    const expectedLines = {
      en: ["3 of 12 PDF pages have no text.", "2 linked PDFs were skipped."],
      bn: [
        "12টি PDF পৃষ্ঠার মধ্যে 3টিতে কোনো লেখা নেই।",
        "লিংক করা 2টি PDF বাদ দেওয়া হয়েছে।",
      ],
    }[locale];
    const partlyReadCard = getCard(page, partlyReadSource.title);
    await expect(partlyReadCard.getByRole("paragraph")).toHaveText(
      expectedLines,
    );
    await expect(
      getCard(page, infectedSource.title).getByText(texts.malwareDetectedText),
    ).toBeVisible();
    await expect(
      getCard(page, unreadableSource.title).getByText(
        messages.errors.pdf_not_readable,
      ),
    ).toBeVisible();
    // A source without a problem has no such line.
    await expect(
      getCard(page, urlSource.title).getByRole("paragraph"),
    ).toHaveCount(0);
  });

  test(`test_sources_empty_error_and_retry_states_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminSourcesPath);
    await expect(page.getByText(texts.emptyText)).toBeVisible();

    // A 422 is not sent again by itself, so the error shows at once.
    sourceMock.refuseEveryRequest({ status: 422, code: "validation_failed" });
    await page.locator(statusFilterSelector).selectOption("failed");
    await expect(
      page.getByRole("alert").filter({ hasText: texts.listErrorTitle }),
    ).toBeVisible();
    sourceMock.refuseEveryRequest(null);
    await getButton(page, texts.retryButton).click();
    await expect(page.getByText(texts.emptyFilterText)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  });

  test(`test_sources_pages_and_filters_in_${locale}`, async ({ page }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      ...buildManySources(41),
      textSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await expect(page.getByText(getPageText(1, 3))).toBeVisible();
    await expect(page.locator(authorityFilterSelector)).toHaveValue("");

    const nextButton = getButton(page, texts.nextPageButton);
    await nextButton.click();
    await expect(page.getByText(getPageText(2, 3))).toBeVisible();
    await nextButton.click();
    await expect(page.getByText(getPageText(3, 3))).toBeVisible();
    // The button blocks at the last page and keeps the focus.
    await expect(nextButton).toBeFocused();
    await expect(nextButton).toBeDisabled();

    await page.locator(authorityFilterSelector).selectOption(jobcenter.id);
    await expect(getAllCardHeadings(page)).toHaveText([textSource.title]);
    expect(sourceMock.getRequests("GET").at(-1)?.query).toBe(
      `?authority_id=${jobcenter.id}&page=1`,
    );

    await page.locator(statusFilterSelector).selectOption("failed");
    await expect(page.getByText(texts.emptyFilterText)).toBeVisible();
    expect(sourceMock.getRequests("GET").at(-1)?.query).toBe(
      `?authority_id=${jobcenter.id}&indexing_status=failed&page=1`,
    );
  });

  test(`test_sources_empty_page_goes_to_the_last_page_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, buildManySources(41));
    await openHydratedPage(page, adminSourcesPath);
    await getButton(page, texts.nextPageButton).click();
    await expect(page.getByText(getPageText(2, 3))).toBeVisible();
    sourceMock.keepOnlyFirst(25);
    await getButton(page, texts.nextPageButton).click();
    await expect(page.getByText(getPageText(2, 2))).toBeVisible();
    await expect(getAllCardHeadings(page)).toHaveCount(5);
  });

  for (const endStatus of ["indexed", "failed"] as const) {
    test(`test_sources_poll_from_pending_to_${endStatus}_keeps_the_focus_in_${locale}`, async ({
      page,
    }) => {
      const { sourceMock } = await prepareAdmin(page, locale, [
        { ...urlSource, indexing_status: "pending", chunk_count: 0 },
        textSource,
      ]);
      await openHydratedPage(page, adminSourcesPath);
      const card = getCard(page, urlSource.title);
      await expect(card.getByText(texts.statusPending)).toBeVisible();
      await getEditButton(page, urlSource).focus();

      sourceMock.changeSource(urlSource.id, { indexing_status: "processing" });
      await expect(card.getByText(texts.statusProcessing)).toBeVisible();
      sourceMock.changeSource(urlSource.id, {
        indexing_status: endStatus,
        chunk_count: endStatus === "indexed" ? 7 : 0,
        error_code: endStatus === "indexed" ? null : "fetch_failed",
      });
      if (endStatus === "indexed") {
        await expect(card.getByText(texts.statusIndexed)).toBeVisible();
        await expect(card.getByText("7", { exact: true })).toBeVisible();
      } else {
        await expect(card.getByText(texts.statusFailed)).toBeVisible();
        await expect(
          card.getByText(messages.errors.fetch_failed),
        ).toBeVisible();
      }
      await expect(getEditButton(page, urlSource)).toBeFocused();
      // Only the page text and the line of the last form are read out.
      await expect(card.getByRole("status")).toHaveCount(0);
      await expect(
        page.getByRole("list").filter({ has: card }).locator("[aria-live]"),
      ).toHaveCount(0);
    });
  }

  test(`test_sources_add_a_web_page_in_${locale}`, async ({ page }) => {
    const { authorityMock, sourceMock } = await prepareAdmin(page, locale, [
      textSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await getButton(page, texts.newButton).click();
    await expect(page.getByRole("radio", { name: texts.typeUrl })).toBeFocused();

    // Another type keeps the authority and the title.
    await page.locator(fieldSelectors.authority).selectOption(techniker.id);
    await page.locator(fieldSelectors.title).fill("Neue Seite");
    await page.getByRole("radio", { name: texts.typeText }).click();
    await expect(page.locator(fieldSelectors.text)).toBeVisible();
    await expect(page.locator(fieldSelectors.address)).toHaveCount(0);
    await page.getByRole("radio", { name: texts.typeUrl }).click();
    await expect(page.locator(fieldSelectors.title)).toHaveValue("Neue Seite");
    await page
      .locator(fieldSelectors.address)
      .fill("https://www.amt.example/neu");

    const authorityRequestCount = authorityMock.getRequests().length;
    await getButton(page, texts.saveButton).click();
    await expect(
      page.getByText(texts.createdText.replace("{name}", "Neue Seite")),
    ).toBeVisible();
    await expect(getCardHeading(page, "Neue Seite")).toBeVisible();
    await expect(getButton(page, texts.newButton)).toBeFocused();
    expect(sourceMock.getRequests("POST").map(({ body }) => body)).toEqual([
      {
        authority_id: techniker.id,
        source_type: "url",
        title: "Neue Seite",
        source_url: "https://www.amt.example/neu",
      },
    ]);
    // The authority list shows the number of sources, so it is loaded again.
    await expect
      .poll(() => authorityMock.getRequests().length)
      .toBe(authorityRequestCount + 1);
  });

  test(`test_sources_failed_authority_reload_keeps_the_page_in_${locale}`, async ({
    page,
  }) => {
    const { authorityMock } = await prepareAdmin(page, locale, [urlSource]);
    await openHydratedPage(page, adminSourcesPath);
    await getEditButton(page, urlSource).click();
    await page.locator(fieldSelectors.title).fill("Neuer Titel");
    const authorityRequestCount = authorityMock.getRequests().length;
    authorityMock.failNext("GET", { status: 503, code: "service_unavailable" });
    await getButton(page, texts.saveButton).click();
    await expect
      .poll(() => authorityMock.getRequests().length)
      .toBe(authorityRequestCount + 1);
    await expect(getCardHeading(page, "Neuer Titel")).toBeVisible();
    await expect(
      page.getByRole("heading", { level: 1, name: texts.title }),
    ).toBeVisible();
    await expect(getEditButton(page, urlSource)).toBeFocused();
  });

  test(`test_sources_add_a_pdf_sends_the_real_form_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminSourcesPath);
    await getButton(page, texts.newButton).click();
    await page.getByRole("radio", { name: texts.typePdf }).click();
    await page.locator(fieldSelectors.authority).selectOption(techniker.id);
    await page.locator(fieldSelectors.title).fill("Merkblatt für Ärzte");
    await page.locator(fieldSelectors.file).setInputFiles(pdfFile);
    await getButton(page, texts.saveButton).click();
    await expect(getButton(page, texts.newButton)).toBeFocused();

    const [sentRequest] = sourceMock.getRequests("POST");
    expect(sentRequest.path).toBe("/pdf-uploads");
    // The names are those of KnowledgeSourcePdfCreateRequest in the API.
    expect(await readForm(sentRequest.request)).toEqual({
      authority_id: techniker.id,
      title: "Merkblatt für Ärzte",
      file: {
        name: "source.pdf",
        type: "application/pdf",
        text: pdfFile.buffer.toString(),
      },
    });
  });

  test(`test_sources_replace_file_sends_only_the_file_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      pdfSource,
      urlSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await expect(getReplaceFileButton(page, urlSource)).toHaveCount(0);
    await getReplaceFileButton(page, pdfSource).click();
    await expect(page.locator(fieldSelectors.file)).toBeFocused();
    await expect(page.getByText(texts.replaceFileHint)).toBeVisible();
    await page.locator(fieldSelectors.file).setInputFiles(pdfFile);
    await getButton(page, texts.saveButton).click();
    await expect(
      page.getByText(texts.fileReplacedText.replace("{name}", pdfSource.title)),
    ).toBeVisible();
    await expect(getReplaceFileButton(page, pdfSource)).toBeFocused();

    const sentRequests = sourceMock.getRequests("POST");
    expect(sentRequests.map(({ path }) => path)).toEqual([
      `/${pdfSource.id}/pdf-file`,
    ]);
    expect(Object.keys(await readForm(sentRequests[0].request))).toEqual([
      "file",
    ]);
  });

  test(`test_sources_edit_sends_only_the_changes_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [textSource]);
    await openHydratedPage(page, adminSourcesPath);

    // Without a change no request is sent.
    await getEditButton(page, textSource).click();
    await expect(page.locator(fieldSelectors.title)).toBeFocused();
    await expect(page.locator(fieldSelectors.text)).toHaveValue(
      textSource.text_content as string,
    );
    await expect(page.getByText(texts.changeHint)).toBeVisible();
    await getButton(page, texts.saveButton).click();
    await expect(page.getByText(texts.noChangesText)).toBeVisible();
    await expect(getEditButton(page, textSource)).toBeFocused();
    expect(sourceMock.getRequests("PATCH")).toHaveLength(0);

    await getEditButton(page, textSource).click();
    await page.locator(fieldSelectors.text).fill("Neuer Text\nZeile 2");
    await getButton(page, texts.saveButton).click();
    await expect(
      page.getByText(texts.savedText.replace("{name}", textSource.title)),
    ).toBeVisible();
    expect(sourceMock.getRequests("PATCH").map(({ body }) => body)).toEqual([
      { text_content: "Neuer Text\nZeile 2" },
    ]);
  });

  test(`test_sources_invalid_state_and_gone_source_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      { ...urlSource, indexing_status: "processing" },
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await getEditButton(page, urlSource).click();
    await page.locator(fieldSelectors.title).fill("Neuer Titel");
    sourceMock.failNext("PATCH", { status: 409, code: "invalid_state" });
    await getButton(page, texts.saveButton).click();
    await expect(page.getByText(texts.invalidStateText)).toBeVisible();
    await expect(page.locator(fieldSelectors.title)).toHaveValue("Neuer Titel");

    // Another admin deletes the source; the list is loaded again.
    sourceMock.keepOnlyFirst(0);
    await getButton(page, texts.saveButton).click();
    await expect(page.getByText(texts.sourceGoneText)).toBeVisible();
    await getButton(page, texts.cancelButton).click();
    await expect(page.getByText(texts.emptyText)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  });

  test(`test_sources_checks_in_the_browser_show_at_the_fields_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, []);
    await openHydratedPage(page, adminSourcesPath);
    await getButton(page, texts.newButton).click();
    await page.locator(fieldSelectors.address).fill("http://www.amt.example/");
    await getButton(page, texts.saveButton).click();
    await expect(getErrorSummary(page)).toBeFocused();
    await expect(getErrorSummary(page).getByRole("link")).toHaveText([
      `${texts.authorityLabel}: ${messages.fieldErrors.required}`,
      `${texts.titleLabel}: ${messages.fieldErrors.required}`,
      `${texts.sourceUrlLabel}: ${texts.sourceUrlFormatText}`,
    ]);

    // A link of the summary leads into its field.
    await getErrorSummary(page).getByRole("link").first().click();
    await expect(page.locator(fieldSelectors.authority)).toBeFocused();

    await page.getByRole("radio", { name: texts.typePdf }).click();
    await page.locator(fieldSelectors.file).setInputFiles({
      name: "bild.png",
      mimeType: "image/png",
      buffer: Buffer.from("invented"),
    });
    await expect(
      page.locator(`${fieldSelectors.file}-error`),
    ).toHaveText(texts.fileTypeText);
    await page.locator(fieldSelectors.file).setInputFiles({
      ...pdfFile,
      buffer: Buffer.alloc(10 * 1024 * 1024 + 1),
    });
    await expect(
      page.locator(`${fieldSelectors.file}-error`),
    ).toHaveText(messages.errors.file_too_large);
    expect(sourceMock.getRequests("POST")).toHaveLength(0);
  });

  const serverErrorCases = [
    {
      failure: { status: 409, code: "knowledge_source_url_exists" },
      fieldSelector: fieldSelectors.address,
      errorText: messages.errors.knowledge_source_url_exists,
    },
    {
      failure: { status: 404, code: "authority_not_found" },
      fieldSelector: fieldSelectors.authority,
      errorText: messages.errors.authority_not_found,
    },
    {
      failure: {
        status: 422,
        code: "validation_failed",
        errors: [{ pointer: "/title", code: "too_long", detail: "invented" }],
      },
      fieldSelector: fieldSelectors.title,
      errorText: messages.fieldErrors.too_long,
    },
    {
      failure: { status: 413, code: "file_too_large" },
      fieldSelector: fieldSelectors.file,
      errorText: messages.errors.file_too_large,
    },
    {
      failure: { status: 415, code: "unsupported_file_type" },
      fieldSelector: fieldSelectors.file,
      errorText: texts.fileTypeText,
    },
    {
      failure: { status: 422, code: "invalid_pdf" },
      fieldSelector: fieldSelectors.file,
      errorText: messages.errors.invalid_pdf,
    },
    {
      failure: { status: 422, code: "knowledge_source_pdf_too_long" },
      fieldSelector: fieldSelectors.file,
      errorText: messages.errors.knowledge_source_pdf_too_long,
    },
  ];
  for (const { failure, fieldSelector, errorText } of serverErrorCases) {
    test(`test_sources_server_error_${failure.code}_shows_at_its_field_in_${locale}`, async ({
      page,
    }) => {
      const { sourceMock } = await prepareAdmin(page, locale, []);
      await openHydratedPage(page, adminSourcesPath);
      await getButton(page, texts.newButton).click();
      if (fieldSelector === fieldSelectors.file) {
        await page.getByRole("radio", { name: texts.typePdf }).click();
        await page.locator(fieldSelectors.file).setInputFiles(pdfFile);
      } else {
        await page
          .locator(fieldSelectors.address)
          .fill("https://www.amt.example/neu");
      }
      await page.locator(fieldSelectors.authority).selectOption(techniker.id);
      await page.locator(fieldSelectors.title).fill("Neue Quelle");
      sourceMock.failNext("POST", failure);
      await getButton(page, texts.saveButton).click();

      await expect(page.locator(`${fieldSelector}-error`)).toHaveText(errorText);
      await expect(page.locator(fieldSelector)).toHaveAttribute(
        "aria-invalid",
        "true",
      );
      await expect(getErrorSummary(page)).toBeFocused();
      await expect(page.locator(fieldSelectors.title)).toHaveValue("Neue Quelle");
    });
  }

  /** Give a text that names a source. */
  const fillName = (text: string, name: string) =>
    text.replace(/<\/?german>/g, "").replace("{name}", name);

  /** Give the question before a source is deleted. */
  const getDeleteDialog = (page: Page) =>
    page.getByRole("alertdialog", { name: texts.deleteDialogTitle });

  /** Open that question for one source. */
  async function openDeleteDialog(page: Page, source: KnowledgeSource) {
    await getDeleteButton(page, source).click();
    await expect(getDeleteDialog(page)).toContainText(
      fillName(texts.deleteDialogText, source.title),
    );
    await expect(getButton(page, texts.cancelButton)).toBeFocused();
  }

  test(`test_sources_cards_say_what_the_search_uses_in_${locale}`, async ({
    page,
  }) => {
    const failedSource = buildMockKnowledgeSource(7, {
      indexing_status: "failed",
      error_code: "fetch_failed",
      searchable_until: "2099-02-16T10:00:00Z",
    });
    const oldSource = buildMockKnowledgeSource(8, {
      indexing_status: "pending",
      searchable_until: "2020-02-16T10:00:00Z",
    });
    await prepareAdmin(page, locale, [failedSource, oldSource, pdfSource]);
    await openHydratedPage(page, adminSourcesPath);
    await expect(
      getCard(page, failedSource.title).getByText(
        texts.searchUntilText.replace("{date}", "16.02.2099"),
      ),
    ).toBeVisible();
    await expect(
      getCard(page, oldSource.title).getByText(texts.searchEndedText),
    ).toBeVisible();
    await expect(
      getCard(page, pdfSource.title).getByText(texts.searchNothingText),
    ).toBeVisible();
  });

  test(`test_sources_index_again_sends_one_request_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      urlSource,
      pdfSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    const reindexButton = getReindexButton(page, urlSource);
    const releaseAnswer = sourceMock.holdNext("POST");
    await reindexButton.dblclick();
    await expect(reindexButton).toHaveAttribute("aria-busy", "true");
    await expect(reindexButton).toBeFocused();
    releaseAnswer();

    await expect(
      page.getByText(fillName(texts.reindexedText, urlSource.title)),
    ).toBeVisible();
    const card = getCard(page, urlSource.title);
    await expect(card.getByText(texts.statusPending)).toBeVisible();
    await expect(reindexButton).toBeFocused();
    expect(sourceMock.getRequests("POST").map(({ path }) => path)).toEqual([
      `/${urlSource.id}/reindex`,
    ]);
  });

  /** The errors that an action shows at its own place. */
  const actionErrorCases = [
    {
      name: "429",
      failure: { status: 429, code: "rate_limited" },
      errorText: messages.errors.rate_limited,
    },
    {
      name: "503",
      failure: { status: 503, code: "service_unavailable" },
      errorText: messages.errors.service_unavailable,
    },
    {
      name: "no_connection",
      failure: "noConnection" as const,
      errorText: messages.errors.network_error,
    },
  ];
  for (const { name, failure, errorText } of [
    ...actionErrorCases,
    {
      name: "409",
      failure: { status: 409, code: "invalid_state" },
      errorText: texts.reindexInvalidStateText,
    },
  ]) {
    test(`test_sources_index_again_error_${name}_shows_in_the_card_in_${locale}`, async ({
      page,
    }) => {
      const { sourceMock } = await prepareAdmin(page, locale, [
        urlSource,
        pdfSource,
      ]);
      await openHydratedPage(page, adminSourcesPath);
      sourceMock.failNext("POST", failure);
      await getReindexButton(page, urlSource).click();
      const alert = getCard(page, urlSource.title).getByRole("alert");
      await expect(alert).toContainText(texts.reindexErrorTitle);
      await expect(alert).toContainText(errorText);
      await expect(getReindexButton(page, urlSource)).toBeFocused();

      // The next try takes the error away.
      await getReindexButton(page, urlSource).click();
      await expect(
        page.getByText(fillName(texts.reindexedText, urlSource.title)),
      ).toBeVisible();
      await expect(alert).toHaveCount(0);
    });
  }

  for (const { name, failure, errorText } of actionErrorCases) {
    test(`test_sources_delete_error_${name}_keeps_the_dialog_in_${locale}`, async ({
      page,
    }) => {
      const { sourceMock } = await prepareAdmin(page, locale, [urlSource]);
      await openHydratedPage(page, adminSourcesPath);
      await openDeleteDialog(page, urlSource);
      sourceMock.failNext("DELETE", failure);
      await getButton(page, texts.deleteConfirmButton).click();
      const alert = getDeleteDialog(page).getByRole("alert");
      await expect(alert).toContainText(texts.deleteErrorTitle);
      await expect(alert).toContainText(errorText);
      await expect(getButton(page, texts.deleteConfirmButton)).toBeFocused();

      await getButton(page, texts.deleteConfirmButton).click();
      await expect(getDeleteDialog(page)).toHaveCount(0);
      await expect(page.getByText(texts.emptyText)).toBeVisible();
    });
  }

  test(`test_sources_gone_source_is_no_error_in_${locale}`, async ({ page }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      urlSource,
      pdfSource,
      textSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    const pageTitle = page.getByRole("heading", { level: 1 });

    await openDeleteDialog(page, textSource);
    sourceMock.keepOnlyFirst(2);
    await getButton(page, texts.deleteConfirmButton).click();
    await expect(
      page.getByText(fillName(texts.goneText, textSource.title)),
    ).toBeVisible();
    await expect(getDeleteDialog(page)).toHaveCount(0);
    await expect(pageTitle).toBeFocused();
    await expect(getAllCardHeadings(page)).toHaveCount(2);

    await expect(getReindexButton(page, pdfSource)).toBeVisible();
    sourceMock.keepOnlyFirst(1);
    await getReindexButton(page, pdfSource).click();
    await expect(
      page.getByText(fillName(texts.goneText, pdfSource.title)),
    ).toBeVisible();
    await expect(getAllCardHeadings(page)).toHaveText([urlSource.title]);
    await expect(pageTitle).toBeFocused();
    // Next.js has an empty alert of its own on every page.
    await expect(
      page.getByRole("alert").filter({ hasText: /\S/ }),
    ).toHaveCount(0);
  });

  for (const action of ["reindex", "delete", "settings"] as const) {
    test(`test_sources_session_expired_on_${action}_asks_for_new_login_in_${locale}`, async ({
      page,
    }) => {
      const { authorityMock, sourceMock, settingsMock } = await prepareAdmin(
        page,
        locale,
        [urlSource],
      );
      await openHydratedPage(page, adminSourcesPath);
      await expect(getCardHeading(page, urlSource.title)).toBeVisible();
      await expect(page.locator(intervalSelector)).toHaveValue("30");
      if (action === "delete") {
        await openDeleteDialog(page, urlSource);
      } else if (action === "settings") {
        await page.locator(intervalSelector).fill("14");
      }
      const refusal = { status: 403, code: "admin_session_expired" };
      authorityMock.refuseEveryRequest(refusal);
      sourceMock.refuseEveryRequest(refusal);
      settingsMock.refuse("GET", refusal);
      settingsMock.refuse("PATCH", refusal);
      if (action === "reindex") {
        await getReindexButton(page, urlSource).click();
      } else {
        await getButton(
          page,
          action === "delete" ? texts.deleteConfirmButton : texts.saveButton,
        ).click();
      }

      await expect(
        page
          .getByRole("alert")
          .filter({ hasText: messages.adminRouteGuard.sessionExpiredTitle }),
      ).toBeVisible();
      await expect(getDeleteDialog(page)).toHaveCount(0);
    });
  }

  test(`test_sources_cancel_and_escape_delete_nothing_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      urlSource,
      pdfSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);

    await openDeleteDialog(page, pdfSource);
    await getButton(page, texts.cancelButton).click();
    await expect(getDeleteDialog(page)).toHaveCount(0);
    await expect(getDeleteButton(page, pdfSource)).toBeFocused();

    await openDeleteDialog(page, pdfSource);
    await page.keyboard.press("Escape");
    await expect(getDeleteDialog(page)).toHaveCount(0);
    await expect(getDeleteButton(page, pdfSource)).toBeFocused();
    expect(sourceMock.getRequests("DELETE")).toHaveLength(0);
  });

  test(`test_sources_running_delete_blocks_the_dialog_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      urlSource,
      pdfSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await openDeleteDialog(page, pdfSource);
    const releaseAnswer = sourceMock.holdNext("DELETE");
    await getButton(page, texts.deleteConfirmButton).dblclick();
    await expect(getButton(page, texts.deleteConfirmButton)).toHaveAttribute(
      "aria-busy",
      "true",
    );
    await expect(getButton(page, texts.deleteConfirmButton)).toBeFocused();
    await expect(getButton(page, texts.cancelButton)).toBeDisabled();
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");
    // The corner of the window is beside the dialog.
    await page.mouse.click(5, 5);
    await expect(getDeleteDialog(page)).toBeVisible();

    releaseAnswer();
    await expect(
      page.getByText(fillName(texts.deletedText, pdfSource.title)),
    ).toBeVisible();
    await expect(getDeleteDialog(page)).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    await expect(getAllCardHeadings(page)).toHaveText([urlSource.title]);
    expect(sourceMock.getRequests("DELETE").map(({ path }) => path)).toEqual([
      `/${pdfSource.id}`,
    ]);
  });

  test(`test_sources_poll_never_changes_the_open_dialog_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      { ...urlSource, indexing_status: "pending" },
      pdfSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await openDeleteDialog(page, pdfSource);
    // The poll removes the card behind the dialog.
    sourceMock.keepOnlyFirst(1);
    await expect(getDeleteButton(page, pdfSource)).toHaveCount(0);
    await expect(getDeleteDialog(page)).toContainText(
      fillName(texts.deleteDialogText, pdfSource.title),
    );
    await expect(getButton(page, texts.cancelButton)).toBeFocused();

    await getButton(page, texts.deleteConfirmButton).click();
    await expect(
      page.getByText(fillName(texts.goneText, pdfSource.title)),
    ).toBeVisible();
    expect(sourceMock.getRequests("DELETE").map(({ path }) => path)).toEqual([
      `/${pdfSource.id}`,
    ]);
    await expect(getAllCardHeadings(page)).toHaveText([urlSource.title]);
  });

  for (const otherSourceCount of [0, 1]) {
    test(`test_sources_focus_goes_to_the_title_when_its_card_leaves_beside_${otherSourceCount}_in_${locale}`, async ({
      page,
    }) => {
      const pendingSource = { ...urlSource, indexing_status: "pending" as const };
      const { sourceMock } = await prepareAdmin(page, locale, [
        pendingSource,
        ...[{ ...textSource, indexing_status: "pending" as const }].slice(
          0,
          otherSourceCount,
        ),
      ]);
      await openHydratedPage(page, adminSourcesPath);
      await page.locator(statusFilterSelector).selectOption("pending");
      await expect
        .poll(() => sourceMock.getRequests("GET").at(-1)?.query)
        .toContain("indexing_status=pending");
      await getDeleteButton(page, pendingSource).focus();

      // The source is read, so it no longer fits the filter (K-106).
      sourceMock.changeSource(pendingSource.id, { indexing_status: "indexed" });
      await expect(getAllCardHeadings(page)).toHaveCount(otherSourceCount);
      await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    });
  }

  test(`test_sources_delete_the_last_card_of_page_2_in_${locale}`, async ({
    page,
  }) => {
    const manySources = buildManySources(21);
    await prepareAdmin(page, locale, manySources);
    await openHydratedPage(page, adminSourcesPath);
    await getButton(page, texts.nextPageButton).click();
    await expect(getAllCardHeadings(page)).toHaveCount(1);
    await openDeleteDialog(page, manySources[20]);
    await getButton(page, texts.deleteConfirmButton).click();
    await expect(getAllCardHeadings(page)).toHaveCount(20);
    await expect(
      page.getByText(fillName(texts.deletedText, manySources[20].title)),
    ).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  });

  test(`test_sources_actions_work_with_the_keyboard_only_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock, settingsMock } = await prepareAdmin(page, locale, [
      urlSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    await page.locator(intervalSelector).focus();
    await page.keyboard.press("ControlOrMeta+a");
    await page.keyboard.type("14");
    await page.keyboard.press("Enter");
    await expect.poll(() => settingsMock.getSentBodies()).toHaveLength(1);

    await getEditButton(page, urlSource).focus();
    await page.keyboard.press("Tab");
    await expect(getReindexButton(page, urlSource)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(
      page.getByText(fillName(texts.reindexedText, urlSource.title)),
    ).toBeVisible();

    await page.keyboard.press("Tab");
    await expect(getDeleteButton(page, urlSource)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(getButton(page, texts.cancelButton)).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(getButton(page, texts.deleteConfirmButton)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByText(texts.emptyText)).toBeVisible();
    expect(sourceMock.getRequests("DELETE")).toHaveLength(1);
  });

  test(`test_sources_interval_is_saved_and_the_list_loads_again_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock, settingsMock } = await prepareAdmin(page, locale, [
      urlSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);
    const field = page.locator(intervalSelector);
    await expect(field).toHaveValue("30");
    await expect(getCardHeading(page, urlSource.title)).toBeVisible();

    // The same number sends nothing.
    await getButton(page, texts.saveButton).click();
    await expect(page.getByText(texts.noChangesText)).toBeVisible();

    for (const wrongText of ["", "14.0", "1e2", "-5", "366"]) {
      await field.fill(wrongText);
      await getButton(page, texts.saveButton).click();
      await expect(page.locator(`${intervalSelector}-error`)).toHaveText(
        texts.intervalErrorText,
      );
      await expect(getErrorSummary(page)).toBeFocused();
    }
    await getErrorSummary(page).getByRole("link").click();
    await expect(field).toBeFocused();
    expect(settingsMock.getSentBodies()).toEqual([]);

    const listRequestCount = sourceMock.getRequests("GET").length;
    const releaseAnswer = settingsMock.holdNextPatch();
    await field.fill("14");
    await getButton(page, texts.saveButton).dblclick();
    await expect(getButton(page, texts.saveButton)).toHaveAttribute(
      "aria-busy",
      "true",
    );
    releaseAnswer();
    const savedText = {
      en: "Saved. Web pages are read again every 14 days.",
      bn: bengaliMessages.adminKnowledgeSources.intervalSavedText.replace(
        "{dayCount}",
        "14",
      ),
    }[locale];
    await expect(page.getByText(savedText)).toBeVisible();
    expect(settingsMock.getSentBodies()).toEqual([
      { recrawl_interval_days: 14 },
    ]);
    await expect
      .poll(() => sourceMock.getRequests("GET").length)
      .toBe(listRequestCount + 1);
  });

  test(`test_sources_interval_save_error_keeps_the_number_in_${locale}`, async ({
    page,
  }) => {
    const { settingsMock } = await prepareAdmin(page, locale, [urlSource]);
    await openHydratedPage(page, adminSourcesPath);
    const field = page.locator(intervalSelector);
    await field.fill("14");
    settingsMock.refuse("PATCH", { status: 503, code: "service_unavailable" });
    await getButton(page, texts.saveButton).click();
    await expect(
      page.getByRole("alert").filter({ hasText: texts.intervalSaveErrorTitle }),
    ).toContainText(messages.errors.service_unavailable);
    await expect(field).toHaveValue("14");
    await expect(getCardHeading(page, urlSource.title)).toBeVisible();
  });

  test(`test_sources_clicks_in_the_same_moment_send_one_request_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock } = await prepareAdmin(page, locale, [
      urlSource,
      pdfSource,
    ]);
    await openHydratedPage(page, adminSourcesPath);

    /** Click a button so fast that React cannot block it in between. */
    const clickEightTimesAtOnce = (button: HTMLElement | SVGElement) => {
      for (let click = 0; click < 8; click += 1) {
        (button as HTMLElement).click();
      }
    };

    await getReindexButton(page, urlSource).evaluate(clickEightTimesAtOnce);
    await expect(
      page.getByText(fillName(texts.reindexedText, urlSource.title)),
    ).toBeVisible();
    expect(sourceMock.getRequests("POST")).toHaveLength(1);

    await openDeleteDialog(page, pdfSource);
    await getButton(page, texts.deleteConfirmButton).evaluate(
      clickEightTimesAtOnce,
    );
    await expect(
      page.getByText(fillName(texts.deletedText, pdfSource.title)),
    ).toBeVisible();
    expect(sourceMock.getRequests("DELETE")).toHaveLength(1);
  });

  test(`test_sources_number_typed_while_the_save_runs_stays_in_${locale}`, async ({
    page,
  }) => {
    const { settingsMock } = await prepareAdmin(page, locale, [urlSource]);
    await openHydratedPage(page, adminSourcesPath);
    const field = page.locator(intervalSelector);
    await expect(field).toHaveValue("30");
    const releaseAnswer = settingsMock.holdNextPatch();
    await field.fill("14");
    await getButton(page, texts.saveButton).click();
    await expect.poll(() => settingsMock.getSentBodies()).toHaveLength(1);

    await field.fill("21");
    releaseAnswer();
    await expect(getButton(page, texts.saveButton)).not.toHaveAttribute(
      "aria-busy",
      "true",
    );
    await expect(field).toHaveValue("21");

    // The new number is not saved yet, and the button saves it.
    await getButton(page, texts.saveButton).click();
    await expect
      .poll(() => settingsMock.getSentBodies())
      .toEqual([{ recrawl_interval_days: 14 }, { recrawl_interval_days: 21 }]);
  });

  test(`test_sources_settings_and_list_errors_stay_apart_in_${locale}`, async ({
    page,
  }) => {
    const { sourceMock, settingsMock } = await prepareAdmin(page, locale, [
      urlSource,
    ]);
    // A 422 is not sent again by itself, so the error shows at once.
    const refusal = { status: 422, code: "validation_failed" };
    settingsMock.refuse("GET", refusal);
    await openHydratedPage(page, adminSourcesPath);
    const settingsAlert = page
      .getByRole("alert")
      .filter({ hasText: texts.intervalLoadErrorTitle });
    await expect(settingsAlert).toBeVisible();
    await expect(getCardHeading(page, urlSource.title)).toBeVisible();
    settingsMock.refuse("GET", null);
    await getButton(page, texts.retryButton).click();
    await expect(page.locator(intervalSelector)).toHaveValue("30");
    await expect(settingsAlert).toHaveCount(0);
    await expect(
      page.getByRole("heading", { level: 2, name: texts.intervalTitle }),
    ).toBeFocused();

    sourceMock.refuseEveryRequest(refusal);
    await page.locator(statusFilterSelector).selectOption("failed");
    await expect(
      page.getByRole("alert").filter({ hasText: texts.listErrorTitle }),
    ).toBeVisible();
    await expect(page.locator(intervalSelector)).toHaveValue("30");
  });

  /** Open one state of the page; every state is checked for axe and width. */
  async function openPageState(page: Page, pageState: PageState) {
    if (pageState === "list") {
      await expect(getCardHeading(page, longGermanTitle)).toBeVisible();
    } else if (pageState === "edit") {
      await getEditButton(page, crowdedSource).click();
      await expect(page.locator(fieldSelectors.address)).toBeVisible();
    } else if (pageState === "file") {
      await getReplaceFileButton(page, pdfSource).click();
      await expect(page.locator(fieldSelectors.file)).toBeVisible();
    } else if (pageState === "delete") {
      await openDeleteDialog(page, crowdedSource);
    } else if (pageState === "settings-error") {
      await page.locator(intervalSelector).fill("14.0");
      await getButton(page, texts.saveButton).click();
      await expect(getErrorSummary(page)).toBeFocused();
    } else {
      await getButton(page, texts.newButton).click();
      if (pageState !== "create-url") {
        const typeText = {
          "create-text": texts.typeText,
          "create-pdf": texts.typePdf,
        }[pageState];
        await page.getByRole("radio", { name: typeText, exact: true }).click();
      }
      await getButton(page, texts.saveButton).click();
      await expect(getErrorSummary(page)).toBeFocused();
    }
  }

  for (const themeChoice of ["light", "dark"] as const) {
    for (const pageState of pageStates) {
      test(`test_sources_${pageState}_has_no_axe_violations_in_${themeChoice}_in_${locale}`, async ({
        page,
      }) => {
        await storeThemeChoiceBeforeEveryLoad(page, themeChoice);
        await prepareAdmin(page, locale, crowdedSources);
        await openHydratedPage(page, adminSourcesPath);
        await openPageState(page, pageState);
        await expect(page.locator("html")).toHaveClass(
          new RegExp(`\\b${themeChoice}\\b`),
        );
        expect(await findAxeViolations(page)).toEqual([]);
      });
    }
  }

  for (const width of [1440, 1024, 768, 375]) {
    test(`test_sources_have_no_sideways_scroll_at_${width}px_in_${locale}`, async ({
      page,
    }) => {
      await prepareAdmin(page, locale, crowdedSources);
      await openPageAtWidth(page, adminSourcesPath, width);
      for (const pageState of pageStates) {
        await openPageState(page, pageState);
        await expectNoHorizontalScroll(page);
        // A card hides what does not fit, so its own width counts too.
        expect(await getCutElements(page, "[data-slot='card']")).toEqual([]);
        expect(
          await getCutElements(page, "[data-slot='modal-dialog']"),
        ).toEqual([]);
        if (pageState !== "list" && pageState !== "settings-error") {
          await getButton(page, texts.cancelButton).click();
          await expect(getButton(page, texts.newButton)).toBeVisible();
        }
      }
    });
  }
}

/**
 * Read the form that the browser sent.
 *
 * @param request - The sent request.
 * @returns The fields; a file with its name, type and content.
 */
async function readForm(request: Request) {
  const formData = await new Response(
    new Uint8Array(request.postDataBuffer() ?? Buffer.alloc(0)),
    { headers: { "Content-Type": request.headers()["content-type"] } },
  ).formData();
  const fields: Record<string, unknown> = {};
  for (const [fieldName, value] of formData) {
    fields[fieldName] =
      typeof value === "string"
        ? value
        : { name: value.name, type: value.type, text: await value.text() };
  }
  return fields;
}
