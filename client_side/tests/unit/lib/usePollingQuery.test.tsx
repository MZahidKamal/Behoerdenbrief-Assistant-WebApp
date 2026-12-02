/**
 * Unit tests for the polling hook (MEMORY D-147). Fake timers move the
 * clock by hand, so no test waits in real time. The query function is a
 * fake that gives prepared answers, so no request is sent. Every test
 * sets NEXT_PUBLIC_POLL_INTERVAL_MS to 4000, not to the 3000 of
 * .env.example, so a hard-coded interval cannot pass the tests.
 */
import {
  focusManager,
  QueryClientProvider,
  type QueryClient,
} from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  expectTypeOf,
  it,
  vi,
} from "vitest";

import { ApiError } from "@/lib/api/client";
import { createQueryClient } from "@/lib/query-client";
import {
  getPollingIntervalInMilliseconds,
  isBackgroundWorkActive,
  usePollingQuery,
  type BackgroundStatus,
  type UsePollingQueryOptions,
} from "@/lib/usePollingQuery";

// The interval of every test, in milliseconds.
const testPollingIntervalInMilliseconds = 4000;

// TanStack Query gives results to React with setTimeout(0), two in a
// row. Fake timers move a setTimeout(0) created while the clock runs to
// 1 ms later, so moving 0 ms is not enough. 10 ms is far below the
// interval, so no new fetch can start.
const queryNotificationDelayInMilliseconds = 10;

// A letter with only the field the polling needs.
type SampleLetter = { processing_status: string };

// A reply state with only the status fields (API_DESIGN §4.6).
type SampleReplyState = {
  preview: { generation_status: string } | null;
  draft: { generation_status: string } | null;
  chat: { messages: { processing_status: string }[] };
  versions: { email_delivery_status: string | null }[];
};

const sampleLetterQueryKey = ["sample-letter"];
const sampleReplyQueryKey = ["sample-reply"];

// A 404 is never retried (MEMORY D-142), so the query fails at once.
const sampleNotFoundError = new ApiError({
  status: 404,
  code: "not_found",
  title: "Not Found",
  detail: null,
  instance: null,
  fieldErrors: [],
});

// A new client for every test, so no cached data leaks between tests.
let queryClient: QueryClient;

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubEnv(
    "NEXT_PUBLIC_POLL_INTERVAL_MS",
    String(testPollingIntervalInMilliseconds),
  );
  queryClient = createQueryClient();
});

afterEach(() => {
  queryClient.clear();
  // Give the tab state back to the browser (jsdom: visible).
  focusManager.setFocused(undefined);
  vi.unstubAllEnvs();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

// Gives the test's query client to the hook.
function QueryClientTestWrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

// A fake query function: each call gives the next answer, and the last
// answer again after the list ends. An ApiError answer is thrown.
function createLetterQueryFunction(
  answers: readonly (SampleLetter | ApiError)[],
) {
  let callCount = 0;
  return vi.fn(async (): Promise<SampleLetter> => {
    const answer = answers[Math.min(callCount, answers.length - 1)];
    callCount += 1;
    if (answer instanceof ApiError) {
      throw answer;
    }
    return answer;
  });
}

// Shortcut for a letter answer with one status.
function createSampleLetter(processingStatus: string): SampleLetter {
  return { processing_status: processingStatus };
}

// Render the hook for a letter, as a letter screen would use it.
function renderLetterPollingHook(
  letterQueryFunction: () => Promise<SampleLetter>,
) {
  return renderHook(
    () =>
      usePollingQuery({
        queryKey: sampleLetterQueryKey,
        queryFn: letterQueryFunction,
        getBackgroundStatuses: (sampleLetter: SampleLetter) => [
          sampleLetter.processing_status,
        ],
      }),
    { wrapper: QueryClientTestWrapper },
  );
}

// Move the fake clock and let React and TanStack Query finish their work.
async function advancePollingClock(milliseconds: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(milliseconds);
  });
}

