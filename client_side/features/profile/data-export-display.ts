/**
 * What the section "My data" shows of the data exports (SCREENS S-13; PRD
 * H-06; API_DESIGN §4.3; MEMORY D-371, D-372). Pure functions, without the
 * look.
 */
import { ApiError, unexpectedResponseErrorCode } from "@/lib/api";
import type { components } from "@/lib/api/schema";
import { getTodayInBerlin } from "@/lib/berlin-date";
import { isBackgroundWorkActive } from "@/lib/usePollingQuery";

/** One data export from the API. */
export type DataExport = components["schemas"]["DataExportResponse"];

/** One ZIP file of a data export. */
export type DataExportPart = components["schemas"]["DataExportPartResponse"];

/** The body of `GET /api/v1/me/data-exports`, the newest export first. */
export type DataExportList = components["schemas"]["DataExportListResponse"];

/** The exports that the section shows; never the whole history. */
export type ShownDataExports = {
  /** An export that is being prepared. */
  openExport: DataExport | undefined;
  /** The export with the files. */
  readyExport: DataExport | undefined;
  /** True when the newest export has failed. */
  hasNewestFailed: boolean;
  /** True when the newest export is over. */
  hasNewestExpired: boolean;
};

/**
 * Choose what the section shows.
 *
 * @param dataExports - The exports of the API, the newest first.
 * @returns The open and the ready export, and how the newest one ended.
 */
export function selectShownDataExports(
  dataExports: readonly DataExport[],
): ShownDataExports {
  const newestStatus = dataExports.at(0)?.export_status;
  return {
    openExport: dataExports.find(({ export_status }) =>
      isBackgroundWorkActive([export_status]),
    ),
    readyExport: dataExports.find(
      ({ export_status }) => export_status === "ready",
    ),
    hasNewestFailed: newestStatus === "failed",
    hasNewestExpired: newestStatus === "expired",
  };
}

/**
 * Give the name of a saved file, the same as the API gives it (API_DESIGN
 * §1.8): the day of the request in Berlin, and no personal data.
 *
 * @param dataExport - The export of the file.
 * @param partNumber - The number of the file, from 1.
 * @returns The file name.
 */
export function getDataExportFileName(
  dataExport: DataExport,
  partNumber: number,
): string {
  const requestDay = getTodayInBerlin(new Date(dataExport.created_at));
  return `behoerdenbrief-data-${requestDay}-part-${partNumber}-of-${dataExport.parts.length}.zip`;
}

const bytesPerKilobyte = 1024;

/**
 * Give the size of a file as a short text, with Latin digits in every UI
 * language. One MB is 1024 × 1024 bytes, as in the limits of the app.
 *
 * @param sizeBytes - The size in bytes.
 * @returns For example `40.0 MB`, or `12 KB` for a small file.
 */
export function formatFileSize(sizeBytes: number): string {
  const kilobytes = Math.max(1, Math.round(sizeBytes / bytesPerKilobyte));
  if (kilobytes < bytesPerKilobyte) {
    return `${kilobytes} KB`;
  }
  return `${(sizeBytes / bytesPerKilobyte ** 2).toFixed(1)} MB`;
}

/** The own texts of a failed download, as keys of the `dataExport` texts. */
export type DownloadErrorTextKey =
  | "filesGoneText"
  | "filesNotReadyText"
  | "fileNotLoadedText";

// For these codes the general text of the code is wrong or not clear here.
const downloadErrorTextKeys: ReadonlyMap<string, DownloadErrorTextKey> = new Map([
  ["data_export_expired", "filesGoneText"],
  ["not_found", "filesGoneText"],
  ["invalid_state", "filesNotReadyText"],
  ["download_token_invalid", "fileNotLoadedText"],
  [unexpectedResponseErrorCode, "fileNotLoadedText"],
]);

/**
 * Choose the own text for a failed download.
 *
 * @param error - The error of the download.
 * @returns The key of the text, or undefined when the text of the code fits.
 */
export function getDownloadErrorTextKey(
  error: unknown,
): DownloadErrorTextKey | undefined {
  return error instanceof ApiError
    ? downloadErrorTextKeys.get(error.code)
    : undefined;
}

// The export has another state than the page shows, or its file is gone.
const outdatedListErrorCodes: ReadonlySet<string> = new Set([
  "data_export_expired",
  "not_found",
  "invalid_state",
  "download_token_invalid",
]);

/**
 * Tell whether a failed download means that the page shows an old state.
 *
 * @param error - The error of the download.
 * @returns True when the exports must be loaded again.
 */
export function isDataExportListOutdated(error: unknown): boolean {
  return error instanceof ApiError && outdatedListErrorCodes.has(error.code);
}
