/**
 * Hook that changes the password of the logged-in user from the profile
 * page (SCREENS S-13; API_DESIGN §2.4, §4.3; SECURITY §4.1): it logs in
 * again with the current password, then sends the new password to the
 * API with the access token of that new login.
 */
import { useMutation } from "@tanstack/react-query";

import { LoginFailedError } from "@/features/users/login-errors";
import type { PasswordChangeRequest } from "@/features/users/password-reset-form-schemas";
import { verifyOwnTotpCode } from "@/features/users/totp-verification";
import { requestApi } from "@/lib/api";
import { runSessionUpgrade } from "@/lib/session-upgrade";
import { getSupabaseAuthClient } from "@/lib/supabase";

/** What a password change needs. */
export type OwnPasswordChange = {
  /** The email of the own account, from `GET /me`; the user never types it. */
  email: string;
  /** The current password, for the new login. */
  currentPassword: string;
  /** The new password. */
  newPassword: string;
  /**
   * The code from the authenticator app; only for a user with 2FA, whose
   * new login must pass the second factor again (MEMORY D-292).
   */
  secondFactorCode?: string;
};

// Log in again, check the 2FA code when there is one, then send the new
// password with the token of that login.
async function changeOwnPassword({
  email,
  currentPassword,
  newPassword,
  secondFactorCode,
}: OwnPasswordChange): Promise<void> {
  const supabaseAuthClient = getSupabaseAuthClient();
  const { data, error } = await supabaseAuthClient.signInWithPassword({
    email,
    password: currentPassword,
  });
  if (error) {
    throw new LoginFailedError(error.status);
  }

  const accessToken =
    secondFactorCode === undefined
      ? data.session.access_token
      : await verifyOwnTotpCode(supabaseAuthClient, secondFactorCode);

  const passwordChangeRequest: PasswordChangeRequest = {
    password: newPassword,
  };
  await requestApi("/api/v1/me/password", {
    method: "POST",
    accessToken,
    body: passwordChangeRequest,
  });
}

/**
 * Give a mutation that logs in again with the current password, then
 * sends `POST /api/v1/me/password` with the access token of that login.
 *
 * The new login gives the `password` entry under 5 minutes old that the
 * API asks for (API_DESIGN §2.4). The API sets the password and ends all
 * other sessions; this new session stays, so the user stays logged in
 * (MEMORY D-194). For a user with 2FA the new login is at level `aal1`,
 * so it passes the code check first and the API gets the `aal2` token
 * (MEMORY D-292).
 *
 * @returns The TanStack Query mutation. Its `error` is a LoginFailedError
 *   when Supabase Auth refused the current password, a
 *   SecondFactorCodeError when it refused the 2FA code, or an ApiError
 *   when the API refused the change.
 */
export function useChangeOwnPassword() {
  return useMutation({
    // Between the new login and the code check, the session of a user with
    // 2FA is at `aal1`. ExpiredSessionHandler waits for the end of the whole
    // change before it judges a `403 mfa_required` (MEMORY D-211).
    mutationFn: (passwordChange: OwnPasswordChange) =>
      runSessionUpgrade(() => changeOwnPassword(passwordChange)),
  });
}
