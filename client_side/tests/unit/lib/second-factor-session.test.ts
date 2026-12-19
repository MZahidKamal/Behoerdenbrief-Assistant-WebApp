/**
 * Unit tests for the rule that a login session still waits for its 2FA
 * code (SECURITY §4.1, MEMORY D-292).
 */
import { describe, expect, it } from "vitest";

import { isSecondFactorRequired } from "@/lib/second-factor-session";
import type { Session } from "@/lib/supabase";
import {
  buildAccessTokenWithAssuranceLevel,
  buildTotpFactor,
  testTotpFactorId,
  type SupabaseFactor,
} from "@/tests/support/second-factor";

/**
 * Build a session with the given token and factors.
 *
 * @param accessToken - The access token of the session.
 * @param factors - The factors of the user; undefined for none.
 * @returns The session.
 */
function buildSession(
  accessToken: string,
  factors: SupabaseFactor[] | undefined,
): Session {
  return {
    access_token: accessToken,
    refresh_token: "invented-refresh-token",
    expires_in: 3600,
    token_type: "bearer",
    user: {
      id: "invented-user-id",
      app_metadata: {},
      user_metadata: {},
      aud: "authenticated",
      created_at: "2026-12-19T00:00:00Z",
      factors,
    },
  };
}

// A verified TOTP factor, as after a finished setup.
const verifiedFactor = buildTotpFactor(testTotpFactorId, "verified");

describe("isSecondFactorRequired", () => {
  it("test_is_second_factor_required_false_without_verified_factor", () => {
    // Arrange
    const session = buildSession(
      buildAccessTokenWithAssuranceLevel("aal1"),
      undefined,
    );

    // Act and Assert
    expect(isSecondFactorRequired(session)).toBe(false);
  });

  it("test_is_second_factor_required_false_for_unverified_factor", () => {
    // Arrange: a setup that was started but not confirmed.
    const session = buildSession(buildAccessTokenWithAssuranceLevel("aal1"), [
      buildTotpFactor(testTotpFactorId, "unverified"),
    ]);

    // Act and Assert
    expect(isSecondFactorRequired(session)).toBe(false);
  });

  it("test_is_second_factor_required_true_for_aal1_with_verified_factor", () => {
    // Arrange
    const session = buildSession(buildAccessTokenWithAssuranceLevel("aal1"), [
      verifiedFactor,
    ]);

    // Act and Assert
    expect(isSecondFactorRequired(session)).toBe(true);
  });

  it("test_is_second_factor_required_false_for_aal2_with_verified_factor", () => {
    // Arrange
    const session = buildSession(buildAccessTokenWithAssuranceLevel("aal2"), [
      verifiedFactor,
    ]);

    // Act and Assert
    expect(isSecondFactorRequired(session)).toBe(false);
  });

  it.each([
    "token-without-dots",
    "header.%%%.signature",
    buildAccessTokenWithAssuranceLevel(undefined),
    `header.${btoa("null")}.signature`,
  ])("test_is_second_factor_required_true_for_unreadable_token %s", (token) => {
    // Arrange: a token without a readable `aal` claim never counts as aal2.
    const session = buildSession(token, [verifiedFactor]);

    // Act and Assert
    expect(isSecondFactorRequired(session)).toBe(true);
  });
});
