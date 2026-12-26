"use client";

/**
 * The content of the letter history (SCREENS S-11; PRD H-01): the letters of
 * one page with the page buttons, or the loading, empty or error state. A
 * basic page (SCREENS §2.4). A read-only account sees the same.
 */
import Link from "next/link";
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { PageNavigation } from "@/components/ui/PageNavigation";
import { LetterHistoryList } from "@/features/letters/components/LetterHistoryList";
import {
  letterHistoryListTitleId,
  useLetterHistory,
} from "@/features/letters/hooks/useLetterHistory";
import { newLetterPath } from "@/features/letters/letter-paths";
import { useApiErrorText } from "@/lib/api";
import { cn } from "@/lib/class-name-merge";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import {
  isAccountDeletedError,
  isEndedSessionError,
  isSecondFactorMissingError,
} from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

// The id of the button that loads the list again after an error.
const retryButtonId = "letter-history-retry";

/**
 * The letter history without the page title.
 *
 * @returns The list title and the state of the list.
 */
export function LetterHistoryView() {
  const translateHistory = useTranslations("letterHistory");
  const getApiErrorText = useApiErrorText();
  const { query, page, changePage } = useLetterHistory();
  const { error, isRequestRunning, errorCount } = useQueryErrorWithRetry(query);
  const letterPage = query.data;
  const letters = letterPage?.items ?? [];
  const pageCount = Math.max(letterPage?.total_pages ?? 1, 1);

  // After an ended session, a deleted account or a missing 2FA step,
  // ExpiredSessionHandler leads the user away.
  const isErrorShown =
    error !== null &&
    !isEndedSessionError(error) &&
    !isAccountDeletedError(error) &&
    !isSecondFactorMissingError(error);

  return (
    <section
      aria-labelledby={letterHistoryListTitleId}
      className="flex min-w-0 flex-col items-stretch gap-6"
    >
      <h2
        id={letterHistoryListTitleId}
        tabIndex={-1}
        className="text-h2 wrap-break-word text-foreground"
      >
        {translateHistory("listTitle")}
      </h2>

      {/* A failed poll keeps the last list below the error. */}
      {isErrorShown && (
        <div className="flex flex-col items-start gap-4">
          <Alert key={errorCount} variant="error">
            <AlertTitle>{translateHistory("loadErrorTitle")}</AlertTitle>
            <AlertDescription>{getApiErrorText(error)}</AlertDescription>
          </Alert>
          <Button
            id={retryButtonId}
            type="button"
            variant="outline"
            isLoading={isRequestRunning}
            onClick={() =>
              void retryAndMoveFocus(
                query.refetch,
                retryButtonId,
                letterHistoryListTitleId,
              )
            }
          >
            {translateHistory("retryButton")}
          </Button>
        </div>
      )}

      {letterPage?.total_items === 0 && (
        <div className="flex flex-col items-start gap-4">
          <p className="text-body text-foreground">
            {translateHistory("emptyText")}
          </p>
          <Link
            href={newLetterPath}
            className={cn(buttonVariants(), "no-underline")}
          >
            {translateHistory("newLetterLink")}
          </Link>
        </div>
      )}

      {/* A page after the last one is empty for a moment, until the address
          shows the last page. */}
      {letters.length === 0 &&
        letterPage?.total_items !== 0 &&
        !isErrorShown && (
          <LoadingText text={translateHistory("loadingText")} />
        )}

      {letters.length > 0 && (
        <>
          <LetterHistoryList
            letters={letters}
            titleId={letterHistoryListTitleId}
            isBusy={query.isPlaceholderData}
          />
          <PageNavigation
            page={page}
            pageCount={pageCount}
            label={translateHistory("pagesLabel")}
            previousPageText={translateHistory("previousPageButton")}
            nextPageText={translateHistory("nextPageButton")}
            shownPageText={translateHistory("pageText", {
              page: letterPage?.page ?? page,
              pageCount,
            })}
            onChangePage={changePage}
          />
        </>
      )}
    </section>
  );
}
