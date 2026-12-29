/**
 * Hook that saves the reminder settings with
 * `PATCH /api/v1/me/notification-settings` (SCREENS S-14; API_DESIGN §4.3).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import { requestApi } from "@/lib/api";
import type { components } from "@/lib/api/schema";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** The body of the request; a missing field keeps its stored value. */
export type NotificationSettingsChangeRequest =
  components["schemas"]["NotificationSettingsChangeRequest"];

/**
 * Give a mutation that saves changed settings and puts the answer into the
 * cache of `GET /api/v1/me`, where the page reads them.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when the
 *   API refused the change.
 */
export function useChangeNotificationSettings() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useMutation({
    mutationFn: async (changes: NotificationSettingsChangeRequest) =>
      requestApi("/api/v1/me/notification-settings", {
        method: "PATCH",
        accessToken: await getAccessToken(),
        body: changes,
      }),
    onSuccess: async (notificationSettings) => {
      // A `GET /me` that started before the save could end later and bring
      // the old settings back, so it is stopped first.
      await queryClient.cancelQueries({ queryKey: ownAccountQueryKey });
      // After a logout there is no account in the cache, and none comes back.
      queryClient.setQueryData<OwnAccount>(ownAccountQueryKey, (ownAccount) =>
        ownAccount === undefined
          ? undefined
          : { ...ownAccount, notification_settings: notificationSettings },
      );
    },
  });
}
