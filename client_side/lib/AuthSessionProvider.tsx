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

import {
  getSupabaseAuthClient,
  type AuthChangeEvent,
  type Session,
  type User,
} from "@/lib/supabase";
import { isSecondFactorRequired } from "@/lib/second-factor-session";
import { clearSentryUser } from "@/lib/sentry/sentry-user";
import { runSessionDataCleanups } from "@/lib/session-data-cleanup";

/**
 * Whether the session is known yet, and whether a user is logged in.
 * `loading` lasts until Supabase reports the first session.
 * `second_factor_required` is a login that still waits for its 2FA code
 * (MEMORY D-292); user pages treat it as not logged in.
 */
export type AuthSessionStatus =
  | "loading"
  | "authenticated"
  | "second_factor_required"
  | "unauthenticated";

/** What `useAuthSession` gives to a component. */
export type AuthSessionValue = {
  /**
   * `loading` first, then `authenticated`, `second_factor_required` or
   * `unauthenticated`.
   */
  status: AuthSessionStatus;
  /** The logged-in user without tokens, or null while loading or when logged out. */
  user: User | null;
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

// The state that changes with every auth event. It holds the user only:
// the session with its tokens is never kept in React state.
type AuthSessionState = {
  status: AuthSessionStatus;
  user: User | null;
};

// Server render and first browser render: the session is not known yet.
// Both renders show the same state, so there is no hydration mismatch.
const initialAuthSessionState: AuthSessionState = {
  status: "loading",
  user: null,
};

// Marks that no auth event has come yet. A user id is a string, and
// "nobody logged in" is null, so this mark can never be mistaken for one.
const userIdNotKnownYet = Symbol("userIdNotKnownYet");

// The last user id the provider has seen: a user, nobody, or not known yet.
type LastKnownUserId = string | null | typeof userIdNotKnownYet;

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
function getSessionStatus(nextSession: Session | null): AuthSessionStatus {
  if (nextSession === null) {
    return "unauthenticated";
  }
  return isSecondFactorRequired(nextSession)
    ? "second_factor_required"
    : "authenticated";
}

// Empty the cache (it can hold letter text) on logout and on every user
// change after the first known state: A to nobody, A to B, nobody to A.
// The first state is only recorded; a refresh for the same user keeps it.
function shouldClearQueryCache(
  authChangeEvent: AuthChangeEvent,
  lastKnownUserId: LastKnownUserId,
  nextUserId: string | null,
): boolean {
  if (authChangeEvent === "SIGNED_OUT") {
    return true;
  }
  if (lastKnownUserId === userIdNotKnownYet) {
    return false;
  }
  return lastKnownUserId !== nextUserId;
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
  const lastKnownUserIdReference = useRef<LastKnownUserId>(userIdNotKnownYet);

  // Listen to Supabase Auth only in the browser, after the first render
  // (MEMORY D-145). Every event sets the new session: first session,
  // login, token refresh, user update and logout. Logout in another tab
  // also comes here. The callback stays synchronous and calls no other
  // Supabase function, as Supabase asks.
  useEffect(() => {
    const { data } = getSupabaseAuthClient().onAuthStateChange(
      (authChangeEvent, nextSession) => {
        const nextUserId = nextSession?.user.id ?? null;

        // Empty the cache before the new state shows, so no component
        // renders the old user's data for the new user. Sentry forgets
        // the old account id at the same moment (SECURITY §15).
        if (
          shouldClearQueryCache(
            authChangeEvent,
            lastKnownUserIdReference.current,
            nextUserId,
          )
        ) {
          queryClient.clear();
          runSessionDataCleanups();
          clearSentryUser();
        }
        lastKnownUserIdReference.current = nextUserId;

        setAuthSessionState({
          status: getSessionStatus(nextSession),
          user: nextSession?.user ?? null,
        });
      },
    );

    // Stop listening when the provider unmounts. React Strict Mode
    // mounts twice in development, so this also stops the first listener.
    return () => {
      data.subscription.unsubscribe();
    };
  }, [queryClient]);

  // A new value only when the session changes, so the components that
  // use the context do not render again for nothing.
  const authSessionValue = useMemo<AuthSessionValue>(
    () => ({ ...authSessionState, getAccessToken: getCurrentAccessToken }),
    [authSessionState],
  );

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
