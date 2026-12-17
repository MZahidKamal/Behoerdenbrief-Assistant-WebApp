/**
 * Unit tests for the field errors of `PATCH /api/v1/me` in the profile
 * completion form (API_DESIGN §3.1, §4.3).
 */
import { describe, expect, it } from "vitest";

import { getProfileCompletionFieldErrors } from "@/features/profile/profile-completion-api-errors";
import { ApiError, type ApiFieldError } from "@/lib/api/client";

/**
 * Build an ApiError of `PATCH /api/v1/me`.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildProfileApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[] = [],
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
 * Build one field error with an invented developer text.
 *
 * @param pointer - The JSON pointer into the request body.
 * @param code - The field error code.
 * @returns The field error.
 */
function buildFieldError(pointer: string, code: string): ApiFieldError {
  return { pointer, code, detail: "Invented detail." };
}

describe("getProfileCompletionFieldErrors", () => {
  it.each([
    ["address_line", "addressLine"],
    ["postal_code", "postalCode"],
    ["city", "city"],
  ] as const)(
    "test_profile_completion_field_errors_map_pointer_%s",
    (apiFieldName, fieldName) => {
      // Arrange
      const error = buildProfileApiError(422, "validation_failed", [
        buildFieldError(`/${apiFieldName}`, "too_long"),
      ]);

      // Act
      const fieldErrors = getProfileCompletionFieldErrors(error);

      // Assert
      expect(fieldErrors).toEqual([{ fieldName, code: "too_long" }]);
    },
  );

  it("test_profile_completion_field_errors_skip_unknown_pointer", () => {
    // Arrange
    const error = buildProfileApiError(422, "validation_failed", [
      buildFieldError("/first_name", "invalid_format"),
      buildFieldError("/city", "required"),
    ]);

    // Act
    const fieldErrors = getProfileCompletionFieldErrors(error);

    // Assert
    expect(fieldErrors).toEqual([{ fieldName: "city", code: "required" }]);
  });

  it("test_profile_completion_field_errors_skip_inherited_pointer", () => {
    // Arrange: a pointer that names a built-in property of every object.
    const error = buildProfileApiError(422, "validation_failed", [
      buildFieldError("__proto__", "invalid_format"),
    ]);

    // Act
    const fieldErrors = getProfileCompletionFieldErrors(error);

    // Assert
    expect(fieldErrors).toEqual([]);
  });

  it("test_profile_completion_field_errors_empty_for_other_api_error", () => {
    // Arrange: a field error list on another code is not used.
    const error = buildProfileApiError(409, "possible_existing_account", [
      buildFieldError("/city", "required"),
    ]);

    // Act
    const fieldErrors = getProfileCompletionFieldErrors(error);

    // Assert
    expect(fieldErrors).toEqual([]);
  });

  it("test_profile_completion_field_errors_empty_for_non_api_error", () => {
    // Act
    const fieldErrors = getProfileCompletionFieldErrors(new Error("Invented"));

    // Assert
    expect(fieldErrors).toEqual([]);
  });
});
