/**
 * Hook for an error alert whose "Try again" button stays in the page while
 * the request runs again (MEMORY D-322). TanStack Query drops the error as
 * soon as the request starts, and the button would vanish with it.
 */
import type { UseQueryResult } from "@tanstack/react-query";
import { useState } from "react";

/** What an error alert with a "Try again" button needs. */
export type QueryErrorWithRetry = {
  /** The error to show; while the request runs again, the last one. */
  error: Error | null;
  /** True while the request runs. */
  isRequestRunning: boolean;
  /** Grows with each error, as the key of an element that is read again. */
  errorCount: number;
  /** Start the request again. */
  retry: () => void;
};

/**
 * Give the error of a query, and keep the last one while the request runs
 * again. A success drops it, so an old error never comes back later.
 *
 * @param query - The result of `useQuery`.
 * @returns The error, the state of the request and the retry function.
 */
export function useQueryErrorWithRetry(
  query: UseQueryResult<unknown>,
): QueryErrorWithRetry {
  // Set during render (React's pattern for storing information from
  // earlier renders).
  const [lastError, setLastError] = useState(query.error);
  if (query.error !== null && query.error !== lastError) {
    setLastError(query.error);
  } else if (query.isSuccess && lastError !== null) {
    setLastError(null);
  }

  const isRequestRunning = query.fetchStatus !== "idle";
  return {
    error: query.error ?? (isRequestRunning ? lastError : null),
    isRequestRunning,
    errorCount: query.errorUpdateCount,
    retry: () => void query.refetch(),
  };
}
