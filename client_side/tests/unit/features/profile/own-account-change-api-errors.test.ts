/**
 * Unit tests for the field errors of `PATCH /api/v1/me` (API_DESIGN §3.1,
 * §4.3): each JSON pointer of the six fields maps to its form field.
 */
import { describe, expect, it } from "vitest";

import { getOwnAccountChangeFieldErrors } from "@/features/profile/own-account-change-api-errors";
import { ApiError, type ApiFieldError } from "@/lib/api/client";

/**
 * Build an ApiError of `PATCH /api/v1/me`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list.
 * @returns The error.
 */
function buildOwnAccountApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[],
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Request failed",
    detail: null,
    instance: "/api/v1/me",
    fieldErrors,
  });
}

/**
 * Build one field error with an invented detail.
 *
 * @param pointer - The JSON pointer into the request body.
 * @param code - The field error code.
 * @returns The field error.
 */
function buildFieldError(pointer: string, code: string): ApiFieldError {
  return { pointer, code, detail: "Invented detail." };
}

describe("getOwnAccountChangeFieldErrors", () => {
  it.each([
    ["first_name", "firstName"],
    ["last_name", "lastName"],
    ["date_of_birth", "dateOfBirth"],
    ["address_line", "addressLine"],
    ["postal_code", "postalCode"],
    ["city", "city"],
  ] as const)(
    "test_own_account_change_field_errors_map_pointer_%s",
    (apiFieldName, fieldName) => {
      // Arrange
      const error = buildOwnAccountApiError(422, "validation_failed", [
        buildFieldError(`/${apiFieldName}`, "too_long"),
      ]);

      // Act
      const fieldErrors = getOwnAccountChangeFieldErrors(error);

      // Assert
      expect(fieldErrors).toEqual([{ fieldName, code: "too_long" }]);
    },
  );

  it("test_own_account_change_field_errors_skip_unknown_pointer", () => {
    // Arrange
    const error = buildOwnAccountApiError(422, "validation_failed", [
      buildFieldError("/email", "invalid_format"),
      buildFieldError("/city", "required"),
    ]);

    // Act
    const fieldErrors = getOwnAccountChangeFieldErrors(error);

    // Assert
    expect(fieldErrors).toEqual([{ fieldName: "city", code: "required" }]);
  });

  it("test_own_account_change_field_errors_skip_inherited_pointer", () => {
    // Arrange: a pointer that names a built-in property of every object.
    const error = buildOwnAccountApiError(422, "validation_failed", [
      buildFieldError("__proto__", "invalid_format"),
    ]);

    // Act
    const fieldErrors = getOwnAccountChangeFieldErrors(error);

    // Assert
    expect(fieldErrors).toEqual([]);
  });

  it("test_own_account_change_field_errors_empty_for_other_api_error", () => {
    // Arrange: a 409 has no field errors of its own.
    const error = buildOwnAccountApiError(409, "possible_existing_account", [
      buildFieldError("/first_name", "invalid_format"),
    ]);

    // Act
    const fieldErrors = getOwnAccountChangeFieldErrors(error);

    // Assert
    expect(fieldErrors).toEqual([]);
  });

  it("test_own_account_change_field_errors_empty_for_non_api_error", () => {
    // Act
    const fieldErrors = getOwnAccountChangeFieldErrors(new Error("Invented."));

    // Assert
    expect(fieldErrors).toEqual([]);
  });
});
