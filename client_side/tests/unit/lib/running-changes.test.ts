/**
 * Unit tests for the running changes of the user (SCREENS §2.3, T-464). The
 * mutation cache is the real one; the clock is a fake.
 */
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  changeWaitLimitInMilliseconds,
  hasRunningChange,
  noChangeMeta,
  trackUpload,
  uploadWaitLimitInMilliseconds,
  waitForRunningChanges,
} from "@/lib/running-changes";

const queryClient = new QueryClient();
const mutationCache = queryClient.getMutationCache();

/** Start a mutation that the test ends. */
function startMutation(meta?: Record<string, unknown>) {
  const end = Promise.withResolvers<void>();
  mutationCache
    .build(queryClient, { mutationFn: () => end.promise, meta })
    .execute(undefined)
    .catch(() => undefined);
  return end;
}

/** Start an upload that the test ends. */
function startUpload() {
  const upload = Promise.withResolvers<boolean>();
  void trackUpload(upload.promise);
  return upload;
}

/** Wait for the changes, and remember the answer. */
function watchWaiting() {
  const watched: { areUploadsSaved: boolean | "waiting" } = {
    areUploadsSaved: "waiting",
  };
  void waitForRunningChanges(mutationCache).then((areUploadsSaved) => {
    watched.areUploadsSaved = areUploadsSaved;
  });
  return watched;
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  mutationCache.clear();
  vi.useRealTimers();
});

describe("hasRunningChange", () => {
  it("test_mutation_counts_only_while_it_runs", async () => {
    expect(hasRunningChange(mutationCache)).toBe(false);
    const mutation = startMutation();
    expect(hasRunningChange(mutationCache)).toBe(true);

    mutation.resolve();
    await vi.advanceTimersByTimeAsync(0);

    expect(hasRunningChange(mutationCache)).toBe(false);
  });

  it("test_mutation_that_changes_nothing_does_not_count", () => {
    startMutation(noChangeMeta);

    expect(hasRunningChange(mutationCache)).toBe(false);
  });

  it("test_upload_counts_until_it_ends", async () => {
    const upload = startUpload();
    expect(hasRunningChange(mutationCache)).toBe(true);

    upload.resolve(true);
    await vi.advanceTimersByTimeAsync(0);

    expect(hasRunningChange(mutationCache)).toBe(false);
  });
});

describe("waitForRunningChanges", () => {
  it("test_nothing_running_ends_the_waiting_at_once", async () => {
    const waiting = watchWaiting();
    await vi.advanceTimersByTimeAsync(0);

    expect(waiting.areUploadsSaved).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("test_waiting_ends_with_the_last_mutation", async () => {
    const mutations = [startMutation(), startMutation()];
    const waiting = watchWaiting();

    mutations[0].resolve();
    await vi.advanceTimersByTimeAsync(100);
    expect(waiting.areUploadsSaved).toBe("waiting");
    mutations[1].reject(new Error("Invented failure"));
    await vi.advanceTimersByTimeAsync(0);

    expect(waiting.areUploadsSaved).toBe(true);
  });

  it("test_waiting_for_a_mutation_has_a_limit", async () => {
    startMutation();
    const waiting = watchWaiting();

    await vi.advanceTimersByTimeAsync(changeWaitLimitInMilliseconds - 1);
    expect(waiting.areUploadsSaved).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1);

    expect(waiting.areUploadsSaved).toBe(true);
    expect(hasRunningChange(mutationCache)).toBe(true);
  });

  it.each([true, false])(
    "test_upload_that_starts_meanwhile_gives_its_end_%s",
    async (hasArrived) => {
      const mutation = startMutation();
      const waiting = watchWaiting();
      const upload = startUpload();
      mutation.resolve();
      await vi.advanceTimersByTimeAsync(changeWaitLimitInMilliseconds);
      expect(waiting.areUploadsSaved).toBe("waiting");

      upload.resolve(hasArrived);
      await vi.advanceTimersByTimeAsync(0);

      expect(waiting.areUploadsSaved).toBe(hasArrived);
    },
  );

  it("test_upload_that_failed_during_the_waiting_is_not_forgotten", async () => {
    const mutation = startMutation();
    const upload = startUpload();
    const waiting = watchWaiting();

    upload.resolve(false);
    await vi.advanceTimersByTimeAsync(100);
    mutation.resolve();
    await vi.advanceTimersByTimeAsync(0);

    expect(waiting.areUploadsSaved).toBe(false);
  });

  it("test_upload_without_an_end_has_a_limit_too", async () => {
    const upload = startUpload();
    const waiting = watchWaiting();

    await vi.advanceTimersByTimeAsync(uploadWaitLimitInMilliseconds - 1);
    expect(waiting.areUploadsSaved).toBe("waiting");
    await vi.advanceTimersByTimeAsync(1);

    expect(waiting.areUploadsSaved).toBe(false);
    upload.resolve(false);
  });
});
