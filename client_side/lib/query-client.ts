/**
 * TanStack Query setup: creates the query client that holds the cache of
 * API data in the browser (ARCHITECTURE §6, MEMORY D-141, D-142).
 */
import { QueryClient } from "@tanstack/react-query";

import { ApiError } from "@/lib/api/client";
import { SessionUnavailableError } from "@/lib/fresh-access-token";

// How often a failed query is tried again; the TanStack Query default.
const maximumQueryRetryCount = 3;

// The one query client of the browser. It is created on first use and
// then kept for the whole visit, so the cache survives page changes.
let browserQueryClient: QueryClient | undefined;

/**
 * Decide if a failed query is tried again.
 * A 4xx error (for example 401, 404, 422 or 429) does not change on a
 * retry, so it is never retried. A session that could not be refreshed has
 * already waited for its whole time limit, so its error shows at once. Other
 * errors, such as 5xx or a network error, get up to 3 retries.
 *
 * @param failureCount - How often the query has failed so far.
 * @param error - The error of the last try.
 * @returns True when the query should run again.
 */
export function shouldRetryQuery(failureCount: number, error: Error): boolean {
  if (error instanceof SessionUnavailableError) {
    return false;
  }
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
    return false;
  }
  return failureCount < maximumQueryRetryCount;
}

/**
 * Create a new query client with the app's settings.
 * Queries are not retried for 4xx errors (MEMORY D-142). Mutations also
 * run while the browser is offline, so they fail at once instead of
 * waiting. The other TanStack Query defaults are kept. Polling is set per
 * query by `usePollingQuery` (MEMORY D-147), not here.
 *
 * @returns A new query client with an empty cache.
 */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: shouldRetryQuery,
      },
      mutations: {
        // Offline, a mutation fails at once with `network_error`, so the
        // form shows its error alert. The default `online` would pause it
        // and send it later by itself, after the user has moved on.
        networkMode: "always",
      },
    },
  });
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
