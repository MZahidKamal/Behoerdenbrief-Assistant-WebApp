/**
 * Ends the session of this browser, and remembers the logout until its request
 * has ended (SECURITY §4.2, MEMORY D-351). Supabase removes the session from
 * the browser first and only then asks the server to revoke it. But before
 * that it refreshes an old access token, and with a silent server its tries
 * take 30 seconds (each one ends by lib/auth-request.ts). So one shorter
 * limit counts from the start for everything, and after it the app removes the
 * session itself. A refresh that ends later finds its session gone and throws
 * the new one away (auth-js `_callRefreshToken`, the commit guard).
 *
 * A new page that loads too early would end the logout request, so
 * ExpiredSessionHandler waits for it. It is JavaScript memory only, so it
 * knows only this tab.
 */
import {
  isStoredSessionGone,
  removeStoredSession,
} from "@/lib/session-storage";
import { getSupabaseAuthClient } from "@/lib/supabase";
import { waitAtMost } from "@/lib/time-limit";

/** The longest time from the start of a logout to its end. */
export const logoutLimitInMilliseconds = 3000;

/** What AuthSessionProvider does at each step of a logout of this tab. */
export type BrowserLogoutWatcher = {
  /** The logout has started; the session is still in the browser. */
  onStart: () => void;
  /** The app removed the session itself, so Supabase sends no event. */
  onSessionRemoved: () => void;
  /** The browser refused to remove the session: the user is logged in. */
  onFailure: () => void;
};

let browserLogoutWatcher: BrowserLogoutWatcher | null = null;

// One logout of this tab.
type BrowserLogout = {
  /** True when the session has left the browser. */
  isSessionRemoved: boolean;
  /** Ends with the logout request, or at the limit. */
  end: Promise<void>;
};

// The logouts that have not ended yet.
const runningLogouts = new Set<BrowserLogout>();

// The logout that has not removed the session yet, or null.
let logoutBeforeRemoval: BrowserLogout | null = null;

// How many logouts of Supabase still run after the app removed the session.
let overtakenLogoutCount = 0;

/**
 * Watch the logouts of this tab. Only AuthSessionProvider calls it.
 *
 * @param watcher - What to do at each step.
 * @returns A function that stops watching.
 */
export function watchBrowserLogout(watcher: BrowserLogoutWatcher): () => void {
  browserLogoutWatcher = watcher;
  return () => {
    if (browserLogoutWatcher === watcher) {
      browserLogoutWatcher = null;
    }
  };
}

/**
 * Remember that the session has left the browser. A later logout then starts
 * its own request: a new session may exist by then. Only AuthSessionProvider
 * calls it, when Supabase or another tab says so.
 */
export function rememberSessionRemoval(): void {
  if (logoutBeforeRemoval !== null) {
    logoutBeforeRemoval.isSessionRemoved = true;
    logoutBeforeRemoval = null;
  }
}

/** Log out with Supabase; after the limit, remove the session without it. */
async function runLogout(logout: BrowserLogout): Promise<void> {
  // Scope "local" ends only the session of this browser. An `error` in the
  // answer is no failure: what counts is that the session leaves the browser.
  let isSignOutRunning = true;
  const signOut = getSupabaseAuthClient()
    .signOut({ scope: "local" })
    .finally(() => {
      isSignOutRunning = false;
    });
  try {
    await waitAtMost(signOut, logoutLimitInMilliseconds);
  } catch (signOutError) {
    if (!logout.isSessionRemoved) {
      throw signOutError;
    }
  }
  if (logout.isSessionRemoved) {
    return;
  }

  if (isSignOutRunning && !isStoredSessionGone()) {
    overtakenLogoutCount += 1;
    const forgetSignOut = () => {
      overtakenLogoutCount -= 1;
    };
    signOut.then(forgetSignOut, forgetSignOut);
  }
  removeStoredSession();
  rememberSessionRemoval();
  browserLogoutWatcher?.onSessionRemoved();
}

/** Start a logout, and remember it until it has ended. */
function startLogout(): BrowserLogout {
  const logout: BrowserLogout = {
    isSessionRemoved: false,
    end: Promise.resolve(),
  };
  logoutBeforeRemoval = logout;
  runningLogouts.add(logout);
  browserLogoutWatcher?.onStart();
  logout.end = runLogout(logout)
    .catch((logoutError: unknown) => {
      browserLogoutWatcher?.onFailure();
      throw logoutError;
    })
    .finally(() => {
      runningLogouts.delete(logout);
      if (logoutBeforeRemoval === logout) {
        logoutBeforeRemoval = null;
      }
    });
  return logout;
}

/**
 * End the session of this browser. Every logout of the app goes through this
 * function; an ESLint rule refuses a direct `signOut`.
 *
 * Calls at the same moment, for example after two `401`, share one logout, so
 * the server gets one request.
 *
 * @returns A promise that resolves when the session has left the browser and
 *   the request has ended, with any answer, or after three seconds.
 * @throws The error of a logout that left the session in the browser, for
 *   example when the browser storage failed.
 */
export async function endBrowserSession(): Promise<void> {
  await (logoutBeforeRemoval ?? startLogout()).end;
}

/**
 * Tell whether something may still wait for a logout of this tab.
 *
 * @returns False also after a logout in another tab, and after the limit.
 */
export function isLogoutRunning(): boolean {
  return runningLogouts.size > 0;
}

/**
 * Wait until the logouts of this tab have ended, also when one fails. Each
 * one ends three seconds after its start at the latest.
 *
 * @returns A promise that never rejects.
 */
export async function waitForRunningLogouts(): Promise<void> {
  await Promise.allSettled([...runningLogouts].map(({ end }) => end));
}

/**
 * Tell whether Supabase still works on a logout that the app has finished
 * without it. It would then also end the next session of this page, so a page
 * that offers a login must load again first.
 *
 * @returns True until this old logout of Supabase has ended.
 */
export function isOvertakenLogoutRunning(): boolean {
  return overtakenLogoutCount > 0;
}
