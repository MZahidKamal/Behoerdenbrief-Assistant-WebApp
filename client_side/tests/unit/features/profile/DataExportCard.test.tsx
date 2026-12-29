/**
 * Tests for the section "My data" (SCREENS S-13; PRD H-06; MEMORY D-371,
 * D-372): what it shows in each state, the start, the download with its stop
 * and its errors, and that nothing comes back after a logout. The real API
 * client runs on a fake `fetch`; the login status is a fake.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DataExportCard } from "@/features/profile/components/DataExportCard";
import type { DataExport } from "@/features/profile/data-export-display";
import { useDataExportDownload } from "@/features/profile/hooks/useDataExportDownload";
import { dataExportsQueryKey } from "@/features/profile/hooks/useDataExports";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import { runSessionDataCleanups } from "@/lib/session-data-cleanup";
import englishMessages from "@/messages/en.json";
import {
  buildDataExport,
  buildReadyDataExport,
  dataExportsPath,
} from "@/tests/support/data-export";
import { buildOwnAccountWithAddress } from "@/tests/support/own-account";

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: () => readAccessToken(),
  }),
}));

const texts = englishMessages.dataExport;
const apiBaseUrl = "https://api.example.test";
const fileText = "invented file";
const smallParts = [
  { part_number: 1, size_bytes: fileText.length },
  { part_number: 2, size_bytes: fileText.length },
];

type Answer = () => Response | Promise<Response>;

// The answers of the fake API; each test changes what it needs.
const answers: { list: Answer; start: Answer; token: Answer; file: Answer } = {
  list: () => Response.json({ items: [] }),
  start: () => Response.json(buildDataExport(), { status: 202 }),
  token: () => Response.json({}),
  file: () => new Response(fileText),
};
// Every request as "METHOD path", in order, and the bodies of the tokens.
const sentRequests: string[] = [];
const sentPartNumbers: unknown[] = [];
const savedFileNames: string[] = [];
let queryClient: QueryClient;
let readAccessToken: () => Promise<string>;

/** Build an error of the API. */
function buildProblem(status: number, code: string): Response {
  return Response.json({ title: "Invented", code }, { status });
}

/** Give a promise with its own switch. */
function holdAnswer() {
  let release: (response: Response) => void = () => {};
  const promise = new Promise<Response>((resolve) => {
    release = resolve;
  });
  return { answer: () => promise, release: (r: Response) => release(r) };
}

/** Count the requests with this start. */
function countRequests(requestStart: string): number {
  return sentRequests.filter((request) => request.startsWith(requestStart))
    .length;
}

/**
 * Answer like the server. It ignores the stop signal, so a late answer still
 * arrives: the page itself must not use it.
 */
async function fakeFetch(
  url: string | URL | Request,
  options?: RequestInit,
): Promise<Response> {
  const path = String(url).replace(apiBaseUrl, "");
  const method = options?.method ?? "GET";
  sentRequests.push(`${method} ${path}`);
  if (path.startsWith("/api/v1/downloads/")) {
    return answers.file();
  }
  if (path.endsWith("/download-token")) {
    sentPartNumbers.push(JSON.parse(String(options?.body)));
    return answers.token();
  }
  if (path === dataExportsPath) {
    return method === "POST" ? answers.start() : answers.list();
  }
  return Response.json(buildOwnAccountWithAddress());
}

/** Render the section with these exports as the first answer. */
async function renderCard(...items: DataExport[]) {
  answers.list = () => Response.json({ items });
  const view = render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <DataExportCard />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  await waitFor(() => {
    expect(screen.queryByText(texts.loadingText)).toBeNull();
  });
  return view;
}

const getStartButton = () =>
  screen.getByRole("button", { name: texts.startButton });
const getPartButtons = () => screen.queryAllByRole("button", { name: /^Download (part|file)/ });
const isDisabled = (button: HTMLElement) =>
  button.getAttribute("aria-disabled") === "true";

