/**
 * Unit tests for the step from a registration API error to errors at the
 * form fields (API_DESIGN §3.1, §4.2; UI_DESIGN §11).
 */
import { describe, expect, it } from "vitest";

import { getRegistrationFieldErrors } from "@/features/users/registration-api-errors";
import type { RegistrationFieldName } from "@/features/users/registration-form-schema";
import { ApiError, type ApiFieldError } from "@/lib/api/client";

/**
 * Build an ApiError of the registration endpoint.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list; empty by default.
 * @returns The error.
 */
function buildRegistrationApiError(
  status: number,
  code: string,
  fieldErrors: ApiFieldError[] = [],
): ApiError {
  return new ApiError({
    status,
    code,
    title: "Registration failed",
    detail: null,
    instance: "/api/v1/registrations",
    fieldErrors,
  });
}

describe("getRegistrationFieldErrors", () => {
  it.each<[string, RegistrationFieldName]>([
    ["/email", "email"],
    ["/first_name", "firstName"],
    ["/last_name", "lastName"],
    ["/date_of_birth", "dateOfBirth"],
    ["/password", "password"],
    ["/disclaimer_accepted", "disclaimerAccepted"],
    ["/privacy_terms_accepted", "privacyTermsAccepted"],
  ])(
    "test_get_registration_field_errors_maps_pointer_%s_when_field_is_known",
    (pointer, fieldName) => {
      // Arrange
      const apiError = buildRegistrationApiError(422, "validation_failed", [
        { pointer, code: "invalid_format", detail: "Invalid." },
      ]);

      // Act
      const fieldErrors = getRegistrationFieldErrors(apiError);

      // Assert
      expect(fieldErrors).toEqual([{ fieldName, code: "invalid_format" }]);
    },
  );

  it("test_get_registration_field_errors_skips_error_when_pointer_is_unknown", () => {
    // Arrange: one unknown pointer and one known pointer.
    const apiError = buildRegistrationApiError(422, "validation_failed", [
      { pointer: "/nickname", code: "invalid_format", detail: "Unknown." },
      { pointer: "/email", code: "too_long", detail: "Too long." },
    ]);

    // Act
    const fieldErrors = getRegistrationFieldErrors(apiError);

    // Assert
    expect(fieldErrors).toEqual([{ fieldName: "email", code: "too_long" }]);
  });

  it("test_get_registration_field_errors_marks_password_when_it_is_rejected", () => {
    // Arrange
    const apiError = buildRegistrationApiError(422, "password_rejected");

    // Act
    const fieldErrors = getRegistrationFieldErrors(apiError);

    // Assert
    expect(fieldErrors).toEqual([
      { fieldName: "password", code: "password_rejected" },
    ]);
  });

  it("test_get_registration_field_errors_returns_empty_list_when_code_is_other", () => {
    // Arrange: a 409 answer with a field error list that must be ignored.
    const apiError = buildRegistrationApiError(
      409,
      "possible_existing_account",
      [{ pointer: "/email", code: "invalid_format", detail: "Ignored." }],
    );

    // Act
    const fieldErrors = getRegistrationFieldErrors(apiError);

    // Assert
    expect(fieldErrors).toEqual([]);
  });

  it("test_get_registration_field_errors_returns_empty_list_when_error_is_plain", () => {
    // Arrange: an error that is not an ApiError.
    const plainError = new Error("Not an API error.");

    // Act
    const fieldErrors = getRegistrationFieldErrors(plainError);

    // Assert
    expect(fieldErrors).toEqual([]);
  });
});
