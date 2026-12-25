/**
 * Hook that reads the own account from the API for the user pages
 * (API_DESIGN §4.3, SCREENS §1.1).
 */
import { useQuery } from "@tanstack/react-query";

import type { OwnAccount } from "@/features/users/login-redirect";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { setSentryUserId } from "@/lib/sentry/sentry-user";

/** The query key of `GET /api/v1/me`; it never holds the token (D-146). */
export const ownAccountQueryKey = ["users", "me"] as const;

/**
 * Give the query of `GET /api/v1/me`. It runs only while a user is
 * logged in, because only then is there a token to send. The cache is
 * emptied on logout and on a user change (MEMORY D-146).
 *
 * @param refetchOnMount - False for a second reader inside UserRouteGuard,
 *   which has just loaded the account, so it sends no second request.
 * @returns The TanStack Query result; its data is the own account.
 */
export function useOwnAccount(refetchOnMount = true) {
  const { status, getAccessToken } = useAuthSession();
  return useQuery({
    refetchOnMount,
    queryKey: ownAccountQueryKey,
    queryFn: async ({ signal }): Promise<OwnAccount> => {
      const ownAccount: OwnAccount = await requestApi("/api/v1/me", {
        method: "GET",
        accessToken: await getAccessToken(),
        signal,
      });
      // Sentry gets the account id only (SECURITY §15).
      setSentryUserId(ownAccount.id);
      return ownAccount;
    },
    enabled: status === "authenticated",
  });
}
