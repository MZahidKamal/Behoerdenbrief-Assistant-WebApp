/**
 * The TOTP steps that the login, the 2FA settings, the password change and
 * the password reset share (PRD A-03, SECURITY §4.1, MEMORY D-292): find
 * the verified TOTP factor, then send a challenge and check the code from
 * the authenticator app. Supabase Auth saves the new `aal2` session itself.
 */
import { SecondFactorCodeError } from "@/features/users/login-errors";
import {
  getFreshAccessToken,
  SessionUnavailableError,
} from "@/lib/fresh-access-token";
import { runSessionUpgrade } from "@/lib/session-upgrade";
import type { SupabaseAuthClient } from "@/lib/supabase";

/**
 * Refresh an old session before a 2FA step. Supabase would do it inside the
 * step, but it tries for 30 seconds, and the button would wait as long
 * (T-467). A missing session is left to the step itself, which refuses it.
 *
 * @throws SecondFactorCodeError with the status of a network error when the
 *   session could not be refreshed in time.
 */
export async function refreshSessionBeforeSecondFactorStep(): Promise<void> {
  try {
    await getFreshAccessToken();
  } catch (error) {
    throw error instanceof SessionUnavailableError
      ? new SecondFactorCodeError(error.status)
      : error;
  }
}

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
  await refreshSessionBeforeSecondFactorStep();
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
  // ExpiredSessionHandler waits for the end of this step before it judges a
  // `403 mfa_required` of an older request (MEMORY D-211).
  return runSessionUpgrade(async () => {
    await refreshSessionBeforeSecondFactorStep();
    // When the answer of the check gets lost, the browser keeps the session
    // without the step. The next try is a new challenge, so it is safe.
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
  });
}

/**
 * Check a 6-digit code for the user's own verified TOTP factor.
 *
 * @param supabaseAuthClient - The auth client of the browser.
 * @param code - The code from the authenticator app.
 * @returns The access token of the new `aal2` session.
 * @throws SecondFactorCodeError when no verified factor came back, or when
 *   Supabase Auth refuses the code or cannot be reached.
 */
export async function verifyOwnTotpCode(
  supabaseAuthClient: SupabaseAuthClient,
  code: string,
): Promise<string> {
  const factorId = await getVerifiedTotpFactorId(supabaseAuthClient);
  if (factorId === null) {
    // The session asks for the code, but no verified factor came back.
    throw new SecondFactorCodeError(undefined);
  }
  return verifyTotpCode(supabaseAuthClient, factorId, code);
}
