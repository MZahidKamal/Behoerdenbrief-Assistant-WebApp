/**
 * Component tests for the admin source page content (SCREENS S-18; PRD AD-02
 * to AD-05): the list with its filters, pages, states and polling, and the
 * three forms with their requests, errors and focus. The API is a small fake
 * server in this file that answers like API_DESIGN §5.3.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AdminKnowledgeSourcesView } from "@/features/admin/components/AdminKnowledgeSourcesView";
import { adminAuthorityListQueryKey } from "@/features/admin/hooks/useAdminAccessCheck";
import { newKnowledgeSourceButtonId } from "@/features/admin/hooks/useKnowledgeSourceForms";
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import englishMessages from "@/messages/en.json";
import { buildAdminAuthority } from "@/tests/support/admin-authority";
import { buildApiError } from "@/tests/support/api-error";
import {
  buildKnowledgeSource,
  buildKnowledgeSourcePage,
} from "@/tests/support/knowledge-source";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakeApiClient = vi.hoisted(() => ({ requestApi: vi.fn() }));

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakeApiClient.requestApi,
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

const texts = englishMessages.adminKnowledgeSources;
const errorTexts = englishMessages.errors;

const authoritiesPath = "/api/v1/admin/authorities";
const sourcesPath = "/api/v1/admin/knowledge-sources";
const sourcePath = `${sourcesPath}/{knowledge_source_id}`;
const pdfUploadsPath = `${sourcesPath}/pdf-uploads`;
const pdfFilePath = `${sourcePath}/pdf-file`;
const reindexPath = `${sourcePath}/reindex`;
const settingsPath = "/api/v1/admin/settings";

const techniker = buildAdminAuthority();
const jobcenter = buildAdminAuthority({
  id: "9a1b0000-0000-4000-8000-000000000002",
  display_name: "Jobcenter Frankfurt am Main",
  is_active: false,
});

const urlSource = buildKnowledgeSource();
const textSource = buildKnowledgeSource({
  id: "9b1b0000-0000-4000-8000-000000000002",
  authority_id: jobcenter.id,
  source_type: "text",
  title: "Hinweise zum Bescheid",
  source_url: null,
  indexing_status: "pending",
  chunk_count: 0,
  last_indexed_at: null,
  next_crawl_at: null,
});
const pdfSource = buildKnowledgeSource({
  id: "9b1b0000-0000-4000-8000-000000000003",
  source_type: "pdf",
  title: "Merkblatt",
  source_url: null,
  indexing_status: "failed",
  error_code: "no_text_layer",
  chunk_count: 0,
  last_indexed_at: null,
  next_crawl_at: null,
});
const savedText = "Der Bescheid gilt ab Januar.";

// A poll comes every second, the shortest time that usePollingQuery takes.
const pollWaitOptions = { timeout: 4000 };

/** The options that the view passes to the mocked `requestApi`. */
type RequestOptions = {
  method: string;
  body?: Record<string, unknown>;
  multipartBody?: Record<string, unknown>;
  pathParameters?: { knowledge_source_id: string };
  queryParameters?: {
    authority_id?: string;
    indexing_status?: string;
    page?: number;
  };
};

// The sources of the fake server, and the failures it gives once per request
// ("METHOD path").
let serverSources: KnowledgeSource[] = [];
let nextFailures = new Map<string, Error>();
let pendingRequest: string | null = null;

/** Answer one request like API_DESIGN §5.3. */
async function answerRequest(path: string, options: RequestOptions) {
  const requestName = `${options.method} ${path}`;
  if (requestName === pendingRequest) {
    return new Promise(() => {});
  }
  const failure = nextFailures.get(requestName);
  if (failure !== undefined) {
    nextFailures.delete(requestName);
    throw failure;
  }

  const sourceId = options.pathParameters?.knowledge_source_id;
  const foundSource = serverSources.find((source) => source.id === sourceId);
  switch (requestName) {
    case `GET ${authoritiesPath}`:
      return { items: [techniker, jobcenter] };
    case `GET ${sourcesPath}`: {
      const { authority_id, indexing_status, page } =
        options.queryParameters ?? {};
      return buildKnowledgeSourcePage(
        serverSources.filter(
          (source) =>
            (authority_id === undefined ||
              source.authority_id === authority_id) &&
            (indexing_status === undefined ||
              source.indexing_status === indexing_status),
        ),
        page,
      );
    }
    case `GET ${settingsPath}`:
      return { recrawl_interval_days: 30 };
    case `DELETE ${sourcePath}`:
      if (foundSource === undefined) {
        throw buildApiError(404, "not_found");
      }
      serverSources = serverSources.filter((source) => source.id !== sourceId);
      return undefined;
    case `GET ${sourcePath}`:
      return { ...foundSource, text_content: savedText };
    case `POST ${sourcesPath}`:
    case `POST ${pdfUploadsPath}`: {
      const newSource = buildKnowledgeSource({
        id: "9b1b0000-0000-4000-8000-000000000099",
        title: String((options.body ?? options.multipartBody)?.title),
        indexing_status: "pending",
      });
      serverSources = [newSource, ...serverSources];
      return newSource;
    }
    default: {
      const changedSource = {
        ...(foundSource as KnowledgeSource),
        ...options.body,
        indexing_status: "pending" as const,
      };
      serverSources = serverSources.map((source) =>
        source.id === sourceId ? changedSource : source,
      );
      return changedSource;
    }
  }
}

