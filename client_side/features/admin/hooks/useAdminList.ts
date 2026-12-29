/**
 * Hook of the admin lists with pages: users, invoices, MCP access tokens and
 * the audit log (SCREENS S-21 to S-24; MEMORY D-353).
 *
 * Each loaded page of users or invoices writes an audit entry (API_DESIGN
 * §5.7), so a page loads only when the admin asks for it: on opening the
 * page, with a new search or filter, with another page and with "Try again".
 * The tokens write no entry, but they load by the same rule, and again after
 * the admin changed them.
 */
import {
  hashKey,
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";

import { recheckAdminAccessAfterRefusal } from "@/features/admin/admin-authority-list-refresh";
import { useAuthSession } from "@/lib/AuthSessionProvider";

/** What every page of such a list has (API_DESIGN §1.6). */
export type AdminListPage = {
  items: readonly unknown[];
  page: number;
  total_items: number;
  total_pages: number;
};

/** What one request of a list needs. */
export type AdminListRequest<TFilters> = {
  filters: TFilters;
  page: number;
  accessToken: string | undefined;
  signal: AbortSignal;
};

/** The options of {@link useAdminList}. */
type AdminListOptions<TFilters, TPage extends AdminListPage> = {
  /** The name of the list in the query key. */
  listName: string;
  /** The filters when the page opens. */
  initialFilters: TFilters;
  /** Sends the request of one page. */
  requestPage: (request: AdminListRequest<TFilters>) => Promise<TPage>;
};

/**
 * Give one page of an admin list.
 *
 * @param options - See {@link AdminListOptions}.
 * @returns `query` (while another page or filter loads, it still has the
 *   last list), `filters`, `page`, and the functions `changeFilters` (goes
 *   to page 1) and `changePage`.
 */
export function useAdminList<TFilters, TPage extends AdminListPage>({
  listName,
  initialFilters,
  requestPage,
}: AdminListOptions<TFilters, TPage>) {
  const queryClient = useQueryClient();
  const { getAccessToken } = useAuthSession();
  const [filters, setFilters] = useState(initialFilters);
  const [page, setPage] = useState(1);

  const query = useQuery({
    queryKey: ["admin", "lists", listName, filters, page],
    queryFn: async ({ signal }) => {
      try {
        return await requestPage({
          filters,
          page,
          accessToken: await getAccessToken(),
          signal,
        });
      } catch (error) {
        recheckAdminAccessAfterRefusal(queryClient, error);
        throw error;
      }
    },
    placeholderData: keepPreviousData,
    // Nothing loads by itself, also not after an error or when the network
    // comes back: "always" fails at once instead of waiting for it.
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
    networkMode: "always",
    // The lists hold personal data: a list that no page shows is removed.
    gcTime: 0,
  });

  // A page can lose its last entry. Then the list goes to the last page that
  // exists. This is set during render (React's pattern for a state that
  // depends on new data).
  const lastExistingPage = Math.max(1, query.data?.total_pages ?? page);
  if (
    query.data !== undefined &&
    !query.isPlaceholderData &&
    query.data.items.length === 0 &&
    page > lastExistingPage
  ) {
    setPage(lastExistingPage);
  }

  /** Show the list with these filters, from page 1. */
  function changeFilters(newFilters: TFilters) {
    // The same request again helps only after an error.
    if (query.isError && page === 1 && hashKey([newFilters]) === hashKey([filters])) {
      void query.refetch();
      return;
    }
    setFilters(newFilters);
    setPage(1);
  }

  return { query, filters, page, changeFilters, changePage: setPage };
}
