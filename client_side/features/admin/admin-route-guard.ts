/**
 * What an admin page shows, from the own account and the admin access check
 * (SCREENS S-16, MEMORY D-293). It runs inside UserRouteGuard, which already
 * handles the login and the profile completion. This only leads the user;
 * the API checks every admin request (API_DESIGN §2.2).
 */
import { dashboardPath, type OwnAccount } from "@/features/users/login-redirect";
import { ApiError } from "@/lib/api/client";
import { isAccountDeletedError, isEndedSessionError } from "@/lib/session-end";

/** What the admin guard does with an admin page. */
export type AdminRouteDecision =
  | { kind: "wait" }
  | { kind: "show" }
  | { kind: "redirect"; path: string }
  | { kind: "refused"; error: ApiError }
  | { kind: "error"; error: unknown };

/** Everything the decision depends on. */
export type AdminRouteState = {
  /** The answer of `GET /api/v1/me`, or undefined while it is not known. */
  ownAccount: OwnAccount | undefined;
  /** The TanStack Query status of the admin access check. */
  accessCheckStatus: "pending" | "error" | "success";
  /** The error of the admin access check, or null. */
  accessCheckError: unknown;
};

// The API refuses an admin request with these codes when the admin has no
// 2FA step or an admin session of 8 hours or more (API_DESIGN §2.2). Until
// T-118 the guard shows them as an alert (MEMORY D-293).
const refusedAdminAccessCodes = new Set(["mfa_required", "admin_session_expired"]);

// Nothing to do yet: the account or the access check is not known.
const waitDecision: AdminRouteDecision = { kind: "wait" };

// A user who is not an admin goes to the home page (SCREENS S-16).
const dashboardRedirectDecision: AdminRouteDecision = {
  kind: "redirect",
  path: dashboardPath,
};

/**
 * Decide what an admin page does (SCREENS S-16).
 *
 * @param adminRouteState - The own account and the admin access check.
 * @returns `wait` while something is not known, also after a 401 or a
 *   deleted account (ExpiredSessionHandler leads away); a redirect to
 *   `/dashboard` for a user who is not an admin or a `403 forbidden`;
 *   `refused` for `403 mfa_required` and `403 admin_session_expired`;
 *   `error` for any other error; else `show`.
 */
export function getAdminRouteDecision({
  ownAccount,
  accessCheckStatus,
  accessCheckError,
}: AdminRouteState): AdminRouteDecision {
  if (ownAccount === undefined) {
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
      refusedAdminAccessCodes.has(accessCheckError.code)
    ) {
      return { kind: "refused", error: accessCheckError };
    }
  }
  return { kind: "error", error: accessCheckError };
}
