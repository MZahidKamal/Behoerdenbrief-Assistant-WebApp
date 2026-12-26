/**
 * Component tests for the settings card of the admin source page (SCREENS
 * S-18; PRD AD-03; API_DESIGN §5.4): loading, error, the check of the number,
 * the one request, and what happens to the typed text.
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
import { beforeEach, describe, expect, it, vi } from "vitest";

import { RecrawlIntervalCard } from "@/features/admin/components/RecrawlIntervalCard";
import { applicationSettingsQueryKey } from "@/features/admin/hooks/useApplicationSettings";
import { knowledgeSourceListQueryKey } from "@/features/admin/knowledge-source-list-refresh";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";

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
const listKey = [...knowledgeSourceListQueryKey, "invented page"];

// What the fake server has, and the error of its next answer.
let serverIntervalDays = 30;
let nextFailure: Error | null = null;

/** Answer one request like API_DESIGN §5.4. */
async function answerRequest(
  _path: string,
  options: { method: string; body?: { recrawl_interval_days: number } },
) {
  if (nextFailure !== null) {
    const failure = nextFailure;
    nextFailure = null;
    throw failure;
  }
  serverIntervalDays =
    options.body?.recrawl_interval_days ?? serverIntervalDays;
  return { recrawl_interval_days: serverIntervalDays };
}

/** Give the body of every PATCH so far. */
function getSentBodies(): unknown[] {
  return fakeApiClient.requestApi.mock.calls
    .filter(([, options]) => options.method === "PATCH")
    .map(([, options]) => options.body);
}

/** Render the card beside a known source list. */
function renderCard(): QueryClient {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  queryClient.setQueryData(listKey, "invented list");
  render(
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <RecrawlIntervalCard />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return queryClient;
}

/** Wait until the form shows and give its field. */
const findField = () =>
  screen.findByLabelText<HTMLInputElement>(texts.intervalLabel);

/** Type a text and press Save. */
async function typeAndSave(typedText: string): Promise<HTMLInputElement> {
  const field = await findField();
  fireEvent.change(field, { target: { value: typedText } });
  fireEvent.click(screen.getByRole("button", { name: texts.saveButton }));
  return field;
}

/** Tell if the source list was marked to load again. */
const isListOutdated = (queryClient: QueryClient) =>
  queryClient.getQueryState(listKey)?.isInvalidated;

beforeEach(() => {
  serverIntervalDays = 30;
  nextFailure = null;
  fakeApiClient.requestApi.mockReset();
  fakeApiClient.requestApi.mockImplementation(answerRequest);
});

describe("RecrawlIntervalCard", () => {
  it("test_card_loads_and_shows_the_saved_number", async () => {
    renderCard();
    expect(screen.queryByText(texts.intervalLoadingText)).not.toBeNull();
    expect((await findField()).value).toBe("30");
    expect(screen.queryByText(texts.intervalLoadingText)).toBeNull();
    expect(screen.queryByText(texts.intervalHint)).not.toBeNull();
  });

  it("test_load_error_and_retry_move_the_focus_to_the_card_title", async () => {
    nextFailure = buildApiError(500, "internal_error");
    renderCard();
    await waitFor(() => {
      expect(screen.queryByText(texts.intervalLoadErrorTitle)).not.toBeNull();
    });
    const retryButton = screen.getByRole("button", { name: texts.retryButton });
    retryButton.focus();
    fireEvent.click(retryButton);
    await waitFor(() => {
      expect(screen.queryByText(texts.intervalLoadErrorTitle)).toBeNull();
      expect(document.activeElement?.textContent).toBe(texts.intervalTitle);
    });
  });

  it("test_new_number_is_sent_once_and_the_source_list_loads_again", async () => {
    const queryClient = renderCard();
    const field = await typeAndSave("14");
    fireEvent.click(screen.getByRole("button", { name: texts.saveButton }));
    await waitFor(() => {
      expect(
        screen.queryByText("Saved. Web pages are read again every 14 days."),
      ).not.toBeNull();
    });
    expect(getSentBodies()).toEqual([{ recrawl_interval_days: 14 }]);
    expect(field.value).toBe("14");
    expect(isListOutdated(queryClient)).toBe(true);
  });

  it("test_same_number_sends_nothing_and_says_so", async () => {
    const queryClient = renderCard();
    const field = await typeAndSave(" 30 ");
    await waitFor(() => {
      expect(screen.queryByText(texts.noChangesText)).not.toBeNull();
    });
    expect(getSentBodies()).toEqual([]);
    expect(field.value).toBe("30");
    expect(isListOutdated(queryClient)).toBe(false);
  });

  it.each(["", "14.0", "1e2", "-5", "0", "366"])(
    "test_wrong_text_%j_shows_an_error_at_the_field_and_sends_nothing",
    async (typedText) => {
      renderCard();
      const field = await typeAndSave(typedText);
      await waitFor(() => {
        expect(document.activeElement?.textContent).toContain(
          texts.errorSummaryTitle,
        );
      });
      const errorId = (field.getAttribute("aria-describedby") ?? "").split(
        " ",
      )[0];
      expect(document.getElementById(errorId)?.textContent).toBe(
        texts.intervalErrorText,
      );
      expect(field.getAttribute("aria-invalid")).toBe("true");
      expect(field.value).toBe(typedText);
      expect(getSentBodies()).toEqual([]);

      // A correct number takes the error away.
      fireEvent.change(field, { target: { value: "14" } });
      expect(field.getAttribute("aria-invalid")).toBeNull();
    },
  );

  it("test_wrong_text_is_checked_when_the_field_loses_the_focus", async () => {
    renderCard();
    const field = await findField();
    fireEvent.blur(field);
    expect(field.getAttribute("aria-invalid")).toBeNull();
    fireEvent.change(field, { target: { value: "x" } });
    expect(field.getAttribute("aria-invalid")).toBeNull();
    fireEvent.blur(field);
    expect(field.getAttribute("aria-invalid")).toBe("true");
  });

  it("test_error_of_the_save_keeps_the_typed_number", async () => {
    const queryClient = renderCard();
    await findField();
    nextFailure = buildApiError(503, "service_unavailable");
    const field = await typeAndSave("14");
    await waitFor(() => {
      expect(screen.queryByText(texts.intervalSaveErrorTitle)).not.toBeNull();
    });
    expect(screen.queryByText(errorTexts.service_unavailable)).not.toBeNull();
    expect(field.value).toBe("14");
    expect(isListOutdated(queryClient)).toBe(false);
  });

  it("test_background_reload_changes_the_field_only_before_typing", async () => {
    const queryClient = renderCard();
    const field = await findField();

    /** Another admin saves a number, and the page loads it. */
    async function reloadWith(intervalDays: number) {
      serverIntervalDays = intervalDays;
      await act(() =>
        queryClient.invalidateQueries({ queryKey: applicationSettingsQueryKey }),
      );
    }

    await reloadWith(7);
    await waitFor(() => {
      expect(field.value).toBe("7");
    });
    fireEvent.change(field, { target: { value: "14" } });
    await reloadWith(90);
    expect(
      queryClient.getQueryData(applicationSettingsQueryKey),
    ).toEqual({ recrawl_interval_days: 90 });
    expect(field.value).toBe("14");
  });
});
