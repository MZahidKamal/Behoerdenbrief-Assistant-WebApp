/**
 * The TOTP steps that the login, the 2FA settings and the password change
 * share (PRD A-03, SECURITY §4.1, MEMORY D-292): find the verified TOTP
 * factor, then send a challenge and check the code from the authenticator
 * app. Supabase Auth saves the new `aal2` session itself.
 */
import { SecondFactorCodeError } from "@/features/users/login-errors";
import type { SupabaseAuthClient } from "@/lib/supabase";

/**
 * Give the id of the user's verified TOTP factor.
 *
 * @param supabaseAuthClient - The auth client of the browser.
 * @returns The factor id, or null when 2FA is off.
 * @throws SecondFactorCodeError when Supabase Auth cannot read the factors.
 */
export async function getVerifiedTotpFactorId(
  supabaseAuthClient: SupabaseAuthClient,
): Promise<string | null> {
  const { data, error } = await supabaseAuthClient.mfa.listFactors();
  if (error) {
    throw new SecondFactorCodeError(error.status);
  }
  return data.totp.at(0)?.id ?? null;
}

/**
 * Check a 6-digit code for one TOTP factor: a challenge, then the check.
 * After a good code, Supabase Auth keeps the new `aal2` session.
 *
 * @param supabaseAuthClient - The auth client of the browser.
 * @param factorId - The TOTP factor; a new one while 2FA is being set up.
 * @param code - The code from the authenticator app.
 * @returns The access token of the new session.
 * @throws SecondFactorCodeError when Supabase Auth refuses the code or
 *   cannot be reached.
 */
export async function verifyTotpCode(
  supabaseAuthClient: SupabaseAuthClient,
  factorId: string,
  code: string,
): Promise<string> {
  const { data: challenge, error: challengeError } =
    await supabaseAuthClient.mfa.challenge({ factorId });
  if (challengeError) {
    throw new SecondFactorCodeError(challengeError.status);
  }
  const { data: verification, error: verificationError } =
    await supabaseAuthClient.mfa.verify({
      factorId,
      challengeId: challenge.id,
      code,
    });
  if (verificationError) {
    throw new SecondFactorCodeError(verificationError.status);
  }
  return verification.access_token;
}
