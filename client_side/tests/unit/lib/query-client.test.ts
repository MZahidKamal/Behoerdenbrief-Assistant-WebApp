/**
 * Unit tests for the query client setup in the browser.
 * The tests run in jsdom, where `window` exists, so getQueryClient
 * takes the browser path. The server path is tested in
 * query-client-server.test.ts.
 */
import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";

import { createQueryClient, getQueryClient } from "@/lib/query-client";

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
