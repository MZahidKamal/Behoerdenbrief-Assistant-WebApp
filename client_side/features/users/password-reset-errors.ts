/**
 * The reset link and its errors (SCREENS S-06, MEMORY D-236). The link in
 * the reset email opens `/reset-password?token_hash=…&type=recovery`; the
 * page checks the token hash with Supabase Auth in the browser.
 */

/** The `type` query value of a password reset link. */
export const recoveryLinkType = "recovery";

/**
 * What the page shows when the link check fails: the "link does not
 * work" text, or the text of `errors.<kind>` for the other cases.
 */
export type RecoveryLinkErrorKind =
  | "invalid_link"
  | "rate_limited"
  | "network_error"
  | "service_unavailable";

/**
 * Supabase Auth refused the reset link, or the recovery session is
 * missing. Only the HTTP status is kept: the Supabase message and code
 * are never shown.
 */
export class RecoveryLinkFailedError extends Error {
  /** HTTP status of Supabase Auth; 0 or undefined when it was not reached. */
  readonly status: number | undefined;

  /**
   * Create a reset link error.
   *
   * @param status - The HTTP status of the Supabase Auth answer.
   */
  constructor(status: number | undefined) {
    super("The password reset link was refused.");
    this.name = "RecoveryLinkFailedError";
    this.status = status;
  }
}

/**
 * Read the token hash of a reset link from a URL query.
 *
 * @param search - The query of the page URL, for example
 *   `?token_hash=abc&type=recovery`.
 * @returns The token hash when `type` is `recovery` and the hash is not
 *   empty; else null.
 */
export function readRecoveryTokenHash(search: string): string | null {
  const searchParameters = new URLSearchParams(search);
  if (searchParameters.get("type") !== recoveryLinkType) {
    return null;
  }
  const tokenHash = searchParameters.get("token_hash");
  if (tokenHash === null || tokenHash === "") {
    return null;
  }
  return tokenHash;
}

/**
 * Give what the page shows for a Supabase Auth status of the link check.
 * Every 4xx except 429 (expired, used or wrong link) is the one "link does
 * not work" text.
 *
 * @param status - The HTTP status of the Supabase Auth answer.
 * @returns The kind of error the page shows.
 */
export function getRecoveryLinkErrorKind(
  status: number | undefined,
): RecoveryLinkErrorKind {
  if (status === 429) {
    return "rate_limited";
  }
  if (status === 0) {
    return "network_error";
  }
  if (status !== undefined && status >= 400 && status < 500) {
    return "invalid_link";
  }
  return "service_unavailable";
}
