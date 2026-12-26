/**
 * Hook of the letter history (SCREENS S-11; PRD H-01): one page of
 * `GET /api/v1/letters` (API_DESIGN §4.5) with its number in the address, so
 * "back" and a reload keep the place. It loads the page again while the app
 * still works on a letter on it (API_DESIGN §1.7, MEMORY D-147).
 */
import { keepPreviousData } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef } from "react";

import {
  getLetterHistoryAddress,
  letterHistoryQueryKey,
  readLetterHistoryPage,
  type LetterListPage,
} from "@/features/letters/letter-history";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { usePollingQuery } from "@/lib/usePollingQuery";

/** The id of the list title, which takes the focus after a page change. */
export const letterHistoryListTitleId = "letter-history-list-title";

/**
 * Give one page of the letter history. It needs a `Suspense` above it,
 * because it reads the address.
 *
 * @returns `query` (the TanStack Query result; while another page loads, it
 *   still has the last one), `page`, and `changePage`, which opens a page
 *   and moves the focus to the list title when the page is there.
 */
export function useLetterHistory() {
  const router = useRouter();
  const page = readLetterHistoryPage(useSearchParams().get("page"));
  const { status, getAccessToken } = useAuthSession();
  // The page that a button asked for, until it is shown.
  const requestedPageRef = useRef<number | null>(null);

  const query = usePollingQuery({
    queryKey: [...letterHistoryQueryKey, page],
    queryFn: async ({ signal }): Promise<LetterListPage> =>
      requestApi("/api/v1/letters", {
        method: "GET",
        accessToken: await getAccessToken(),
        queryParameters: { page },
        signal,
      }),
    getBackgroundStatuses: (letterPage) =>
      letterPage.items.map((letter) => letter.processing_status),
    placeholderData: keepPreviousData,
    enabled: status === "authenticated",
  });

  // A page after the last one leads to the last one. The wrong address does
  // not stay in the history of the browser.
  const lastPage =
    query.data === undefined || query.isPlaceholderData
      ? null
      : Math.max(1, query.data.total_pages);
  useEffect(() => {
    if (lastPage !== null && page > lastPage) {
      router.replace(getLetterHistoryAddress(lastPage), { scroll: false });
    }
  }, [lastPage, page, router]);

  // A page that could not be loaded counts too: its error takes the place
  // of the list, and the pressed button is gone. A poll asks for no page,
  // so it never moves the focus.
  const isPageShown = !query.isPending && !query.isPlaceholderData;
  useEffect(() => {
    if (isPageShown && requestedPageRef.current === page) {
      requestedPageRef.current = null;
      document.getElementById(letterHistoryListTitleId)?.focus();
    }
  }, [isPageShown, page]);

  /** Open another page; the browser can go back to this one. */
  function changePage(newPage: number): void {
    requestedPageRef.current = newPage;
    router.push(getLetterHistoryAddress(newPage), { scroll: false });
  }

  return { query, page, changePage };
}
