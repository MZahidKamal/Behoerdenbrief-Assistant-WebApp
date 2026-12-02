/**
 * Polling of background work: a query that loads a resource again and
 * again while its work still runs, and stops when the work is done
 * (API_DESIGN §1.7, ARCHITECTURE §6, §7.9, MEMORY D-147).
 */
import {
  useQuery,
  type DefaultError,
  type QueryKey,
  type UseQueryOptions,
  type UseQueryResult,
} from "@tanstack/react-query";

// The allowed polling interval in milliseconds. The lower limit stops a
// wrong value from flooding the API; the upper limit keeps screens fresh.
const minimumPollingIntervalInMilliseconds = 1000;
const maximumPollingIntervalInMilliseconds = 60000;

// Statuses of work that still runs (ARCHITECTURE §7.9, DATA_MODEL).
// Every other value, also an unknown one, means "done", so a new status
// can never make the app poll forever.
const activeBackgroundStatuses: ReadonlySet<string> = new Set([
  "queued",
  "pending",
  "processing",
]);

// Only digits: no sign, no decimal point, no spaces, no exponent.
const wholeNumberPattern = /^\d+$/;

/** One status value from API data; `null` or `undefined` when there is none. */
export type BackgroundStatus = string | null | undefined;

/**
 * Read the polling interval from `NEXT_PUBLIC_POLL_INTERVAL_MS`.
 *
 * @returns The interval in milliseconds, from 1000 to 60000.
 * @throws Error when the value is missing, not a whole number, or out of range.
 */
export function getPollingIntervalInMilliseconds(): number {
  // Written out in full, so Next.js puts the value into the browser code.
  const pollingIntervalText = process.env.NEXT_PUBLIC_POLL_INTERVAL_MS;
  if (!pollingIntervalText) {
    throw new Error("NEXT_PUBLIC_POLL_INTERVAL_MS is not set.");
  }

  // Check the text first, so values like "3e3" or " 3000" are refused.
  const pollingIntervalInMilliseconds = Number(pollingIntervalText);
  if (
    !wholeNumberPattern.test(pollingIntervalText) ||
    pollingIntervalInMilliseconds < minimumPollingIntervalInMilliseconds ||
    pollingIntervalInMilliseconds > maximumPollingIntervalInMilliseconds
  ) {
    throw new Error(
      `NEXT_PUBLIC_POLL_INTERVAL_MS must be a whole number from ${minimumPollingIntervalInMilliseconds} to ${maximumPollingIntervalInMilliseconds}.`,
    );
  }
  return pollingIntervalInMilliseconds;
}

/**
 * Check if any background work of one resource still runs.
 *
 * @param backgroundStatuses - All status values of the resource, for
 *   example every status of a reply state.
 * @returns True when at least one status is `queued`, `pending` or `processing`.
 */
export function isBackgroundWorkActive(
  backgroundStatuses: readonly BackgroundStatus[],
): boolean {
  return backgroundStatuses.some(
    (backgroundStatus) =>
      typeof backgroundStatus === "string" &&
      activeBackgroundStatuses.has(backgroundStatus),
  );
}

/**
 * Options of `usePollingQuery`: the normal query options without
 * `refetchInterval` and `refetchIntervalInBackground` (the hook sets
 * them), plus `getBackgroundStatuses`.
 */
export type UsePollingQueryOptions<
  TQueryFnData,
  TError,
  TData,
  TQueryKey extends QueryKey,
> = Omit<
  UseQueryOptions<TQueryFnData, TError, TData, TQueryKey>,
  "refetchInterval" | "refetchIntervalInBackground"
> & {
  /**
   * List every status of the loaded data. Polling goes on while any of
   * them is `queued`, `pending` or `processing`.
   */
  getBackgroundStatuses: (
    queryData: TQueryFnData,
  ) => readonly BackgroundStatus[];
};

/**
 * Load a resource with TanStack Query and load it again every
 * `NEXT_PUBLIC_POLL_INTERVAL_MS` while its background work runs.
 * Polling stops when no status is active, after a failed fetch, and
 * while the tab is hidden. It starts again by itself when new data has
 * an active status again, for example after a retry `POST` put its
 * `202` answer into the cache.
 *
 * @param pollingQueryOptions - Query options plus `getBackgroundStatuses`.
 * @returns The normal `useQuery` result.
 * @throws Error when `NEXT_PUBLIC_POLL_INTERVAL_MS` is missing or invalid.
 */
export function usePollingQuery<
  TQueryFnData = unknown,
  TError = DefaultError,
  TData = TQueryFnData,
  TQueryKey extends QueryKey = QueryKey,
>(
  pollingQueryOptions: UsePollingQueryOptions<
    TQueryFnData,
    TError,
    TData,
    TQueryKey
  >,
): UseQueryResult<TData, TError> {
  const { getBackgroundStatuses, ...queryOptions } = pollingQueryOptions;

  // Read on every render, so a wrong value fails at once on the screen
  // that polls, and not later inside a timer.
  const pollingIntervalInMilliseconds = getPollingIntervalInMilliseconds();

  return useQuery({
    ...queryOptions,
    // TanStack Query asks again after every fetch and every cache change.
    refetchInterval: (query) => {
      // A failed fetch (after the retries of D-142) stops polling; the
      // next successful fetch starts it again.
      if (query.state.status === "error") {
        return false;
      }
      // No data yet: the first fetch is still running.
      const queryData = query.state.data;
      if (queryData === undefined) {
        return false;
      }
      return isBackgroundWorkActive(getBackgroundStatuses(queryData))
        ? pollingIntervalInMilliseconds
        : false;
    },
    // A hidden tab does not poll; showing it again fetches once
    // (refetchOnWindowFocus) and polling goes on.
    refetchIntervalInBackground: false,
  });
}
