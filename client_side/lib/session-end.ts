/**
 * Helpers for the end of a login session (SECURITY §4.2, SCREENS §1.1,
 * §2.3): which API errors end the session, where the browser goes after
 * it, and a mark that tells a deliberate logout from an ended session
 * (MEMORY D-234).
 */
import { ApiError } from "@/lib/api/client";

/** The path of the login page. */
export const loginPath = "/login";

/** The home page of a logged-in user. */
export const dashboardPath = "/dashboard";

/** The `reason` query value that tells the login page a session ended. */
export const sessionEndedReason = "session_ended";

/**
 * The `reason` query value that tells the login page the password was
 * changed with a reset link (SCREENS S-06, MEMORY D-236).
 */
export const passwordChangedReason = "password_changed";

// Set by the Logout button and read once by ExpiredSessionHandler. It is
// JavaScript memory only, like the registration email store.
let isDeliberateLogoutRemembered = false;

// Set after a new password from a reset link, just before the logout, and
// read once by ExpiredSessionHandler. JavaScript memory only.
let isPasswordChangedLogoutRemembered = false;

/**
 * The `reason` query value that tells the login page the account was
 * deleted, so it can offer reactivation (SCREENS §1.1, MEMORY K-63).
 */
export const accountDeletedReason = "account_deleted";

// The API code of a deleted account (API_DESIGN §2.2).
const accountDeletedErrorCode = "account_deleted";

// The API code of a session without the needed 2FA step (API_DESIGN §2.2).
const secondFactorMissingErrorCode = "mfa_required";

// The start of every admin path of the API (API_DESIGN §5).
const adminApiPathPrefix = "/api/v1/admin/";

// Set when the API answered `403 account_deleted`, just before the logout,
// and read once by ExpiredSessionHandler. JavaScript memory only.
let isAccountDeletedLogoutRemembered = false;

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

// The page that sets a new password with a reset link.
const resetPasswordPath = "/reset-password";

/**
 * Check whether a page logs in and out by itself, as a part of its own steps:
 * the login page and the password reset (SCREENS S-03, S-06).
 *
 * @param pathname - The path of the current page.
 * @returns True for these two pages.
 */
export function hasOwnSessionFlow(pathname: string): boolean {
  return isLoginPath(pathname) || pathname === resetPasswordPath;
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

/**
 * Build the login path after a new password from a reset link. It keeps
 * no `next` path; `reason` lets the login page say that the password was
 * changed.
 *
 * @returns The login path with the `reason` value.
 */
export function buildLoginPathAfterPasswordChange(): string {
  const loginSearchParameters = new URLSearchParams({
    reason: passwordChangedReason,
  });
  return `${loginPath}?${loginSearchParameters.toString()}`;
}

/** Remember that the logout follows a new password from a reset link. */
export function rememberPasswordChangedLogout(): void {
  isPasswordChangedLogoutRemembered = true;
}

/**
 * Read the password-changed mark and clear it.
 *
 * @returns True once after `rememberPasswordChangedLogout`, then false.
 */
export function takePasswordChangedLogout(): boolean {
  const wasPasswordChangedLogout = isPasswordChangedLogoutRemembered;
  isPasswordChangedLogoutRemembered = false;
  return wasPasswordChangedLogout;
}

/**
 * Build the login path for a logged-out user who opens a user page
 * (SCREENS §1.1). The page goes into `next`, so the user comes back after
 * the login; there is no `reason`, because no session ended here.
 *
 * @param currentLocation - The path, query and hash of the current page.
 * @returns The login path with the encoded `next` value.
 */
export function buildLoginPathForProtectedPage(
  currentLocation: Pick<Location, "pathname" | "search" | "hash">,
): string {
  const nextPath = `${currentLocation.pathname}${currentLocation.search}${currentLocation.hash}`;
  const loginSearchParameters = new URLSearchParams({ next: nextPath });
  return `${loginPath}?${loginSearchParameters.toString()}`;
}

/**
 * Check whether an error means the account was deleted (SCREENS §1.1).
 *
 * @param error - Any error, for example the error of a query.
 * @returns True for an ApiError with the code `account_deleted`.
 */
export function isAccountDeletedError(error: unknown): boolean {
  return error instanceof ApiError && error.code === accountDeletedErrorCode;
}

/**
 * Check whether a user endpoint refused the session because the user has
 * 2FA and the code step is missing (API_DESIGN §2.2, MEMORY D-211). An
 * admin endpoint gives the same code to an admin without 2FA; the admin
 * area handles that answer itself (SCREENS S-16).
 *
 * @param error - Any error, for example the error of a query.
 * @returns True for an ApiError with the code `mfa_required` that does not
 *   come from an admin endpoint.
 */
export function isSecondFactorMissingError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.code === secondFactorMissingErrorCode &&
    !(error.instance ?? "").startsWith(adminApiPathPrefix)
  );
}

/**
 * Build the login path after the API said the account was deleted. It
 * keeps no `next` path; `reason` lets the login page offer reactivation.
 *
 * @returns The login path with the `reason` value.
 */
export function buildLoginPathAfterAccountDeleted(): string {
  const loginSearchParameters = new URLSearchParams({
    reason: accountDeletedReason,
  });
  return `${loginPath}?${loginSearchParameters.toString()}`;
}

/**
 * The `reason` query value that tells the login page that a change may not be
 * saved (SCREENS §2.3). It is a fixed word, never data of the user.
 */
export const changeUnconfirmedReason = "change_unconfirmed";

// Set when a change was refused or still running at the end of a session, and
// read once by ExpiredSessionHandler. JavaScript memory only.
let isUnconfirmedChangeRemembered = false;

/** Remember that a change of the user may not be saved. */
export function rememberUnconfirmedChange(): void {
  isUnconfirmedChangeRemembered = true;
}

/**
 * Read the unconfirmed-change mark and clear it.
 *
 * @returns True once after `rememberUnconfirmedChange`, then false.
 */
export function takeUnconfirmedChange(): boolean {
  const wasChangeUnconfirmed = isUnconfirmedChangeRemembered;
  isUnconfirmedChangeRemembered = false;
  return wasChangeUnconfirmed;
}

/**
 * Build the login path for a user whose last change may not be saved. The
 * current page goes into `next`, so the user can check it there.
 *
 * @param currentLocation - The path, query and hash of the current page.
 * @returns The login path with the encoded `next` and `reason` values.
 */
export function buildLoginPathAfterUnconfirmedChange(
  currentLocation: Pick<Location, "pathname" | "search" | "hash">,
): string {
  const nextPath = `${currentLocation.pathname}${currentLocation.search}${currentLocation.hash}`;
  const loginSearchParameters = new URLSearchParams({
    next: nextPath,
    reason: changeUnconfirmedReason,
  });
  return `${loginPath}?${loginSearchParameters.toString()}`;
}

/** Remember that the logout follows a `403 account_deleted`. */
export function rememberAccountDeletedLogout(): void {
  isAccountDeletedLogoutRemembered = true;
}

/**
 * Read the account-deleted mark and clear it.
 *
 * @returns True once after `rememberAccountDeletedLogout`, then false.
 */
export function takeAccountDeletedLogout(): boolean {
  const wasAccountDeletedLogout = isAccountDeletedLogoutRemembered;
  isAccountDeletedLogoutRemembered = false;
  return wasAccountDeletedLogout;
}
