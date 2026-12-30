/**
 * Unit tests for the decision of the user route guard (SCREENS §1.1,
 * MEMORY D-237).
 */
import { describe, expect, it } from "vitest";

import { getUserRouteDecision } from "@/features/users/user-route-guard";
import { buildOwnAccount } from "@/tests/support/own-account";

describe("getUserRouteDecision", () => {
  it("test_get_user_route_decision_waits_while_status_is_loading", () => {
    // Act: even a known account does not count while the status loads.
    const userRouteDecision = getUserRouteDecision({
      status: "loading",
      hasBeenAuthenticated: false,
      ownAccount: buildOwnAccount("active", true),
      pathname: "/dashboard",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "wait" });
  });

  it("test_get_user_route_decision_waits_while_logging_out", () => {
    // Act: the account can still be known, but nothing of it may show.
    const userRouteDecision = getUserRouteDecision({
      status: "logging_out",
      hasBeenAuthenticated: true,
      ownAccount: buildOwnAccount("active", true),
      pathname: "/profile",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "wait" });
  });

  it("test_get_user_route_decision_sends_first_logged_out_status_to_login", () => {
    // Act
    const userRouteDecision = getUserRouteDecision({
      status: "unauthenticated",
      hasBeenAuthenticated: false,
      ownAccount: undefined,
      pathname: "/dashboard",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "login" });
  });

  it("test_get_user_route_decision_waits_when_logged_out_after_logged_in", () => {
    // Act: ExpiredSessionHandler leads an ended session (MEMORY D-234).
    const userRouteDecision = getUserRouteDecision({
      status: "unauthenticated",
      hasBeenAuthenticated: true,
      ownAccount: undefined,
      pathname: "/dashboard",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "wait" });
  });

  it("test_get_user_route_decision_sends_new_2fa_login_to_login", () => {
    // Act: a login that still waits for its 2FA code (MEMORY D-292).
    const userRouteDecision = getUserRouteDecision({
      status: "second_factor_required",
      hasBeenAuthenticated: false,
      ownAccount: buildOwnAccount("active", true),
      pathname: "/dashboard",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "login" });
  });

  it("test_get_user_route_decision_keeps_page_in_2fa_password_change", () => {
    // Act: the password change logged in again and waits for the code.
    const userRouteDecision = getUserRouteDecision({
      status: "second_factor_required",
      hasBeenAuthenticated: true,
      ownAccount: buildOwnAccount("active", true),
      pathname: "/profile",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "show" });
  });

  it("test_get_user_route_decision_waits_while_own_account_is_loading", () => {
    // Act
    const userRouteDecision = getUserRouteDecision({
      status: "authenticated",
      hasBeenAuthenticated: true,
      ownAccount: undefined,
      pathname: "/dashboard",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "wait" });
  });

  it("test_get_user_route_decision_sends_verified_account_to_complete_profile", () => {
    // Act
    const userRouteDecision = getUserRouteDecision({
      status: "authenticated",
      hasBeenAuthenticated: true,
      ownAccount: buildOwnAccount("verified", false),
      pathname: "/letters",
    });

    // Assert
    expect(userRouteDecision).toEqual({
      kind: "redirect",
      path: "/complete-profile",
    });
  });

  it("test_get_user_route_decision_shows_complete_profile_to_verified_account", () => {
    // Act
    const userRouteDecision = getUserRouteDecision({
      status: "authenticated",
      hasBeenAuthenticated: true,
      ownAccount: buildOwnAccount("verified", false),
      pathname: "/complete-profile",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "show" });
  });

  it("test_get_user_route_decision_sends_active_account_to_dashboard", () => {
    // Act: the profile is already complete.
    const userRouteDecision = getUserRouteDecision({
      status: "authenticated",
      hasBeenAuthenticated: true,
      ownAccount: buildOwnAccount("active", true),
      pathname: "/complete-profile",
    });

    // Assert
    expect(userRouteDecision).toEqual({
      kind: "redirect",
      path: "/dashboard",
    });
  });

  it("test_get_user_route_decision_shows_page_to_active_account", () => {
    // Act
    const userRouteDecision = getUserRouteDecision({
      status: "authenticated",
      hasBeenAuthenticated: true,
      ownAccount: buildOwnAccount("active", true),
      pathname: "/letters",
    });

    // Assert
    expect(userRouteDecision).toEqual({ kind: "show" });
  });
});
