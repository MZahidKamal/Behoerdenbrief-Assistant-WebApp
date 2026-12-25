/**
 * What an admin page shows, from the own account and the admin access check
 * (SCREENS S-16, MEMORY D-293). It runs inside UserRouteGuard, which already
 * handles the login and the profile completion. This only leads the user;
 * the API checks every admin request (API_DESIGN §2.2).
 */
import { dashboardPath, type OwnAccount } from "@/features/users/login-redirect";
import { ApiError } from "@/lib/api/client";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** What the admin guard does with an admin page. */
export type AdminRouteDecision =
  | { kind: "wait" }
  | { kind: "show" }
  | { kind: "login" }
  | { kind: "redirect"; path: string }
  | { kind: "setUpTwoFactor" }
  | { kind: "logInAgain" }
  | { kind: "error"; error: unknown };

/** Everything the decision depends on. */
export type AdminRouteState = {
  /** The login status of the browser. */
  authSessionStatus: AuthSessionStatus;
  /** The answer of `GET /api/v1/me`, or undefined while it is not known. */
  ownAccount: OwnAccount | undefined;
  /** The TanStack Query status of the admin access check. */
  accessCheckStatus: "pending" | "error" | "success";
  /** The error of the admin access check, or null. */
  accessCheckError: unknown;
  /** True when an earlier access check let the admin in (MEMORY D-327). */
  hasEarlierAnswer: boolean;
};

// The API refuses an admin request with this code when the session has no
// 2FA step (API_DESIGN §2.2); the admin sets up 2FA in the admin area.
const twoFactorRequiredCode = "mfa_required";

// The API refuses an admin request with this code when the admin session
// started 8 hours ago or earlier (API_DESIGN §2.2, SECURITY §4.2); only a
// new login helps, because a refresh keeps the session start.
const adminSessionExpiredCode = "admin_session_expired";

// Nothing to do yet: the account or the access check is not known.
const waitDecision: AdminRouteDecision = { kind: "wait" };

// A user who is not an admin goes to the home page (SCREENS S-16).
const dashboardRedirectDecision: AdminRouteDecision = {
  kind: "redirect",
  path: dashboardPath,
};

/**
 * Check whether the API refused the admin access: every 401 and every 403
 * (API_DESIGN §2.2). Any other error, such as a 503 or a lost connection,
 * says nothing about the access.
 *
 * @param error - The error of an admin request.
 * @returns True for an ApiError with status 401 or 403.
 */
export function isAdminAccessRefused(error: unknown): boolean {
  return (
    error instanceof ApiError && (error.status === 401 || error.status === 403)
  );
}

/**
 * Decide what an admin page does (SCREENS S-16).
 *
 * @param adminRouteState - The login status, the own account and the admin
 *   access check.
 * @returns `login` for a session that waits for its 2FA code (the login
 *   page asks for it); `wait` while something is not known, also after a
 *   401 or a deleted account (ExpiredSessionHandler leads away); a
 *   redirect to `/dashboard` for a user who is not an admin or a
 *   `403 forbidden`; `setUpTwoFactor` for `403 mfa_required`;
 *   `logInAgain` for `403 admin_session_expired`; `error` for any other
 *   403, and for any other error without an earlier answer; else `show`,
 *   also when only a reload failed.
 */
export function getAdminRouteDecision({
  authSessionStatus,
  ownAccount,
  accessCheckStatus,
  accessCheckError,
  hasEarlierAnswer,
}: AdminRouteState): AdminRouteDecision {
  if (authSessionStatus === "second_factor_required") {
    // The session fell back to `aal1` while the page was open, for example
    // after a new password login in another tab. UserRouteGuard keeps the
    // page then (MEMORY D-292), and the access check never runs.
    return { kind: "login" };
  }
  // After a logout nothing in the cache opens the page.
  if (authSessionStatus !== "authenticated" || ownAccount === undefined) {
    return waitDecision;
  }
  if (ownAccount.role !== "admin") {
    return dashboardRedirectDecision;
  }
  if (accessCheckStatus === "success") {
    return { kind: "show" };
  }
  if (accessCheckStatus === "pending") {
    return waitDecision;
  }
  if (
    isEndedSessionError(accessCheckError) ||
    isAccountDeletedError(accessCheckError)
  ) {
    return waitDecision;
  }
  if (accessCheckError instanceof ApiError) {
    if (accessCheckError.status === 403 && accessCheckError.code === "forbidden") {
      return dashboardRedirectDecision;
    }
    if (
      accessCheckError.status === 403 &&
      accessCheckError.code === twoFactorRequiredCode
    ) {
      return { kind: "setUpTwoFactor" };
    }
    if (
      accessCheckError.status === 403 &&
      accessCheckError.code === adminSessionExpiredCode
    ) {
      return { kind: "logInAgain" };
    }
  }
  // Only the reload failed, for example with a 503: the page stays, and an
  // open form keeps its typed values (MEMORY D-327).
  if (hasEarlierAnswer && !isAdminAccessRefused(accessCheckError)) {
    return { kind: "show" };
  }
  return { kind: "error", error: accessCheckError };
}
