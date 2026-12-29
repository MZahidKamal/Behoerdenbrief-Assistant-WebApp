/**
 * Hooks that read and start the data exports of the user (SCREENS S-13;
 * PRD H-06; API_DESIGN §4.3; MEMORY D-372).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";

import type {
  DataExport,
  DataExportList,
} from "@/features/profile/data-export-display";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";
import { usePollingQuery } from "@/lib/usePollingQuery";

/**
 * The query key of `GET /api/v1/me/data-exports`. It does not start with the
 * key of the own account, because a save there stops the queries below it.
 */
export const dataExportsQueryKey = ["profile", "data-exports"] as const;

/**
 * Give the query of the own data exports. It loads them again while one of
 * them is being prepared (API_DESIGN §1.7, MEMORY D-147).
 *
 * @returns The TanStack Query result.
 */
export function useDataExports() {
  const { status, getAccessToken } = useAuthSession();
  return usePollingQuery({
    queryKey: dataExportsQueryKey,
    queryFn: async ({ signal }): Promise<DataExportList> =>
      requestApi("/api/v1/me/data-exports", {
        method: "GET",
        accessToken: await getAccessToken(),
        signal,
      }),
    getBackgroundStatuses: (dataExportList) =>
      dataExportList.items.map((dataExport) => dataExport.export_status),
    enabled: status === "authenticated",
  });
}

/** Put an export at the start of the list; it is there only once. */
function addDataExport(
  dataExportList: DataExportList,
  dataExport: DataExport,
): DataExportList {
  const otherExports = dataExportList.items.filter(
    ({ id }) => id !== dataExport.id,
  );
  return { items: [dataExport, ...otherExports] };
}

/**
 * Give a mutation that starts an export and puts the answer into the cache,
 * so the page shows it at once and starts to poll. While an export is open,
 * the API gives this one back.
 *
 * @returns The TanStack Query mutation. Its `error` is an ApiError when the
 *   API refused the start.
 */
export function useStartDataExport() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  return useMutation({
    mutationFn: async (): Promise<void> => {
      // After the end of this session, also when another user has logged in
      // since, the answer must not come into the cache.
      const sessionEnd = new AbortController();
      const forgetSession = registerSessionDataCleanup(() => {
        sessionEnd.abort();
      });
      try {
        const dataExport = await requestApi("/api/v1/me/data-exports", {
          method: "POST",
          accessToken: await getAccessToken(),
          signal: sessionEnd.signal,
        });
        // A `GET` that started before could end later and take the new export
        // out of the list again, so it is stopped first.
        await queryClient.cancelQueries({ queryKey: dataExportsQueryKey });
        sessionEnd.signal.throwIfAborted();
        queryClient.setQueryData<DataExportList>(
          dataExportsQueryKey,
          (dataExportList) =>
            dataExportList === undefined
              ? undefined
              : addDataExport(dataExportList, dataExport),
        );
      } finally {
        forgetSession();
      }
    },
  });
}
