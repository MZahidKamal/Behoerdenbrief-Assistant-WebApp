/**
 * Hook that changes the password of the logged-in user from the profile
 * page (SCREENS S-13; API_DESIGN §2.4, §4.3; SECURITY §4.1): it logs in
 * again with the current password, then sends the new password to the
 * API with the access token of that new login.
 */
import { useMutation } from "@tanstack/react-query";

import { LoginFailedError } from "@/features/users/login-errors";
import type { PasswordChangeRequest } from "@/features/users/password-reset-form-schemas";
import { requestApi } from "@/lib/api";
import { getSupabaseAuthClient } from "@/lib/supabase";

/** What a password change needs. */
export type OwnPasswordChange = {
  /** The email of the own account, from `GET /me`; the user never types it. */
  email: string;
  /** The current password, for the new login. */
  currentPassword: string;
  /** The new password. */
  newPassword: string;
};

/**
 * Give a mutation that logs in again with the current password, then
 * sends `POST /api/v1/me/password` with the access token of that login.
 *
 * The new login gives the `password` entry under 5 minutes old that the
 * API asks for (API_DESIGN §2.4). The API sets the password and ends all
 * other sessions; this new session stays, so the user stays logged in
 * (MEMORY D-194).
 *
 * @returns The TanStack Query mutation. Its `error` is a LoginFailedError
 *   when Supabase Auth refused the current password, or an ApiError when
 *   the API refused the change.
 */
export function useChangeOwnPassword() {
  return useMutation({
    mutationFn: async ({
      email,
      currentPassword,
      newPassword,
    }: OwnPasswordChange): Promise<void> => {
      const { data, error } = await getSupabaseAuthClient().signInWithPassword(
        { email, password: currentPassword },
      );
      if (error) {
        throw new LoginFailedError(error.status);
      }

      const passwordChangeRequest: PasswordChangeRequest = {
        password: newPassword,
      };
      await requestApi("/api/v1/me/password", {
        method: "POST",
        accessToken: data.session.access_token,
        body: passwordChangeRequest,
      });
    },
  });
}
