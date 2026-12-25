/**
 * Hook that changes the own account with `PATCH /api/v1/me`: the address
 * of a new account (SCREENS S-08) and the personal data on the profile
 * page (SCREENS S-13; API_DESIGN §4.3).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { markProfileCompletion } from "@/features/users/profile-completion-mark";
import { requestApi } from "@/lib/api";
import type { components } from "@/lib/api/schema";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** The request body of `PATCH /api/v1/me` (generated type). */
export type OwnAccountChangeRequest =
  components["schemas"]["OwnAccountChangeRequest"];

/**
 * Give a mutation that sends a change of the own account and puts the
 * answer into the cache of `GET /api/v1/me`.
 *
 * After a profile completion the answer shows the account as `active`,
 * so UserRouteGuard leads the user from `/complete-profile` to
 * `/dashboard`; the form itself never navigates (MEMORY D-237). The cache
 * is written here and not in a callback of `mutate`, because that form is
 * gone when the guard leads on.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when
 *   the API refused the change.
 */
export function useChangeOwnAccount() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();

  return useMutation({
    // A running `GET /me` started before the save could end later with
    // the old account and overwrite the saved one, so it is stopped.
    onMutate: async () => {
      await queryClient.cancelQueries({ queryKey: ownAccountQueryKey });
    },
    mutationFn: async (
      ownAccountChangeRequest: OwnAccountChangeRequest,
    ): Promise<OwnAccount> =>
      requestApi("/api/v1/me", {
        method: "PATCH",
        accessToken: await getAccessToken(),
        body: ownAccountChangeRequest,
      }),
    onSuccess: (ownAccount) => {
      // The home page tells the user that the profile is complete; the
      // mark compares with the account from before the save.
      markProfileCompletion(queryClient, ownAccount);
      queryClient.setQueryData(ownAccountQueryKey, ownAccount);
    },
  });
}