/** Give the options of every request to one path with one method. */
function getRequests(method: string, path: string): RequestOptions[] {
  return (
    fakeApiClient.requestApi.mock.calls as Array<[string, RequestOptions]>
  )
    .filter(
      ([requestPath, options]) =>
        requestPath === path && options.method === method,
    )
    .map(([, options]) => options);
}

/** Render the view with the authority list known, as under AdminRouteGuard. */
function renderView(sources: KnowledgeSource[]): QueryClient {
  serverSources = sources;
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  queryClient.setQueryData(adminAuthorityListQueryKey, {
    items: [techniker, jobcenter],
  });
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <AdminKnowledgeSourcesView />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return queryClient;
}

/** Give a button by its accessible name. */
function getButton(name: string): HTMLButtonElement {
  return screen.getByRole<HTMLButtonElement>("button", { name });
}

/** Wait until the list shows and give the card of one source. */
async function findCard(title: string): Promise<HTMLElement> {
  const heading = await screen.findByRole("heading", { level: 2, name: title });
  return heading.closest("li") as HTMLElement;
}

/** Give the titles of all cards in order. */
function getCardTitles(): Array<string | null> {
  // The settings card has a heading too, but it is not in the list.
  return screen
    .queryAllByRole("listitem")
    .flatMap((card) => within(card).queryAllByRole("heading", { level: 2 }))
    .map((heading) => heading.textContent);
}

