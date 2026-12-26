/**
 * Hook that logs out of this browser with Supabase Auth (SECURITY §4.2,
 * MEMORY D-234).
 */
import { useMutation } from "@tanstack/react-query";

import { endBrowserSession } from "@/lib/browser-logout";
import {
  rememberDeliberateLogout,
  takeDeliberateLogout,
} from "@/lib/session-end";

/**
 * Give a mutation that ends this browser's session.
 *
 * With scope `local`, Supabase removes the session from the browser
 * before it asks the server to revoke the refresh token. So an `error` in
 * the answer (for example no network) does not keep the user logged in,
 * and it is not shown. ExpiredSessionHandler leads to the login page once
 * the request has ended (`lib/browser-logout.ts`).
 *
 * @returns The TanStack Query mutation. Its `error` is set only when the
 *   logout threw, for example when the browser storage failed.
 */
export function useLogOut() {
  return useMutation({
    mutationFn: async (): Promise<void> => {
      rememberDeliberateLogout();
      try {
        await endBrowserSession();
      } catch (logoutError) {
        // The logout did not finish, so the mark must not stay for a
        // later ended session.
        takeDeliberateLogout();
        throw logoutError;
      }
    },
  });
}
