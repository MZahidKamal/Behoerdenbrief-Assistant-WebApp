/**
 * Component tests for the letter history page `/letters` (SCREENS S-11; PRD
 * H-01): the cards, the pages with the address, the states and the polling.
 * The API client, the login status and the address are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import LettersPage, { instant } from "@/app/(user)/letters/page";
import {
  getLetterHistoryAddress,
  letterHistoryQueryKey,
  readLetterHistoryPage,
  type LetterListItem,
} from "@/features/letters/letter-history";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import {
  buildLetterListItem,
  buildLetterListPage,
} from "@/tests/support/letter-list-item";

// The mocks are created before vi.mock runs, so the factories can use them.
const { fakeApiClient, fakeAddress } = vi.hoisted(() => {
  const listeners = new Set<() => void>();
  const fakeAddress = {
    search: "",
    pushed: [] as string[],
    replaced: [] as string[],
    /** Change the address like the browser, so the page renders again. */
    open: (address: string) => {
      fakeAddress.search = address.split("?")[1] ?? "";
      listeners.forEach((listener) => {
        listener();
      });
    },
    subscribe: (listener: () => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    router: {
      push: (address: string) => {
        fakeAddress.pushed.push(address);
        fakeAddress.open(address);
      },
      replace: (address: string) => {
        fakeAddress.replaced.push(address);
        fakeAddress.open(address);
      },
    },
  };
  return { fakeApiClient: { requestApi: vi.fn() }, fakeAddress };
});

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

vi.mock("next/navigation", async (importOriginal) => {
  const { useSyncExternalStore } = await import("react");
  return {
    ...(await importOriginal<typeof import("next/navigation")>()),
    useRouter: () => fakeAddress.router,
    useSearchParams: () =>
      new URLSearchParams(
        useSyncExternalStore(fakeAddress.subscribe, () => fakeAddress.search),
      ),
  };
});

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const texts = englishMessages.letterHistory;

// A poll comes every second, the shortest time that usePollingQuery takes.
const pollWaitOptions = { timeout: 4000 };

let serverLetters: LetterListItem[] = [];

afterEach(() => {
  vi.unstubAllEnvs();
});

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "1000");
  fakeAddress.search = "";
  fakeAddress.pushed = [];
  fakeAddress.replaced = [];
  fakeApiClient.requestApi
    .mockReset()
    .mockImplementation(
      async (
        _path: string,
        { queryParameters }: { queryParameters: { page: number } },
      ) => buildLetterListPage(serverLetters, queryParameters.page),
    );
});

/** Render the page with these letters on the server. */
function renderPage(
  letters: LetterListItem[],
  {
    locale = "en" as keyof typeof messagesByLocale,
    search = "",
  }: { locale?: keyof typeof messagesByLocale; search?: string } = {},
): QueryClient {
  serverLetters = letters;
  fakeAddress.search = search;
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <LettersPage />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return queryClient;
}

/** Build letters that the app has finished, so nothing polls. */
function buildReadyLetters(count: number): LetterListItem[] {
  return Array.from({ length: count }, (_, index) =>
    buildLetterListItem(index + 1, { processing_status: "ready" }),
  );
}

/** The labels and values of the first card. */
async function readFirstCard(): Promise<Record<string, string[]>> {
  const [card] = await screen.findAllByRole("listitem");
  return Object.fromEntries(
    Array.from(card.querySelectorAll("dl > div")).map((detail) => {
      const badges = Array.from(detail.querySelectorAll("[data-slot='badge']"));
      const value = detail.querySelector("dd") as Element;
      return [
        detail.querySelector("dt")?.textContent ?? "",
        badges.length === 0
          ? [value.textContent ?? ""]
          : badges.map(
              (badge) =>
                `${badge.getAttribute("data-variant")}: ${badge.textContent}`,
            ),
      ];
    }),
  );
}

/** The page numbers that the page asked the API for. */
function getRequestedPages(): number[] {
  return fakeApiClient.requestApi.mock.calls.map(
    ([, { queryParameters }]) => queryParameters.page as number,
  );
}

/** A button of the page by its English name. */
function getButton(name: string): HTMLElement {
  return screen.getByRole("button", { name });
}

