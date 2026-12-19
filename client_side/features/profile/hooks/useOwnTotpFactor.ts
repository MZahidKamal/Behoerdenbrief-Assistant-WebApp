/**
 * Hook that reads whether the logged-in user has 2FA on (SCREENS S-13;
 * PRD A-03; MEMORY D-292). Supabase Auth keeps the factors; the backend
 * has no 2FA data.
 */
import { useQuery } from "@tanstack/react-query";

import { getVerifiedTotpFactorId } from "@/features/users/totp-verification";
import { getSupabaseAuthClient } from "@/lib/supabase";

/** The query key of the own verified TOTP factor. */
export const ownTotpFactorQueryKey = ["ownTotpFactor"] as const;

/**
 * Give the query of the own verified TOTP factor.
 *
 * @returns The TanStack Query result; its data is the factor id, or null
 *   when 2FA is off.
 */
export function useOwnTotpFactor() {
  return useQuery({
    queryKey: ownTotpFactorQueryKey,
    queryFn: () => getVerifiedTotpFactorId(getSupabaseAuthClient()),
  });
}
