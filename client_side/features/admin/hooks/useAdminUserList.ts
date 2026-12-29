/**
 * Hook of the admin users page (SCREENS S-21; PRD AD-08): the list of
 * `GET /api/v1/admin/users` and its search form (API_DESIGN §5.7).
 */
import { useState } from "react";

import { useAdminList } from "@/features/admin/hooks/useAdminList";
import { useErrorSummaryFocus } from "@/features/admin/hooks/useErrorSummaryFocus";
import { readUserSearch } from "@/features/admin/user-search";
import { requestApi } from "@/lib/api";

/** What the users list shows; null shows all accounts. */
type AdminUserFilters = { searchText: string | null };

const allUsers: AdminUserFilters = { searchText: null };

/**
 * Give the users list with its search.
 *
 * @returns `list` (see useAdminList), `searchForm` with the typed text, its
 *   error state and the functions `changeText`, `checkText` (after the field
 *   lost the focus) and `search` (sends the text, only after its check).
 */
export function useAdminUserList() {
  const list = useAdminList({
    listName: "users",
    initialFilters: allUsers,
    requestPage: ({ filters, page, accessToken, signal }) =>
      requestApi("/api/v1/admin/users", {
        method: "GET",
        accessToken,
        queryParameters: { search: filters.searchText ?? undefined, page },
        signal,
      }),
  });

  const [typedText, setTypedText] = useState("");
  const [isTextChecked, setIsTextChecked] = useState(false);
  const [isSearchRefused, setIsSearchRefused] = useState(false);
  const { errorSummaryRef, focusErrorSummary } = useErrorSummaryFocus();

  const searchReading = readUserSearch(typedText);
  const hasError = isTextChecked && !searchReading.isUsable;

  /** Send the search from page 1, or show why the text cannot be used. */
  function search() {
    if (!searchReading.isUsable) {
      setIsTextChecked(true);
      setIsSearchRefused(true);
      focusErrorSummary();
      return;
    }
    setIsTextChecked(false);
    setIsSearchRefused(false);
    list.changeFilters({ searchText: searchReading.searchText });
  }

  return {
    list,
    searchForm: {
      typedText,
      hasError,
      isErrorSummaryShown: hasError && isSearchRefused,
      errorSummaryRef,
      changeText: setTypedText,
      checkText: () => {
        setIsTextChecked(true);
      },
      search,
    },
  };
}
