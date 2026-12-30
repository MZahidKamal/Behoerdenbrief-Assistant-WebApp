"use client";

/**
 * The login session of the browser, shared with the whole app through
 * one React context (API_DESIGN §2.1, ARCHITECTURE §7.7). It listens to
 * Supabase Auth, follows token refresh and logout, and empties the
 * TanStack Query cache when the user changes (MEMORY D-141, D-142, D-145).
 * Components get the user, never the session with its tokens; the access
 * token comes only from `getAccessToken()` (MEMORY D-146).
 */
import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { rememberSessionRemoval, watchBrowserLogout } from "@/lib/browser-logout";
import { hasRunningChange } from "@/lib/running-changes";
import {
  getSupabaseAuthClient,
  type Session,
  type User,
} from "@/lib/supabase";
import { isSecondFactorRequired } from "@/lib/second-factor-session";
import { clearSentryUser } from "@/lib/sentry/sentry-user";
import { runSessionDataCleanups } from "@/lib/session-data-cleanup";
import {
  hasOwnSessionFlow,
  isLoginPath,
  rememberUnconfirmedChange,
  takeUnconfirmedChange,
} from "@/lib/session-end";
import { isStoredSessionGone, refuseNewSessions } from "@/lib/session-storage";

/**
 * Whether the session is known yet, and whether a user is logged in.
 * `loading` lasts until Supabase reports the first session.
 * `second_factor_required` is a login that still waits for its 2FA code
 * (MEMORY D-292); user pages treat it as not logged in.
 * `logging_out` lasts from the start of a logout until the session has left
 * the browser: nothing of the user may show any more, whatever the token and
 * the network do (T-464).
 */
export type AuthSessionStatus =
  | "loading"
  | "authenticated"
  | "second_factor_required"
  | "logging_out"
  | "unauthenticated";

/** The address of a page, for the way back after the login. */
export type SessionEndPage = Pick<Location, "pathname" | "search" | "hash">;

/** What `useAuthSession` gives to a component. */
export type AuthSessionValue = {
  /**
   * `loading` first, then `authenticated`, `second_factor_required`,
   * `logging_out` or `unauthenticated`.
   */
  status: AuthSessionStatus;
  /** The logged-in user without tokens, or null while loading or when logged out. */
  user: User | null;
  /**
   * How many sessions of a logged-in user have ended on this page. React can
   * show two quick changes as one, so a status alone could hide an end.
   */
  sessionEndCount: number;
  /**
   * The page on which the session ended, when `/login` must load after it.
   * Null when no page load follows. It is decided one time, at the end, and
   * together with the ban on a new session: only a page load lifts this ban.
   */
  sessionEndPage: SessionEndPage | null;
  /** True after a logout that the browser storage refused. */
  hasLogoutFailed: boolean;
  /**
   * Read the access token at the moment of the API call. Pass the result
   * to `requestApi` as `accessToken` (MEMORY D-142).
   */
  getAccessToken: () => Promise<string | undefined>;
};

/** Props of the AuthSessionProvider component. */
export type AuthSessionProviderProps = {
  /** The part of the app that may use `useAuthSession`. */
  children: ReactNode;
};

// Marks that no auth event has come yet. A user id is a string, and
// "nobody logged in" is null, so this mark can never be mistaken for one.
const userIdNotKnownYet = Symbol("userIdNotKnownYet");

// The last user id the provider has seen: a user, nobody, or not known yet.
type LastKnownUserId = string | null | typeof userIdNotKnownYet;

// Everything the provider knows. It holds the user only: the session with its
// tokens is never kept in React state.
type AuthSessionState = {
  /** The status of the last auth event, also while a logout runs. */
  sessionStatus: Exclude<AuthSessionStatus, "logging_out">;
  user: User | null;
  lastKnownUserId: LastKnownUserId;
  isLoggingOut: boolean;
  /** True when this session was fully logged in on this page. */
  hasBeenAuthenticated: boolean;
  sessionEndCount: number;
  sessionEndPage: SessionEndPage | null;
  hasLogoutFailed: boolean;
};

