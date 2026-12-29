/**
 * Invented data exports, as `GET /api/v1/me/data-exports` gives them
 * (API_DESIGN §4.3), for unit and E2E tests.
 */
import type { DataExport } from "@/features/profile/data-export-display";

/** The path of the list and of the start. */
export const dataExportsPath = "/api/v1/me/data-exports";

/** The size of each invented part: exactly 40 MB of the app. */
export const defaultPartSizeBytes = 40 * 1024 * 1024;

/**
 * Build one export.
 *
 * @param changedFields - Fields that differ from a waiting export. The time
 *   of the request is the 29th in UTC and the 30th in Berlin.
 * @returns The export.
 */
export function buildDataExport(
  changedFields: Partial<DataExport> = {},
): DataExport {
  return {
    id: "11111111-1111-4111-8111-111111111111",
    export_status: "queued",
    created_at: "2026-12-29T23:30:00Z",
    expires_at: null,
    parts: [],
    ...changedFields,
  };
}

/**
 * Build one export with files.
 *
 * @param partCount - The number of the files.
 * @param changedFields - Fields that differ. The end is 08:05 in UTC and
 *   09:05 in Berlin.
 * @returns The export.
 */
export function buildReadyDataExport(
  partCount: number,
  changedFields: Partial<DataExport> = {},
): DataExport {
  return buildDataExport({
    id: "22222222-2222-4222-8222-222222222222",
    export_status: "ready",
    expires_at: "2027-01-06T08:05:00Z",
    parts: Array.from({ length: partCount }, (_value, index) => ({
      part_number: index + 1,
      size_bytes: defaultPartSizeBytes,
    })),
    ...changedFields,
  });
}