/** Set the value of the field with the given label. */
function changeField(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

/** Choose a file in the file field. */
function chooseFile(file: File) {
  fireEvent.change(screen.getByLabelText(texts.fileLabel), {
    target: { files: [file] },
  });
}

/** Open the edit form of a source and wait for its title field. */
async function openEditForm(title: string): Promise<void> {
  await findCard(title);
  fireEvent.click(getButton(`Edit ${title}`));
  await screen.findByLabelText(texts.titleLabel);
}

/** Give the text that describes a field: its error and its hint. */
function getDescription(label: string): string {
  const field = screen.getByLabelText(label);
  return (field.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");
}

/** Build many sources, so the list has several pages. */
function buildManySources(count: number): KnowledgeSource[] {
  return Array.from({ length: count }, (_value, index) =>
    buildKnowledgeSource({ id: `source-${index}`, title: `Quelle ${index}` }),
  );
}

const pdfFile = new File(["%PDF-1.7"], "geheimer-name.pdf", {
  type: "application/pdf",
});

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "1000");
  nextFailures = new Map();
  pendingRequest = null;
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(answerRequest);
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("AdminKnowledgeSourcesView: list", () => {
  it("test_view_shows_a_loading_text_first", () => {
    pendingRequest = `GET ${sourcesPath}`;
    renderView([]);
    expect(screen.queryByText(texts.loadingText)).not.toBeNull();
  });

  it("test_card_of_a_url_source_shows_every_value", async () => {
    renderView([urlSource]);
    const card = await findCard(urlSource.title);
    const values = within(card)
      .getAllByRole("definition")
      .map((value) => value.textContent);
    expect(values).toEqual([
      techniker.display_name,
      texts.typeUrl,
      texts.statusIndexed,
      "12",
      // Berlin time: the evening of the 18th in UTC still is the 18th.
      "18.12.2026",
      "17.01.2027",
      urlSource.source_url,
    ]);
    // The address is text, never a link.
    expect(within(card).queryByRole("link")).toBeNull();
    expect(
      within(card).getByRole("heading", { level: 2 }).getAttribute("lang"),
    ).toBe("de");
  });

  it("test_card_of_a_failed_pdf_shows_the_error_and_no_url_values", async () => {
    renderView([pdfSource]);
    const card = await findCard(pdfSource.title);
    expect(within(card).queryByText(texts.statusFailed)).not.toBeNull();
    expect(within(card).queryByText(errorTexts.no_text_layer)).not.toBeNull();
    expect(within(card).queryByText(texts.notIndexedYet)).not.toBeNull();
    expect(within(card).queryByText(texts.nextCrawlLabel)).toBeNull();
    expect(within(card).queryByText(texts.addressLabel)).toBeNull();
  });

  it.each([
    ["pdf_not_readable", errorTexts.pdf_not_readable],
    ["malware_detected", texts.malwareDetectedText],
  ] as const)(
    "test_card_shows_a_clear_text_for_%s",
    async (errorCode, expectedText) => {
      renderView([{ ...pdfSource, error_code: errorCode }]);
      const card = await findCard(pdfSource.title);
      expect(within(card).queryByText(expectedText)).not.toBeNull();
    },
  );

  it.each([
    { counts: [null, null, null], expectedLines: [] },
    { counts: [12, 0, 0], expectedLines: [] },
    {
      counts: [12, 3, 0],
      expectedLines: ["3 of 12 PDF pages have no text."],
    },
    { counts: [12, 1, null], expectedLines: ["1 of 12 PDF pages has no text."] },
    { counts: [null, null, 1], expectedLines: ["1 linked PDF was skipped."] },
    {
      counts: [12, 3, 2],
      expectedLines: [
        "3 of 12 PDF pages have no text.",
        "2 linked PDFs were skipped.",
      ],
    },
  ])(
    "test_card_says_what_was_not_read_for_$counts",
    async ({ counts, expectedLines }) => {
      const [pageCount, emptyPageCount, skippedPdfCount] = counts;
      renderView([
        {
          ...urlSource,
          page_count: pageCount,
          empty_page_count: emptyPageCount,
          skipped_document_count: skippedPdfCount,
        },
      ]);
      const card = await findCard(urlSource.title);
      const lines = within(card)
        .queryAllByText(/(no text|skipped)\.$/)
        .map((line) => line.textContent);
      expect(lines).toEqual(expectedLines);
    },
  );

  it("test_only_a_pdf_source_has_the_replace_file_button", async () => {
    renderView([urlSource, textSource, pdfSource]);
    await findCard(urlSource.title);
    const buttonNames = screen
      .getAllByRole("button", { name: /^Replace file/ })
      .map((button) => button.getAttribute("aria-label"));
    expect(buttonNames).toEqual([`Replace file: ${pdfSource.title}`]);
  });

  it("test_empty_list_and_empty_filter_have_their_own_texts", async () => {
    renderView([]);
    await waitFor(() => {
      expect(screen.queryByText(texts.emptyText)).not.toBeNull();
    });
    changeField(texts.statusLabel, "failed");
    await waitFor(() => {
      expect(screen.queryByText(texts.emptyFilterText)).not.toBeNull();
    });
  });

  it("test_authority_filter_has_all_first_and_marks_inactive_ones", async () => {
    renderView([urlSource]);
    const options = within(
      screen.getByLabelText(texts.authorityLabel),
    ).getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual([
      texts.filterAll,
      techniker.display_name,
      `${jobcenter.display_name} (inactive)`,
    ]);
  });

  it("test_pages_and_filters_ask_the_server_and_a_filter_starts_at_page_1", async () => {
    renderView([...buildManySources(41), textSource]);
    await findCard("Quelle 0");
    expect(screen.queryByText("Page 1 of 3")).not.toBeNull();
    expect(getButton(texts.previousPageButton).getAttribute("aria-disabled")).toBe(
      "true",
    );

    fireEvent.click(getButton(texts.nextPageButton));
    await findCard("Quelle 20");
    fireEvent.click(getButton(texts.nextPageButton));
    await findCard("Quelle 40");
    expect(screen.queryByText("Page 3 of 3")).not.toBeNull();
    expect(getButton(texts.nextPageButton).getAttribute("aria-disabled")).toBe(
      "true",
    );

    changeField(texts.authorityLabel, jobcenter.id);
    await waitFor(() => {
      expect(getCardTitles()).toEqual([textSource.title]);
    });
    expect(getRequests("GET", sourcesPath).at(-1)?.queryParameters).toEqual({
      authority_id: jobcenter.id,
      indexing_status: undefined,
      page: 1,
    });
  });

  it("test_empty_page_goes_to_the_last_page_that_exists", async () => {
    renderView(buildManySources(41));
    await findCard("Quelle 0");
    fireEvent.click(getButton(texts.nextPageButton));
    await findCard("Quelle 20");
    // Another admin removed the sources of pages 2 and 3 meanwhile.
    serverSources = serverSources.slice(0, 5);
    fireEvent.click(getButton(texts.nextPageButton));
    await waitFor(() => {
      expect(screen.queryByText("Page 1 of 1")).not.toBeNull();
    });
    expect(getCardTitles()).toHaveLength(5);
  });

  it("test_polling_runs_until_every_source_of_the_page_is_done", async () => {
    renderView([urlSource, textSource]);
    const card = await findCard(textSource.title);
    expect(within(card).queryByText(texts.statusPending)).not.toBeNull();

    serverSources = [urlSource, { ...textSource, indexing_status: "indexed" }];
    await waitFor(() => {
      expect(screen.queryByText(texts.statusPending, { selector: "span" })).toBeNull();
    }, pollWaitOptions);
    const requestCount = getRequests("GET", sourcesPath).length;
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1500));
    });
    expect(getRequests("GET", sourcesPath)).toHaveLength(requestCount);
  });

  it("test_failed_poll_keeps_the_list_and_retry_moves_the_focus_to_the_title", async () => {
    renderView([textSource]);
    await findCard(textSource.title);
    nextFailures.set(
      `GET ${sourcesPath}`,
      buildApiError(503, "service_unavailable"),
    );
    await waitFor(() => {
      expect(screen.queryByText(texts.listErrorTitle)).not.toBeNull();
    }, pollWaitOptions);
    expect(getCardTitles()).toEqual([textSource.title]);

    const retryButton = getButton(texts.retryButton);
    retryButton.focus();
    fireEvent.click(retryButton);
    await waitFor(() => {
      expect(screen.queryByText(texts.listErrorTitle)).toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
  });

  it("test_403_of_the_list_checks_the_admin_access_again", async () => {
    nextFailures.set(`GET ${sourcesPath}`, buildApiError(403, "forbidden"));
    const queryClient = renderView([]);
    await waitFor(() => {
      expect(
        queryClient.getQueryState(adminAuthorityListQueryKey)?.isInvalidated ||
          getRequests("GET", authoritiesPath).length > 0,
      ).toBe(true);
    });
  });
});

