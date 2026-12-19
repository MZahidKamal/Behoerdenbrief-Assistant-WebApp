/**
 * Test builders for 2FA (MEMORY D-178, D-292): Supabase TOTP factors, the
 * answer of `mfa.listFactors()`, and access tokens with an `aal` claim.
 * Every value is invented.
 */
import type { User } from "@/lib/supabase";

/** One Supabase MFA factor, as `session.user.factors` holds it. */
export type SupabaseFactor = NonNullable<User["factors"]>[number];

/** The id of the invented TOTP factor. */
export const testTotpFactorId = "invented-totp-factor-id";

/** The id of the invented challenge. */
export const testChallengeId = "invented-challenge-id";

/**
 * Build a TOTP factor.
 *
 * @param factorId - The factor id.
 * @param status - Verified after a good code, unverified during setup.
 * @returns The factor.
 */
export function buildTotpFactor(
  factorId: string,
  status: "verified" | "unverified",
): SupabaseFactor {
  return {
    id: factorId,
    factor_type: "totp",
    status,
    created_at: "2026-12-19T00:00:00Z",
    updated_at: "2026-12-19T00:00:00Z",
  };
}

/**
 * Build the answer of `mfa.listFactors()`: every factor in `all`, and the
 * verified TOTP factors in `totp`, as Supabase sorts them.
 *
 * @param factors - The factors of the user.
 * @returns The answer without an error.
 */
export function buildFactorList(factors: SupabaseFactor[]) {
  return {
    data: {
      all: factors,
      totp: factors.filter(
        (factor) =>
          factor.factor_type === "totp" && factor.status === "verified",
      ),
      phone: [],
      webauthn: [],
    },
    error: null,
  };
}

// Encode a JSON value as one Base64url part of a JWT, without padding.
function encodeTokenPart(value: object): string {
  return btoa(JSON.stringify(value))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");
}

/**
 * Build an access token whose payload has the given `aal` claim. The
 * signature is invented; only the payload is read in the browser.
 *
 * @param assuranceLevel - The `aal` claim, or undefined for no claim.
 * @returns The token.
 */
export function buildAccessTokenWithAssuranceLevel(
  assuranceLevel: string | undefined,
): string {
  const payload = assuranceLevel === undefined ? {} : { aal: assuranceLevel };
  return [
    encodeTokenPart({ alg: "HS256", typ: "JWT" }),
    encodeTokenPart(payload),
    "invented-signature",
  ].join(".");
}
