/**
 * Errors of the login with Supabase Auth (SCREENS S-03, SECURITY §4.1).
 * A refused login gets one general message, so the page never shows
 * whether an account exists, is unconfirmed or is deleted.
 */

/**
 * What the login form shows for a failed login: the general message,
 * or the text of `errors.<kind>` for the other cases.
 */
export type LoginErrorKind =
  | "invalid_login"
  | "rate_limited"
  | "network_error"
  | "service_unavailable";

/**
 * Supabase Auth refused the login or could not be reached. Only the HTTP
 * status is kept: the Supabase message and code are never shown.
 */
export class LoginFailedError extends Error {
  /** HTTP status of Supabase Auth; 0 or undefined when it was not reached. */
  readonly status: number | undefined;

  /**
   * Create a login error.
   *
   * @param status - The HTTP status of the Supabase Auth answer.
   */
  constructor(status: number | undefined) {
    super("The login was refused.");
    this.name = "LoginFailedError";
    this.status = status;
  }
}

/**
 * Give what the login form shows for a Supabase Auth status. Every 4xx
 * except 429 (wrong password, unconfirmed email, deleted account) is the
 * one general message (SECURITY §4.1).
 *
 * @param status - The HTTP status of the Supabase Auth answer.
 * @returns The kind of error the form shows.
 */
export function getLoginErrorKind(status: number | undefined): LoginErrorKind {
  if (status === 429) {
    return "rate_limited";
  }
  if (status === 0) {
    return "network_error";
  }
  if (status !== undefined && status >= 400 && status < 500) {
    return "invalid_login";
  }
  return "service_unavailable";
}

/**
 * Supabase Auth refused the 2FA code or could not be reached (MEMORY
 * D-292). It is not a LoginFailedError, so a wrong code is never shown as
 * a wrong password. `getLoginErrorKind` gives its kind: `invalid_login`
 * means a wrong or expired code.
 */
export class SecondFactorCodeError extends Error {
  /** HTTP status of Supabase Auth; 0 or undefined when it was not reached. */
  readonly status: number | undefined;

  /**
   * Create a 2FA code error.
   *
   * @param status - The HTTP status of the Supabase Auth answer.
   */
  constructor(status: number | undefined) {
    super("The 2FA code was refused.");
    this.name = "SecondFactorCodeError";
    this.status = status;
  }
}
