/**
 * Hooks that load and change the global settings (SCREENS S-18; PRD AD-03;
 * API_DESIGN §5.4). There is one setting: after how many days a web page is
 * read again.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { recheckAdminAccessAfterRefusal } from "@/features/admin/admin-authority-list-refresh";
import { knowledgeSourceListQueryKey } from "@/features/admin/knowledge-source-list-refresh";
import { requestApi } from "@/lib/api";
import type { components } from "@/lib/api/schema";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** The global settings. */
export type ApplicationSettings =
  components["schemas"]["ApplicationSettingsResponse"];

/** The query key of the settings. */
export const applicationSettingsQueryKey = [
  "admin",
  "application-settings",
] as const;

/** Load the global settings. */
export function useApplicationSettings() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useQuery({
    queryKey: applicationSettingsQueryKey,
    queryFn: async ({ signal }): Promise<ApplicationSettings> => {
      try {
        return await requestApi("/api/v1/admin/settings", {
          method: "GET",
          accessToken: await getAccessToken(),
          signal,
        });
      } catch (error) {
        recheckAdminAccessAfterRefusal(queryClient, error);
        throw error;
      }
    },
  });
}

/**
 * Give a mutation that saves the number of days. After it, the source list
 * loads again: the end of the time in the search depends on this number.
 */
export function useChangeRecrawlInterval() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useMutation({
    mutationFn: async (intervalDays: number) =>
      requestApi("/api/v1/admin/settings", {
        method: "PATCH",
        accessToken: await getAccessToken(),
        body: { recrawl_interval_days: intervalDays },
      }),
    onSuccess: async (savedSettings) => {
      // An older request that still runs would bring the old number back.
      await queryClient.cancelQueries({
        queryKey: applicationSettingsQueryKey,
      });
      // After a logout the cache is empty and must stay empty.
      queryClient.setQueryData<ApplicationSettings>(
        applicationSettingsQueryKey,
        (knownSettings) =>
          knownSettings === undefined ? undefined : savedSettings,
      );
      void queryClient.invalidateQueries({
        queryKey: knowledgeSourceListQueryKey,
      });
    },
    onError: (error) => {
      recheckAdminAccessAfterRefusal(queryClient, error);
    },
  });
}
