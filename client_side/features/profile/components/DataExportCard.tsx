"use client";

/**
 * The section "My data" of the profile page (SCREENS S-13; PRD H-06;
 * MEMORY D-371, D-372): the user asks for a copy of the own data, waits and
 * downloads its files. A basic part (SCREENS §2.4). A read-only account can
 * use all of it (PRD B-09).
 */
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { DataExportDownloadError } from "@/features/profile/components/DataExportDownloadError";
import { DataExportParts } from "@/features/profile/components/DataExportParts";
import { ProfileSection } from "@/features/profile/components/ProfileSection";
import { selectShownDataExports } from "@/features/profile/data-export-display";
import { useDataExportDownload } from "@/features/profile/hooks/useDataExportDownload";
import {
  useDataExports,
  useStartDataExport,
} from "@/features/profile/hooks/useDataExports";
import { useOwnAccount } from "@/features/users/hooks/useOwnAccount";
import { ApiError, useApiErrorText } from "@/lib/api";
import { getTimeInBerlin } from "@/lib/berlin-date";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import {
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useFocusAfterCardLeft } from "@/lib/useFocusAfterCardLeft";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

// The content takes the focus when the element that had it goes away.
const contentId = "data-export-content";
const retryButtonId = "data-export-retry";

// The code of the daily limit for new exports, and of the general limit.
const rateLimitErrorCode = "rate_limited";

/** Tell whether ExpiredSessionHandler leads the user away after an error. */
function isSessionError(error: Error): boolean {
  return (
    isEndedSessionError(error) ||
    isAccountDeletedError(error) ||
    isSecondFactorMissingError(error)
  );
}

/**
 * The section of the profile sheet. It shows nothing while the own account
 * is not known; under UserRouteGuard it is always known.
 *
 * @returns The section, or null.
 */
export function DataExportCard() {
  const ownAccountQuery = useOwnAccount(false);
  return ownAccountQuery.data === undefined ? null : <DataExportSection />;
}

/** The start button, the state of the exports and the files. */
function DataExportSection() {
  const translateExport = useTranslations("dataExport");
  const getApiErrorText = useApiErrorText();
  const query = useDataExports();
  const { error, isRequestRunning, errorCount } = useQueryErrorWithRetry(query);
  const startExport = useStartDataExport();
  const { openExport, readyExport, hasNewestFailed, hasNewestExpired } =
    selectShownDataExports(query.data?.items ?? []);
  const download = useDataExportDownload(readyExport?.id);
  const focusHandlers = useFocusAfterCardLeft(readyExport?.id, contentId);

  const isListKnown = query.data !== undefined;
  const isErrorShown = error !== null && !isSessionError(error);
  // The files of this download are not on the page any more.
  const goneDownload =
    download.lastDownload?.status === "failed" &&
    download.lastDownload.exportId !== readyExport?.id
      ? download.lastDownload
      : null;

  function start() {
    // An old error of a download does not belong to the new export.
    if (download.lastDownload?.status === "failed") {
      download.cancelDownload();
    }
    startExport.mutate();
  }

  return (
    <ProfileSection
      titleId="profile-data-title"
      title={translateExport("title")}
      text={translateExport("introText")}
      actions={
        <div className="mt-5">
          <Button
            type="button"
            variant="outline"
            isLoading={startExport.isPending}
            disabled={!isListKnown || openExport !== undefined}
            // The keyboard focus stays here while the export is prepared.
            focusableWhenDisabled
            onClick={start}
          >
            {translateExport("startButton")}
          </Button>
        </div>
      }
    >
      <div
        id={contentId}
        tabIndex={-1}
        className="grid min-w-0 content-start gap-5"
        {...focusHandlers}
      >
        {startExport.error !== null && !isSessionError(startExport.error) && (
          <Alert key={startExport.submittedAt} variant="error">
            <AlertTitle>{translateExport("startErrorTitle")}</AlertTitle>
            <AlertDescription>
              {/* The general text says "wait a moment", but the number of new
                  exports has a limit for each day. */}
              {startExport.error instanceof ApiError &&
              startExport.error.code === rateLimitErrorCode
                ? translateExport("startLimitText")
                : getApiErrorText(startExport.error)}
            </AlertDescription>
          </Alert>
        )}

        {/* A failed poll keeps the last state below the error. */}
        {isErrorShown && (
          <div className="grid justify-items-start gap-4">
            <Alert key={errorCount} variant="error">
              <AlertTitle>
                {translateExport(isListKnown ? "outdatedTitle" : "loadErrorTitle")}
              </AlertTitle>
              <AlertDescription>{getApiErrorText(error)}</AlertDescription>
            </Alert>
            <Button
              id={retryButtonId}
              type="button"
              variant="outline"
              isLoading={isRequestRunning}
              onClick={() =>
                void retryAndMoveFocus(query.refetch, retryButtonId, contentId)
              }
            >
              {translateExport("retryButton")}
            </Button>
          </div>
        )}

        {goneDownload !== null && (
          <DataExportDownloadError error={goneDownload.error} />
        )}

        {!isListKnown && !isErrorShown && (
          <LoadingText text={translateExport("loadingText")} />
        )}

        {/* Always in the page: a screen reader reads a change inside once. A
            poll without a change leaves the texts as they are. */}
        <div role="status" className="grid gap-2 text-body text-foreground">
          {openExport !== undefined && <p>{translateExport("preparingText")}</p>}
          {openExport !== undefined && readyExport !== undefined && (
            <p>{translateExport("replaceText")}</p>
          )}
          {hasNewestFailed && <p>{translateExport("failedText")}</p>}
          {hasNewestExpired && <p>{translateExport("expiredText")}</p>}
          {readyExport?.expires_at != null && (
            <p>
              {translateExport("readyText", {
                date: formatTimeStampAsGermanDate(readyExport.expires_at),
                time: getTimeInBerlin(new Date(readyExport.expires_at)).slice(0, 5),
              })}
            </p>
          )}
          {readyExport !== undefined && readyExport.parts.length > 1 && (
            <p>
              {translateExport("allPartsText", {
                count: readyExport.parts.length,
              })}
            </p>
          )}
        </div>

        {readyExport !== undefined && (
          <DataExportParts
            key={readyExport.id}
            dataExport={readyExport}
            download={download}
          />
        )}
      </div>
    </ProfileSection>
  );
}
