/**
 * Hook of the admin source list (SCREENS S-18; PRD AD-04): one page of
 * `GET /api/v1/admin/knowledge-sources` with its two filters (API_DESIGN
 * §5.3). It loads the page again while a source on it is still worked on
 * (API_DESIGN §1.7, MEMORY D-147).
 */
import { keepPreviousData, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { recheckAdminAccessAfterRefusal } from "@/features/admin/admin-authority-list-refresh";
import { knowledgeSourceListQueryKey } from "@/features/admin/knowledge-source-list-refresh";
import type {
  IndexingStatus,
  KnowledgeSourcePage,
} from "@/features/admin/knowledge-source-types";
import { requestApi } from "@/lib/api";
import { useAuthSession } from "@/lib/AuthSessionProvider";
import { usePollingQuery } from "@/lib/usePollingQuery";

/** The filters of the list; `null` shows all. */
export type KnowledgeSourceFilters = {
  /** Only the sources of this authority. */
  authorityId: string | null;
  /** Only the sources with this status. */
  indexingStatus: IndexingStatus | null;
};

/** One page of the list, with the time when it came. */
export type ReceivedKnowledgeSourcePage = KnowledgeSourcePage & {
  /**
   * The browser clock in milliseconds, taken once for each new list. So no
   * component reads the clock during render, and the old list that still
   * shows while another page loads keeps its own time.
   */
  receivedAt: number;
};

const noFilters: KnowledgeSourceFilters = {
  authorityId: null,
  indexingStatus: null,
};

/**
 * Give the source list with its filters and page number.
 *
 * @returns `query` (the TanStack Query result; while another page or filter
 *   loads, it still has the last list), `filters`, `page`, and the functions
 *   `changeFilters` (goes to page 1) and `changePage`.
 */
export function useKnowledgeSourceList() {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  const [filters, setFilters] = useState(noFilters);
  const [page, setPage] = useState(1);

  const query = usePollingQuery({
    queryKey: [...knowledgeSourceListQueryKey, filters, page],
    queryFn: async ({ signal }): Promise<ReceivedKnowledgeSourcePage> => {
      try {
        const sourcePage = await requestApi("/api/v1/admin/knowledge-sources", {
          method: "GET",
          accessToken: await getAccessToken(),
          queryParameters: {
            authority_id: filters.authorityId ?? undefined,
            indexing_status: filters.indexingStatus ?? undefined,
            page,
          },
          signal,
        });
        return { ...sourcePage, receivedAt: Date.now() };
      } catch (error) {
        recheckAdminAccessAfterRefusal(queryClient, error);
        throw error;
      }
    },
    getBackgroundStatuses: (sourcePage) =>
      sourcePage.items.map((source) => source.indexing_status),
    placeholderData: keepPreviousData,
  });

  // A page can lose its last source, for example when a source got another
  // status. Then the list goes to the last page that exists. This is set
  // during render (React's pattern for a state that depends on new data).
  const lastExistingPage = Math.max(1, query.data?.total_pages ?? page);
  if (
    query.data !== undefined &&
    !query.isPlaceholderData &&
    query.data.items.length === 0 &&
    page > lastExistingPage
  ) {
    setPage(lastExistingPage);
  }

  /** Set one or both filters; another filter starts at page 1. */
  function changeFilters(changedFilters: Partial<KnowledgeSourceFilters>) {
    setFilters((currentFilters) => ({ ...currentFilters, ...changedFilters }));
    setPage(1);
  }

  return { query, filters, page, changeFilters, changePage: setPage };
}
