"use client";

/**
 * The frame of the admin pages with a list: users, invoices, MCP access
 * tokens and the audit log (SCREENS S-21 to S-24). It shows the title, the
 * search, the filters or a form, the states of the list and its pages. Built
 * from Design System parts until the final design round (MEMORY D-320,
 * D-353).
 */
import type { UseQueryResult } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { LoadingText } from "@/components/ui/LoadingText";
import { PageNavigation } from "@/components/ui/PageNavigation";
import { useFocusAfterCardLeft } from "@/features/admin/hooks/useFocusAfterCardLeft";
import type { AdminListPage } from "@/features/admin/hooks/useAdminList";
import { useApiErrorText } from "@/lib/api";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

const pageTitleId = "admin-list-title";
const retryButtonId = "admin-list-retry";

/** The props of {@link AdminListFrame}. */
type AdminListFrameProps<TPage extends AdminListPage> = {
  title: string;
  introText: string;
  /** Shown when nothing fits. */
  emptyText: string;
  /** The list of useAdminList. */
  list: {
    query: UseQueryResult<TPage>;
    page: number;
    changePage: (page: number) => void;
  };
  /** The search, the filters or a form above the list. */
  children: ReactNode;
  /** Shows the cards; `isBusy` while the old list waits for a new one. */
  renderCards: (listPage: TPage, isBusy: boolean) => ReactNode;
};

/**
 * Give the page title, which takes the focus after a dialog whose button left
 * the page.
 *
 * @returns The element, or null when no list is on the page.
 */
export function getAdminListTitle(): HTMLElement | null {
  return document.getElementById(pageTitleId);
}

/**
 * Move the focus to the page title, when the pressed button leaves the page.
 */
export function focusAdminListTitle(): void {
  getAdminListTitle()?.focus();
}

/**
 * Show an admin list with all its states.
 *
 * @param props - See {@link AdminListFrameProps}.
 * @returns The page content.
 */
export function AdminListFrame<TPage extends AdminListPage>({
  title,
  introText,
  emptyText,
  list,
  children,
  renderCards,
}: AdminListFrameProps<TPage>) {
  const translateLists = useTranslations("adminLists");
  const getApiErrorText = useApiErrorText();
  const { query, page, changePage } = list;
  const { error, isRequestRunning, errorCount } = useQueryErrorWithRetry(query);
  // After a 401 or for a deleted account ExpiredSessionHandler loads the
  // login page, so these errors need no text.
  const shownError =
    isEndedSessionError(error) || isAccountDeletedError(error) ? null : error;
  const listPage = query.data;
  const pageCount = Math.max(listPage?.total_pages ?? 1, 1);
  const focusHandlers = useFocusAfterCardLeft(listPage, pageTitleId);

  /** Give the line that a screen reader reads out after each new list. */
  function getStatusText(): string {
    if (listPage === undefined) {
      return "";
    }
    return listPage.total_items === 0
      ? emptyText
      : translateLists("countText", { count: listPage.total_items });
  }

  return (
    <div className="flex min-w-0 flex-col gap-6" {...focusHandlers}>
      <h1 id={pageTitleId} tabIndex={-1} className="text-h1 text-foreground">
        {title}
      </h1>
      <p className="text-body text-foreground">{introText}</p>

      {/* The hints of the fields have too little contrast on the coloured
          background of the page, so the form stands on a card. */}
      <Card>
        <CardContent className="flex min-w-0 flex-col gap-4">
          {children}
        </CardContent>
      </Card>

      {shownError !== null && (
        <div className="flex flex-col items-start gap-4">
          <Alert key={errorCount} variant="error">
            <AlertTitle>{translateLists("listErrorTitle")}</AlertTitle>
            <AlertDescription>{getApiErrorText(shownError)}</AlertDescription>
          </Alert>
          {/* While it loads it still catches the mouse, or a second click
              would take its focus away (MEMORY K-122). */}
          <Button
            id={retryButtonId}
            type="button"
            variant="outline"
            className="data-disabled:aria-busy:pointer-events-auto"
            isLoading={isRequestRunning}
            focusableWhenDisabled
            onClick={() =>
              void retryAndMoveFocus(query.refetch, retryButtonId, pageTitleId)
            }
          >
            {translateLists("retryButton")}
          </Button>
        </div>
      )}

      {listPage === undefined && shownError === null && (
        <LoadingText text={translateLists("loadingText")} />
      )}

      <p role="status" className="text-body text-foreground">
        {getStatusText()}
      </p>

      {listPage !== undefined && listPage.items.length > 0 && (
        <>
          {renderCards(listPage, query.isPlaceholderData)}
          <PageNavigation
            page={page}
            pageCount={pageCount}
            label={translateLists("pagesLabel")}
            previousPageText={translateLists("previousPageButton")}
            nextPageText={translateLists("nextPageButton")}
            shownPageText={translateLists("pageText", {
              page: listPage.page,
              pageCount,
            })}
            onChangePage={changePage}
          />
        </>
      )}
    </div>
  );
}