describe("AdminKnowledgeSourcesView: add a source", () => {
  /** Open the create form. */
  async function openCreateForm(sources: KnowledgeSource[] = [urlSource]) {
    renderView(sources);
    await waitFor(() => {
      expect(getRequests("GET", sourcesPath)).toHaveLength(1);
    });
    fireEvent.click(getButton(texts.newButton));
  }

  it("test_form_opens_with_the_focus_on_the_type", async () => {
    await openCreateForm();
    expect(document.activeElement).toBe(screen.getByLabelText(texts.typeUrl));
  });

  it("test_type_shows_only_its_fields_and_keeps_authority_and_title", async () => {
    await openCreateForm();
    changeField(texts.authorityLabel, jobcenter.id);
    changeField(texts.titleLabel, "Titel");

    fireEvent.click(screen.getByLabelText(texts.typePdf));
    expect(screen.queryByLabelText(texts.sourceUrlLabel)).toBeNull();
    expect(screen.queryByLabelText(texts.fileLabel)).not.toBeNull();

    fireEvent.click(screen.getByLabelText(texts.typeText));
    expect(screen.queryByLabelText(texts.fileLabel)).toBeNull();
    expect(
      screen.queryByLabelText(texts.textContentLabel, { selector: "textarea" }),
    ).not.toBeNull();
    expect(
      screen.getByLabelText<HTMLSelectElement>(texts.authorityLabel).value,
    ).toBe(jobcenter.id);
    expect(screen.getByLabelText<HTMLInputElement>(texts.titleLabel).value).toBe(
      "Titel",
    );
  });

  it("test_empty_form_sends_nothing_and_the_summary_takes_the_focus", async () => {
    await openCreateForm();
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(document.activeElement?.textContent).toContain(
        texts.errorSummaryTitle,
      );
    });
    expect(
      within(document.activeElement as HTMLElement)
        .getAllByRole("link")
        .map((link) => link.getAttribute("href")),
    ).toEqual([
      "#knowledge-source-authority",
      "#knowledge-source-title",
      "#knowledge-source-address",
    ]);
    expect(getRequests("POST", sourcesPath)).toHaveLength(0);
  });

  it("test_url_source_is_sent_with_only_its_own_fields", async () => {
    await openCreateForm();
    changeField(texts.authorityLabel, techniker.id);
    changeField(texts.titleLabel, " Neue Quelle ");
    changeField(texts.sourceUrlLabel, "https://amt.example/seite");
    fireEvent.click(getButton(texts.saveButton));

    await waitFor(() => {
      expect(screen.queryByText("“Neue Quelle” was added.")).not.toBeNull();
    });
    expect(getRequests("POST", sourcesPath).map(({ body }) => body)).toEqual([
      {
        authority_id: techniker.id,
        source_type: "url",
        title: "Neue Quelle",
        source_url: "https://amt.example/seite",
      },
    ]);
    // The list and the authority list are loaded again; the focus is back.
    expect(getCardTitles()[0]).toBe("Neue Quelle");
    expect(getRequests("GET", authoritiesPath)).toHaveLength(1);
    expect(document.activeElement?.id).toBe(newKnowledgeSourceButtonId);
  });

  it("test_failed_reload_of_the_authorities_keeps_the_known_list", async () => {
    await openCreateForm();
    nextFailures.set(
      `GET ${authoritiesPath}`,
      buildApiError(503, "service_unavailable"),
    );
    changeField(texts.authorityLabel, techniker.id);
    changeField(texts.titleLabel, "Neue Quelle");
    changeField(texts.sourceUrlLabel, "https://amt.example/seite");
    fireEvent.click(getButton(texts.saveButton));
    const card = await findCard("Neue Quelle");
    expect(within(card).queryByText(techniker.display_name)).not.toBeNull();
  });

  it("test_pdf_source_is_sent_as_a_form", async () => {
    await openCreateForm();
    fireEvent.click(screen.getByLabelText(texts.typePdf));
    changeField(texts.authorityLabel, techniker.id);
    changeField(texts.titleLabel, "Merkblatt");
    chooseFile(pdfFile);
    fireEvent.click(getButton(texts.saveButton));

    await waitFor(() => {
      expect(getRequests("POST", pdfUploadsPath)).toHaveLength(1);
    });
    const [request] = getRequests("POST", pdfUploadsPath);
    expect(request.multipartBody).toEqual({
      authority_id: techniker.id,
      title: "Merkblatt",
      file: pdfFile,
    });
    expect(request.body).toBeUndefined();
  });

  it("test_another_type_forgets_the_chosen_file", async () => {
    await openCreateForm();
    fireEvent.click(screen.getByLabelText(texts.typePdf));
    changeField(texts.authorityLabel, techniker.id);
    changeField(texts.titleLabel, "Merkblatt");
    chooseFile(pdfFile);
    fireEvent.click(screen.getByLabelText(texts.typeText));
    fireEvent.click(screen.getByLabelText(texts.typePdf));
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(getDescription(texts.fileLabel)).toContain(texts.fileRequiredText);
    });
    expect(getRequests("POST", pdfUploadsPath)).toHaveLength(0);
  });

  it("test_wrong_file_type_has_its_own_text_without_pictures", async () => {
    await openCreateForm();
    fireEvent.click(screen.getByLabelText(texts.typePdf));
    chooseFile(new File(["x"], "bild.png", { type: "image/png" }));
    await waitFor(() => {
      expect(getDescription(texts.fileLabel)).toContain(texts.fileTypeText);
    });
  });

  it("test_url_that_exists_shows_at_the_address_and_values_stay", async () => {
    await openCreateForm();
    nextFailures.set(
      `POST ${sourcesPath}`,
      buildApiError(409, "knowledge_source_url_exists"),
    );
    changeField(texts.authorityLabel, techniker.id);
    changeField(texts.titleLabel, "Neue Quelle");
    changeField(texts.sourceUrlLabel, "https://amt.example/seite");
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(getDescription(texts.sourceUrlLabel)).toContain(
        errorTexts.knowledge_source_url_exists,
      );
      expect(document.activeElement?.textContent).toContain(
        texts.errorSummaryTitle,
      );
    });
    expect(screen.queryByText(texts.apiErrorTitle)).toBeNull();
    expect(
      screen.getByLabelText<HTMLInputElement>(texts.sourceUrlLabel).value,
    ).toBe("https://amt.example/seite");
  });
});

