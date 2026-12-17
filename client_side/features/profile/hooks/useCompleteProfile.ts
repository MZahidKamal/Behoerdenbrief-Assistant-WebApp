/**
 * Hook that saves the address of a new account with `PATCH /api/v1/me`
 * (API_DESIGN §4.3; SCREENS S-08).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import type { ProfileCompletionRequest } from "@/features/profile/profile-completion-form-schema";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/**
 * Give a mutation that sends the address and puts the answer into the
 * cache of `GET /api/v1/me`.
 *
 * The answer shows the account as `active`, so UserRouteGuard leads the
 * user from `/complete-profile` to `/dashboard`; the form itself never
 * navigates (MEMORY D-237). The cache is written here and not in a
 * callback of `mutate`, because the form is gone when the guard leads on.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when
 *   the API refused the address.
 */
export function useCompleteProfile() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();

  return useMutation({
    // A running `GET /me` started before the save could end later with
    // the old account and overwrite the saved one, so it is stopped.
    onMutate: async () => {
      await queryClient.cancelQueries({ queryKey: ownAccountQueryKey });
    },
    mutationFn: async (
      profileCompletionRequest: ProfileCompletionRequest,
    ): Promise<OwnAccount> =>
      requestApi("/api/v1/me", {
        method: "PATCH",
        accessToken: await getAccessToken(),
        body: profileCompletionRequest,
      }),
    onSuccess: (ownAccount) => {
      queryClient.setQueryData(ownAccountQueryKey, ownAccount);
    },
  });
}
