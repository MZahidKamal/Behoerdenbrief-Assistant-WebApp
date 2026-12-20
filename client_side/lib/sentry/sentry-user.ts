/**
 * The user that Sentry attaches to an error: the account id only, never
 * the email, the name or the customer number (SECURITY §15). Without
 * `Sentry.init` these calls only change local state and send nothing.
 */
import { setUser } from "@sentry/react";

/**
 * Attach the account id from `GET /api/v1/me` to later Sentry errors.
 *
 * @param accountId - The internal account id.
 */
export function setSentryUserId(accountId: string): void {
  setUser({ id: accountId });
}

/** Remove the user from later Sentry errors, on logout or a user change. */
export function clearSentryUser(): void {
  setUser(null);
}
