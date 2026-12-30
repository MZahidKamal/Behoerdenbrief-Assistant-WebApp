/**
 * Unit tests for the query client setup in the browser.
 * The tests run in jsdom, where `window` exists, so getQueryClient
 * takes the browser path. The server path is tested in
 * query-client-server.test.ts.
 */
import { onlineManager, QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/client";
import { SessionUnavailableError } from "@/lib/fresh-access-token";
import {
  createQueryClient,
  getQueryClient,
  shouldRetryQuery,
} from "@/lib/query-client";

/** Build an ApiError with the given status and code. */
function createApiError(status: number, code: string): ApiError {
  return new ApiError({
    status,
    code,
    title: "Test error",
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

describe("createQueryClient", () => {
  it("test_create_query_client_returns_new_client_with_empty_cache_when_called", () => {
    // Act
    const queryClient = createQueryClient();

    // Assert
    expect(queryClient).toBeInstanceOf(QueryClient);
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });

  it("test_create_query_client_returns_different_clients_when_called_twice", () => {
    // Act
    const firstQueryClient = createQueryClient();
    const secondQueryClient = createQueryClient();

    // Assert
    expect(firstQueryClient).not.toBe(secondQueryClient);
  });

  it("test_create_query_client_uses_retry_rule_when_queries_fail", () => {
    // Act
    const queryClient = createQueryClient();

    // Assert
    expect(queryClient.getDefaultOptions().queries?.retry).toBe(
      shouldRetryQuery,
    );
  });

  it("test_create_query_client_fails_mutation_at_once_when_offline", async () => {
    // Arrange: the browser reports that it is offline.
    onlineManager.setOnline(false);
    try {
      const queryClient = createQueryClient();
      const mutation = queryClient.getMutationCache().build(queryClient, {
        mutationFn: async () => {
          throw createApiError(0, "network_error");
        },
      });

      // Act: a paused mutation would still wait after 50 ms.
      const mutationOutcome = await Promise.race([
        mutation.execute(undefined).then(
          () => "succeeded",
          () => "failed",
        ),
        new Promise<string>((resolve) => {
          setTimeout(() => resolve("still waiting"), 50);
        }),
      ]);

      // Assert
      expect(mutationOutcome).toBe("failed");
      expect(mutation.state.isPaused).toBe(false);
    } finally {
      onlineManager.setOnline(true);
    }
  });

  it("test_create_query_client_keeps_query_network_mode_default", () => {
    // Act
    const queryClient = createQueryClient();

    // Assert: only mutations change; queries keep the TanStack default.
    expect(queryClient.getDefaultOptions().queries?.networkMode).toBeUndefined();
  });
});

describe("shouldRetryQuery", () => {
  // It has waited for its whole time limit already (T-467).
  it("test_should_retry_query_returns_false_when_session_is_unavailable", () => {
    expect(shouldRetryQuery(0, new SessionUnavailableError())).toBe(false);
  });

  it.each([400, 401, 403, 404, 409, 422, 429, 499])(
    "test_should_retry_query_returns_false_when_api_error_status_is_%i",
    (status) => {
      // Act
      const shouldRetry = shouldRetryQuery(0, createApiError(status, "some_code"));

      // Assert
      expect(shouldRetry).toBe(false);
    },
  );

  it.each([
    ["server error", createApiError(500, "internal_error")],
    ["unavailable service", createApiError(503, "service_unavailable")],
    ["network error", createApiError(0, "network_error")],
    ["error that is not an ApiError", new Error("Some other problem.")],
  ])(
    "test_should_retry_query_retries_three_times_when_error_is_%s",
    (_caseName, error) => {
      // Act and Assert: retries after failures 0, 1 and 2, then stops.
      expect(shouldRetryQuery(0, error)).toBe(true);
      expect(shouldRetryQuery(2, error)).toBe(true);
      expect(shouldRetryQuery(3, error)).toBe(false);
    },
  );
});

describe("getQueryClient", () => {
  it("test_get_query_client_returns_same_client_when_called_twice_in_browser", () => {
    // Act
    const firstQueryClient = getQueryClient();
    const secondQueryClient = getQueryClient();

    // Assert
    expect(firstQueryClient).toBe(secondQueryClient);
  });
});
