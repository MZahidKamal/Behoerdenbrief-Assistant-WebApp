/**
 * Helpers for the end of a login session (SECURITY §4.2, SCREENS §1.1,
 * §2.3): which API errors end the session, where the browser goes after
 * it, and a mark that tells a deliberate logout from an ended session
 * (MEMORY D-234).
 */
import { ApiError } from "@/lib/api/client";

/** The path of the login page. */
export const loginPath = "/login";

/** The `reason` query value that tells the login page a session ended. */
export const sessionEndedReason = "session_ended";

// Set by the Logout button and read once by ExpiredSessionHandler. It is
// JavaScript memory only, like the registration email store.
let isDeliberateLogoutRemembered = false;

/**
 * Check whether an error means the API no longer accepts the session.
 * Every `401` counts: `authentication_required`, `invalid_token` and
 * `session_expired` (SCREENS §2.3).
 *
 * @param error - Any error, for example the error of a query.
 * @returns True for an ApiError with status 401.
 */
export function isEndedSessionError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

/**
 * Check whether a path is the login page.
 *
 * @param pathname - The path of the current page.
 * @returns True on the login page.
 */
export function isLoginPath(pathname: string): boolean {
  return pathname === loginPath;
}

/**
 * Build the login path for an ended session. The current page goes into
 * `next`, so the user comes back after the login; `reason` lets the login
 * page explain why the login is asked for again.
 *
 * @param currentLocation - The path, query and hash of the current page.
 * @returns The login path with the encoded `next` and `reason` values.
 */
export function buildLoginPathAfterSessionEnd(
  currentLocation: Pick<Location, "pathname" | "search" | "hash">,
): string {
  const nextPath = `${currentLocation.pathname}${currentLocation.search}${currentLocation.hash}`;
  const loginSearchParameters = new URLSearchParams({
    next: nextPath,
    reason: sessionEndedReason,
  });
  return `${loginPath}?${loginSearchParameters.toString()}`;
}

/** Remember that the user pressed Logout, so no `next` path is kept. */
export function rememberDeliberateLogout(): void {
  isDeliberateLogoutRemembered = true;
}

/**
 * Read the deliberate-logout mark and clear it.
 *
 * @returns True once after `rememberDeliberateLogout`, then false.
 */
export function takeDeliberateLogout(): boolean {
  const wasDeliberateLogout = isDeliberateLogoutRemembered;
  isDeliberateLogoutRemembered = false;
  return wasDeliberateLogout;
}
