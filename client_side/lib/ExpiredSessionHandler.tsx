"use client";

/**
 * Ends the browser's session when the API no longer accepts it, and leads
 * to the login page when the session ends (SECURITY §4.2; SCREENS §1.1,
 * §2.3; MEMORY D-234). It shows nothing.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

import {
  useAuthSession,
  type AuthSessionStatus,
} from "@/lib/AuthSessionProvider";
import {
  buildLoginPathAfterPasswordChange,
  buildLoginPathAfterSessionEnd,
  isEndedSessionError,
  isLoginPath,
  loginPath,
  takeDeliberateLogout,
  takePasswordChangedLogout,
} from "@/lib/session-end";
import { getSupabaseAuthClient } from "@/lib/supabase";

/**
 * Watches every query and mutation for a `401` and the login status for
 * the end of the session. Mount it once, inside AuthSessionProvider.
 *
 * @returns Nothing; the component has no output.
 */
export function ExpiredSessionHandler(): null {
  const queryClient = useQueryClient();
  const router = useRouter();
  const { status } = useAuthSession();
  const previousStatusRef = useRef<AuthSessionStatus>(status);

  // A 401 from any query or mutation ends this browser's session. The
  // login page handles its own errors (useLogIn), so it is skipped there.
  // The SIGNED_OUT event then changes the status, and the effect below
  // leads to the login page.
  useEffect(() => {
    function signOutWhenSessionEnded(error: unknown) {
      if (!isEndedSessionError(error) || isLoginPath(window.location.pathname)) {
        return;
      }
      void getSupabaseAuthClient().signOut({ scope: "local" });
    }

    const unsubscribeFromQueries = queryClient
      .getQueryCache()
      .subscribe((queryCacheEvent) => {
        if (
          queryCacheEvent.type === "updated" &&
          queryCacheEvent.action.type === "error"
        ) {
          signOutWhenSessionEnded(queryCacheEvent.action.error);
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

    const isDeliberateLogout = takeDeliberateLogout();
    const isPasswordChangedLogout = takePasswordChangedLogout();
    if (isLoginPath(window.location.pathname)) {
      return;
    }
    // After a new password from a reset link, the login page says that the
    // password was changed (SCREENS S-06).
    if (isPasswordChangedLogout) {
      router.replace(buildLoginPathAfterPasswordChange());
      return;
    }
    router.replace(
      isDeliberateLogout
        ? loginPath
        : buildLoginPathAfterSessionEnd(window.location),
    );
  }, [status, router]);

  return null;
}
