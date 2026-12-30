/**
 * Where a user page goes, from the login status and the own account
 * (SCREENS §1.1, MEMORY D-237). This only leads the user to the right
 * page; the API still checks every request (API_DESIGN §2.2).
 */
import {
  completeProfilePath,
  dashboardPath,
  type OwnAccount,
} from "@/features/users/login-redirect";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";

/** What the guard does with a user page. */
export type UserRouteDecision =
  | { kind: "wait" }
  | { kind: "login" }
  | { kind: "show" }
  | { kind: "redirect"; path: string };

/** Everything the decision depends on. */
export type UserRouteState = {
  /** The login status of the browser. */
  status: AuthSessionStatus;
  /** True when the guard has seen a logged-in user since it was mounted. */
  hasBeenAuthenticated: boolean;
  /** The answer of `GET /api/v1/me`, or undefined while it is not known. */
  ownAccount: OwnAccount | undefined;
  /** The path of the current page. */
  pathname: string;
};

// Nothing to do yet: the status or the own account is not known.
const waitDecision: UserRouteDecision = { kind: "wait" };

/**
 * Decide what a user page does (SCREENS §1.1).
 *
 * @param userRouteState - The login status, the own account and the path.
 * @returns `wait` while something is not known; `login` for a user who
 *   was never logged in on this page; a redirect to `/complete-profile`
 *   for a verified account without a complete profile, or to
 *   `/dashboard` for a complete profile on `/complete-profile`; else
 *   `show`.
 */
export function getUserRouteDecision({
  status,
  hasBeenAuthenticated,
  ownAccount,
  pathname,
}: UserRouteState): UserRouteDecision {
  // While a logout runs, nothing of the user shows, also when the account is
  // still known. A session that could not be refreshed yet is not over, so
  // the user stays here and can try again (T-467).
  if (
    status === "loading" ||
    status === "logging_out" ||
    status === "session_unavailable"
  ) {
    return waitDecision;
  }
  if (status === "second_factor_required" && !hasBeenAuthenticated) {
    // A login that waits for its 2FA code: the login page asks for it.
    // A user who was fully logged in on this page keeps the page, because
    // the password change logs in again and then asks for the code
    // (MEMORY D-292).
    return { kind: "login" };
  }
  if (status === "unauthenticated") {
    // A session that ends while the page is open is led to the login page
    // by ExpiredSessionHandler (MEMORY D-234).
    return hasBeenAuthenticated ? waitDecision : { kind: "login" };
  }
  if (ownAccount === undefined) {
    return waitDecision;
  }

  const isProfileIncomplete =
    ownAccount.account_status === "verified" && !ownAccount.is_profile_complete;
  if (isProfileIncomplete && pathname !== completeProfilePath) {
    return { kind: "redirect", path: completeProfilePath };
  }
  if (!isProfileIncomplete && pathname === completeProfilePath) {
    return { kind: "redirect", path: dashboardPath };
  }
  return { kind: "show" };
}