describe("AdminKnowledgeSourcesView: change a source", () => {
  it("test_edit_sends_only_the_changed_title_and_keeps_the_page", async () => {
    renderView([urlSource, textSource]);
    await openEditForm(urlSource.title);
    expect(document.activeElement).toBe(screen.getByLabelText(texts.titleLabel));
    expect(getDescription(texts.titleLabel)).toContain(texts.changeHint);

    changeField(texts.titleLabel, "Neuer Titel");
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(screen.queryByText("“Neuer Titel” was saved.")).not.toBeNull();
    });
    expect(getRequests("PATCH", sourcePath)).toEqual([
      expect.objectContaining({
        body: { title: "Neuer Titel" },
        pathParameters: { knowledge_source_id: urlSource.id },
      }),
    ]);
    expect(document.activeElement).toBe(getButton("Edit Neuer Titel"));
  });

  it("test_edit_without_a_change_sends_no_request", async () => {
    renderView([urlSource]);
    await openEditForm(urlSource.title);
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(screen.queryByText(texts.noChangesText)).not.toBeNull();
    });
    expect(getRequests("PATCH", sourcePath)).toHaveLength(0);
  });

  it("test_text_source_is_read_first_and_a_poll_never_resets_the_form", async () => {
    renderView([textSource]);
    await openEditForm(textSource.title);
    const textField = screen.getByLabelText<HTMLTextAreaElement>(
      texts.textContentLabel,
    );
    expect(textField.value).toBe(savedText);

    changeField(texts.textContentLabel, "Neuer Text");
    const requestCount = getRequests("GET", sourcesPath).length;
    await waitFor(() => {
      expect(getRequests("GET", sourcesPath).length).toBeGreaterThan(
        requestCount + 1,
      );
    }, pollWaitOptions);
    expect(textField.value).toBe("Neuer Text");
    expect(textField.isConnected).toBe(true);
    expect(getRequests("GET", sourcePath)).toHaveLength(1);

    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(getRequests("PATCH", sourcePath).map(({ body }) => body)).toEqual([
        { text_content: "Neuer Text" },
      ]);
    });
  });

  it("test_text_source_that_is_gone_says_so_and_cancel_goes_to_the_title", async () => {
    renderView([textSource]);
    await findCard(textSource.title);
    nextFailures.set(`GET ${sourcePath}`, buildApiError(404, "not_found"));
    serverSources = [];
    fireEvent.click(getButton(`Edit ${textSource.title}`));
    await waitFor(() => {
      expect(screen.queryByText(texts.sourceGoneText)).not.toBeNull();
    });
    fireEvent.click(getButton(texts.cancelButton));
    await waitFor(() => {
      expect(screen.queryByText(texts.emptyText)).not.toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
  });

  it.each([
    [409, "invalid_state", texts.invalidStateText],
    [404, "not_found", texts.sourceGoneText],
    [503, "service_unavailable", errorTexts.service_unavailable],
  ])("test_change_with_%i_%s_shows_a_text_and_keeps_the_values", async (status, code, text) => {
    renderView([urlSource]);
    await openEditForm(urlSource.title);
    nextFailures.set(`PATCH ${sourcePath}`, buildApiError(status, code));
    changeField(texts.titleLabel, "Neuer Titel");
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(screen.queryByText(text)).not.toBeNull();
    });
    expect(screen.getByLabelText<HTMLInputElement>(texts.titleLabel).value).toBe(
      "Neuer Titel",
    );
  });

  it("test_card_that_a_filter_hides_after_the_save_gives_the_focus_to_the_title", async () => {
    renderView([urlSource]);
    changeField(texts.statusLabel, "indexed");
    await openEditForm(urlSource.title);
    changeField(texts.titleLabel, "Neuer Titel");
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(screen.queryByText(texts.emptyFilterText)).not.toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
  });
});

