"use client";

/**
 * The Previous and Next buttons of a list with pages and a text such as
 * "Page 1 of 3" (SCREENS S-11, S-18; API_DESIGN §1.6).
 */
import { Button } from "@/components/ui/button";

/** The props of {@link PageNavigation}. */
export type PageNavigationProps = {
  /** The chosen page, starting at 1. */
  page: number;
  /** How many pages there are. */
  pageCount: number;
  /** The name of the navigation for screen readers. */
  label: string;
  /** The text of the button to the page before. */
  previousPageText: string;
  /** The text of the button to the next page. */
  nextPageText: string;
  /**
   * Which page the list shows, for example "Page 1 of 3"; the old page while
   * another one loads.
   */
  shownPageText: string;
  /** Called with the page to show. */
  onChangePage: (page: number) => void;
};

/**
 * The page navigation. The page text is a status, so a screen reader reads
 * it out when the new page is there; a new list of the same page changes
 * nothing in it and stays silent.
 *
 * @param props - See {@link PageNavigationProps}.
 * @returns The navigation element.
 */
export function PageNavigation({
  page,
  pageCount,
  label,
  previousPageText,
  nextPageText,
  shownPageText,
  onChangePage,
}: PageNavigationProps) {
  // A button that blocks at the first or last page keeps the focus.
  return (
    <nav aria-label={label} className="flex flex-wrap items-center gap-3">
      <Button
        type="button"
        variant="outline"
        disabled={page <= 1}
        focusableWhenDisabled
        onClick={() => {
          onChangePage(page - 1);
        }}
      >
        {previousPageText}
      </Button>
      <p role="status" className="text-body text-foreground">
        {shownPageText}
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
        {nextPageText}
      </Button>
    </nav>
  );
}
