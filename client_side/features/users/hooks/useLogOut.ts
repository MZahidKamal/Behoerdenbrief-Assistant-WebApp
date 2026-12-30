/**
 * Hook that logs out of this browser with Supabase Auth (SECURITY §4.2,
 * MEMORY D-234).
 */
import { useMutation } from "@tanstack/react-query";

import { endBrowserSession } from "@/lib/browser-logout";
import { runDeviceLeaveTasks } from "@/lib/device-leave";
import { noChangeMeta } from "@/lib/running-changes";
import {
  rememberDeliberateLogout,
  takeDeliberateLogout,
} from "@/lib/session-end";

/**
 * Give a mutation that ends this browser's session.
 *
 * The content of the user leaves the page at once, and the session leaves
 * the browser after three seconds at the latest, also without a network. So
 * an `error` in the answer of the server does not keep the user logged in,
 * and it is not shown. ExpiredSessionHandler leads to the login page once
 * the logout has ended (`lib/browser-logout.ts`).
 *
 * @returns The TanStack Query mutation. Its `error` is set only when the
 *   logout threw, for example when the browser storage failed.
 */
export function useLogOut() {
  return useMutation({
    meta: noChangeMeta,
    mutationFn: async (): Promise<void> => {
      rememberDeliberateLogout();
      runDeviceLeaveTasks();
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