describe("AdminKnowledgeSourcesView: replace a file", () => {
  it("test_new_file_is_sent_in_one_request", async () => {
    renderView([pdfSource]);
    await findCard(pdfSource.title);
    fireEvent.click(getButton(`Replace file: ${pdfSource.title}`));
    expect(document.activeElement).toBe(screen.getByLabelText(texts.fileLabel));
    expect(getDescription(texts.fileLabel)).toContain(texts.replaceFileHint);

    chooseFile(pdfFile);
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(
        screen.queryByText("The file of “Merkblatt” was replaced."),
      ).not.toBeNull();
    });
    expect(getRequests("POST", pdfFilePath)).toEqual([
      expect.objectContaining({
        multipartBody: { file: pdfFile },
        pathParameters: { knowledge_source_id: pdfSource.id },
      }),
    ]);
    expect(document.activeElement).toBe(
      getButton(`Replace file: ${pdfSource.title}`),
    );
  });

  it.each([
    [413, "file_too_large", errorTexts.file_too_large],
    [415, "unsupported_file_type", texts.fileTypeText],
    [422, "invalid_pdf", errorTexts.invalid_pdf],
    [
      422,
      "knowledge_source_pdf_too_long",
      errorTexts.knowledge_source_pdf_too_long,
    ],
  ])("test_server_error_%i_%s_shows_at_the_file", async (status, code, text) => {
    renderView([pdfSource]);
    await findCard(pdfSource.title);
    fireEvent.click(getButton(`Replace file: ${pdfSource.title}`));
    nextFailures.set(`POST ${pdfFilePath}`, buildApiError(status, code));
    chooseFile(pdfFile);
    fireEvent.click(getButton(texts.saveButton));
    await waitFor(() => {
      expect(getDescription(texts.fileLabel)).toContain(text);
    });
  });
});

