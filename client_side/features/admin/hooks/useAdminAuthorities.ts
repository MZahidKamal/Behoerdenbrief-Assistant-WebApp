/**
 * Hook that reads the admin authority list (SCREENS S-17). It is the same
 * query as the admin access check of AdminRouteGuard (MEMORY D-293), so the
 * page shows the list the guard already loaded without a second request,
 * and a reload of the list after a change also checks the admin access
 * again.
 */
import { useAdminAccessCheck } from "@/features/admin/hooks/useAdminAccessCheck";

/**
 * Give the query of `GET /api/v1/admin/authorities`. The page shows only
 * after the guard knows the account is an admin, so the query is on.
 *
 * @returns The TanStack Query result; its data is the authority list.
 */
export function useAdminAuthorities() {
  return useAdminAccessCheck(true, false);
}
