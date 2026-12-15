/**
 * Hook that logs in with Supabase Auth in the browser and then reads the
 * own account from the API (API_DESIGN §2.1, SCREENS S-03).
 */
import { useMutation } from "@tanstack/react-query";

import { LoginFailedError } from "@/features/users/login-errors";
import type { LoginFormValues } from "@/features/users/login-form-schema";
import type { OwnAccount } from "@/features/users/login-redirect";
import { requestApi } from "@/lib/api";
import { getSupabaseAuthClient } from "@/lib/supabase";

/**
 * Give a mutation that logs in and then sends `GET /api/v1/me`.
 *
 * Supabase keeps the new session in `localStorage` (SECURITY §4.2). When
 * `GET /me` fails, the new session is ended again, so the browser never
 * keeps a login the page could not finish.
 *
 * @returns The TanStack Query mutation; its data is the own account. Its
 *   `error` is a LoginFailedError when Supabase Auth refused the login,
 *   or an ApiError when `GET /me` failed.
 */
export function useLogIn() {
  return useMutation({
    mutationFn: async (loginValues: LoginFormValues): Promise<OwnAccount> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      const { data, error } =
        await supabaseAuthClient.signInWithPassword(loginValues);
      if (error) {
        throw new LoginFailedError(error.status);
      }

      try {
        return await requestApi("/api/v1/me", {
          method: "GET",
          accessToken: data.session.access_token,
        });
      } catch (ownAccountError) {
        // Only this browser's session ends (scope "local"); its refresh
        // token is revoked by Supabase Auth.
        await supabaseAuthClient.signOut({ scope: "local" });
        throw ownAccountError;
      }
    },
  });
}
