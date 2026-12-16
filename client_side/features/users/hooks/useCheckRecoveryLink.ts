/**
 * Hook that checks the token hash of a password reset link with Supabase
 * Auth in the browser (SCREENS S-06, MEMORY D-236).
 */
import { useMutation } from "@tanstack/react-query";

import {
  RecoveryLinkFailedError,
  recoveryLinkType,
} from "@/features/users/password-reset-errors";
import { getSupabaseAuthClient } from "@/lib/supabase";

/**
 * Give a mutation that checks a reset link with `verifyOtp`.
 *
 * Supabase keeps the new recovery session in `localStorage` and sends the
 * `PASSWORD_RECOVERY` event, so the user counts as logged in. The token
 * hash is used once: a second check of the same link is refused.
 *
 * @returns The TanStack Query mutation; its `error` is a
 *   RecoveryLinkFailedError when Supabase Auth refused the link.
 */
export function useCheckRecoveryLink() {
  return useMutation({
    mutationFn: async (tokenHash: string): Promise<void> => {
      // A missing session is found when the new password is sent
      // (useSetNewPassword), and then shows the "link does not work" text.
      const { error } = await getSupabaseAuthClient().verifyOtp({
        token_hash: tokenHash,
        type: recoveryLinkType,
      });
      if (error) {
        throw new RecoveryLinkFailedError(error.status);
      }
    },
  });
}
