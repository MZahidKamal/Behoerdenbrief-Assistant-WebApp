/**
 * Unit tests for the kind of a failed login (SCREENS S-03, SECURITY §4.1).
 */
import { describe, expect, it } from "vitest";

import {
  getLoginErrorKind,
  type LoginErrorKind,
} from "@/features/users/login-errors";

describe("getLoginErrorKind", () => {
  it.each<[number | undefined, LoginErrorKind]>([
    [400, "invalid_login"],
    [401, "invalid_login"],
    [422, "invalid_login"],
    [499, "invalid_login"],
    [429, "rate_limited"],
    [0, "network_error"],
    [399, "service_unavailable"],
    [500, "service_unavailable"],
    [503, "service_unavailable"],
    [undefined, "service_unavailable"],
  ])("test_get_login_error_kind_maps_each_status %s", (status, expectedKind) => {
    // Act
    const loginErrorKind = getLoginErrorKind(status);

    // Assert
    expect(loginErrorKind).toBe(expectedKind);
  });
});
