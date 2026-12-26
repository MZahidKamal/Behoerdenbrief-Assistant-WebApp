"use client";

/**
 * The list of knowledge sources on the admin source page (SCREENS S-18; PRD
 * AD-04): one card for each source with its title, authority, type, status,
 * error, text chunks and dates, and the buttons to change it. A list of
 * cards needs no sideways scroll on a phone (DESIGN_HANDOFF §5).
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { AdminAuthority } from "@/features/admin/authority-types";
import type { ReindexState } from "@/features/admin/hooks/useKnowledgeSourceActions";
import { useReindexErrorText } from "@/features/admin/hooks/useKnowledgeSourceFormErrors";
import {
  getDeleteButtonId,
  getEditSourceButtonId,
  getReindexButtonId,
  getReplaceFileButtonId,
} from "@/features/admin/hooks/useKnowledgeSourceForms";
import {
  statusBadgeVariants,
  statusMessageKeys,
  typeMessageKeys,
} from "@/features/admin/knowledge-source-labels";
import { getSearchUse } from "@/features/admin/knowledge-source-search-use";
import type { KnowledgeSource } from "@/features/admin/knowledge-source-types";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";
import { cn } from "@/lib/class-name-merge";

/** One label with its value in a source card. */
function SourceDetail({
  label,
  isWide = false,
  children,
}: {
  label: string;
  /** True for a long value that takes the whole width of the card. */
  isWide?: boolean;
  children: ReactNode;
}) {
  return (
    <div className={cn("min-w-0", isWide && "md:col-span-2")}>
      <dt className="text-small text-muted-foreground">{label}</dt>
      <dd className="text-body wrap-anywhere text-foreground">{children}</dd>
    </div>
  );
}

/**
 * Quiet lines about text that the search does not have: PDF pages without text
 * and linked PDFs that were skipped. Nothing shows when there is nothing to
 * say (SCREENS S-18).
 */
function SourceReadingNotes({ source }: { source: KnowledgeSource }) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const emptyPageCount = source.empty_page_count ?? 0;
  const skippedPdfCount = source.skipped_document_count ?? 0;
  if (emptyPageCount === 0 && skippedPdfCount === 0) {
    return null;
  }
  return (
    <div className="flex flex-col gap-1 text-small text-muted-foreground">
      {emptyPageCount > 0 && (
        <p>
          {translateSources("emptyPagesText", {
            emptyPageCount,
            pageCount: source.page_count ?? emptyPageCount,
          })}
        </p>
      )}
      {skippedPdfCount > 0 && (
        <p>{translateSources("skippedPdfsText", { skippedPdfCount })}</p>
      )}
    </div>
  );
}

/**
 * A clear line about what the search still uses, only for a source with a
 * problem (SCREENS S-18; PRD AD-04).
 */
function SourceSearchNote({
  source,
  currentTime,
}: {
  source: KnowledgeSource;
  /** The browser clock when the list came, in milliseconds. */
  currentTime: number;
}) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const searchUse = getSearchUse(source, currentTime);
  if (searchUse === null) {
    return null;
  }
  return (
    <p className="text-body text-foreground">
      {searchUse.kind === "until" &&
        translateSources("searchUntilText", {
          date: formatTimeStampAsGermanDate(searchUse.endTimeStamp),
        })}
      {searchUse.kind === "ended" && translateSources("searchEndedText")}
      {searchUse.kind === "nothing" && translateSources("searchNothingText")}
    </p>
  );
}

/** The props of the source list. */
type KnowledgeSourceListProps = {
  /** The sources of this page, in the order the server gave them. */
  sources: readonly KnowledgeSource[];
  /** The browser clock when the list came, in milliseconds. */
  receivedAt: number;
  /** All authorities; a source only has the id of its authority. */
  authorities: readonly AdminAuthority[];
  /** True while another page or filter loads and the old list still shows. */
  isBusy: boolean;
  /** Called when the Edit button of a source is pressed. */
  onEdit: (source: KnowledgeSource) => void;
  /** Called when the Replace file button of a PDF source is pressed. */
  onReplaceFile: (source: KnowledgeSource) => void;
  /** The state of "Index again" by source id. */
  reindexStates: Readonly<Partial<Record<string, ReindexState>>>;
  /** Called when the Index again button of a source is pressed. */
  onReindex: (source: KnowledgeSource) => void;
  /** Called when the Delete button of a source is pressed. */
  onDelete: (source: KnowledgeSource) => void;
};

/**
 * The list of source cards.
 *
 * @param props - See {@link KnowledgeSourceListProps}.
 * @returns The list of cards.
 */
