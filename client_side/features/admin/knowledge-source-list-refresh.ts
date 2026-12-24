/**
 * Keeps the cached lists current after a knowledge source changed (SCREENS
 * S-18; MEMORY D-326): the source list, and the authority list, which shows
 * how many sources each authority has.
 */
import type { QueryClient } from "@tanstack/react-query";

import { recheckAdminAccessAfterRefusal } from "@/features/admin/admin-authority-list-refresh";
import {
  adminAuthorityListQueryKey,
  requestAdminAuthorityList,
  type AdminAuthorityList,
} from "@/features/admin/hooks/useAdminAccessCheck";
import { ApiError } from "@/lib/api/client";

/** The start of the query key of every page of the source list. */
export const knowledgeSourceListQueryKey = [
  "admin",
  "knowledge-sources",
  "list",
] as const;

/**
 * Load the authority list again without touching the state of its query.
 * AdminRouteGuard reads that query as the access check: a normal reload that
 * fails (for example with a 503) would take the whole page away. So the new
 * list goes into the cache only when it came; the old one stays otherwise.
 *
 * @param queryClient - The query client of the page.
 * @param getAccessToken - Gives the access token of the admin.
 */
async function reloadAuthorityListQuietly(
  queryClient: QueryClient,
  getAccessToken: () => Promise<string | undefined>,
): Promise<void> {
  try {
    const authorityList = await requestAdminAuthorityList(
      await getAccessToken(),
    );
    // After a logout the cache is empty and must stay empty.
    queryClient.setQueryData<AdminAuthorityList>(
      adminAuthorityListQueryKey,
      (knownList) => (knownList === undefined ? undefined : authorityList),
    );
  } catch (error) {
    recheckAdminAccessAfterRefusal(queryClient, error);
  }
}

/**
 * Load the source list and the authority list again.
 *
 * @param queryClient - The query client of the page.
 * @param getAccessToken - Gives the access token of the admin.
 * @returns A promise that ends when the source list is loaded; it does not
 *   wait for the authority list.
 */
export function refreshKnowledgeSourceLists(
  queryClient: QueryClient,
  getAccessToken: () => Promise<string | undefined>,
): Promise<void> {
  void reloadAuthorityListQuietly(queryClient, getAccessToken);
  return queryClient.invalidateQueries({
    queryKey: knowledgeSourceListQueryKey,
  });
}

/**
 * Do what an error of a request about one source needs, besides showing it:
 * a 403 checks the admin access again, and a 404 (the source is gone) loads
 * the lists again.
 *
 * @param queryClient - The query client of the page.
 * @param getAccessToken - Gives the access token of the admin.
 * @param error - The error of the request.
 */
export function reactToKnowledgeSourceError(
  queryClient: QueryClient,
  getAccessToken: () => Promise<string | undefined>,
  error: unknown,
): void {
  recheckAdminAccessAfterRefusal(queryClient, error);
  if (error instanceof ApiError && error.status === 404) {
    void refreshKnowledgeSourceLists(queryClient, getAccessToken);
  }
}
