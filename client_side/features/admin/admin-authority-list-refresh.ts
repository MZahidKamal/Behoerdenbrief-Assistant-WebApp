/**
 * Keeps the cached admin authority list current after a change (SCREENS
 * S-17; MEMORY D-293): the server sorts the list, so the page loads it again
 * instead of sorting on its own (the Python `casefold()` of API_DESIGN §5.2
 * has no exact twin in the browser).
 */
import type { QueryClient } from "@tanstack/react-query";

import {
  adminAuthorityListQueryKey,
  forgetEarlierAuthorityList,
} from "@/features/admin/hooks/useAdminAccessCheck";
import { ApiError } from "@/lib/api/client";

/**
 * Load the admin authority list again.
 *
 * @param queryClient - The query client of the page.
 * @returns A promise that ends when the new list is in the cache.
 */
export function refreshAdminAuthorityList(
  queryClient: QueryClient,
): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: adminAuthorityListQueryKey });
}

/**
 * Check the admin access again after a save was refused with a 403. The
 * list request is the admin access check, so the guard of the admin pages
 * shows the 2FA page, "Log in again" or the dashboard for the new answer
 * (MEMORY D-293, D-300). When this check fails too, for example with a 503,
 * the page closes: the list from before the refusal proves nothing any more
 * (MEMORY D-327).
 *
 * @param queryClient - The query client of the page.
 * @param error - The error of the failed save.
 */
export function recheckAdminAccessAfterRefusal(
  queryClient: QueryClient,
  error: unknown,
): void {
  if (!(error instanceof ApiError) || error.status !== 403) {
    return;
  }
  void refreshAdminAuthorityList(queryClient).then(() => {
    const checkState = queryClient.getQueryState(adminAuthorityListQueryKey);
    if (checkState?.status === "error") {
      forgetEarlierAuthorityList(queryClient);
    }
  });
}
