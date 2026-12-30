/**
 * Hook that downloads the files of a data export, one at a time (SCREENS
 * S-13; PRD H-06; API_DESIGN §1.8, §4.3; MEMORY D-372).
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type RefObject } from "react";

import {
  getDataExportFileName,
  isDataExportListOutdated,
  type DataExport,
  type DataExportPart,
} from "@/features/profile/data-export-display";
import { dataExportsQueryKey } from "@/features/profile/hooks/useDataExports";
import { downloadApiFile, requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { noChangeMeta } from "@/lib/running-changes";
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";

/** One started download. */
type DownloadRequest = {
  dataExport: DataExport;
  part: DataExportPart;
  /** Stops exactly this download. */
  controller: AbortController;
};

/** The state of the last download. */
export type LastDataExportDownload = {
  exportId: string;
  partNumber: number;
  status: "loading" | "saved" | "failed";
  /** Why it failed; null in the other states. */
  error: Error | null;
};

/** What `useDataExportDownload` gives to the section. */
export type DataExportDownload = {
  /** The last download; null before the first one and after a stop. */
  lastDownload: LastDataExportDownload | null;
  /** Tell whether a part was saved in this visit. */
  isPartSaved: (exportId: string, partNumber: number) => boolean;
  /** Start a download; it does nothing while another one runs. */
  startDownload: (dataExport: DataExport, part: DataExportPart) => void;
  /** Stop the running download; nothing is saved. */
  cancelDownload: () => void;
};

// The words of the section for the states of a TanStack Query mutation.
const downloadStatuses = {
  pending: "loading",
  success: "saved",
  error: "failed",
} as const;

/** Stop the running download, so the next one can start. */
function stopDownload(
  runningControllerRef: RefObject<AbortController | null>,
): void {
  runningControllerRef.current?.abort();
  runningControllerRef.current = null;
}

/** Give the key of one part of one export. */
function getPartKey(exportId: string, partNumber: number): string {
  return `${exportId}:${partNumber}`;
}

/**
 * Give the download of the parts. Every try asks for a new token, because a
 * token works only once. Leaving the page, the end of the session and a
 * newer export stop a running download.
 *
 * @param readyExportId - The export whose files the page offers.
 * @returns See {@link DataExportDownload}.
 */
export function useDataExportDownload(
  readyExportId: string | undefined,
): DataExportDownload {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  const runningControllerRef = useRef<AbortController | null>(null);
  // Only in memory: a reload of the page forgets the marks.
  const [savedPartKeys, setSavedPartKeys] = useState<ReadonlySet<string>>(
    () => new Set(),
  );

  // The answer with the download path stays inside this function: a query or
  // a mutation would keep it in the cache.
  const download = useMutation({
    meta: noChangeMeta,
    mutationFn: async ({
      dataExport,
      part,
      controller: { signal },
    }: DownloadRequest): Promise<void> => {
      const { download_url: downloadPath } = await requestApi(
        "/api/v1/me/data-exports/{data_export_id}/download-token",
        {
          method: "POST",
          accessToken: await getAccessToken(),
          pathParameters: { data_export_id: dataExport.id },
          body: { part_number: part.part_number },
          signal,
        },
      );
      await downloadApiFile(downloadPath, {
        fileName: getDataExportFileName(dataExport, part.part_number),
        sizeBytes: part.size_bytes,
        signal,
      });
    },
    onSuccess: (_result, { dataExport, part }) => {
      const partKey = getPartKey(dataExport.id, part.part_number);
      setSavedPartKeys((partKeys) => new Set(partKeys).add(partKey));
    },
    onError: (error, { controller }) => {
      if (!controller.signal.aborted && isDataExportListOutdated(error)) {
        void queryClient.invalidateQueries({ queryKey: dataExportsQueryKey });
      }
    },
    onSettled: (_result, _error, { controller }) => {
      // After a stop, the next download can be running already.
      if (runningControllerRef.current === controller) {
        runningControllerRef.current = null;
      }
    },
  });

  // Next.js keeps a page that the user has left, but hides it and ends its
  // effects, so this also stops the download then.
  useEffect(() => {
    const forgetCleanup = registerSessionDataCleanup(() => {
      stopDownload(runningControllerRef);
    });
    return () => {
      stopDownload(runningControllerRef);
      forgetCleanup();
    };
  }, []);

  // A newer export has ended the one whose part is loading.
  const loadingExportId = download.isPending
    ? download.variables.dataExport.id
    : undefined;
  useEffect(() => {
    if (loadingExportId !== undefined && loadingExportId !== readyExportId) {
      stopDownload(runningControllerRef);
    }
  }, [loadingExportId, readyExportId]);

  function startDownload(dataExport: DataExport, part: DataExportPart): void {
    // The ref and not the state: two clicks can come before the next render.
    if (runningControllerRef.current !== null) {
      return;
    }
    const controller = new AbortController();
    runningControllerRef.current = controller;
    download.mutate({ dataExport, part, controller });
  }

  function cancelDownload(): void {
    stopDownload(runningControllerRef);
    // The page is free again at once, also while the access token is read.
    download.reset();
  }

  function getLastDownload(): LastDataExportDownload | null {
    if (download.isIdle || download.variables.controller.signal.aborted) {
      return null;
    }
    const { dataExport, part } = download.variables;
    return {
      exportId: dataExport.id,
      partNumber: part.part_number,
      status: downloadStatuses[download.status],
      error: download.error,
    };
  }

  return {
    lastDownload: getLastDownload(),
    isPartSaved: (exportId, partNumber) =>
      savedPartKeys.has(getPartKey(exportId, partNumber)),
    startDownload,
    cancelDownload,
  };
}
