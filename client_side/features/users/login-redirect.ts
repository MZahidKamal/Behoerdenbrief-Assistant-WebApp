/**
 * Where the login page goes after a successful login (SCREENS S-03,
 * §1.1): profile completion first, else the `next` path, else the home
 * page. The `next` path is checked, so a link can never send the user to
 * another site after the login (open redirect).
 */
import type { components } from "@/lib/api/schema";
import { dashboardPath } from "@/lib/session-end";

/** The answer of `GET /api/v1/me` (generated type). */
export type OwnAccount = components["schemas"]["OwnAccountResponse"];

// A path of this site: one "/" first, never "//" or "/\", which a
// browser reads as another host.
const singleSlashStartPattern = /^\/(?![/\\])/;

// The login page itself is never a target after the login.
const loginPath = "/login";

/** The page for a verified account without a complete profile. */
export const completeProfilePath = "/complete-profile";

// The home page of a logged-in user; lib/ needs it too.
export { dashboardPath };

/**
 * Give the `next` value as a path of this site, or null when it is not
 * safe to go there.
 *
 * @param nextValue - The `next` query value, or null when there is none.
 * @param currentOrigin - The origin of the page, for example
 *   `https://app.example`.
 * @returns Path, query and hash on the same origin, or null.
 */
export function getSafeNextPath(
  nextValue: string | null,
  currentOrigin: string,
): string | null {
  if (nextValue === null || !singleSlashStartPattern.test(nextValue)) {
    return null;
  }

  // The URL parser drops tabs and line breaks, so a value can still
  // leave the site after the check above; the origin is checked again.
  const nextUrl = new URL(nextValue, currentOrigin);
  if (nextUrl.origin !== currentOrigin || nextUrl.pathname === loginPath) {
    return null;
  }
  return `${nextUrl.pathname}${nextUrl.search}${nextUrl.hash}`;
}

/**
 * Give the page after the login (SCREENS §1.1).
 *
 * @param ownAccount - The answer of `GET /api/v1/me`.
 * @param safeNextPath - The checked `next` path, or null.
 * @returns `/complete-profile` for a verified account without a complete
 *   profile; else the `next` path, or `/dashboard`.
 */
export function getPathAfterLogin(
  ownAccount: OwnAccount,
  safeNextPath: string | null,
): string {
  if (
    ownAccount.account_status === "verified" &&
    !ownAccount.is_profile_complete
  ) {
    return completeProfilePath;
  }
  return safeNextPath ?? dashboardPath;
}
