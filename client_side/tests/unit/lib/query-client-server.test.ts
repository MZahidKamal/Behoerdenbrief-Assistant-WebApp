// @vitest-environment node
/**
 * Unit tests for the query client setup during a server render.
 * The first line runs this file in Node.js instead of jsdom. Node.js has
 * no `window`, like a server render of a Client Component, so
 * getQueryClient takes the server path (MEMORY D-141).
 */
import { describe, expect, it } from "vitest";

import { getQueryClient } from "@/lib/query-client";

describe("getQueryClient on the server", () => {
  it("test_get_query_client_returns_different_clients_when_called_twice_on_server", () => {
    // Act
    const firstQueryClient = getQueryClient();
    const secondQueryClient = getQueryClient();

    // Assert
    expect(firstQueryClient).not.toBe(secondQueryClient);
  });

  it("test_get_query_client_keeps_cached_data_apart_when_called_twice_on_server", () => {
    // Arrange
    const firstRequestQueryClient = getQueryClient();
    firstRequestQueryClient.setQueryData(["sample-letter"], { text: "Sample" });

    // Act
    const secondRequestQueryClient = getQueryClient();

    // Assert
    expect(secondRequestQueryClient.getQueryData(["sample-letter"])).toBeUndefined();
  });
});
