/**
 * Ends the session of this browser, and remembers the logout request until it
 * has ended (SECURITY §4.2, MEMORY D-351). Supabase removes the session from
 * the browser first and only then asks the server to revoke it. A new page
 * that loads in between would end this request, so ExpiredSessionHandler
 * waits for it. It is JavaScript memory only, so it knows only this tab.
 */
import { registerSessionDataCleanup } from "@/lib/session-data-cleanup";
import { getSupabaseAuthClient } from "@/lib/supabase";

/** The longest time that anything waits for a logout request. */
export const logoutWaitLimitInMilliseconds = 3000;

// The running logouts; each one ends together with its request.
const runningLogouts = new Set<Promise<void>>();

// The logout that has not removed the session yet, or null.
let logoutBeforeRemoval: Promise<void> | null = null;

// This runs when the session is gone. A later call then starts its own
// logout: a new session may exist by then.
registerSessionDataCleanup(() => {
  logoutBeforeRemoval = null;
});

/** Wait for a promise, but never longer than the limit. */
async function waitWithLimit(promise: Promise<unknown>): Promise<void> {
  let limitTimer: ReturnType<typeof setTimeout> | undefined;
  const limit = new Promise<void>((resolve) => {
    limitTimer = setTimeout(resolve, logoutWaitLimitInMilliseconds);
  });
  try {
    await Promise.race([promise, limit]);
  } finally {
    clearTimeout(limitTimer);
  }
}

/** Log out with Supabase, and remember it until its request has ended. */
function startLogout(): Promise<void> {
  // Scope "local" ends only the session of this browser. An `error` in the
  // answer changes nothing: the session has left the browser already.
  const logout = getSupabaseAuthClient()
    .signOut({ scope: "local" })
    .then(() => undefined)
    .finally(() => {
      runningLogouts.delete(logout);
      if (logoutBeforeRemoval === logout) {
        logoutBeforeRemoval = null;
      }
    });
  runningLogouts.add(logout);
  return logout;
}

/**
 * End the session of this browser. Every logout of the app goes through this
 * function; an ESLint rule refuses a direct `signOut`.
 *
 * Calls at the same moment, for example after two `401`, share one logout, so
 * the server gets one request.
 *
 * @returns A promise that resolves when the request has ended, with any
 *   answer, or after three seconds.
 * @throws The error of a logout that threw, for example when the browser
 *   storage failed.
 */
export async function endBrowserSession(): Promise<void> {
  logoutBeforeRemoval ??= startLogout();
  await waitWithLimit(logoutBeforeRemoval);
}

/**
 * Tell whether a logout request of this tab is still on its way.
 *
 * @returns False also after a logout in another tab.
 */
export function isLogoutRunning(): boolean {
  return runningLogouts.size > 0;
}

/**
 * Wait until the logout requests of this tab have ended, also when one
 * fails, but never longer than three seconds.
 *
 * @returns A promise that never rejects.
 */
export async function waitForRunningLogouts(): Promise<void> {
  await waitWithLimit(Promise.allSettled(runningLogouts));
}
