/**
 * Hook that logs in with Supabase Auth in the browser and then reads the
 * own account from the API (API_DESIGN §2.1, SCREENS S-03).
 */
import { useMutation } from "@tanstack/react-query";

import { LoginFailedError } from "@/features/users/login-errors";
import type { LoginFormValues } from "@/features/users/login-form-schema";
import type { OwnAccount } from "@/features/users/login-redirect";
import { readOwnAccountAfterLogin } from "@/features/users/read-own-account-after-login";
import { isSecondFactorRequired } from "@/lib/second-factor-session";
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
      // An answer after the time limit never arrives: the request was cut
      // off, so it cannot log the user in later (T-467).
      const { data, error } =
        await getSupabaseAuthClient().signInWithPassword(loginValues);
      if (error) {
        throw new LoginFailedError(error.status);
      }

      // The answer itself tells it. Every other function of Supabase could
      // first wait for the refresh of an old session.
      if (isSecondFactorRequired(data.session)) {
        return null;
      }

      return readOwnAccountAfterLogin(data.session.access_token);
    },
  });
}
