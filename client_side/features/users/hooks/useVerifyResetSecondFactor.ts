/**
 * Hook for the 2FA code step of the password reset (SCREENS S-06;
 * SECURITY §4.1; MEMORY D-211): it only checks the code from the
 * authenticator app. The reset link gave a session at level `aal1`; after
 * the code it is at `aal2`, and the API accepts the new password.
 */
import { useMutation } from "@tanstack/react-query";

import { verifyOwnTotpCode } from "@/features/users/totp-verification";
import { getSupabaseAuthClient } from "@/lib/supabase";

/**
 * Give a mutation that checks the 2FA code of a password reset.
 *
 * @returns The TanStack Query mutation; its variable is the code. Its
 *   `error` is a SecondFactorCodeError when Supabase Auth refused the code.
 */
export function useVerifyResetSecondFactor() {
  return useMutation({
    mutationFn: async (code: string): Promise<void> => {
      await verifyOwnTotpCode(getSupabaseAuthClient(), code);
    },
  });
}
