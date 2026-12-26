/**
 * Unit tests for the requests of a new letter (T-239; API_DESIGN §4.5). The
 * query client is real, the two ways to send a request are fakes.
 */
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { subscriptionOverviewQueryKey } from "@/features/billing/hooks/useSubscriptionOverview";
import { createLetterConnection } from "@/features/letters/letter-connection";
import { letterHistoryQueryKey } from "@/features/letters/letter-history";
import type { LetterConnection } from "@/features/letters/letter-upload-store";
import { buildApiError } from "@/tests/support/api-error";

const { requestApiMock, uploadToApiMock } = vi.hoisted(() => ({
  requestApiMock: vi.fn(),
  uploadToApiMock: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  requestApi: requestApiMock,
  uploadToApi: uploadToApiMock,
}));

const uploadedLetter = { id: "letter-1", transaction_number: "V-1" };
let queryClient: QueryClient;
let connection: LetterConnection;

beforeEach(() => {
  requestApiMock.mockReset().mockResolvedValue({ items: [uploadedLetter] });
  uploadToApiMock.mockReset().mockResolvedValue({ transaction_number: "V-2" });
  queryClient = new QueryClient();
  connection = createLetterConnection(queryClient, async () => "test-token");
});

afterEach(() => {
  vi.restoreAllMocks();
  queryClient.clear();
});

/** Send two files with the connection. */
function uploadTwoFiles() {
  const files = [new Blob(["a"]), new Blob(["b"])];
  return connection.uploadFiles(files, "key-1", {
    signal: new AbortController().signal,
    onProgress: () => undefined,
    onBodySent: () => undefined,
  });
}

describe("looking for the letter of an upload", () => {
  it("test_each_look_asks_the_server_again_for_one_letter", async () => {
    expect(await connection.findUploadedLetter("key-1")).toBe(uploadedLetter);
    requestApiMock.mockResolvedValue({ items: [] });
    expect(await connection.findUploadedLetter("key-1")).toBeNull();

    expect(requestApiMock).toHaveBeenCalledTimes(2);
    expect(requestApiMock).toHaveBeenCalledWith(
      "/api/v1/letters",
      expect.objectContaining({
        method: "GET",
        queryParameters: { page: 1, page_size: 1, upload_key: "key-1" },
        accessToken: "test-token",
      }),
    );
  });

  it("test_failed_look_is_not_repeated_and_the_query_cache_sees_it", async () => {
    // ExpiredSessionHandler listens to this cache.
    const error = buildApiError(401, "token_expired");
    requestApiMock.mockRejectedValue(error);
    const seenErrors: unknown[] = [];
    queryClient.getQueryCache().subscribe(({ query }) => {
      seenErrors.push(query.state.error);
    });

    await expect(connection.findUploadedLetter("key-1")).rejects.toBe(error);

    expect(requestApiMock).toHaveBeenCalledTimes(1);
    expect(seenErrors).toContain(error);
  });

  it("test_look_over_the_time_limit_is_a_network_error", async () => {
    const timeLimit = new AbortController();
    const timeoutSpy = vi
      .spyOn(AbortSignal, "timeout")
      .mockReturnValue(timeLimit.signal);
    requestApiMock.mockImplementation(async (_path, { signal }) => {
      timeLimit.abort();
      throw signal.reason;
    });

    await expect(connection.findUploadedLetter("key-1")).rejects.toMatchObject({
      status: 0,
      code: "network_error",
    });
    expect(timeoutSpy).toHaveBeenCalledWith(15_000);
  });
});

describe("sending the files", () => {
  it("test_upload_goes_out_once_with_the_token_and_all_files", async () => {
    expect(await uploadTwoFiles()).toEqual({ transaction_number: "V-2" });

    expect(uploadToApiMock).toHaveBeenCalledTimes(1);
    const [path, options] = uploadToApiMock.mock.calls[0];
    expect(path).toBe("/api/v1/letters");
    expect(options.accessToken).toBe("test-token");
    expect(options.idempotencyKey).toBe("key-1");
    expect(options.multipartBody.pages).toHaveLength(2);
  });

  it("test_failed_upload_is_not_repeated_and_the_cache_sees_it", async () => {
    const error = buildApiError(401, "token_expired");
    uploadToApiMock.mockRejectedValue(error);
    const seenErrors: unknown[] = [];
    queryClient.getMutationCache().subscribe(({ mutation }) => {
      seenErrors.push(mutation?.state.error);
    });

    await expect(uploadTwoFiles()).rejects.toBe(error);

    expect(uploadToApiMock).toHaveBeenCalledTimes(1);
    expect(seenErrors).toContain(error);
  });

  it("test_upload_is_not_kept_in_the_cache", async () => {
    await uploadTwoFiles();

    await vi.waitFor(() => {
      expect(queryClient.getMutationCache().getAll()).toEqual([]);
    });
  });

  it("test_arrived_letter_loads_the_usage_and_the_history_again", () => {
    // Also a page of the history that is not open now.
    const queryKeys = [
      subscriptionOverviewQueryKey,
      [...letterHistoryQueryKey, 1],
      [...letterHistoryQueryKey, 2],
    ];
    queryKeys.forEach((queryKey) => queryClient.setQueryData(queryKey, {}));

    connection.onArrived();

    expect(
      queryKeys.map(
        (queryKey) => queryClient.getQueryState(queryKey)?.isInvalidated,
      ),
    ).toEqual([true, true, true]);
  });
});
