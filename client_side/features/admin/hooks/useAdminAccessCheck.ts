/**
 * Hook that checks admin access with the first admin request (SCREENS S-16,
 * MEMORY D-293): `GET /api/v1/admin/authorities` (API_DESIGN §5.2). The API
 * answers `403 forbidden`, `403 mfa_required` or `403 admin_session_expired`
 * when the account may not use the admin area (API_DESIGN §2.2).
 */
import { useQuery, type QueryClient } from "@tanstack/react-query";

import { isAdminAccessRefused } from "@/features/admin/admin-route-guard";
import { requestApi } from "@/lib/api";
import type { components } from "@/lib/api/schema";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** The answer of `GET /api/v1/admin/authorities` (generated type). */
export type AdminAuthorityList =
  components["schemas"]["AdminAuthorityListResponse"];

/**
 * The query key of `GET /api/v1/admin/authorities`; it never holds the token
 * (MEMORY D-146). The authorities page (T-119) reads the same query.
 */
export const adminAuthorityListQueryKey = ["admin", "authorities"] as const;

/**
 * Ask the API for the authority list.
 *
 * @param accessToken - The access token of the admin.
 * @param signal - The signal to cancel the request.
 * @returns The authority list.
 */
export function requestAdminAuthorityList(
  accessToken: string | undefined,
  signal?: AbortSignal,
): Promise<AdminAuthorityList> {
  return requestApi("/api/v1/admin/authorities", {
    method: "GET",
    accessToken,
    signal,
  });
}

/**
 * Remove the earlier authority list after the API refused the access. The
 * cache keeps an old answer when a reload fails, and a later 503 would then
 * open the admin page again (MEMORY D-327).
 *
 * @param queryClient - The query client of the page.
 */
export function forgetEarlierAuthorityList(queryClient: QueryClient): void {
  const authorityListCacheEntry = queryClient
    .getQueryCache()
    .find({ queryKey: adminAuthorityListQueryKey, exact: true });
  authorityListCacheEntry?.setState({
    data: undefined,
    dataUpdatedAt: 0,
    // A failed check keeps its error, so the guard can show it.
    status:
      authorityListCacheEntry.state.status === "error" ? "error" : "pending",
  });
}

/**
 * Give the query of the admin access check. It runs only for a logged-in
 * admin, so a user never sends an admin request. After a refusal (401 or
 * 403) its data is gone; after any other error the last list stays.
 *
 * @param isAdmin - True when `GET /api/v1/me` gives the role `admin`.
 * @param refetchOnMount - False for a second reader of the same query (the
 *   authorities page), so showing the page does not load the list again.
 * @returns The TanStack Query result; its data is the authority list.
 */
export function useAdminAccessCheck(isAdmin: boolean, refetchOnMount = true) {
  const { status, getAccessToken } = useAuthSession();
  return useQuery({
    refetchOnMount,
    queryKey: adminAuthorityListQueryKey,
    queryFn: async ({ client, signal }) => {
      try {
        return await requestAdminAuthorityList(await getAccessToken(), signal);
      } catch (error) {
        if (isAdminAccessRefused(error)) {
          forgetEarlierAuthorityList(client);
        }
        throw error;
      }
    },
    enabled: status === "authenticated" && isAdmin,
  });
}