export function KnowledgeSourceList({
  sources,
  receivedAt,
  authorities,
  isBusy,
  onEdit,
  onReplaceFile,
  reindexStates,
  onReindex,
  onDelete,
}: KnowledgeSourceListProps) {
  const translateSources = useTranslations("adminKnowledgeSources");
  const translateErrors = useTranslations("errors");
  const getReindexErrorText = useReindexErrorText();

  /** Give a time stamp as a German date, or a text when there is none. */
  function formatDate(timeStamp: string | null, emptyText: string): string {
    return timeStamp === null
      ? emptyText
      : formatTimeStampAsGermanDate(timeStamp);
  }

  return (
    <ul
      aria-label={translateSources("listLabel")}
      aria-busy={isBusy || undefined}
      className="flex flex-col gap-4"
    >
      {sources.map((source) => {
        const authorityName = authorities.find(
          (authority) => authority.id === source.authority_id,
        )?.display_name;
        const reindexState = reindexStates[source.id];
        const reindexErrorText = getReindexErrorText(
          reindexState?.error ?? null,
        );
        return (
          <li key={source.id}>
            <Card>
              <CardContent className="flex min-w-0 flex-col gap-4">
                <h2 lang="de" className="text-h3 wrap-anywhere text-foreground">
                  {source.title}
                </h2>

                <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
                  <SourceDetail label={translateSources("authorityLabel")}>
                    {/* An authority that was added after the authority list
                        was loaded has no name here yet. */}
                    {authorityName === undefined ? (
                      translateSources("authorityUnknown")
                    ) : (
                      <span lang="de">{authorityName}</span>
                    )}
                  </SourceDetail>
                  <SourceDetail label={translateSources("typeLabel")}>
                    {translateSources(typeMessageKeys[source.source_type])}
                  </SourceDetail>
                  <SourceDetail label={translateSources("statusLabel")}>
                    <Badge variant={statusBadgeVariants[source.indexing_status]}>
                      {translateSources(
                        statusMessageKeys[source.indexing_status],
                      )}
                    </Badge>
                  </SourceDetail>
                  <SourceDetail label={translateSources("chunksLabel")}>
                    {source.chunk_count}
                  </SourceDetail>
                  {source.error_code !== null && (
                    <SourceDetail label={translateSources("errorLabel")} isWide>
                      {/* The shared text of this code is about the upload of a
                          letter, but a source can also be a web page. */}
                      {source.error_code === "malware_detected"
                        ? translateSources("malwareDetectedText")
                        : translateErrors(source.error_code)}
                    </SourceDetail>
                  )}
                  <SourceDetail label={translateSources("lastIndexedLabel")}>
                    {formatDate(
                      source.last_indexed_at,
                      translateSources("notIndexedYet"),
                    )}
                  </SourceDetail>
                  {source.source_type === "url" && (
                    <SourceDetail label={translateSources("nextCrawlLabel")}>
                      {formatDate(
                        source.next_crawl_at,
                        translateSources("noNextCrawl"),
                      )}
                    </SourceDetail>
                  )}
                  {/* Text, not a link: the page of an address can change, so
                      nobody opens it from here by mistake. */}
                  {source.source_url !== null && (
                    <SourceDetail
                      label={translateSources("addressLabel")}
                      isWide
                    >
                      {source.source_url}
                    </SourceDetail>
                  )}
                </dl>
                <SourceSearchNote source={source} currentTime={receivedAt} />
                <SourceReadingNotes source={source} />

                {reindexErrorText !== null && (
                  <Alert variant="error">
                    <AlertTitle>
                      {translateSources("reindexErrorTitle")}
                    </AlertTitle>
                    <AlertDescription>{reindexErrorText}</AlertDescription>
                  </Alert>
                )}

                {/* The buttons name their source for screen readers; the
                    visible word stays inside the name. They stay usable
                    while the source is processed, so a new list never takes
                    the focus away; the server refuses such a change. */}
                <div className="flex flex-col gap-3 md:flex-row md:flex-wrap">
                  <Button
                    id={getEditSourceButtonId(source.id)}
                    type="button"
                    variant="outline"
                    aria-label={translateSources("editButtonLabel", {
                      name: source.title,
                    })}
                    onClick={() => {
                      onEdit(source);
                    }}
                  >
                    {translateSources("editButton")}
                  </Button>
                  {source.source_type === "pdf" && (
                    <Button
                      id={getReplaceFileButtonId(source.id)}
                      type="button"
                      variant="outline"
                      aria-label={translateSources("replaceFileButtonLabel", {
                        name: source.title,
                      })}
                      onClick={() => {
                        onReplaceFile(source);
                      }}
                    >
                      {translateSources("replaceFileButton")}
                    </Button>
                  )}
                  {/* While it loads it still catches the mouse, or the second
                      click of a double click would take its focus away. */}
                  <Button
                    id={getReindexButtonId(source.id)}
                    type="button"
                    variant="outline"
                    className="data-disabled:aria-busy:pointer-events-auto"
                    isLoading={reindexState?.isRunning ?? false}
                    aria-label={translateSources("reindexButtonLabel", {
                      name: source.title,
                    })}
                    onClick={() => {
                      onReindex(source);
                    }}
                  >
                    {translateSources("reindexButton")}
                  </Button>
                  <Button
                    id={getDeleteButtonId(source.id)}
                    type="button"
                    variant="outline"
                    aria-label={translateSources("deleteButtonLabel", {
                      name: source.title,
                    })}
                    onClick={() => {
                      onDelete(source);
                    }}
                  >
                    {translateSources("deleteButton")}
                  </Button>
                </div>
              </CardContent>
            </Card>
          </li>
        );
      })}
    </ul>
  );
}
