/**
 * Hook that reads the devices with push messages from the API (SCREENS S-14;
 * PRD N-02; API_DESIGN §4.3).
 */
import { useQuery } from "@tanstack/react-query";

import {
  requestPushDevices,
  type PushDeviceList,
} from "@/features/notifications/push-subscription-requests";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** The query key of `GET /api/v1/me/push-subscriptions`. */
export const pushDeviceListQueryKey = ["notifications", "push-devices"] as const;

/**
 * Give the query of the devices. The end of a session empties the cache, so
 * the next user never sees this list (MEMORY D-146).
 *
 * @returns The TanStack Query result.
 */
export function usePushDeviceList() {
  const { status, getAccessToken } = useAuthSession();
  return useQuery({
    queryKey: pushDeviceListQueryKey,
    queryFn: async (): Promise<PushDeviceList> =>
      requestPushDevices(await getAccessToken()),
    enabled: status === "authenticated",
  });
}
