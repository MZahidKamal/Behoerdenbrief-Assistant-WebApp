/**
 * Tests for the pure rules of the section "My data" (SCREENS S-13; MEMORY
 * D-372): the shown size, the file name and the texts of errors.
 */
import { describe, expect, it } from "vitest";

import {
  formatFileSize,
  getDataExportFileName,
  getDownloadErrorTextKey,
  isDataExportListOutdated,
} from "@/features/profile/data-export-display";
import { ApiError } from "@/lib/api";
import { buildReadyDataExport } from "@/tests/support/data-export";

/** Build an error of the API with this code. */
function buildApiError(code: string): ApiError {
  return new ApiError({
    status: 400,
    code,
    title: "Invented",
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

describe("formatFileSize", () => {
  it.each([
    [1, "1 KB"],
    [12_300, "12 KB"],
    [1024 * 1023, "1023 KB"],
    [1024 * 1024 - 1, "1.0 MB"],
    [1_572_864, "1.5 MB"],
    [40 * 1024 * 1024, "40.0 MB"],
  ])("test_%i_bytes_are_%s", (sizeBytes, sizeText) => {
    expect(formatFileSize(sizeBytes)).toBe(sizeText);
  });
});

describe("getDataExportFileName", () => {
  it.each([
    ["2026-12-29T22:59:59Z", "2026-12-29"],
    ["2026-12-29T23:00:00Z", "2026-12-30"],
    ["2026-07-01T22:00:00Z", "2026-07-02"],
  ])("test_request_at_%s_has_the_berlin_day_%s", (createdAt, day) => {
    const dataExport = buildReadyDataExport(12, { created_at: createdAt });
    expect(getDataExportFileName(dataExport, 7)).toBe(
      `behoerdenbrief-data-${day}-part-7-of-12.zip`,
    );
  });
});

describe("Errors of a download", () => {
  it.each([
    ["data_export_expired", "filesGoneText", true],
    ["not_found", "filesGoneText", true],
    ["invalid_state", "filesNotReadyText", true],
    ["download_token_invalid", "fileNotLoadedText", true],
    ["unexpected_response", "fileNotLoadedText", false],
    ["service_unavailable", undefined, false],
    ["rate_limited", undefined, false],
  ])("test_%s_has_the_text_%s", (code, textKey, isOutdated) => {
    const error = buildApiError(code);
    expect(getDownloadErrorTextKey(error)).toBe(textKey);
    expect(isDataExportListOutdated(error)).toBe(isOutdated);
  });

  it("test_an_error_of_our_own_code_has_no_own_text", () => {
    const error = new Error("invented");
    expect(getDownloadErrorTextKey(error)).toBeUndefined();
    expect(isDataExportListOutdated(error)).toBe(false);
  });
});