describe("AdminKnowledgeSourcesView: what the search uses", () => {
  const pastTime = "2020-03-16T12:00:00Z";
  const allLines = [
    "The last reading failed. The search still uses the old content until 16.02.2099.",
    texts.searchEndedText,
    texts.searchNothingText,
  ];

  it.each([
    { name: "healthy", fields: {}, line: undefined },
    {
      name: "failed",
      fields: { indexing_status: "failed" },
      line: allLines[0],
    },
    {
      name: "failed_too_old",
      fields: { indexing_status: "failed", searchable_until: pastTime },
      line: allLines[1],
    },
    {
      name: "pending_too_old",
      fields: { indexing_status: "pending", searchable_until: pastTime },
      line: allLines[1],
    },
    {
      name: "failed_without_chunks",
      fields: {
        indexing_status: "failed",
        chunk_count: 0,
        searchable_until: null,
      },
      line: allLines[2],
    },
  ] as const)(
    "test_card_line_of_a_source_that_is_$name",
    async ({ fields, line }) => {
      renderView([
        { ...urlSource, searchable_until: "2099-02-16T12:00:00Z", ...fields },
      ]);
      const card = await findCard(urlSource.title);
      const shownLines = allLines.filter(
        (possibleLine) => within(card).queryByText(possibleLine) !== null,
      );
      expect(shownLines).toEqual(line === undefined ? [] : [line]);
    },
  );
});

describe("AdminKnowledgeSourcesView: a card leaves the list", () => {
  it.each([
    { name: "with_the_focus", isFocused: true },
    { name: "without_the_focus", isFocused: false },
  ])("test_poll_takes_away_a_card_$name", async ({ isFocused }) => {
    // The waiting source keeps the poll running.
    renderView([urlSource, textSource]);
    await findCard(urlSource.title);
    const focusedButton = getButton(
      `Delete ${(isFocused ? urlSource : textSource).title}`,
    );
    focusedButton.focus();
    serverSources = [textSource];
    await waitFor(() => {
      expect(getCardTitles()).toEqual([textSource.title]);
    }, pollWaitOptions);
    if (isFocused) {
      await waitFor(() => {
        expect(document.activeElement?.textContent).toBe(texts.title);
      });
    } else {
      expect(document.activeElement).toBe(focusedButton);
    }
  });
});