describe("page number of the address", () => {
  it.each([
    [null, 1],
    ["1", 1],
    ["2", 2],
    ["999999", 999999],
    ["", 1],
    ["0", 1],
    ["-2", 1],
    ["2.5", 1],
    ["02", 1],
    ["1e3", 1],
    [" 2", 1],
    ["২", 1],
    ["two", 1],
    ["1000000", 1],
  ])("test_page_text_%s_gives_page_%i", (pageText, page) => {
    expect(readLetterHistoryPage(pageText)).toBe(page);
  });

  it("test_address_has_a_number_only_after_page_1", () => {
    expect([1, 2].map(getLetterHistoryAddress)).toEqual([
      "/letters",
      "/letters?page=2",
    ]);
  });
});

describe("letter cards", () => {
  it.each([
    ["queued", "info: Waiting"],
    ["processing", "inProgress: Processing"],
    ["ready", "success: Ready"],
    ["failed", "destructive: Failed"],
  ] as const)("test_status_%s_shows_%s", async (status, badge) => {
    renderPage([buildLetterListItem(1, { processing_status: status })]);

    expect((await readFirstCard())[texts.statusLabel]).toEqual([badge]);
  });

  it("test_new_letter_shows_only_what_is_known", async () => {
    renderPage([
      // 23:30 in UTC is already the next day in Berlin.
      buildLetterListItem(7, { created_at: "2026-12-20T23:30:00Z" }),
    ]);

    expect(await readFirstCard()).toEqual({
      Status: ["info: Waiting"],
      "Uploaded on": ["21.12.2026"],
      "Letter number": ["V-2026-000007"],
    });
    expect(screen.getByRole("heading", { level: 3 }).textContent).toBe(
      texts.authorityPending,
    );
  });

  it("test_failed_letter_says_not_recognised_without_yet", async () => {
    renderPage([buildLetterListItem(1, { processing_status: "failed" })]);

    const title = await screen.findByRole("heading", { level: 3 });
    expect(title.textContent).toBe("Authority not recognised");
    expect(title.hasAttribute("lang")).toBe(false);
  });

  it("test_authority_name_is_marked_as_german", async () => {
    renderPage([
      buildLetterListItem(1, {
        processing_status: "ready",
        authority: { id: "invented-id", display_name: "Jobcenter Musterstadt" },
      }),
    ]);

    const title = await screen.findByRole("heading", { level: 3 });
    expect(title.textContent).toBe("Jobcenter Musterstadt");
    expect(title.getAttribute("lang")).toBe("de");
  });

  it.each([
    [{ reply_needed: null }, undefined],
    [{ reply_needed: false }, undefined],
    [{ reply_needed: true }, ["info: reply needed"]],
    [{ reply_needed: true, latest_version_number: 2 }, ["neutral: v2"]],
    [
      { reply_needed: true, latest_version_number: 2, is_sent: true },
      ["neutral: v2", "success: sent"],
    ],
    [{ reply_needed: true, is_sent: true }, ["success: sent"]],
  ])("test_reply_of_%j_shows_%j", async (fields, badges) => {
    renderPage([
      buildLetterListItem(1, { processing_status: "ready", ...fields }),
    ]);

    expect((await readFirstCard())[texts.replyLabel]).toEqual(badges);
  });

  it("test_deadline_shows_in_its_badge_and_no_card_has_a_link", async () => {
    renderPage([
      buildLetterListItem(1, {
        processing_status: "ready",
        effective_deadline: "2020-01-31",
      }),
    ]);

    expect((await readFirstCard())[texts.deadlineLabel]).toEqual([
      "deadline: The deadline has passed · 31.01.2020",
    ]);
    expect(screen.queryAllByRole("link")).toEqual([]);
  });
});

