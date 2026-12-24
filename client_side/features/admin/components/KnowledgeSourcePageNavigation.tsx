"use client";

/**
 * The Previous and Next buttons of the admin source list with "Page 1 of 3"
 * (SCREENS S-18).
 */
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";

/** The props of the page navigation. */
type KnowledgeSourcePageNavigationProps = {
  /** The chosen page, starting at 1. */
  page: number;
  /** The page that the list shows; the old one while another page loads. */
  loadedPage: number;
  /** How many pages there are. */
  pageCount: number;
  /** Called with the page to show. */
  onChangePage: (page: number) => void;
};

/**
 * The page navigation. The page text is a status, so a screen reader reads
 * it out when the new page is there; a new list of the same page changes
 * nothing in it and stays silent.
 *
 * @param props - See {@link KnowledgeSourcePageNavigationProps}.
 * @returns The navigation element.
 */
export function KnowledgeSourcePageNavigation({
  page,
  loadedPage,
  pageCount,
  onChangePage,
}: KnowledgeSourcePageNavigationProps) {
  const translateSources = useTranslations("adminKnowledgeSources");
  // A button that blocks at the first or last page keeps the focus.
  return (
    <nav
      aria-label={translateSources("pagesLabel")}
      className="flex flex-wrap items-center gap-3"
    >
      <Button
        type="button"
        variant="outline"
        disabled={page <= 1}
        focusableWhenDisabled
        onClick={() => {
          onChangePage(page - 1);
        }}
      >
        {translateSources("previousPageButton")}
      </Button>
      <p role="status" className="text-body text-foreground">
        {translateSources("pageText", { page: loadedPage, pageCount })}
      </p>
      <Button
        type="button"
        variant="outline"
        disabled={page >= pageCount}
        focusableWhenDisabled
        onClick={() => {
          onChangePage(page + 1);
        }}
      >
        {translateSources("nextPageButton")}
      </Button>
    </nav>
  );
}
