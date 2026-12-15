/**
 * Unit tests for the page after the login and the check of the `next`
 * path (SCREENS S-03, §1.1).
 */
import { describe, expect, it } from "vitest";

import {
  getPathAfterLogin,
  getSafeNextPath,
  type OwnAccount,
} from "@/features/users/login-redirect";

// The origin of the page in these tests.
const currentOrigin = "https://app.example";

/**
 * Build an own account with invented data.
 *
 * @param accountStatus - The account status.
 * @param isProfileComplete - Whether the profile is complete.
 * @returns The account as `GET /api/v1/me` gives it.
 */
function buildOwnAccount(
  accountStatus: OwnAccount["account_status"],
  isProfileComplete: boolean,
): OwnAccount {
  return {
    id: "6b0d2f9e-1c55-4a8e-9a43-0e2b7a1d5c10",
    customer_number: "C-000123",
    email: "rahim@example.com",
    first_name: "Rahim",
    last_name: "Uddin",
    date_of_birth: "1990-05-14",
    address: null,
    account_status: accountStatus,
    role: "user",
    is_profile_complete: isProfileComplete,
    notification_settings: {
      reminder_email_enabled: true,
      reminder_push_enabled: false,
      reminder_days_before_deadline: [7, 3, 1],
    },
    created_at: "2026-11-19T21:43:00Z",
  };
}

describe("getSafeNextPath", () => {
  it("test_get_safe_next_path_keeps_same_origin_path_query_and_hash", () => {
    // Act
    const safeNextPath = getSafeNextPath("/letters?page=2#top", currentOrigin);

    // Assert
    expect(safeNextPath).toBe("/letters?page=2#top");
  });

  it("test_get_safe_next_path_rejects_absolute_url_of_same_origin", () => {
    // Act
    const safeNextPath = getSafeNextPath(
      "https://app.example/letters",
      currentOrigin,
    );

    // Assert
    expect(safeNextPath).toBeNull();
  });

  it("test_get_safe_next_path_rejects_protocol_relative_path", () => {
    // Act
    const safeNextPath = getSafeNextPath("//app.example/letters", currentOrigin);

    // Assert
    expect(safeNextPath).toBeNull();
  });

  it("test_get_safe_next_path_rejects_backslash_after_first_slash", () => {
    // Act
    const safeNextPath = getSafeNextPath("/\\app.example/letters", currentOrigin);

    // Assert
    expect(safeNextPath).toBeNull();
  });

  it("test_get_safe_next_path_rejects_path_that_leaves_the_origin", () => {
    // Arrange: the URL parser drops the tab, so "/<tab>/evil" is "//evil".
    const nextValue = "/\t/evil.example/x";

    // Act
    const safeNextPath = getSafeNextPath(nextValue, currentOrigin);

    // Assert
    expect(safeNextPath).toBeNull();
  });

  it("test_get_safe_next_path_rejects_javascript_url", () => {
    // Act
    const safeNextPath = getSafeNextPath("javascript:alert(1)", currentOrigin);

    // Assert
    expect(safeNextPath).toBeNull();
  });

  it.each(["/login", "/login?next=%2Fletters"])(
    "test_get_safe_next_path_rejects_login_page_itself %s",
    (nextValue) => {
      // Act
      const safeNextPath = getSafeNextPath(nextValue, currentOrigin);

      // Assert
      expect(safeNextPath).toBeNull();
    },
  );

  it("test_get_safe_next_path_returns_null_for_missing_value", () => {
    // Act
    const safeNextPath = getSafeNextPath(null, currentOrigin);

    // Assert
    expect(safeNextPath).toBeNull();
  });
});

describe("getPathAfterLogin", () => {
  it("test_get_path_after_login_prefers_profile_completion", () => {
    // Arrange
    const ownAccount = buildOwnAccount("verified", false);

    // Act
    const pathAfterLogin = getPathAfterLogin(ownAccount, "/letters");

    // Assert
    expect(pathAfterLogin).toBe("/complete-profile");
  });

  it("test_get_path_after_login_uses_next_path_or_dashboard", () => {
    // Arrange
    const ownAccount = buildOwnAccount("active", true);

    // Act
    const pathWithNext = getPathAfterLogin(ownAccount, "/letters");
    const pathWithoutNext = getPathAfterLogin(ownAccount, null);

    // Assert
    expect(pathWithNext).toBe("/letters");
    expect(pathWithoutNext).toBe("/dashboard");
  });
});