describe("pages", () => {
  it("test_next_page_changes_address_and_moves_focus_to_the_title", async () => {
    renderPage(buildReadyLetters(41));
    await screen.findByText("Page 1 of 3");
    expect(document.activeElement).toBe(document.body);

    fireEvent.click(getButton(texts.nextPageButton));

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toBe("Page 2 of 3");
      expect(document.activeElement?.textContent).toBe(texts.listTitle);
    });
    expect(fakeAddress.pushed).toEqual(["/letters?page=2"]);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(20);
    expect(getRequestedPages()).toEqual([1, 2]);
  });

  it("test_old_page_stays_and_is_busy_while_the_next_one_loads", async () => {
    renderPage(buildReadyLetters(21));
    await screen.findByText("Page 1 of 2");
    fakeApiClient.requestApi.mockImplementation(() => new Promise(() => {}));

    getButton(texts.nextPageButton).focus();
    fireEvent.click(getButton(texts.nextPageButton));

    const list = screen.getByRole("list");
    expect(list.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByRole("status").textContent).toBe("Page 1 of 2");
    expect(document.activeElement).toBe(getButton(texts.nextPageButton));
  });

  it("test_failed_page_change_moves_the_focus_to_the_title", async () => {
    renderPage(buildReadyLetters(21));
    await screen.findByText("Page 1 of 2");
    fakeApiClient.requestApi.mockRejectedValue(buildApiError(503, "service_unavailable"));

    fireEvent.click(getButton(texts.nextPageButton));

    await screen.findByText(texts.loadErrorTitle);
    expect(document.activeElement?.textContent).toBe(texts.listTitle);
  });

  it("test_browser_back_shows_the_page_of_the_address", async () => {
    renderPage(buildReadyLetters(21), { search: "page=2" });
    await screen.findByText("Page 2 of 2");

    act(() => {
      fakeAddress.open("/letters");
    });

    expect(await screen.findByText("Page 1 of 2")).not.toBeNull();
  });

  // Page 3 comes directly after the last one.
  it.each([3, 9])(
    "test_page_%i_after_the_last_one_goes_to_the_last_page",
    async (page) => {
      renderPage(buildReadyLetters(21), { search: `page=${page}` });

      expect(await screen.findByText("Page 2 of 2")).not.toBeNull();
      expect(fakeAddress.replaced).toEqual(["/letters?page=2"]);
      expect(fakeAddress.pushed).toEqual([]);
      expect(screen.queryByText(texts.emptyText)).toBeNull();
    },
  );
});

describe("states", () => {
  it("test_empty_list_has_a_link_to_the_upload", async () => {
    renderPage([]);

    expect(await screen.findByText(texts.emptyText)).not.toBeNull();
    expect(
      screen.getByRole("link", { name: texts.newLetterLink }).getAttribute(
        "href",
      ),
    ).toBe("/upload");
    expect(screen.queryByRole("navigation")).toBeNull();
  });

  it("test_error_can_be_tried_again_and_gives_the_focus_to_the_title", async () => {
    fakeApiClient.requestApi.mockRejectedValueOnce(
      buildApiError(503, "service_unavailable"),
    );
    renderPage(buildReadyLetters(1));
    const retryButton = await screen.findByRole("button", {
      name: texts.retryButton,
    });
    expect(screen.queryByText(texts.loadingText)).toBeNull();
    retryButton.focus();

    fireEvent.click(retryButton);

    await waitFor(() => {
      expect(document.activeElement?.textContent).toBe(texts.listTitle);
    });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(1);
  });

  it("test_page_shows_its_bengali_texts", async () => {
    renderPage([buildLetterListItem(1)], { locale: "bn" });

    expect(instant).toBe(false);
    expect(await screen.findByText("কর্তৃপক্ষ এখনো চেনা যায়নি")).not.toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      "চিঠিপত্র",
    );
  });
});

describe("polling", () => {
  it("test_poll_shows_the_new_status_and_leaves_the_focus", async () => {
    renderPage([
      buildLetterListItem(1),
      ...buildReadyLetters(25).slice(1),
    ]);
    await screen.findByText("Page 1 of 2");
    const nextButton = getButton(texts.nextPageButton);
    nextButton.focus();
    const [card] = screen.getAllByRole("listitem");

    serverLetters = buildReadyLetters(25);
    await waitFor(() => {
      expect(screen.queryByText(texts.statusQueued)).toBeNull();
    }, pollWaitOptions);

    expect(document.activeElement).toBe(nextButton);
    // The same card element, and no list inside a live region.
    expect(screen.getAllByRole("listitem")[0]).toBe(card);
    expect(card.closest("[aria-live], [role='status']")).toBeNull();
  });

  it("test_finished_letters_are_not_loaded_again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      renderPage(buildReadyLetters(1));
      await screen.findByText("Page 1 of 1");
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      expect(getRequestedPages()).toEqual([1]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("test_query_key_starts_with_the_key_of_the_history", async () => {
    const queryClient = renderPage(buildReadyLetters(1));
    await screen.findByText("Page 1 of 1");

    expect(
      queryClient.getQueriesData({ queryKey: letterHistoryQueryKey }),
    ).toHaveLength(1);
  });
});
