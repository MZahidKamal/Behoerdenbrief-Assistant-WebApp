/**
 * Unit tests for the session-end helpers (SECURITY §4.2, SCREENS §2.3,
 * MEMORY D-234).
 */
import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/client";
import {
  buildLoginPathAfterSessionEnd,
  buildLoginPathForProtectedPage,
  isEndedSessionError,
  isSecondFactorMissingError,
  buildLoginPathAfterPasswordChange,
  rememberAccountDeletedLogout,
  rememberDeliberateLogout,
  rememberPasswordChangedLogout,
  takeAccountDeletedLogout,
  takeDeliberateLogout,
  takePasswordChangedLogout,
} from "@/lib/session-end";

/**
 * Build an ApiError with the given status and code.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param instance - The path of the failed request, or null for none.
 * @returns The error.
 */
function buildApiError(
  status: number,
  code: string,
  instance: string | null = "/api/v1/me",
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance,
    fieldErrors: [],
  });
}

describe("isSecondFactorMissingError", () => {
  it.each([
    ["a_user_endpoint", "mfa_required", "/api/v1/me", true],
    ["no_path", "mfa_required", null, true],
    ["an_admin_endpoint", "mfa_required", "/api/v1/admin/authorities", false],
    ["another_code", "forbidden", "/api/v1/me", false],
  ])(
    "test_is_second_factor_missing_error_for_%s",
    (_caseName, code, instance, expectedResult) => {
      // Act
      const isMissing = isSecondFactorMissingError(
        buildApiError(403, code, instance),
      );

      // Assert
      expect(isMissing).toBe(expectedResult);
    },
  );
});

describe("isEndedSessionError", () => {
  it("test_is_ended_session_error_returns_true_when_api_error_has_status_401", () => {
    // Act
    const isEnded = isEndedSessionError(buildApiError(401, "session_expired"));

    // Assert
    expect(isEnded).toBe(true);
  });

  it("test_is_ended_session_error_returns_false_when_api_error_has_status_403", () => {
    // Act
    const isEnded = isEndedSessionError(buildApiError(403, "forbidden"));

    // Assert
    expect(isEnded).toBe(false);
  });

  it("test_is_ended_session_error_returns_false_when_error_is_not_api_error", () => {
    // Arrange: a plain object and an Error that only look like a 401.
    const lookalikeObject = { status: 401, code: "session_expired" };
    const lookalikeError = Object.assign(new Error("401"), { status: 401 });

    // Act and Assert
    expect(isEndedSessionError(lookalikeObject)).toBe(false);
    expect(isEndedSessionError(lookalikeError)).toBe(false);
  });
});

describe("buildLoginPathAfterSessionEnd", () => {
  it("test_build_login_path_keeps_path_query_and_hash_as_encoded_next_value", () => {
    // Arrange
    const currentLocation = {
      pathname: "/letters/abc",
      search: "?page=2&sort=new",
      hash: "#top",
    };

    // Act
    const loginPathAfterSessionEnd =
      buildLoginPathAfterSessionEnd(currentLocation);

    // Assert
    expect(loginPathAfterSessionEnd).toBe(
      "/login?next=%2Fletters%2Fabc%3Fpage%3D2%26sort%3Dnew%23top" +
        "&reason=session_ended",
    );
  });
});

describe("rememberDeliberateLogout and takeDeliberateLogout", () => {
  it("test_take_deliberate_logout_returns_true_once_after_it_was_remembered", () => {
    // Arrange
    const markBeforeLogout = takeDeliberateLogout();
    rememberDeliberateLogout();

    // Act
    const firstMark = takeDeliberateLogout();
    const secondMark = takeDeliberateLogout();

    // Assert
    expect(markBeforeLogout).toBe(false);
    expect(firstMark).toBe(true);
    expect(secondMark).toBe(false);
  });
});

describe("buildLoginPathAfterPasswordChange", () => {
  it("test_build_login_path_after_password_change_sets_reason_password_changed", () => {
    // Act
    const loginPathAfterPasswordChange = buildLoginPathAfterPasswordChange();

    // Assert: no `next` path, only the reason.
    expect(loginPathAfterPasswordChange).toBe(
      "/login?reason=password_changed",
    );
  });
});

describe("rememberPasswordChangedLogout and takePasswordChangedLogout", () => {
  it("test_take_password_changed_logout_returns_true_once_then_false", () => {
    // Arrange
    const markBeforeLogout = takePasswordChangedLogout();
    rememberPasswordChangedLogout();

    // Act
    const firstMark = takePasswordChangedLogout();
    const secondMark = takePasswordChangedLogout();

    // Assert
    expect(markBeforeLogout).toBe(false);
    expect(firstMark).toBe(true);
    expect(secondMark).toBe(false);
  });
});

describe("buildLoginPathForProtectedPage", () => {
  it("test_build_login_path_for_protected_page_keeps_path_query_and_hash", () => {
    // Arrange
    const currentLocation = {
      pathname: "/letters/abc",
      search: "?page=2&sort=new",
      hash: "#top",
    };

    // Act
    const loginPathForProtectedPage =
      buildLoginPathForProtectedPage(currentLocation);

    // Assert: only `next`, no `reason`, because no session ended.
    expect(loginPathForProtectedPage).toBe(
      "/login?next=%2Fletters%2Fabc%3Fpage%3D2%26sort%3Dnew%23top",
    );
  });
});

describe("rememberAccountDeletedLogout and takeAccountDeletedLogout", () => {
  it("test_take_account_deleted_logout_is_true_once_after_remember", () => {
    // Arrange
    const markBeforeLogout = takeAccountDeletedLogout();
    rememberAccountDeletedLogout();

    // Act
    const firstMark = takeAccountDeletedLogout();
    const secondMark = takeAccountDeletedLogout();

    // Assert
    expect(markBeforeLogout).toBe(false);
    expect(firstMark).toBe(true);
    expect(secondMark).toBe(false);
  });
});