// Server render and first browser render: the session is not known yet.
// Both renders show the same state, so there is no hydration mismatch.
const initialAuthSessionState: AuthSessionState = {
  sessionStatus: "loading",
  user: null,
  lastKnownUserId: userIdNotKnownYet,
  isLoggingOut: false,
  hasBeenAuthenticated: false,
  sessionEndCount: 0,
  sessionEndPage: null,
  hasLogoutFailed: false,
};

// No default value: useAuthSession outside the provider gets null and throws.
const AuthSessionContext = createContext<AuthSessionValue | null>(null);

// Read the access token from Supabase at call time. Supabase refreshes
// an expired token first, so the token is fresh, also after a tab slept.
async function getCurrentAccessToken(): Promise<string | undefined> {
  const { data } = await getSupabaseAuthClient().getSession();
  return data.session?.access_token;
}

// The status of a new session: nobody, a login that still waits for its
// 2FA code, or a finished login (MEMORY D-292).
function getSessionStatus(
  nextSession: Session | null,
): AuthSessionState["sessionStatus"] {
  if (nextSession === null) {
    return "unauthenticated";
  }
  return isSecondFactorRequired(nextSession)
    ? "second_factor_required"
    : "authenticated";
}

// Whether the browser holds a session, also one that waits for its 2FA code.
function isLoggedIn(sessionStatus: AuthSessionState["sessionStatus"]): boolean {
  return (
    sessionStatus === "authenticated" ||
    sessionStatus === "second_factor_required"
  );
}

/**
 * Gives the login session to every component inside it. It must be
 * inside QueryProvider, because it empties the query cache on logout
 * and when the user changes.
 *
 * @param props - The component props.
 * @param props.children - The part of the app that may use `useAuthSession`.
 * @returns The children inside the session context.
 */
