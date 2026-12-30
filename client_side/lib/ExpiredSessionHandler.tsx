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
  type SessionEndPage,
} from "@/lib/AuthSessionProvider";
import {
  endBrowserSession,
  isLogoutRunning,
  waitForRunningLogouts,
} from "@/lib/browser-logout";
import { replaceLocation } from "@/lib/browser-navigation";
import { runDeviceLeaveTasks } from "@/lib/device-leave";
import {
  hasTwoFactorAssuranceLevel,
  isSecondFactorRequired,
} from "@/lib/second-factor-session";
import {
  hasRunningChange,
  isChangeMutation,
  waitForRunningChanges,
} from "@/lib/running-changes";
import { runSessionDataCleanups } from "@/lib/session-data-cleanup";
import {
  buildLoginPathAfterAccountDeleted,
  buildLoginPathAfterPasswordChange,
  buildLoginPathAfterSessionEnd,
  buildLoginPathAfterUnconfirmedChange,
  buildLoginPathForProtectedPage,
  dashboardPath,
  isAccountDeletedError,
  isEndedSessionError,
  isLoginPath,
  isSecondFactorMissingError,
  loginPath,
  rememberAccountDeletedLogout,
  rememberUnconfirmedChange,
  takeAccountDeletedLogout,
  takeDeliberateLogout,
  takePasswordChangedLogout,
  takeUnconfirmedChange,
} from "@/lib/session-end";
import { readStoredSession } from "@/lib/session-storage";
import { getSupabaseAuthClient, type Session } from "@/lib/supabase";
import { waitAtMost } from "@/lib/time-limit";

// The longest time to ask Supabase for the session. It may refresh its token
// first, and that can take longer than this page should wait.
const sessionReadLimitInMilliseconds = 3000;

/**
 * Read the session of now; null also when it cannot be read in time. The
 * stored one is enough, also with an old token: the 2FA step is written in it.
 * So a refresh that was cut off never ends the session here (T-467). Supabase
 * is asked only when the browser has no storage.
 */
async function readSession(): Promise<Session | null> {
  const storedSession = readStoredSession();
  if (storedSession !== null) {
    return storedSession;
  }
  try {
    const answer = await waitAtMost(
      getSupabaseAuthClient().getSession(),
      sessionReadLimitInMilliseconds,
    );
    return answer?.data.session ?? null;
  } catch {
    return null;
  }
}

/**
 * Give the login path for this end of the session, or null when no page load
 * follows it. The marks are cleared in both cases.
 */
function takeLoginPathAfterSessionEnd(
  sessionEndPage: SessionEndPage | null,
): string | null {
  const isDeliberateLogout = takeDeliberateLogout();
  const isPasswordChangedLogout = takePasswordChangedLogout();
  const isAccountDeletedLogout = takeAccountDeletedLogout();
  const hasUnconfirmedChange = takeUnconfirmedChange();
  if (sessionEndPage === null) {
    return null;
  }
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
  if (isDeliberateLogout) {
    return loginPath;
  }
  return hasUnconfirmedChange
    ? buildLoginPathAfterUnconfirmedChange(sessionEndPage)
    : buildLoginPathAfterSessionEnd(sessionEndPage);
}

/**
 * Watches every query and mutation for a `401` and the login status for
 * the end of the session. Mount it once, inside AuthSessionProvider.
 *
 * @returns Nothing; the component has no output.
 */
