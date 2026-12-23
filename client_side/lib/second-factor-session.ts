/**
 * Whether a login session still waits for its 2FA code (PRD A-03,
 * SECURITY §4.1, MEMORY D-292). The rule is the one of Supabase's
 * `mfa.getAuthenticatorAssuranceLevel()`: a user with a verified factor
 * needs a session at level `aal2`. It reads only the session itself and
 * calls no Supabase function, so the auth event callback can use it.
 */
import type { Session } from "@/lib/supabase";

// The `aal` claim of a session that passed the second factor.
const twoFactorAssuranceLevel = "aal2";

// Read the `aal` claim from the payload of a JWT, or undefined when the
// token has no readable payload. The token is not checked here: Supabase
// Auth and the API check it.
function readAssuranceLevel(accessToken: string): unknown {
  const payloadPart = accessToken.split(".")[1];
  if (payloadPart === undefined) {
    return undefined;
  }
  try {
    // Base64url to Base64; `atob` accepts the missing padding.
    const base64Payload = payloadPart.replaceAll("-", "+").replaceAll("_", "/");
    const payload: unknown = JSON.parse(atob(base64Payload));
    if (typeof payload !== "object" || payload === null || !("aal" in payload)) {
      return undefined;
    }
    return payload.aal;
  } catch {
    return undefined;
  }
}

/**
 * Tell whether the session passed the second factor.
 *
 * @param session - The login session from Supabase Auth.
 * @returns True when the token is at level `aal2`.
 */
export function hasTwoFactorAssuranceLevel(session: Session): boolean {
  return readAssuranceLevel(session.access_token) === twoFactorAssuranceLevel;
}

/**
 * Tell whether the session still needs the 2FA code: the user has a
 * verified factor, and the token is not at level `aal2`.
 *
 * @param session - The login session from Supabase Auth.
 * @returns True when the login must still pass the second factor.
 */
export function isSecondFactorRequired(session: Session): boolean {
  const hasVerifiedFactor = (session.user.factors ?? []).some(
    (factor) => factor.status === "verified",
  );
  if (!hasVerifiedFactor) {
    return false;
  }
  return !hasTwoFactorAssuranceLevel(session);
}
