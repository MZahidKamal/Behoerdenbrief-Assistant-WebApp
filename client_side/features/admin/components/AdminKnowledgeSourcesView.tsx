"use client";

/**
 * The content of the admin source page (SCREENS S-18; PRD AD-02 to AD-05):
 * the list of knowledge sources with its filters and pages, and the forms to
 * add a source, change it and replace its file. A form opens in place of the
 * list. Built from Design System parts until the S-18 design comes (MEMORY
 * D-326).
 */
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LoadingText } from "@/components/ui/LoadingText";
import { KnowledgeSourceCreateForm } from "@/features/admin/components/KnowledgeSourceCreateForm";
import { KnowledgeSourceEditForm } from "@/features/admin/components/KnowledgeSourceEditForm";
import { KnowledgeSourceFileForm } from "@/features/admin/components/KnowledgeSourceFileForm";
import { KnowledgeSourceFilterFields } from "@/features/admin/components/KnowledgeSourceFilterFields";
import { KnowledgeSourceList } from "@/features/admin/components/KnowledgeSourceList";
import { KnowledgeSourcePageNavigation } from "@/features/admin/components/KnowledgeSourcePageNavigation";
import { useAdminAuthorities } from "@/features/admin/hooks/useAdminAuthorities";
import { useKnowledgeSourceErrorText } from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import {
  knowledgeSourcesTitleId,
  newKnowledgeSourceButtonId,
  useKnowledgeSourceForms,
  type KnowledgeSourceFormCloseHandler,
  type KnowledgeSourceFormCloseResult,
} from "@/features/admin/hooks/useKnowledgeSourceForms";
import { useKnowledgeSourceList } from "@/features/admin/hooks/useKnowledgeSourceList";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

// The id of the button that loads the list again after an error.
const retryButtonId = "knowledge-sources-retry";

// The status text after a form closed; a Cancel needs no text.
const statusTextKeys = {
  created: "createdText",
  saved: "savedText",
  fileReplaced: "fileReplacedText",
  unchanged: "noChangesText",
  cancelled: undefined,
} as const satisfies Record<KnowledgeSourceFormCloseResult, string | undefined>;

/**
 * The source page content. It shows only after AdminRouteGuard let the admin
 * in, so the authority list is normally known already.
 *
 * @returns The title, the texts, and the list or the open form.
 */
export function AdminKnowledgeSourcesView() {
  const translateSources = useTranslations("adminKnowledgeSources");
  const getErrorText = useKnowledgeSourceErrorText();
  const authorities = useAdminAuthorities().data?.items ?? [];
  const { query, filters, page, changeFilters, changePage } =
    useKnowledgeSourceList();
  const { error, isRequestRunning, errorCount } = useQueryErrorWithRetry(query);
  const { formState, closeResult, closedSourceTitle, openForm, closeForm } =
    useKnowledgeSourceForms();

  // A new source is the newest one, so it is on page 1.
  const closeCreateForm: KnowledgeSourceFormCloseHandler = (
    formCloseResult,
    sourceTitle,
  ) => {
    if (formCloseResult === "created") {
      changePage(1);
    }
    closeForm(formCloseResult, sourceTitle);
  };

  // The retry button vanishes with the error, so the title takes the focus,
  // unless the admin went on to another element.
  async function loadListAgain() {
    const { isSuccess } = await query.refetch();
    const focusedElement = document.activeElement;
    // Without the button, the browser gives the focus to the body.
    const isFocusOnButton =
      focusedElement === document.body || focusedElement?.id === retryButtonId;
    if (isSuccess && isFocusOnButton) {
      document.getElementById(knowledgeSourcesTitleId)?.focus();
    }
  }

  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];
  const listErrorText = getErrorText(error);
  const sourcePage = query.data;
  const isFiltered =
    filters.authorityId !== null || filters.indexingStatus !== null;

  return (
    <div className="flex min-w-0 flex-col gap-6">
      <h1
        id={knowledgeSourcesTitleId}
        tabIndex={-1}
        className="text-h1 text-foreground"
      >
        {translateSources("title")}
      </h1>
      <p className="text-body text-foreground">
        {translateSources("introText")}
      </p>

      {/* How the last form closed; screen readers read it out. */}
      <p role="status" className="text-body wrap-anywhere text-foreground">
        {statusTextKey === undefined
          ? ""
          : translateSources(statusTextKey, { name: closedSourceTitle })}
      </p>

      {formState.mode === "create" && (
        <KnowledgeSourceCreateForm
          authorities={authorities}
          initialAuthorityId={filters.authorityId}
          onClosed={closeCreateForm}
        />
      )}
      {formState.mode === "edit" && (
        <KnowledgeSourceEditForm
          source={formState.source}
          onClosed={closeForm}
        />
      )}
      {formState.mode === "replaceFile" && (
        <KnowledgeSourceFileForm
          source={formState.source}
          onClosed={closeForm}
        />
      )}

      {formState.mode === "closed" && (
        <>
          <Button
            id={newKnowledgeSourceButtonId}
            type="button"
            className="self-start"
            onClick={() => {
              openForm({ mode: "create" });
            }}
          >
            {translateSources("newButton")}
          </Button>

          <KnowledgeSourceFilterFields
            authorities={authorities}
            filters={filters}
            onChange={changeFilters}
          />

          {/* A failed poll keeps the last list below the error. */}
          {listErrorText !== null && (
            <div className="flex flex-col items-start gap-4">
              <Alert key={errorCount} variant="error">
                <AlertTitle>{translateSources("listErrorTitle")}</AlertTitle>
                <AlertDescription>{listErrorText}</AlertDescription>
              </Alert>
              <Button
                id={retryButtonId}
                type="button"
                variant="outline"
                isLoading={isRequestRunning}
                focusableWhenDisabled
                onClick={() => void loadListAgain()}
              >
                {translateSources("retryButton")}
              </Button>
            </div>
          )}

          {sourcePage === undefined && listErrorText === null && (
            <LoadingText text={translateSources("loadingText")} />
          )}

          {sourcePage !== undefined && sourcePage.items.length === 0 && (
            <p role="status" className="text-body text-foreground">
              {translateSources(isFiltered ? "emptyFilterText" : "emptyText")}
            </p>
          )}

          {sourcePage !== undefined && sourcePage.items.length > 0 && (
            <>
              <KnowledgeSourceList
                sources={sourcePage.items}
                authorities={authorities}
                isBusy={query.isPlaceholderData}
                onEdit={(source) => {
                  openForm({ mode: "edit", source });
                }}
                onReplaceFile={(source) => {
                  openForm({ mode: "replaceFile", source });
                }}
              />
              <KnowledgeSourcePageNavigation
                page={page}
                loadedPage={sourcePage.page}
                pageCount={Math.max(sourcePage.total_pages, 1)}
                onChangePage={changePage}
              />
            </>
          )}
        </>
      )}
    </div>
  );
}