export function AuthSessionProvider({ children }: AuthSessionProviderProps) {
  const queryClient = useQueryClient();
  const [authSessionState, setAuthSessionState] = useState<AuthSessionState>(
    initialAuthSessionState,
  );
  // The state of now. An event can come before React has shown the last one.
  const latestStateReference = useRef<AuthSessionState>(
    initialAuthSessionState,
  );

  // Listen to Supabase Auth only in the browser, after the first render
  // (MEMORY D-145). Every event sets the new session: first session,
  // login, token refresh, user update and logout. Logout in another tab
  // also comes here. The callback stays synchronous and calls no other
  // Supabase function, as Supabase asks.
  useEffect(() => {
    function changeState(changedFields: Partial<AuthSessionState>) {
      latestStateReference.current = {
        ...latestStateReference.current,
        ...changedFields,
      };
      setAuthSessionState(latestStateReference.current);
    }

    // Empty the cache before the new state shows, so no component renders
    // the old user's data for the new user. Sentry forgets the old account
    // id at the same moment (SECURITY §15).
    function removeUserData() {
      queryClient.clear();
      runSessionDataCleanups();
      clearSentryUser();
    }

    // The cleanup below stops or forgets running changes, so this comes first.
    function rememberRunningChange() {
      if (hasRunningChange(queryClient.getMutationCache())) {
        rememberUnconfirmedChange();
      }
    }

    // The session has left the browser. For a user who was logged in on this
    // page, ExpiredSessionHandler then loads the login page, so a login that
    // is still on its way must not save a new session here. The address can
    // change before the handler runs, so both follow this one decision.
    function endSession() {
      const { sessionStatus, hasBeenAuthenticated, sessionEndCount } =
        latestStateReference.current;
      let { sessionEndPage } = latestStateReference.current;
      const { pathname, search, hash } = window.location;
      const isEndForThisPage =
        sessionStatus === "authenticated" ||
        (sessionStatus === "second_factor_required" &&
          hasBeenAuthenticated &&
          !hasOwnSessionFlow(pathname));
      if (isEndForThisPage) {
        rememberRunningChange();
        if (!isLoginPath(pathname)) {
          refuseNewSessions();
          sessionEndPage = { pathname, search, hash };
        }
      }
      removeUserData();
      changeState({
        sessionStatus: "unauthenticated",
        user: null,
        lastKnownUserId: null,
        isLoggingOut: false,
        hasBeenAuthenticated: false,
        sessionEndCount: sessionEndCount + (isEndForThisPage ? 1 : 0),
        sessionEndPage,
        hasLogoutFailed: false,
      });
    }

    const { data } = getSupabaseAuthClient().onAuthStateChange(
      (authChangeEvent, nextSession) => {
        const latestState = latestStateReference.current;
        if (
          authChangeEvent === "SIGNED_OUT" ||
          (nextSession === null && isLoggedIn(latestState.sessionStatus))
        ) {
          rememberSessionRemoval();
          endSession();
          return;
        }

        // The user changed after the first known state: A to B, nobody to A.
        const nextUserId = nextSession?.user.id ?? null;
        if (
          latestState.lastKnownUserId !== userIdNotKnownYet &&
          latestState.lastKnownUserId !== nextUserId
        ) {
          removeUserData();
        }
        const sessionStatus = getSessionStatus(nextSession);
        changeState({
          sessionStatus,
          user: nextSession?.user ?? null,
          lastKnownUserId: nextUserId,
          hasBeenAuthenticated:
            latestState.hasBeenAuthenticated ||
            sessionStatus === "authenticated",
        });
      },
    );

    // A logout of this tab takes the data of the user away at its start,
    // because the token and the network can keep the session for a while.
    // The login page and the password reset have no such data, and go on
    // with their own steps.
    const stopWatchingLogout = watchBrowserLogout({
      onStart: () => {
        const { sessionStatus } = latestStateReference.current;
        const isLoggingOut =
          isLoggedIn(sessionStatus) &&
          !hasOwnSessionFlow(window.location.pathname);
        if (isLoggingOut) {
          rememberRunningChange();
          removeUserData();
        }
        changeState({ isLoggingOut, hasLogoutFailed: false });
      },
      onSessionRemoved: endSession,
      // The pages with their own steps show their own error.
      onFailure: () => {
        takeUnconfirmedChange();
        changeState({
          isLoggingOut: false,
          hasLogoutFailed: latestStateReference.current.isLoggingOut,
        });
      },
    });

    // Another tab can remove the session without an event of Supabase, and a
    // page from the back/forward cache has missed every event.
    function endSessionWhenItIsGone() {
      if (
        isLoggedIn(latestStateReference.current.sessionStatus) &&
        isStoredSessionGone()
      ) {
        rememberSessionRemoval();
        endSession();
      }
    }
    window.addEventListener("storage", endSessionWhenItIsGone);
    window.addEventListener("pageshow", endSessionWhenItIsGone);

    // Stop listening when the provider unmounts. React Strict Mode
    // mounts twice in development, so this also stops the first listener.
    return () => {
      data.subscription.unsubscribe();
      stopWatchingLogout();
      window.removeEventListener("storage", endSessionWhenItIsGone);
      window.removeEventListener("pageshow", endSessionWhenItIsGone);
    };
  }, [queryClient]);

  // A new value only when the session changes, so the components that
  // use the context do not render again for nothing.
  const authSessionValue = useMemo<AuthSessionValue>(() => {
    const {
      sessionStatus,
      user,
      isLoggingOut,
      sessionEndCount,
      sessionEndPage,
      hasLogoutFailed,
    } = authSessionState;
    return {
      status: isLoggingOut ? "logging_out" : sessionStatus,
      user: isLoggingOut ? null : user,
      sessionEndCount,
      sessionEndPage,
      hasLogoutFailed,
      getAccessToken: getCurrentAccessToken,
    };
  }, [authSessionState]);

  return (
    <AuthSessionContext value={authSessionValue}>{children}</AuthSessionContext>
  );
}

/**
 * Get the login state: its status, the logged-in user, and a function
 * that reads the access token for an API call. Features call
 * `requestApi(path, { method, accessToken: await getAccessToken() })`
 * inside a query function, and never put the token in a query key.
 *
 * @returns The session value of the nearest AuthSessionProvider.
 * @throws Error when used outside AuthSessionProvider.
 */
export function useAuthSession(): AuthSessionValue {
  const authSessionValue = useContext(AuthSessionContext);
  if (authSessionValue === null) {
    throw new Error(
      "useAuthSession must be used inside AuthSessionProvider.",
    );
  }
  return authSessionValue;
}
