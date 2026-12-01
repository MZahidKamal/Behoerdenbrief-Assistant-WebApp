/**
 * TanStack Query setup: creates the query client that holds the cache of
 * API data in the browser (ARCHITECTURE §6, MEMORY D-141).
 */
import { QueryClient } from "@tanstack/react-query";

// The one query client of the browser. It is created on first use and
// then kept for the whole visit, so the cache survives page changes.
let browserQueryClient: QueryClient | undefined;

/**
 * Create a new query client with the app's settings.
 * The TanStack Query defaults are kept for now. T-052 adds "no retry for
 * 4xx errors" and T-057 adds polling (MEMORY D-141).
 *
 * @returns A new query client with an empty cache.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient();
}

/**
 * Get the query client for the current render.
 * On the server, every call gives a new client, so two requests never
 * share cached data. In the browser, every call gives the same client.
 * The cache can hold personal data, so logout must empty it with
 * `queryClient.clear()` (T-056).
 *
 * @returns The query client to use.
 */
export function getQueryClient(): QueryClient {
  // Server render: there is no window. A new client keeps each
  // request apart, so one user's data never reaches another user.
  if (typeof window === "undefined") {
    return createQueryClient();
  }

  // Browser: create the client once, then reuse it.
  browserQueryClient ??= createQueryClient();
  return browserQueryClient;
}