describe("AdminKnowledgeSourcesView: index again", () => {
  it("test_double_click_sends_one_request_and_a_status_shows", async () => {
    renderView([urlSource, pdfSource]);
    await findCard(urlSource.title);
    const reindexButton = getButton(`Index again: ${urlSource.title}`);
    reindexButton.focus();
    fireEvent.click(reindexButton);
    fireEvent.click(reindexButton);
    await waitFor(() => {
      expect(
        screen.queryByText(`“${urlSource.title}” is waiting to be read again.`),
      ).not.toBeNull();
    });
    expect(getRequests("POST", reindexPath)).toEqual([
      expect.objectContaining({
        pathParameters: { knowledge_source_id: urlSource.id },
      }),
    ]);
    expect(document.activeElement).toBe(reindexButton);
  });

  it("test_only_the_pressed_button_shows_the_running_request", async () => {
    pendingRequest = `POST ${reindexPath}`;
    renderView([urlSource, pdfSource]);
    await findCard(urlSource.title);
    fireEvent.click(getButton(`Index again: ${urlSource.title}`));
    await waitFor(() => {
      expect(
        getButton(`Index again: ${urlSource.title}`).getAttribute("aria-busy"),
      ).toBe("true");
    });
    expect(
      getButton(`Index again: ${pdfSource.title}`).getAttribute("aria-busy"),
    ).toBeNull();
  });

  it("test_409_has_its_own_text_in_the_card", async () => {
    renderView([urlSource, pdfSource]);
    const card = await findCard(urlSource.title);
    nextFailures.set(`POST ${reindexPath}`, buildApiError(409, "invalid_state"));
    fireEvent.click(getButton(`Index again: ${urlSource.title}`));
    await waitFor(() => {
      expect(
        within(card).queryByText(texts.reindexInvalidStateText),
      ).not.toBeNull();
    });
    expect(screen.queryByText(texts.invalidStateText)).toBeNull();
  });

  it("test_404_loads_the_list_again_and_says_that_the_source_is_gone", async () => {
    renderView([urlSource, pdfSource]);
    await findCard(urlSource.title);
    serverSources = [pdfSource];
    nextFailures.set(`POST ${reindexPath}`, buildApiError(404, "not_found"));
    const reindexButton = getButton(`Index again: ${urlSource.title}`);
    reindexButton.focus();
    fireEvent.click(reindexButton);
    await waitFor(() => {
      expect(
        screen.queryByText(
          `“${urlSource.title}” does not exist any more. The list was loaded again.`,
        ),
      ).not.toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
    expect(getCardTitles()).toEqual([pdfSource.title]);
  });
});

describe("AdminKnowledgeSourcesView: delete", () => {
  /** Open the question for one source and give the dialog. */
  async function openDeleteDialog(title: string): Promise<HTMLElement> {
    await findCard(title);
    fireEvent.click(getButton(`Delete ${title}`));
    return screen.findByRole("alertdialog", { name: texts.deleteDialogTitle });
  }

  it("test_cancel_sends_nothing_and_the_focus_goes_back", async () => {
    renderView([urlSource]);
    const dialog = await openDeleteDialog(urlSource.title);
    expect(dialog.textContent).toContain(urlSource.title);
    fireEvent.click(getButton(texts.cancelButton));
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).toBeNull();
    });
    expect(getRequests("DELETE", sourcePath)).toHaveLength(0);
    await waitFor(() => {
      expect(document.activeElement).toBe(
        getButton(`Delete ${urlSource.title}`),
      );
    });
  });

  it("test_double_click_deletes_once_and_the_title_takes_the_focus", async () => {
    // The middle one, so neither "the first" nor "the last" is right.
    renderView([urlSource, pdfSource, textSource]);
    await openDeleteDialog(pdfSource.title);
    const confirmButton = getButton(texts.deleteConfirmButton);
    fireEvent.click(confirmButton);
    fireEvent.click(confirmButton);
    await waitFor(() => {
      expect(
        screen.queryByText(`“${pdfSource.title}” was deleted.`),
      ).not.toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.title);
    });
    expect(getRequests("DELETE", sourcePath)).toHaveLength(1);
    expect(getCardTitles()).toEqual([urlSource.title, textSource.title]);
  });

  it("test_new_list_never_closes_the_dialog_or_changes_its_target", async () => {
    // The waiting source keeps the poll running.
    renderView([urlSource, textSource]);
    const dialog = await openDeleteDialog(urlSource.title);
    serverSources = [textSource, pdfSource];
    const requestCount = getRequests("GET", sourcesPath).length;
    await waitFor(() => {
      expect(getRequests("GET", sourcesPath).length).toBeGreaterThan(
        requestCount + 1,
      );
    }, pollWaitOptions);
    expect(dialog.isConnected).toBe(true);
    expect(dialog.textContent).toContain(urlSource.title);
    expect(getRequests("DELETE", sourcePath)).toHaveLength(0);

    fireEvent.click(getButton(texts.deleteConfirmButton));
    await waitFor(() => {
      expect(getRequests("DELETE", sourcePath)).toHaveLength(1);
    });
    expect(getRequests("DELETE", sourcePath)[0].pathParameters).toEqual({
      knowledge_source_id: urlSource.id,
    });
    // The source was gone already, and this is no error.
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).toBeNull();
      expect(
        screen.queryByText(
          `“${urlSource.title}” does not exist any more. The list was loaded again.`,
        ),
      ).not.toBeNull();
    });
    expect(screen.queryByText(texts.deleteErrorTitle)).toBeNull();
  });

  it("test_error_keeps_the_dialog_open_and_a_second_try_works", async () => {
    renderView([urlSource]);
    const dialog = await openDeleteDialog(urlSource.title);
    nextFailures.set(
      `DELETE ${sourcePath}`,
      buildApiError(503, "service_unavailable"),
    );
    fireEvent.click(getButton(texts.deleteConfirmButton));
    await waitFor(() => {
      expect(
        within(dialog).queryByText(errorTexts.service_unavailable),
      ).not.toBeNull();
    });
    fireEvent.click(getButton(texts.deleteConfirmButton));
    await waitFor(() => {
      expect(screen.queryByText(texts.emptyText)).not.toBeNull();
      expect(screen.queryByRole("alertdialog")).toBeNull();
    });
  });
});