describe("getPollingIntervalInMilliseconds", () => {
  it("test_get_polling_interval_returns_value_when_value_is_valid", () => {
    expect(getPollingIntervalInMilliseconds()).toBe(4000);
  });

  it.each(["1000", "60000"])(
    "test_get_polling_interval_accepts_limit_when_value_is_%s",
    (limitValue) => {
      vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", limitValue);

      expect(getPollingIntervalInMilliseconds()).toBe(Number(limitValue));
    },
  );

  it.each([undefined, ""])(
    "test_get_polling_interval_throws_when_value_is_missing (%s)",
    (missingValue) => {
      vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", missingValue);

      expect(() => getPollingIntervalInMilliseconds()).toThrow(
        "NEXT_PUBLIC_POLL_INTERVAL_MS is not set.",
      );
    },
  );

  it.each(["999", "60001", "0", "abc", "3000.5", "-3000", "3e3", " 3000", "0x0FA0"])(
    "test_get_polling_interval_throws_when_value_is_invalid (%s)",
    (invalidValue) => {
      vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", invalidValue);

      expect(() => getPollingIntervalInMilliseconds()).toThrow(
        "NEXT_PUBLIC_POLL_INTERVAL_MS must be a whole number from 1000 to 60000.",
      );
    },
  );
});

describe("isBackgroundWorkActive", () => {
  it.each(["queued", "pending", "processing"])(
    "test_is_background_work_active_returns_true_when_status_is_%s",
    (activeStatus) => {
      expect(isBackgroundWorkActive([activeStatus])).toBe(true);
    },
  );

  it.each<BackgroundStatus>([
    "ready",
    "failed",
    "indexed",
    "expired",
    "sent",
    "locked",
    "some_new_status",
    "QUEUED",
    null,
    undefined,
  ])(
    "test_is_background_work_active_returns_false_when_status_is_%s",
    (finishedStatus) => {
      expect(isBackgroundWorkActive([finishedStatus])).toBe(false);
    },
  );

  it("test_is_background_work_active_returns_false_when_list_is_empty", () => {
    expect(isBackgroundWorkActive([])).toBe(false);
  });

  it("test_is_background_work_active_returns_true_when_one_of_many_is_active", () => {
    expect(isBackgroundWorkActive(["ready", null, "processing", "sent"])).toBe(
      true,
    );
  });
});

