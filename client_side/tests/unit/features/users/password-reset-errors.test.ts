/**
 * Unit tests for the reset link helpers (SCREENS S-06, MEMORY D-236).
 */
import { describe, expect, it } from "vitest";

import {
  getRecoveryLinkErrorKind,
  readRecoveryTokenHash,
} from "@/features/users/password-reset-errors";

describe("readRecoveryTokenHash", () => {
  it("test_password_reset_errors_reads_the_token_hash_of_a_recovery_link", () => {
    // Act
    const tokenHash = readRecoveryTokenHash(
      "?token_hash=invented-token-hash&type=recovery",
    );

    // Assert
    expect(tokenHash).toBe("invented-token-hash");
  });

  it("test_password_reset_errors_gives_null_when_the_type_is_not_recovery", () => {
    // Act
    const tokenHashForSignup = readRecoveryTokenHash(
      "?token_hash=invented-token-hash&type=signup",
    );
    const tokenHashWithoutType = readRecoveryTokenHash(
      "?token_hash=invented-token-hash",
    );

    // Assert
    expect(tokenHashForSignup).toBeNull();
    expect(tokenHashWithoutType).toBeNull();
  });

  it("test_password_reset_errors_gives_null_for_a_missing_or_empty_hash", () => {
    // Act
    const missingTokenHash = readRecoveryTokenHash("?type=recovery");
    const emptyTokenHash = readRecoveryTokenHash("?token_hash=&type=recovery");

    // Assert
    expect(missingTokenHash).toBeNull();
    expect(emptyTokenHash).toBeNull();
  });
});

describe("getRecoveryLinkErrorKind", () => {
  it("test_password_reset_errors_maps_429_to_rate_limited", () => {
    // Act and Assert
    expect(getRecoveryLinkErrorKind(429)).toBe("rate_limited");
  });

  it("test_password_reset_errors_maps_status_0_to_network_error", () => {
    // Act and Assert
    expect(getRecoveryLinkErrorKind(0)).toBe("network_error");
  });

  it.each([400, 401, 403, 404, 422, 499])(
    "test_password_reset_errors_maps_every_other_4xx_to_invalid_link",
    (status) => {
      // Act and Assert
      expect(getRecoveryLinkErrorKind(status)).toBe("invalid_link");
    },
  );

  it.each([500, 503, 399, undefined])(
    "test_password_reset_errors_maps_5xx_and_unknown_to_service_unavailable",
    (status) => {
      // Act and Assert
      expect(getRecoveryLinkErrorKind(status)).toBe("service_unavailable");
    },
  );
});