/** Wait until the mark "Downloaded" shows this often. */
async function waitForMarks(count: number) {
  await waitFor(() => {
    expect(screen.queryAllByText(texts.savedMark)).toHaveLength(count);
  });
}

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", apiBaseUrl);
  vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "1000");
  vi.stubGlobal("fetch", fakeFetch);
  let tokenCount = 0;
  readAccessToken = async () => "invented-access-token";
  answers.start = () => Response.json(buildDataExport(), { status: 202 });
  answers.token = () => {
    tokenCount += 1;
    return Response.json({
      download_url: `/api/v1/downloads/invented-token-${tokenCount}`,
      expires_at: "2026-12-30T00:00:00Z",
    });
  };
  answers.file = () => new Response(fileText);
  sentRequests.length = 0;
  sentPartNumbers.length = 0;
  savedFileNames.length = 0;
  URL.createObjectURL = () => "blob:http://localhost/invented";
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    savedFileNames.push(this.download);
  });
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  queryClient.setQueryData(ownAccountQueryKey, buildOwnAccountWithAddress());
});

afterEach(() => {
  queryClient.clear();
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("What the section shows", () => {
  it("test_without_an_export_only_the_text_and_the_button_show", async () => {
    await renderCard();

    expect(screen.queryByText(texts.introText)).not.toBeNull();
    expect(isDisabled(getStartButton())).toBe(false);
    expect(getPartButtons()).toEqual([]);
    expect(screen.getByRole("status").textContent).toBe("");
  });

  it.each(["queued", "processing"] as const)(
    "test_a_%s_export_shows_the_waiting_text_and_blocks_the_start",
    async (exportStatus) => {
      await renderCard(buildDataExport({ export_status: exportStatus }));

      expect(screen.queryByText(texts.preparingText)).not.toBeNull();
      expect(screen.queryByText(texts.replaceText)).toBeNull();
      expect(isDisabled(getStartButton())).toBe(true);
      fireEvent.click(getStartButton());
      expect(countRequests("POST")).toBe(0);
    },
  );

  it("test_an_open_and_a_ready_export_show_together", async () => {
    await renderCard(buildDataExport(), buildReadyDataExport(2));

    expect(screen.getByRole("list")).not.toBeNull();
    expect(screen.queryByText(texts.preparingText)).not.toBeNull();
    expect(screen.queryByText(texts.replaceText)).not.toBeNull();
    expect(getPartButtons()).toHaveLength(2);
  });

  it("test_a_ready_export_shows_its_end_in_berlin_and_its_parts", async () => {
    await renderCard(buildReadyDataExport(2));

    expect(
      screen.queryByText(
        "Your data is ready. You can download it until 06.01.2027, 09:05 (Berlin time).",
      ),
    ).not.toBeNull();
    expect(
      screen.queryByText("Your data is in 2 files. You need all of them."),
    ).not.toBeNull();
    expect(getPartButtons().map((button) => button.textContent)).toEqual([
      "Download part 1 of 2 (40.0 MB)",
      "Download part 2 of 2 (40.0 MB)",
    ]);
  });

  it("test_a_single_file_has_no_number", async () => {
    await renderCard(buildReadyDataExport(1));

    expect(getPartButtons().map((button) => button.textContent)).toEqual([
      "Download file (40.0 MB)",
    ]);
    expect(screen.queryByText(/You need all of them/)).toBeNull();
  });

  it("test_only_the_newest_export_shows_a_failure_or_an_end", async () => {
    const { unmount } = await renderCard(
      buildDataExport({ export_status: "failed" }),
      buildReadyDataExport(1),
    );
    expect(screen.queryByText(texts.failedText)).not.toBeNull();
    expect(getPartButtons()).toHaveLength(1);
    unmount();
    queryClient.removeQueries({ queryKey: dataExportsQueryKey });

    await renderCard(
      buildDataExport({ export_status: "expired" }),
      buildDataExport({ id: "older", export_status: "failed" }),
    );
    expect(screen.getByRole("status").textContent).toBe(texts.expiredText);
  });

  it("test_more_than_ten_parts_show_after_a_click_with_the_focus", async () => {
    await renderCard(buildReadyDataExport(60));
    expect(getPartButtons()).toHaveLength(10);
    const showAllButton = screen.getByRole("button", {
      name: "Show all 60 parts",
    });

    showAllButton.focus();
    fireEvent.click(showAllButton);

    expect(getPartButtons()).toHaveLength(60);
    expect(document.activeElement).toBe(getPartButtons()[10]);
  });

  it("test_ten_parts_need_no_button_for_all", async () => {
    await renderCard(buildReadyDataExport(10));

    expect(getPartButtons()).toHaveLength(10);
    expect(screen.queryByRole("button", { name: /^Show all/ })).toBeNull();
  });

  it("test_a_poll_without_a_change_is_not_announced_again", async () => {
    await renderCard(buildDataExport());
    const region = screen.getByRole("status");
    const changes: MutationRecord[] = [];
    const observer = new MutationObserver((records) => {
      changes.push(...records);
    });
    observer.observe(region, {
      childList: true,
      characterData: true,
      subtree: true,
    });

    // The change from "queued" to "processing" is no news for the user.
    answers.list = () =>
      Response.json({ items: [buildDataExport({ export_status: "processing" })] });
    await waitFor(() => expect(countRequests("GET")).toBeGreaterThanOrEqual(3), {
      timeout: 4000,
    });
    expect(changes).toEqual([]);

    answers.list = () => Response.json({ items: [buildReadyDataExport(1)] });
    await waitFor(() => expect(getPartButtons()).toHaveLength(1), {
      timeout: 4000,
    });
    observer.disconnect();
    expect(changes.length).toBeGreaterThan(0);
  });
});

describe("Errors of the list", () => {
  it("test_a_failed_first_load_offers_a_new_try", async () => {
    answers.list = () => buildProblem(429, "rate_limited");
    render(
      <NextIntlClientProvider locale="en" messages={englishMessages}>
        <QueryClientProvider client={queryClient}>
          <DataExportCard />
        </QueryClientProvider>
      </NextIntlClientProvider>,
    );
    expect(await screen.findByText(texts.loadErrorTitle)).not.toBeNull();
    expect(isDisabled(getStartButton())).toBe(true);

    answers.list = () => Response.json({ items: [] });
    fireEvent.click(screen.getByRole("button", { name: texts.retryButton }));

    await waitFor(() => {
      expect(screen.queryByText(texts.loadErrorTitle)).toBeNull();
    });
    expect(isDisabled(getStartButton())).toBe(false);
  });

  it("test_a_failed_poll_keeps_the_state_and_says_that_it_is_old", async () => {
    await renderCard(buildDataExport(), buildReadyDataExport(2));

    answers.list = () => buildProblem(429, "rate_limited");
    expect(
      await screen.findByText(texts.outdatedTitle, undefined, { timeout: 3000 }),
    ).not.toBeNull();

    expect(screen.queryByText(texts.preparingText)).not.toBeNull();
    expect(getPartButtons()).toHaveLength(2);
    expect(
      screen.queryByRole("button", { name: texts.retryButton }),
    ).not.toBeNull();
  });
});

describe("The start", () => {
  it("test_start_shows_the_new_export_and_a_late_list_cannot_remove_it", async () => {
    await renderCard();
    // A GET that started before the start and answers after it.
    const lateList = holdAnswer();
    answers.list = lateList.answer;
    void queryClient.refetchQueries({ queryKey: dataExportsQueryKey });
    await waitFor(() => expect(countRequests("GET")).toBe(2));

    fireEvent.click(getStartButton());
    expect(await screen.findByText(texts.preparingText)).not.toBeNull();
    answers.list = () => Response.json({ items: [buildDataExport()] });
    await act(async () => {
      lateList.release(Response.json({ items: [] }));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });

    expect(screen.queryByText(texts.preparingText)).not.toBeNull();
    expect(isDisabled(getStartButton())).toBe(true);
    expect(countRequests("POST")).toBe(1);
  });

  it("test_the_same_open_export_is_in_the_list_only_once", async () => {
    const openExport = buildDataExport();
    await renderCard(buildReadyDataExport(1));
    answers.start = () => Response.json(openExport, { status: 202 });
    // Another tab has started it, and this page does not know it yet.
    queryClient.setQueryData(dataExportsQueryKey, {
      items: [{ ...openExport, export_status: "failed" }],
    });
    await screen.findByText(texts.failedText);

    fireEvent.click(getStartButton());

    await screen.findByText(texts.preparingText);
    expect(queryClient.getQueryData(dataExportsQueryKey)).toEqual({
      items: [openExport],
    });
  });

  it("test_start_answer_after_a_logout_does_not_come_into_the_cache", async () => {
    const { unmount } = await renderCard();
    const lateStart = holdAnswer();
    answers.start = lateStart.answer;
    fireEvent.click(getStartButton());
    await waitFor(() => expect(countRequests("POST")).toBe(1));

    // The logout, and then a login of another user in this tab.
    unmount();
    queryClient.clear();
    runSessionDataCleanups();
    const listOfAnotherUser = { items: [] };
    queryClient.setQueryData(dataExportsQueryKey, listOfAnotherUser);
    lateStart.release(Response.json(buildDataExport(), { status: 202 }));
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(queryClient.getQueryData(dataExportsQueryKey)).toEqual({ items: [] });
  });

  it("test_start_over_the_limit_shows_its_own_text", async () => {
    await renderCard();
    answers.start = () => buildProblem(429, "rate_limited");

    fireEvent.click(getStartButton());

    expect(await screen.findByText(texts.startLimitText)).not.toBeNull();
    expect(screen.queryByText(englishMessages.errors.rate_limited)).toBeNull();
    expect(isDisabled(getStartButton())).toBe(false);
  });

  it("test_another_start_error_shows_the_text_of_its_code", async () => {
    await renderCard();
    answers.start = () => buildProblem(503, "service_unavailable");

    fireEvent.click(getStartButton());

    expect(await screen.findByText(texts.startErrorTitle)).not.toBeNull();
    expect(
      screen.queryByText(englishMessages.errors.service_unavailable),
    ).not.toBeNull();
  });
});

describe("The download", () => {
  it("test_download_saves_each_part_with_a_new_token_and_marks_it", async () => {
    await renderCard(buildReadyDataExport(2, { parts: smallParts }));

    fireEvent.click(getPartButtons()[1]);
    await waitForMarks(1);
    fireEvent.click(getPartButtons()[1]);
    await waitFor(() => expect(savedFileNames).toHaveLength(2));
    fireEvent.click(getPartButtons()[0]);
    await waitForMarks(2);

    // The day of the request in Berlin, not in UTC.
    expect(savedFileNames).toEqual([
      "behoerdenbrief-data-2026-12-30-part-2-of-2.zip",
      "behoerdenbrief-data-2026-12-30-part-2-of-2.zip",
      "behoerdenbrief-data-2026-12-30-part-1-of-2.zip",
    ]);
    expect(sentPartNumbers).toEqual([
      { part_number: 2 },
      { part_number: 2 },
      { part_number: 1 },
    ]);
    expect(countRequests("GET /api/v1/downloads/")).toBe(3);
    expect(new Set(sentRequests.filter((r) => r.includes("/downloads/"))).size).toBe(3);
    expect(
      screen.queryByText("Part 1 of 2 was downloaded."),
    ).not.toBeNull();
  });

  it("test_the_token_is_not_kept_in_the_cache_the_storage_or_the_page", async () => {
    await renderCard(buildReadyDataExport(2, { parts: smallParts }));

    fireEvent.click(getPartButtons()[0]);
    await waitForMarks(1);

    const cachedStates = [
      ...queryClient.getQueryCache().getAll(),
      ...queryClient.getMutationCache().getAll(),
    ].map(({ state }) => state);
    const everything = [
      JSON.stringify(cachedStates),
      JSON.stringify({ ...localStorage }),
      JSON.stringify({ ...sessionStorage }),
      window.location.href,
      document.documentElement.outerHTML,
    ].join("\n");
    expect(everything).not.toContain("invented-token");
  });

  it("test_only_one_download_runs_and_cancel_saves_nothing", async () => {
    await renderCard(buildReadyDataExport(2, { parts: smallParts }));
    const heldFile = holdAnswer();
    answers.file = heldFile.answer;

    // Two clicks before the next render, and one on the other part.
    act(() => {
      getPartButtons()[0].click();
      getPartButtons()[0].click();
    });
    await waitFor(() => expect(countRequests("GET /api/v1/downloads/")).toBe(1));
    expect(getPartButtons()[0].getAttribute("aria-busy")).toBe("true");
    expect(isDisabled(getPartButtons()[1])).toBe(true);
    fireEvent.click(getPartButtons()[1]);
    expect(sentPartNumbers).toEqual([{ part_number: 1 }]);

    const cancelButton = screen.getByRole("button", { name: texts.cancelButton });
    cancelButton.focus();
    fireEvent.click(cancelButton);
    await act(async () => {
      heldFile.release(new Response(fileText));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });

    expect(savedFileNames).toEqual([]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(texts.savedMark)).toBeNull();
    expect(document.activeElement).toBe(getPartButtons()[0]);

    // The next try works at once.
    answers.file = () => new Response(fileText);
    fireEvent.click(getPartButtons()[1]);
    await waitForMarks(1);
    expect(savedFileNames).toHaveLength(1);
  });

  it("test_the_late_end_of_a_stopped_download_leaves_the_next_one", async () => {
    const dataExport = buildReadyDataExport(2, { parts: smallParts });
    const [stoppedFile, nextFile] = [holdAnswer(), holdAnswer()];
    const { result } = renderHook(() => useDataExportDownload(dataExport.id), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      ),
    });
    const start = (partIndex: number) => {
      act(() => {
        result.current.startDownload(dataExport, smallParts[partIndex]);
      });
    };
    answers.file = stoppedFile.answer;
    start(0);
    await waitFor(() => expect(countRequests("GET /api/v1/downloads/")).toBe(1));
    act(() => result.current.cancelDownload());
    answers.file = nextFile.answer;
    start(1);
    await waitFor(() => expect(countRequests("GET /api/v1/downloads/")).toBe(2));

    await act(async () => {
      stoppedFile.release(new Response(fileText));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });

    // No third one starts beside the second one, and the second one stops.
    start(0);
    expect(result.current.lastDownload?.partNumber).toBe(2);
    act(() => result.current.cancelDownload());
    await act(async () => {
      nextFile.release(new Response(fileText));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(sentPartNumbers).toEqual([{ part_number: 1 }, { part_number: 2 }]);
    expect(savedFileNames).toEqual([]);
  });

  it("test_cancel_frees_the_page_while_the_access_token_is_read", async () => {
    let releaseToken: (accessToken: string) => void = () => {};
    await renderCard(buildReadyDataExport(2, { parts: smallParts }));
    readAccessToken = () =>
      new Promise((resolve) => {
        releaseToken = resolve;
      });
    fireEvent.click(getPartButtons()[0]);
    await waitFor(() => {
      expect(getPartButtons()[0].getAttribute("aria-busy")).toBe("true");
    });

    fireEvent.click(screen.getByRole("button", { name: texts.cancelButton }));

    // The token still waits, so only the stop itself can free the page.
    await waitFor(() => {
      expect(isDisabled(getPartButtons()[1])).toBe(false);
    });
    expect(getPartButtons()[0].getAttribute("aria-busy")).not.toBe("true");
    await act(async () => {
      releaseToken("invented-access-token");
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(savedFileNames).toEqual([]);
  });

  it.each(["logout", "leaving the page"])(
    "test_after_%s_during_a_download_nothing_is_saved",
    async (reason) => {
      const { unmount } = await renderCard(
        buildReadyDataExport(2, { parts: smallParts }),
      );
      const heldFile = holdAnswer();
      answers.file = heldFile.answer;
      fireEvent.click(getPartButtons()[0]);
      await waitFor(() => {
        expect(countRequests("GET /api/v1/downloads/")).toBe(1);
      });

      await act(async () => {
        if (reason === "logout") {
          runSessionDataCleanups();
        } else {
          unmount();
        }
        heldFile.release(new Response(fileText));
        await new Promise((resolve) => setTimeout(resolve, 50));
      });

      expect(savedFileNames).toEqual([]);
    },
  );

  it.each([
    [410, "data_export_expired", texts.filesGoneText],
    [404, "not_found", texts.filesGoneText],
    [409, "invalid_state", texts.filesNotReadyText],
  ])(
    "test_token_error_%i_%s_loads_the_list_again",
    async (status, code, errorText) => {
      await renderCard(buildReadyDataExport(2, { parts: smallParts }));
      answers.token = () => buildProblem(status, code);
      answers.list = () =>
        Response.json({
          items: [buildReadyDataExport(2, { export_status: "expired", parts: [] })],
        });

      getPartButtons()[0].focus();
      fireEvent.click(getPartButtons()[0]);

      expect(await screen.findByText(texts.expiredText)).not.toBeNull();
      expect(screen.queryByText(errorText)).not.toBeNull();
      expect(getPartButtons()).toEqual([]);
      expect(savedFileNames).toEqual([]);
      // The button is gone; the focus stays in the section.
      expect(document.activeElement?.id).toBe("data-export-content");
    },
  );

  it("test_a_file_with_another_size_is_an_error_at_its_part", async () => {
    await renderCard(buildReadyDataExport(2, { parts: smallParts }));
    answers.file = () => new Response(`${fileText} and more`);

    fireEvent.click(getPartButtons()[1]);

    const errorText = await screen.findByText(texts.fileNotLoadedText);
    expect(errorText.closest("li")).toBe(getPartButtons()[1].closest("li"));
    expect(savedFileNames).toEqual([]);
    expect(screen.queryByText(texts.savedMark)).toBeNull();
    expect(isDisabled(getPartButtons()[0])).toBe(false);
  });

  it("test_a_storage_error_shows_the_text_of_its_code", async () => {
    await renderCard(buildReadyDataExport(1, { parts: [smallParts[0]] }));
    answers.file = () => buildProblem(503, "service_unavailable");

    fireEvent.click(getPartButtons()[0]);

    expect(
      await screen.findByText(englishMessages.errors.service_unavailable),
    ).not.toBeNull();
    expect(countRequests(`GET ${dataExportsPath}`)).toBe(1);
  });

  it("test_a_new_export_stops_the_old_download_and_has_no_marks", async () => {
    await renderCard(buildReadyDataExport(2, { parts: smallParts }));
    fireEvent.click(getPartButtons()[0]);
    await waitForMarks(1);
    const heldFile = holdAnswer();
    answers.file = heldFile.answer;
    fireEvent.click(getPartButtons()[1]);
    await waitFor(() => expect(countRequests("GET /api/v1/downloads/")).toBe(2));

    act(() => {
      queryClient.setQueryData(dataExportsQueryKey, {
        items: [buildReadyDataExport(2, { id: "newer", parts: smallParts })],
      });
    });
    await waitForMarks(0);
    await act(async () => {
      heldFile.release(new Response(fileText));
      await new Promise((resolve) => setTimeout(resolve, 50));
    });

    expect(savedFileNames).toHaveLength(1);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(isDisabled(getPartButtons()[0])).toBe(false);
  });
});
