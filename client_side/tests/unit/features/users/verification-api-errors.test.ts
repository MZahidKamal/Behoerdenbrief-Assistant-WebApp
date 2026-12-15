/**
 * Unit tests for the field errors of a failed code check (API_DESIGN
 * §3.1, §4.2; SCREENS S-05).
 */
import { describe, expect, it } from "vitest";

import { getVerificationFieldErrors } from "@/features/users/verification-api-errors";
import { ApiError, type ApiFieldError } from "@/lib/api/client";

/**
 * Build an ApiError of the code check endpoint.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildVerificationApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[] = [],
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Verification failed",
    detail: null,
    instance: "/api/v1/registrations/verify",
    fieldErrors,
  });
}

describe("getVerificationFieldErrors", () => {
  it("test_get_verification_field_errors_maps_code_and_email_pointers", () => {
    // Arrange
    const apiError = buildVerificationApiError(422, "validation_failed", [
      { pointer: "/email", code: "invalid_format", detail: "Wrong format." },
      { pointer: "/code", code: "invalid_format", detail: "Wrong format." },
      { pointer: "/code", code: "required", detail: "Missing." },
    ]);

    // Act
    const fieldErrors = getVerificationFieldErrors(apiError);

    // Assert
    expect(fieldErrors).toEqual([
      { fieldName: "email", code: "invalid_format" },
      { fieldName: "code", code: "six_digits_required" },
      { fieldName: "code", code: "required" },
    ]);
  });

  it("test_get_verification_field_errors_returns_empty_when_not_validation", () => {
    // Arrange
    const apiError = buildVerificationApiError(400, "invalid_verification_code", [
      { pointer: "/code", code: "invalid_format", detail: "Wrong format." },
    ]);

    // Act
    const fieldErrors = getVerificationFieldErrors(apiError);

    // Assert
    expect(fieldErrors).toEqual([]);
  });

  it("test_get_verification_field_errors_skips_unknown_pointer", () => {
    // Arrange
    const apiError = buildVerificationApiError(422, "validation_failed", [
      { pointer: "/constructor", code: "invalid_format", detail: "Unknown." },
      { pointer: "/code", code: "invalid_format", detail: "Wrong format." },
    ]);

    // Act
    const fieldErrors = getVerificationFieldErrors(apiError);

    // Assert
    expect(fieldErrors).toEqual([
      { fieldName: "code", code: "six_digits_required" },
    ]);
  });

  it("test_get_verification_field_errors_returns_empty_when_not_api_error", () => {
    // Act
    const fieldErrors = getVerificationFieldErrors(new Error("bug"));

    // Assert
    expect(fieldErrors).toEqual([]);
  });
});
