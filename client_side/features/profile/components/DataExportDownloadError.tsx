"use client";

import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { getDownloadErrorTextKey } from "@/features/profile/data-export-display";
import { useApiErrorText } from "@/lib/api";

/** Props of {@link DataExportDownloadError}. */
export type DataExportDownloadErrorProps = {
  /** Why the download failed. */
  error: Error | null;
};

/**
 * The error of a failed download of the section "My data" (SCREENS S-13;
 * MEMORY D-372). It never shows the address of the file.
 *
 * @param props - See {@link DataExportDownloadErrorProps}.
 * @returns The alert.
 */
export function DataExportDownloadError({ error }: DataExportDownloadErrorProps) {
  const translateExport = useTranslations("dataExport");
  const getApiErrorText = useApiErrorText();
  const ownTextKey = getDownloadErrorTextKey(error);
  return (
    <Alert variant="error">
      <AlertTitle>{translateExport("downloadErrorTitle")}</AlertTitle>
      <AlertDescription>
        {ownTextKey === undefined
          ? getApiErrorText(error)
          : translateExport(ownTextKey)}
      </AlertDescription>
    </Alert>
  );
}
