"use client";

/**
 * Ends the browser's session when the API no longer accepts it, and leads
 * to the login page when the session ends (SECURITY §4.2; SCREENS §1.1,
 * §2.3; MEMORY D-234). It shows nothing.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import {
  useAuthSession,
  type AuthSessionStatus,
} from "@/lib/AuthSessionProvider";
import {
  endBrowserSession,
  isLogoutRunning,
  waitForRunningLogouts,
} from "@/lib/browser-logout";
import { replaceLocation } from "@/lib/browser-navigation";
import {
  hasTwoFactorAssuranceLevel,
  isSecondFactorRequired,
} from "@/lib/second-factor-session";
import {
  buildLoginPathAfterAccountDeleted,
  buildLoginPathAfterPasswordChange,
  buildLoginPathAfterSessionEnd,
  buildLoginPathForProtectedPage,
  dashboardPath,
  isAccountDeletedError,
  isEndedSessionError,
  isLoginPath,
  isSecondFactorMissingError,
  loginPath,
  rememberAccountDeletedLogout,
  takeAccountDeletedLogout,
  takeDeliberateLogout,
  takePasswordChangedLogout,
} from "@/lib/session-end";
import { waitForSessionUpgrades } from "@/lib/session-upgrade";
import { getSupabaseAuthClient } from "@/lib/supabase";

/** Give the login path for this end of the session, and clear its marks. */
function takeLoginPathAfterSessionEnd(): string {
  const isDeliberateLogout = takeDeliberateLogout();
  const isPasswordChangedLogout = takePasswordChangedLogout();
  const isAccountDeletedLogout = takeAccountDeletedLogout();
  // After a new password from a reset link, the login page says that the
  // password was changed (SCREENS S-06).
  if (isPasswordChangedLogout) {
    return buildLoginPathAfterPasswordChange();
  }
  // After a `403 account_deleted`, the login page offers reactivation
  // (SCREENS §1.1).
  if (isAccountDeletedLogout) {
    return buildLoginPathAfterAccountDeleted();
  }
  return isDeliberateLogout
    ? loginPath
    : buildLoginPathAfterSessionEnd(window.location);
}

/**
 * Watches every query and mutation for a `401` and the login status for
 * the end of the session. Mount it once, inside AuthSessionProvider.
 *
 * @returns Nothing; the component has no output.
 */
export function ExpiredSessionHandler(): null {
  const queryClient = useQueryClient();
  const { status } = useAuthSession();
  const previousStatusRef = useRef<AuthSessionStatus>(status);
  // How many times a session has ended on this page.
  const sessionEndCountRef = useRef(0);

  // A 401 or a `403 account_deleted` from any query or mutation ends this
  // browser's session (SCREENS §1.1, §2.3). The login page handles its own
  // errors (useLogIn), so it is skipped there. The SIGNED_OUT event then
  // changes the status, and the effect below leads to the login page.
  useEffect(() => {
    function signOutWhenSessionEnded(error: unknown) {
      const isAccountDeleted = isAccountDeletedError(error);
      if (
        (!isEndedSessionError(error) && !isAccountDeleted) ||
        isLoginPath(window.location.pathname)
      ) {
        return;
      }
      // A deleted account leads to the login page with the reactivation
      // info instead of the session-ended info.
      if (isAccountDeleted) {
        rememberAccountDeletedLogout();
      }
      void endBrowserSession();
    }

    // A user endpoint refused a session without the 2FA step (SECURITY
    // §4.1, MEMORY D-211). The answer can be older than the session: while a
    // code check or a password change runs, wait for its end, then look at
    // the session of now.
    async function leadToSecondFactor(error: unknown, loadAgain?: () => void) {
      if (
        !isSecondFactorMissingError(error) ||
        isLoginPath(window.location.pathname)
      ) {
        return;
      }
      await waitForSessionUpgrades();
      const {
        data: { session },
      } = await getSupabaseAuthClient().getSession();
      if (session === null) {
        return;
      }
      if (hasTwoFactorAssuranceLevel(session)) {
        loadAgain?.();
        return;
      }
      // The login page asks a session that knows its factor for the code.
      if (isSecondFactorRequired(session)) {
        replaceLocation(buildLoginPathForProtectedPage(window.location));
        return;
      }
      // 2FA was turned on elsewhere, and this older session does not know
      // it. Only a new login tells Supabase Auth to ask for the code; the
      // effect below leads to the login page.
      await endBrowserSession();
    }

    const unsubscribeFromQueries = queryClient
      .getQueryCache()
      .subscribe((queryCacheEvent) => {
        if (
          queryCacheEvent.type === "updated" &&
          queryCacheEvent.action.type === "error"
        ) {
          const { queryKey } = queryCacheEvent.query;
          signOutWhenSessionEnded(queryCacheEvent.action.error);
          void leadToSecondFactor(queryCacheEvent.action.error, () => {
            void queryClient.refetchQueries({ queryKey, exact: true });
          });
        }
      });
    const unsubscribeFromMutations = queryClient
      .getMutationCache()
      .subscribe((mutationCacheEvent) => {
        if (
          mutationCacheEvent.type === "updated" &&
          mutationCacheEvent.action.type === "error"
        ) {
          signOutWhenSessionEnded(mutationCacheEvent.action.error);
          // A change is never sent twice by itself; its form shows the error.
          void leadToSecondFactor(mutationCacheEvent.action.error);
        }
      });

    return () => {
      unsubscribeFromQueries();
      unsubscribeFromMutations();
    };
  }, [queryClient]);

  // When a logged-in user becomes logged out (Logout button, logout in
  // another tab, a refresh refused by Supabase, or the 401 above), go to
  // the login page. A deliberate logout keeps no `next` path, so the next
  // person on this device does not land on the last user's page.
  useEffect(() => {
    const previousStatus = previousStatusRef.current;
    previousStatusRef.current = status;
    if (previousStatus !== "authenticated" || status !== "unauthenticated") {
      return;
    }

    // The marks belong to this end of the session, so they are read now and
    // not after the waiting below.
    const loginPathAfterSessionEnd = takeLoginPathAfterSessionEnd();
    if (isLoginPath(window.location.pathname)) {
      return;
    }
    sessionEndCountRef.current += 1;
    const sessionEndNumber = sessionEndCountRef.current;

    // Every way out is a full page load, not a client navigation: Next.js
    // keeps visited pages hidden with their state (Cache Components), and
    // only a new page clears that state and the cached queries of the
    // ended session (MEMORY D-237).
    // A logout in another tab and a session that Supabase refused have no
    // request in this tab, so nothing has to wait.
    if (!isLogoutRunning()) {
      replaceLocation(loginPathAfterSessionEnd);
      return;
    }

    // A new page would end the logout request, and the session would stay on
    // the server. The data of the user has left the page already (MEMORY
    // D-351).
    async function leaveAfterLogout() {
      await waitForRunningLogouts();
      // A later end of a session waits by itself, so one page loads.
      if (sessionEndNumber !== sessionEndCountRef.current) {
        return;
      }
      // Another tab can have logged in while this one waited. This page can
      // belong to the user before, so the new user starts at the home page.
      const hasNewSession = previousStatusRef.current !== "unauthenticated";
      replaceLocation(hasNewSession ? dashboardPath : loginPathAfterSessionEnd);
    }
    void leaveAfterLogout();
  }, [status]);

  return null;
}
