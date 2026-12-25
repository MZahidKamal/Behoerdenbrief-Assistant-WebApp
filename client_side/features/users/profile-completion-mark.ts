/**
 * The mark "this account just completed its profile" (SCREENS S-08, S-09;
 * MEMORY D-327). The save happens on `/complete-profile`, but the route
 * guard leads to the home page at once, so the message is shown there. The
 * mark is only in the memory of the query cache: a reload, a logout and a
 * user change remove it (MEMORY D-146), and it is never in the URL or in the
 * browser storage.
 */
import type { QueryClient } from "@tanstack/react-query";

import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";

// The value is the id of the account.
const profileCompletionMarkKey = ["users", "profile-completion-mark"] as const;

/**
 * Set the mark when a saved change completed the profile. Call it before the
 * new account goes into the cache; a change of a complete profile sets
 * nothing.
 *
 * @param queryClient - The query client of the page.
 * @param savedAccount - The answer of the save.
 */
export function markProfileCompletion(
  queryClient: QueryClient,
  savedAccount: OwnAccount,
): void {
  const accountBefore =
    queryClient.getQueryData<OwnAccount>(ownAccountQueryKey);
  if (
    accountBefore?.id === savedAccount.id &&
    !accountBefore.is_profile_complete &&
    savedAccount.is_profile_complete
  ) {
    queryClient.setQueryData(profileCompletionMarkKey, savedAccount.id);
  }
}

/**
 * Check whether the shown account just completed its profile.
 *
 * @param queryClient - The query client of the page.
 * @returns True while the mark is there and belongs to the shown account.
 */
export function hasProfileCompletionMark(queryClient: QueryClient): boolean {
  const markedAccountId = queryClient.getQueryData<string>(
    profileCompletionMarkKey,
  );
  return (
    markedAccountId !== undefined &&
    markedAccountId ===
      queryClient.getQueryData<OwnAccount>(ownAccountQueryKey)?.id
  );
}

/**
 * Remove the mark, so the message shows only once.
 *
 * @param queryClient - The query client of the page.
 */
export function removeProfileCompletionMark(queryClient: QueryClient): void {
  queryClient.removeQueries({ queryKey: profileCompletionMarkKey, exact: true });
}
