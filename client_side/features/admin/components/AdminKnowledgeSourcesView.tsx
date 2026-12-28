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
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { LoadingText } from "@/components/ui/LoadingText";
import { PageNavigation } from "@/components/ui/PageNavigation";
import { KnowledgeSourceCreateForm } from "@/features/admin/components/KnowledgeSourceCreateForm";
import { KnowledgeSourceEditForm } from "@/features/admin/components/KnowledgeSourceEditForm";
import { KnowledgeSourceFileForm } from "@/features/admin/components/KnowledgeSourceFileForm";
import { KnowledgeSourceFilterFields } from "@/features/admin/components/KnowledgeSourceFilterFields";
import { KnowledgeSourceList } from "@/features/admin/components/KnowledgeSourceList";
import { RecrawlIntervalCard } from "@/features/admin/components/RecrawlIntervalCard";
import { useAdminAuthorities } from "@/features/admin/hooks/useAdminAuthorities";
import { useFocusAfterCardLeft } from "@/features/admin/hooks/useFocusAfterCardLeft";
import { useKnowledgeSourceActions } from "@/features/admin/hooks/useKnowledgeSourceActions";
import { useKnowledgeSourceErrorText } from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import {
  knowledgeSourcesTitleId,
  newKnowledgeSourceButtonId,
  useKnowledgeSourceForms,
  type KnowledgeSourceFormCloseHandler,
  type KnowledgeSourceStatus,
} from "@/features/admin/hooks/useKnowledgeSourceForms";
import { useKnowledgeSourceList } from "@/features/admin/hooks/useKnowledgeSourceList";
import { retryAndMoveFocus } from "@/lib/retry-focus";
import { useQueryErrorWithRetry } from "@/lib/useQueryErrorWithRetry";

// The id of the button that loads the list again after an error.
const retryButtonId = "knowledge-sources-retry";

// The status text after a form closed or an action ended; a Cancel needs no
// text.
const statusTextKeys = {
  created: "createdText",
  saved: "savedText",
  fileReplaced: "fileReplacedText",
  unchanged: "noChangesText",
  cancelled: undefined,
  reindexed: "reindexedText",
  deleted: "deletedText",
  gone: "goneText",
} as const satisfies Record<KnowledgeSourceStatus, string | undefined>;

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
  const {
    formState,
    closeResult,
    closedSourceTitle,
    openForm,
    closeForm,
    showStatus,
    clearStatus,
  } = useKnowledgeSourceForms();
  const actions = useKnowledgeSourceActions({ showStatus, clearStatus });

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

  const statusTextKey =
    closeResult === null ? undefined : statusTextKeys[closeResult];
  const listErrorText = getErrorText(error);
  const sourcePage = query.data;
  const pageCount = Math.max(sourcePage?.total_pages ?? 1, 1);
  const isFiltered =
    filters.authorityId !== null || filters.indexingStatus !== null;
  const focusHandlers = useFocusAfterCardLeft(
    sourcePage,
    knowledgeSourcesTitleId,
  );

  return (
    <div className="flex min-w-0 flex-col gap-6" {...focusHandlers}>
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
          <RecrawlIntervalCard />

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
                onClick={() =>
                  void retryAndMoveFocus(
                    query.refetch,
                    retryButtonId,
                    knowledgeSourcesTitleId,
                  )
                }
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
                receivedAt={sourcePage.receivedAt}
                reindexStates={actions.reindexStates}
                onReindex={(source) => void actions.reindexSource(source)}
                onDelete={actions.askToDelete}
                authorities={authorities}
                isBusy={query.isPlaceholderData}
                onEdit={(source) => {
                  openForm({ mode: "edit", source });
                }}
                onReplaceFile={(source) => {
                  openForm({ mode: "replaceFile", source });
                }}
              />
              <PageNavigation
                page={page}
                pageCount={pageCount}
                label={translateSources("pagesLabel")}
                previousPageText={translateSources("previousPageButton")}
                nextPageText={translateSources("nextPageButton")}
                shownPageText={translateSources("pageText", {
                  page: sourcePage.page,
                  pageCount,
                })}
                onChangePage={changePage}
              />
            </>
          )}
        </>
      )}

      {/* Outside the list: a new list can remove the card behind the dialog,
          but never the dialog itself. */}
      {actions.deleteTarget !== null && (
        <ConfirmDialog
          title={translateSources("deleteDialogTitle")}
          description={translateSources.rich("deleteDialogText", {
            name: actions.deleteTarget.title,
            german: (chunks) => <span lang="de">{chunks}</span>,
          })}
          confirmText={translateSources("deleteConfirmButton")}
          cancelText={translateSources("cancelButton")}
          isRunning={actions.isDeleteRunning}
          errorTitle={translateSources("deleteErrorTitle")}
          errorText={getErrorText(actions.deleteError)}
          onConfirm={() => void actions.confirmDelete()}
          onCancel={actions.cancelDelete}
        />
      )}
    </div>
  );
}
