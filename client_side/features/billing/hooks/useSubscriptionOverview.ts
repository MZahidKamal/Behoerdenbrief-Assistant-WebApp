/**
 * Hook that reads the own subscription and the usage of this month from the
 * API (API_DESIGN §4.8). The subscription page, the usage card of the home
 * page and the message after the profile completion share it, so one page
 * sends one request.
 */
import { useQuery } from "@tanstack/react-query";

import type { SubscriptionOverview } from "@/features/billing/subscription-types";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/**
 * The query key of `GET /api/v1/billing/subscription`; it never holds the
 * token (MEMORY D-146).
 */
export const subscriptionOverviewQueryKey = [
  "billing",
  "subscription",
] as const;

/**
 * Give the query of `GET /api/v1/billing/subscription`. It runs only while a
 * user is logged in. The cache is emptied on logout and on a user change
 * (MEMORY D-146).
 *
 * @returns The TanStack Query result; its data is the subscription overview.
 */
export function useSubscriptionOverview() {
  const { status, getAccessToken } = useAuthSession();
  return useQuery({
    queryKey: subscriptionOverviewQueryKey,
    queryFn: async ({ signal }): Promise<SubscriptionOverview> =>
      requestApi("/api/v1/billing/subscription", {
        method: "GET",
        accessToken: await getAccessToken(),
        signal,
      }),
    enabled: status === "authenticated",
  });
}
