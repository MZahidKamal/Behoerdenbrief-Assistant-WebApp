/**
 * Unit tests for the decision of the admin route guard (SCREENS S-16,
 * MEMORY D-293). The function is pure, so each test passes a state and
 * checks the decision.
 */
import { describe, expect, it } from "vitest";

import {
  getAdminRouteDecision,
  type AdminRouteState,
} from "@/features/admin/admin-route-guard";
import type { OwnAccount } from "@/features/users/login-redirect";
import { buildApiError } from "@/tests/support/api-error";
import { buildOwnAccount } from "@/tests/support/own-account";

// An admin account with a complete profile.
const adminAccount: OwnAccount = { ...buildOwnAccount(), role: "admin" };

/**
 * Build the state of an admin whose access check failed.
 *
 * @param accessCheckError - The error of the access check.
 * @param hasEarlierAnswer - True when an earlier check let the admin in.
 * @returns The state.
 */
function buildFailedAccessCheckState(
  accessCheckError: unknown,
  hasEarlierAnswer = false,
): AdminRouteState {
  return {
    authSessionStatus: "authenticated",
    ownAccount: adminAccount,
    accessCheckStatus: "error",
    accessCheckError,
    hasEarlierAnswer,
  };
}

describe("getAdminRouteDecision", () => {
  it("test_get_admin_route_decision_waits_without_own_account", () => {
    // Act
    const adminRouteDecision = getAdminRouteDecision({
      authSessionStatus: "authenticated",
      ownAccount: undefined,
      accessCheckStatus: "pending",
      accessCheckError: null,
      hasEarlierAnswer: false,
    });

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "wait" });
  });

  it("test_get_admin_route_decision_sends_user_to_dashboard", () => {
    // Act: the access check of a user never runs, so it stays pending.
    const adminRouteDecision = getAdminRouteDecision({
      authSessionStatus: "authenticated",
      ownAccount: buildOwnAccount(),
      accessCheckStatus: "pending",
      accessCheckError: null,
      hasEarlierAnswer: false,
    });

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "redirect", path: "/dashboard" });
  });

  it("test_get_admin_route_decision_waits_for_pending_access_check", () => {
    // Act
    const adminRouteDecision = getAdminRouteDecision({
      authSessionStatus: "authenticated",
      ownAccount: adminAccount,
      accessCheckStatus: "pending",
      accessCheckError: null,
      hasEarlierAnswer: false,
    });

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "wait" });
  });

  it("test_get_admin_route_decision_shows_page_after_access_check", () => {
    // Act
    const adminRouteDecision = getAdminRouteDecision({
      authSessionStatus: "authenticated",
      ownAccount: adminAccount,
      accessCheckStatus: "success",
      accessCheckError: null,
      hasEarlierAnswer: false,
    });

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "show" });
  });

  it("test_get_admin_route_decision_sends_forbidden_to_dashboard", () => {
    // Arrange: the role changed in the database after `GET /me`.
    const forbiddenError = buildApiError(403, "forbidden");

    // Act
    const adminRouteDecision = getAdminRouteDecision(
      buildFailedAccessCheckState(forbiddenError),
    );

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "redirect", path: "/dashboard" });
  });

  it("test_get_admin_route_decision_asks_setup_for_mfa_required", () => {
    // Arrange
    const twoFactorRequiredError = buildApiError(403, "mfa_required");

    // Act
    const adminRouteDecision = getAdminRouteDecision(
      buildFailedAccessCheckState(twoFactorRequiredError),
    );

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "setUpTwoFactor" });
  });

  it("test_get_admin_route_decision_asks_new_login_for_expired_session", () => {
    // Arrange
    const sessionExpiredError = buildApiError(403, "admin_session_expired");

    // Act
    const adminRouteDecision = getAdminRouteDecision(
      buildFailedAccessCheckState(sessionExpiredError),
    );

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "logInAgain" });
  });

  it("test_get_admin_route_decision_sends_second_factor_status_to_login", () => {
    // Act: the access check does not run for this status, so it stays
    // pending, which alone would mean "wait".
    const adminRouteDecision = getAdminRouteDecision({
      authSessionStatus: "second_factor_required",
      ownAccount: adminAccount,
      accessCheckStatus: "pending",
      accessCheckError: null,
      hasEarlierAnswer: false,
    });

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "login" });
  });

  it.each([
    [401, "session_expired"],
    [403, "account_deleted"],
  ])(
    "test_get_admin_route_decision_waits_after_ended_session [%i %s]",
    (status, errorCode) => {
      // Act: ExpiredSessionHandler leads the user away.
      const adminRouteDecision = getAdminRouteDecision(
        buildFailedAccessCheckState(buildApiError(status, errorCode)),
      );

      // Assert
      expect(adminRouteDecision).toEqual({ kind: "wait" });
    },
  );

  it("test_get_admin_route_decision_gives_error_for_other_403_code", () => {
    // Arrange
    const profileIncompleteError = buildApiError(403, "profile_incomplete");

    // Act
    const adminRouteDecision = getAdminRouteDecision(
      buildFailedAccessCheckState(profileIncompleteError),
    );

    // Assert
    expect(adminRouteDecision).toEqual({
      kind: "error",
      error: profileIncompleteError,
    });
  });

  it.each(["forbidden", "mfa_required"])(
    "test_get_admin_route_decision_gives_error_for_server_error [%s]",
    (errorCode) => {
      // Arrange: a known code with another status is not an access answer.
      const serverError = buildApiError(500, errorCode);

      // Act
      const adminRouteDecision = getAdminRouteDecision(
        buildFailedAccessCheckState(serverError),
      );

      // Assert
      expect(adminRouteDecision).toEqual({ kind: "error", error: serverError });
    },
  );

  it("test_get_admin_route_decision_gives_error_for_network_failure", () => {
    // Arrange
    const networkFailure = new TypeError("Failed to fetch");

    // Act
    const adminRouteDecision = getAdminRouteDecision(
      buildFailedAccessCheckState(networkFailure),
    );

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "error", error: networkFailure });
  });

  it.each([
    ["503", buildApiError(503, "service_unavailable")],
    ["429", buildApiError(429, "rate_limited")],
    ["network", new TypeError("Failed to fetch")],
  ])(
    "test_get_admin_route_decision_keeps_page_after_failed_reload [%s]",
    (_errorName, reloadError) => {
      // Act: an earlier check let the admin in (MEMORY K-105).
      const adminRouteDecision = getAdminRouteDecision(
        buildFailedAccessCheckState(reloadError, true),
      );

      // Assert
      expect(adminRouteDecision).toEqual({ kind: "show" });
    },
  );

  it.each([
    [401, "session_expired", { kind: "wait" }],
    [403, "account_deleted", { kind: "wait" }],
    [403, "forbidden", { kind: "redirect", path: "/dashboard" }],
    [403, "mfa_required", { kind: "setUpTwoFactor" }],
    [403, "admin_session_expired", { kind: "logInAgain" }],
  ])(
    "test_get_admin_route_decision_closes_page_after_refusal [%i %s]",
    (status, errorCode, expectedDecision) => {
      // Act: an earlier answer changes nothing for a refusal.
      const adminRouteDecision = getAdminRouteDecision(
        buildFailedAccessCheckState(buildApiError(status, errorCode), true),
      );

      // Assert
      expect(adminRouteDecision).toEqual(expectedDecision);
    },
  );

  it("test_get_admin_route_decision_closes_page_for_unknown_403_code", () => {
    // Arrange
    const unknownRefusal = buildApiError(403, "invented_new_code");

    // Act
    const adminRouteDecision = getAdminRouteDecision(
      buildFailedAccessCheckState(unknownRefusal, true),
    );

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "error", error: unknownRefusal });
  });

  it.each([
    ["unauthenticated", { kind: "wait" }],
    ["second_factor_required", { kind: "login" }],
  ] as const)(
    "test_get_admin_route_decision_closes_page_for_session [%s]",
    (authSessionStatus, expectedDecision) => {
      // Act: the account and the list are still in the cache.
      const adminRouteDecision = getAdminRouteDecision({
        authSessionStatus,
        ownAccount: adminAccount,
        accessCheckStatus: "success",
        accessCheckError: null,
        hasEarlierAnswer: true,
      });

      // Assert
      expect(adminRouteDecision).toEqual(expectedDecision);
    },
  );

  it("test_get_admin_route_decision_closes_page_for_former_admin", () => {
    // Act
    const adminRouteDecision = getAdminRouteDecision({
      authSessionStatus: "authenticated",
      ownAccount: buildOwnAccount(),
      accessCheckStatus: "success",
      accessCheckError: null,
      hasEarlierAnswer: true,
    });

    // Assert
    expect(adminRouteDecision).toEqual({ kind: "redirect", path: "/dashboard" });
  });
});
