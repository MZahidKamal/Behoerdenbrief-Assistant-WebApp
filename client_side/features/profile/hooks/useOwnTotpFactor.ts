/**
 * Hook that reads whether the logged-in user has 2FA on (SCREENS S-13;
 * PRD A-03; MEMORY D-292). Supabase Auth keeps the factors; the backend
 * has no 2FA data.
 */
import { useQuery } from "@tanstack/react-query";

import { SecondFactorCodeError } from "@/features/users/login-errors";
import { getVerifiedTotpFactorId } from "@/features/users/totp-verification";
import { SessionUnavailableError } from "@/lib/fresh-access-token";
import { getSupabaseAuthClient } from "@/lib/supabase";

/** The query key of the own verified TOTP factor. */
export const ownTotpFactorQueryKey = ["ownTotpFactor"] as const;

// A request without an answer (status 0) has waited for its whole time limit.
// Three more tries would hide the error for 40 seconds more, so it becomes the
// error that `shouldRetryQuery` never tries again (T-467).
async function readOwnTotpFactorId(): Promise<string | null> {
  try {
    return await getVerifiedTotpFactorId(getSupabaseAuthClient());
  } catch (error) {
    throw error instanceof SecondFactorCodeError && error.status === 0
      ? new SessionUnavailableError()
      : error;
  }
}

/**
 * Give the query of the own verified TOTP factor.
 *
 * @returns The TanStack Query result; its data is the factor id, or null
 *   when 2FA is off.
 */
export function useOwnTotpFactor() {
  return useQuery({
    queryKey: ownTotpFactorQueryKey,
    queryFn: readOwnTotpFactorId,
  });
}
