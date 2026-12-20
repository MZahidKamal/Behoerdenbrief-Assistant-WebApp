/**
 * Hook that adds an authority with `POST /api/v1/admin/authorities`
 * (SCREENS S-17; API_DESIGN §5.2).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  recheckAdminAccessAfterRefusal,
  refreshAdminAuthorityList,
} from "@/features/admin/admin-authority-list-refresh";
import type {
  AdminAuthority,
  AuthorityCreateRequest,
} from "@/features/admin/authority-types";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/**
 * Give a mutation that adds an authority. It ends after the authority list
 * is loaded again, so the page shows the new row when the save is done.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when the
 *   API refused the new authority.
 */
export function useCreateAuthority() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();

  return useMutation({
    mutationFn: async (
      authorityCreateRequest: AuthorityCreateRequest,
    ): Promise<AdminAuthority> =>
      requestApi("/api/v1/admin/authorities", {
        method: "POST",
        accessToken: await getAccessToken(),
        body: authorityCreateRequest,
      }),
    onSuccess: () => refreshAdminAuthorityList(queryClient),
    onError: (error) => {
      recheckAdminAccessAfterRefusal(queryClient, error);
    },
  });
}
