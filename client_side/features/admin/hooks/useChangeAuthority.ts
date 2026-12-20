/**
 * Hook that changes an authority with
 * `PATCH /api/v1/admin/authorities/{authority_id}`: the name, the
 * description, the other names, and activate or deactivate (SCREENS S-17;
 * API_DESIGN §5.2).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  recheckAdminAccessAfterRefusal,
  refreshAdminAuthorityList,
} from "@/features/admin/admin-authority-list-refresh";
import type {
  AdminAuthority,
  AuthorityChangeRequest,
} from "@/features/admin/authority-types";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** What one change of an authority needs. */
export type AuthorityChange = {
  /** The id of the authority to change. */
  authorityId: string;
  /** Only the fields to change. */
  changes: AuthorityChangeRequest;
};

/**
 * Give a mutation that changes one authority. It ends after the authority
 * list is loaded again, so the page shows the new values when the save is
 * done.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when the
 *   API refused the change; `variables` tells which authority is saving.
 */
export function useChangeAuthority() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();

  return useMutation({
    mutationFn: async ({
      authorityId,
      changes,
    }: AuthorityChange): Promise<AdminAuthority> =>
      requestApi("/api/v1/admin/authorities/{authority_id}", {
        method: "PATCH",
        accessToken: await getAccessToken(),
        pathParameters: { authority_id: authorityId },
        body: changes,
      }),
    onSuccess: () => refreshAdminAuthorityList(queryClient),
    onError: (error) => {
      recheckAdminAccessAfterRefusal(queryClient, error);
    },
  });
}
