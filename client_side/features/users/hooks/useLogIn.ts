/**
 * Hook that logs in with Supabase Auth in the browser and then reads the
 * own account from the API (API_DESIGN §2.1, SCREENS S-03).
 */
import { useMutation } from "@tanstack/react-query";

import { LoginFailedError } from "@/features/users/login-errors";
import type { LoginFormValues } from "@/features/users/login-form-schema";
import type { OwnAccount } from "@/features/users/login-redirect";
import { readOwnAccountAfterLogin } from "@/features/users/read-own-account-after-login";
import { getSupabaseAuthClient } from "@/lib/supabase";

/**
 * Give a mutation that logs in and then sends `GET /api/v1/me`.
 *
 * Supabase keeps the new session in `localStorage` (SECURITY §4.2). When
 * `GET /me` fails, the new session is ended again, so the browser never
 * keeps a login the page could not finish. A user with 2FA first gets a
 * session at level `aal1` whose next level is `aal2`; then `GET /me`
 * waits for the code step of the login page (MEMORY D-292).
 *
 * @returns The TanStack Query mutation; its data is the own account, or
 *   null when the login waits for the 2FA code. Its `error` is a
 *   LoginFailedError when Supabase Auth refused the login, or an ApiError
 *   when `GET /me` failed.
 */
export function useLogIn() {
  return useMutation({
    mutationFn: async (
      loginValues: LoginFormValues,
    ): Promise<OwnAccount | null> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      const { data, error } =
        await supabaseAuthClient.signInWithPassword(loginValues);
      if (error) {
        throw new LoginFailedError(error.status);
      }

      // Supabase reads the level from the new session, without a request.
      const { data: assuranceLevel, error: assuranceLevelError } =
        await supabaseAuthClient.mfa.getAuthenticatorAssuranceLevel();
      if (assuranceLevelError) {
        await supabaseAuthClient.signOut({ scope: "local" });
        throw new LoginFailedError(assuranceLevelError.status);
      }
      if (
        assuranceLevel.currentLevel === "aal1" &&
        assuranceLevel.nextLevel === "aal2"
      ) {
        return null;
      }

      return readOwnAccountAfterLogin(
        supabaseAuthClient,
        data.session.access_token,
      );
    },
  });
}