describe("usePollingQuery", () => {
  it("test_polling_waits_for_full_interval_when_status_is_active", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("queued"),
    ]);
    renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);
    expect(letterQueryFunction).toHaveBeenCalledTimes(1);

    // One millisecond before the interval: no new call yet.
    await advancePollingClock(3999);
    expect(letterQueryFunction).toHaveBeenCalledTimes(1);

    // The interval is reached: exactly one new call.
    await advancePollingClock(1);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
  });

  it("test_polling_stops_when_status_becomes_ready", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("queued"),
      createSampleLetter("processing"),
      createSampleLetter("ready"),
    ]);
    const { result } = renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);

    await advancePollingClock(testPollingIntervalInMilliseconds);
    await advancePollingClock(testPollingIntervalInMilliseconds);
    await advancePollingClock(queryNotificationDelayInMilliseconds);
    expect(letterQueryFunction).toHaveBeenCalledTimes(3);
    expect(result.current.data).toEqual(createSampleLetter("ready"));

    // Long after ready: no more calls.
    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(3);
  });

  it("test_polling_stops_when_status_becomes_failed", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("processing"),
      createSampleLetter("failed"),
    ]);
    renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);

    await advancePollingClock(testPollingIntervalInMilliseconds);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);

    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
  });

  it("test_polling_goes_on_while_pending_and_stops_when_indexed", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("pending"),
      createSampleLetter("indexed"),
    ]);
    renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);

    await advancePollingClock(testPollingIntervalInMilliseconds);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);

    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
  });

  it("test_polling_never_starts_when_status_is_unknown", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("some_new_status"),
    ]);
    renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);

    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(1);
  });

  it("test_polling_goes_on_while_any_nested_reply_status_is_active", async () => {
    const replyQueryFunction = vi
      .fn<() => Promise<SampleReplyState>>()
      // A chat answer is still running.
      .mockResolvedValueOnce({
        preview: { generation_status: "ready" },
        draft: null,
        chat: {
          messages: [
            { processing_status: "ready" },
            { processing_status: "processing" },
          ],
        },
        versions: [],
      })
      // The chat answer is done, but a version email is still queued.
      .mockResolvedValueOnce({
        preview: { generation_status: "ready" },
        draft: { generation_status: "ready" },
        chat: { messages: [{ processing_status: "ready" }] },
        versions: [{ email_delivery_status: "queued" }],
      })
      // Everything is done.
      .mockResolvedValue({
        preview: { generation_status: "ready" },
        draft: { generation_status: "ready" },
        chat: { messages: [{ processing_status: "ready" }] },
        versions: [{ email_delivery_status: "sent" }],
      });
    renderHook(
      () =>
        usePollingQuery({
          queryKey: sampleReplyQueryKey,
          queryFn: replyQueryFunction,
          getBackgroundStatuses: (sampleReplyState: SampleReplyState) => [
            sampleReplyState.preview?.generation_status,
            sampleReplyState.draft?.generation_status,
            ...sampleReplyState.chat.messages.map(
              (chatMessage) => chatMessage.processing_status,
            ),
            ...sampleReplyState.versions.map(
              (replyVersion) => replyVersion.email_delivery_status,
            ),
          ],
        }),
      { wrapper: QueryClientTestWrapper },
    );
    await advancePollingClock(0);

    await advancePollingClock(testPollingIntervalInMilliseconds);
    await advancePollingClock(testPollingIntervalInMilliseconds);
    expect(replyQueryFunction).toHaveBeenCalledTimes(3);

    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(replyQueryFunction).toHaveBeenCalledTimes(3);
  });

  it("test_polling_starts_again_when_cache_gets_active_status_after_failed", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("failed"),
    ]);
    renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);
    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(1);

    // A retry POST answered 202 with a queued letter; the feature puts it
    // into the cache.
    act(() => {
      queryClient.setQueryData(
        sampleLetterQueryKey,
        createSampleLetter("queued"),
      );
    });
    await advancePollingClock(testPollingIntervalInMilliseconds);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);

    // The fake answers "failed" again, so polling stops again.
    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
  });

  it("test_polling_pauses_when_tab_is_hidden_and_goes_on_when_shown", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("processing"),
    ]);
    renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);
    expect(letterQueryFunction).toHaveBeenCalledTimes(1);

    // Hidden tab: no calls, however long it stays hidden.
    act(() => {
      focusManager.setFocused(false);
    });
    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(1);

    // Shown again: one call at once, then polling goes on.
    act(() => {
      focusManager.setFocused(true);
    });
    await advancePollingClock(0);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
    await advancePollingClock(testPollingIntervalInMilliseconds);
    expect(letterQueryFunction).toHaveBeenCalledTimes(3);
  });

  it("test_polling_stops_when_fetch_fails", async () => {
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("queued"),
      sampleNotFoundError,
      createSampleLetter("queued"),
    ]);
    const { result } = renderLetterPollingHook(letterQueryFunction);
    await advancePollingClock(0);

    await advancePollingClock(testPollingIntervalInMilliseconds);
    await advancePollingClock(queryNotificationDelayInMilliseconds);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
    expect(result.current.error).toBe(sampleNotFoundError);

    // The old data is still "queued", but the error stops polling.
    await advancePollingClock(testPollingIntervalInMilliseconds * 3);
    expect(letterQueryFunction).toHaveBeenCalledTimes(2);
  });

  it("test_polling_hook_throws_and_never_fetches_when_interval_is_invalid", () => {
    vi.stubEnv("NEXT_PUBLIC_POLL_INTERVAL_MS", "abc");
    // React reports the render error on the console; keep the output clean.
    vi.spyOn(console, "error").mockImplementation(() => {});
    const letterQueryFunction = createLetterQueryFunction([
      createSampleLetter("queued"),
    ]);

    expect(() => renderLetterPollingHook(letterQueryFunction)).toThrow(
      "NEXT_PUBLIC_POLL_INTERVAL_MS must be a whole number from 1000 to 60000.",
    );
    expect(letterQueryFunction).not.toHaveBeenCalled();
  });

  it("test_polling_options_reject_own_interval_settings (checked by npx tsc --noEmit)", () => {
    type SampleLetterPollingOptions = UsePollingQueryOptions<
      SampleLetter,
      Error,
      SampleLetter,
      string[]
    >;

    expectTypeOf<SampleLetterPollingOptions>().not.toHaveProperty(
      "refetchInterval",
    );
    expectTypeOf<SampleLetterPollingOptions>().not.toHaveProperty(
      "refetchIntervalInBackground",
    );
  });
});