export function ExpiredSessionHandler(): null {
  const queryClient = useQueryClient();
  const { status, sessionEndCount, sessionEndPage, hasLogoutFailed } =
    useAuthSession();
  const latestStatusRef = useRef<AuthSessionStatus>(status);
  const hasLogoutFailedRef = useRef(hasLogoutFailed);
  // The last end of a session that the effect below has seen.
  const seenSessionEndCountRef = useRef(sessionEndCount);
  // True when the next page is on its way, so only one page loads.
  const isLeavingRef = useRef(false);

  useEffect(() => {
    latestStatusRef.current = status;
    hasLogoutFailedRef.current = hasLogoutFailed;
  }, [status, hasLogoutFailed]);

  // A 401 or a `403 account_deleted` from any query or mutation ends this
  // browser's session (SCREENS §1.1, §2.3). The login page handles its own
  // errors (useLogIn), so it is skipped there. The SIGNED_OUT event then
  // changes the status, and the effect below leads to the login page.
  useEffect(() => {
    // True when a change got `403 mfa_required`; the user hears about it.
    let hasRefusedChange = false;

    // An answer that comes after the end of the session changes nothing: it
    // could end the new session of another tab. After a logout that the
    // browser refused, only the user starts the next one, or it would run
    // again and again.
    function canAnswerEndSession(): boolean {
      return (
        latestStatusRef.current !== "unauthenticated" &&
        !hasLogoutFailedRef.current &&
        !isLeavingRef.current &&
        !isLoginPath(window.location.pathname)
      );
    }

    // A missing 2FA step does not matter any more when a logout runs.
    function canAnswerLeadToSecondFactor(): boolean {
      return (
        canAnswerEndSession() && latestStatusRef.current !== "logging_out"
      );
    }

    // A real end of the session waits for no change of the user.
    function signOutWhenSessionEnded(error: unknown) {
      const isAccountDeleted = isAccountDeletedError(error);
      if (
        (!isEndedSessionError(error) && !isAccountDeleted) ||
        !canAnswerEndSession()
      ) {
        return;
      }
      // A deleted account leads to the login page with the reactivation
      // info instead of the session-ended info.
      if (isAccountDeleted) {
        rememberAccountDeletedLogout();
        runDeviceLeaveTasks();
      }
      // After an error the user is still logged in, and LogoutArea says so.
      void endBrowserSession().catch(takeAccountDeletedLogout);
    }

    // A user endpoint refused a session without the 2FA step (SECURITY
    // §4.1, MEMORY D-211). The session is still good, so running changes may
    // end first. The answer can also be older than the session: a code check
    // or a password change can lift it meanwhile.
    async function leadToSecondFactor(
      error: unknown,
      isChange: boolean,
      loadAgain?: () => void,
    ) {
      if (
        !isSecondFactorMissingError(error) ||
        !canAnswerLeadToSecondFactor()
      ) {
        return;
      }
      hasRefusedChange ||= isChange;
      const mutationCache = queryClient.getMutationCache();
      const areUploadsSaved = await waitForRunningChanges(mutationCache);
      const session = await readSession();
      if (!canAnswerLeadToSecondFactor()) {
        return;
      }
      if (session !== null && hasTwoFactorAssuranceLevel(session)) {
        hasRefusedChange = false;
        loadAgain?.();
        return;
      }
      const isChangeUnconfirmed =
        hasRefusedChange || !areUploadsSaved || hasRunningChange(mutationCache);
      // The login page asks a session that knows its factor for the code.
      if (session !== null && isSecondFactorRequired(session)) {
        isLeavingRef.current = true;
        // Without this, the browser asks a question when files are left.
        runSessionDataCleanups();
        replaceLocation(
          isChangeUnconfirmed
            ? buildLoginPathAfterUnconfirmedChange(window.location)
            : buildLoginPathForProtectedPage(window.location),
        );
        return;
      }
      // 2FA was turned on elsewhere, and this older session does not know
      // it. Only a new login tells Supabase Auth to ask for the code; the
      // effect below leads to the login page. A session that cannot be read
      // ends in the same way, or this page would wait for ever.
      if (isChangeUnconfirmed) {
        rememberUnconfirmedChange();
      }
      await endBrowserSession().catch(() => undefined);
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
          void leadToSecondFactor(queryCacheEvent.action.error, false, () => {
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
          void leadToSecondFactor(
            mutationCacheEvent.action.error,
            isChangeMutation(mutationCacheEvent.mutation),
          );
        }
      });

    return () => {
      unsubscribeFromQueries();
      unsubscribeFromMutations();
    };
  }, [queryClient]);

  // When a session of a logged-in user has ended (Logout button, logout in
  // another tab, a refresh refused by Supabase, or the 401 above), also
  // while a password change waits for its 2FA code, go to the login page. A
  // deliberate logout keeps no `next` path, so the next person on this
  // device does not land on the last user's page.
  useEffect(() => {
    if (sessionEndCount === seenSessionEndCountRef.current) {
      return;
    }
    seenSessionEndCountRef.current = sessionEndCount;

    // The marks belong to this end of the session, so they are read now and
    // not after the waiting below.
    // The address of now does not matter: the provider has decided already.
    const loginPathAfterSessionEnd =
      takeLoginPathAfterSessionEnd(sessionEndPage);
    if (loginPathAfterSessionEnd === null || isLeavingRef.current) {
      return;
    }

    // Every way out is a full page load, not a client navigation: Next.js
    // keeps visited pages hidden with their state (Cache Components), and
    // only a new page clears that state and the cached queries of the
    // ended session (MEMORY D-237).
    // A logout in another tab and a session that Supabase refused have no
    // request in this tab, so nothing has to wait.
    if (!isLogoutRunning()) {
      isLeavingRef.current = true;
      replaceLocation(loginPathAfterSessionEnd);
      return;
    }

    // A new page would end the logout request, and the session would stay on
    // the server. The data of the user has left the page already (MEMORY
    // D-351).
    async function leaveAfterLogout(nextLoginPath: string) {
      while (isLogoutRunning()) {
        await waitForRunningLogouts();
      }
      // A later end of a session waits by itself, so one page loads.
      if (
        sessionEndCount !== seenSessionEndCountRef.current ||
        isLeavingRef.current
      ) {
        return;
      }
      // Another tab can have logged in while this one waited. This page can
      // belong to the user before, so the new user starts at the home page.
      const hasNewSession = latestStatusRef.current !== "unauthenticated";
      isLeavingRef.current = true;
      replaceLocation(hasNewSession ? dashboardPath : nextLoginPath);
    }
    void leaveAfterLogout(loginPathAfterSessionEnd);
  }, [sessionEndCount, sessionEndPage]);

  return null;
}
