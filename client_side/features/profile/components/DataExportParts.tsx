"use client";

/**
 * The files of a ready data export (SCREENS S-13; PRD H-06; MEMORY D-372):
 * one download button for each part. A large export can have 60 of them, so
 * only the first ones show at once.
 */
import { CircleCheck, Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { DataExportDownloadError } from "@/features/profile/components/DataExportDownloadError";
import {
  formatFileSize,
  type DataExport,
  type DataExportPart,
} from "@/features/profile/data-export-display";
import type {
  DataExportDownload,
  LastDataExportDownload,
} from "@/features/profile/hooks/useDataExportDownload";
import { useFocusAfterCardLeft } from "@/lib/useFocusAfterCardLeft";

// How many parts show before the user asks for all of them.
const firstShownPartCount = 10;

/** Give the id of the download button of one part. */
function getPartButtonId(partNumber: number): string {
  return `data-export-part-${partNumber}`;
}

/** Props of {@link DataExportPartRow}. */
type DataExportPartRowProps = {
  part: DataExportPart;
  partCount: number;
  /** The last download, when it was this part. */
  lastDownload: LastDataExportDownload | null;
  /** True while any part is loading. */
  isDownloadRunning: boolean;
  /** True when this part was saved in this visit. */
  isSaved: boolean;
  onDownload: () => void;
  onCancel: () => void;
};

/** One part: its button, "Cancel" while it loads, its mark and its error. */
function DataExportPartRow({
  part,
  partCount,
  lastDownload,
  isDownloadRunning,
  isSaved,
  onDownload,
  onCancel,
}: DataExportPartRowProps) {
  const translateExport = useTranslations("dataExport");
  const isLoading = lastDownload?.status === "loading";
  const buttonId = getPartButtonId(part.part_number);
  // "Cancel" goes away with the end of the download; the focus then goes to
  // the download button beside it.
  const focusHandlers = useFocusAfterCardLeft(isLoading, buttonId);
  const size = formatFileSize(part.size_bytes);

  return (
    <li className="grid min-w-0 gap-3" {...focusHandlers}>
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <Button
          id={buttonId}
          type="button"
          variant="outline"
          isLoading={isLoading}
          disabled={isDownloadRunning}
          // The keyboard focus never gets lost on a button that waits.
          focusableWhenDisabled
          onClick={onDownload}
        >
          {!isLoading && <Download aria-hidden="true" />}
          {partCount === 1
            ? translateExport("singleFileButton", { size })
            : translateExport("partButton", {
                number: part.part_number,
                count: partCount,
                size,
              })}
        </Button>
        {isLoading && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            {translateExport("cancelButton")}
          </Button>
        )}
        {isSaved && !isLoading && (
          <span className="inline-flex items-center gap-1.5 text-small text-success">
            <CircleCheck aria-hidden="true" className="size-[15px] shrink-0" />
            {translateExport("savedMark")}
          </span>
        )}
      </div>
      {lastDownload?.status === "failed" && (
        <DataExportDownloadError error={lastDownload.error} />
      )}
    </li>
  );
}

/** Props of {@link DataExportParts}. */
export type DataExportPartsProps = {
  /** The ready export. */
  dataExport: DataExport;
  /** The download of the section. */
  download: DataExportDownload;
};

/**
 * The parts of one export. Give it the id of the export as `key`, so a new
 * export starts with the first parts again.
 *
 * @param props - See {@link DataExportPartsProps}.
 * @returns The list, the button for all parts and the status region.
 */
export function DataExportParts({ dataExport, download }: DataExportPartsProps) {
  const translateExport = useTranslations("dataExport");
  const [areAllPartsShown, setAreAllPartsShown] = useState(false);
  const { parts } = dataExport;
  const partCount = parts.length;
  const lastDownload =
    download.lastDownload?.exportId === dataExport.id
      ? download.lastDownload
      : null;
  const shownParts = areAllPartsShown
    ? parts
    : parts.slice(0, firstShownPartCount);
  // The button for all parts goes away; the first new part takes the focus.
  const focusHandlers = useFocusAfterCardLeft(
    areAllPartsShown,
    getPartButtonId(parts.at(firstShownPartCount)?.part_number ?? 1),
  );

  /** Give the text of the status region, or undefined without a download. */
  function getStatusText(): string | undefined {
    if (lastDownload === null || lastDownload.status === "failed") {
      return undefined;
    }
    const isLoading = lastDownload.status === "loading";
    if (partCount === 1) {
      return translateExport(
        isLoading ? "singleFileLoadingStatus" : "singleFileSavedStatus",
      );
    }
    return translateExport(isLoading ? "partLoadingStatus" : "partSavedStatus", {
      number: lastDownload.partNumber,
      count: partCount,
    });
  }

  return (
    <div className="grid min-w-0 justify-items-start gap-4">
      <ul
        aria-label={translateExport("partListLabel")}
        className="grid min-w-0 gap-3"
      >
        {shownParts.map((part) => (
          <DataExportPartRow
            key={part.part_number}
            part={part}
            partCount={partCount}
            lastDownload={
              lastDownload?.partNumber === part.part_number ? lastDownload : null
            }
            isDownloadRunning={lastDownload?.status === "loading"}
            isSaved={download.isPartSaved(dataExport.id, part.part_number)}
            onDownload={() => download.startDownload(dataExport, part)}
            onCancel={download.cancelDownload}
          />
        ))}
      </ul>
      {shownParts.length < partCount && (
        <div {...focusHandlers}>
          <Button
            type="button"
            variant="outline"
            onClick={() => setAreAllPartsShown(true)}
          >
            {translateExport("showAllButton", { count: partCount })}
          </Button>
        </div>
      )}
      {/* For screen readers: the buttons show the same with their look. */}
      <p role="status" className="sr-only">
        {getStatusText()}
      </p>
    </div>
  );
}
