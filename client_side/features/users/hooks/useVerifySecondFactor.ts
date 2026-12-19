/**
 * Hook for the 2FA code step of the login (SCREENS S-03; PRD A-03;
 * MEMORY D-292): it checks the code from the authenticator app, then
 * reads the own account from the API.
 */
import { useMutation } from "@tanstack/react-query";

import { SecondFactorCodeError } from "@/features/users/login-errors";
import type { OwnAccount } from "@/features/users/login-redirect";
import { readOwnAccountAfterLogin } from "@/features/users/read-own-account-after-login";
import {
  getVerifiedTotpFactorId,
  verifyTotpCode,
} from "@/features/users/totp-verification";
import { getSupabaseAuthClient } from "@/lib/supabase";

/**
 * Give a mutation that checks the 2FA code of a login that waits for it,
 * then sends `GET /api/v1/me` with the new `aal2` token.
 *
 * @returns The TanStack Query mutation; its variable is the code and its
 *   data the own account. Its `error` is a SecondFactorCodeError when
 *   Supabase Auth refused the code, or an ApiError when `GET /me` failed.
 */
export function useVerifySecondFactor() {
  return useMutation({
    mutationFn: async (code: string): Promise<OwnAccount> => {
      const supabaseAuthClient = getSupabaseAuthClient();
      const factorId = await getVerifiedTotpFactorId(supabaseAuthClient);
      if (factorId === null) {
        // The session asks for the code, but no verified factor came back.
        throw new SecondFactorCodeError(undefined);
      }
      const accessToken = await verifyTotpCode(
        supabaseAuthClient,
        factorId,
        code,
      );
      return readOwnAccountAfterLogin(supabaseAuthClient, accessToken);
    },
  });
}
