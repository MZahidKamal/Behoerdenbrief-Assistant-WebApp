/**
 * Unit tests for `getFieldErrorsByPointer` (API_DESIGN §3.1; UI_DESIGN
 * §11): known pointers become form fields; unknown and inherited
 * pointers, and errors that are not `validation_failed`, give nothing.
 */
import { describe, expect, it } from "vitest";

import { ApiError, type ApiFieldError } from "@/lib/api/client";
import { getFieldErrorsByPointer } from "@/lib/api/field-errors";

// The form field of each pointer, as a form passes it.
const fieldNamesByPointer = {
  "/city": "city",
  "/postal_code": "postalCode",
} as const;

/**
 * Build an ApiError with field errors.
 *
 * @param status - The HTTP status.
 * @param code - The error code.
 * @param fieldErrors - The `errors` list.
 * @returns The error.
 */
function buildApiError(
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

describe("getFieldErrorsByPointer", () => {
  it("test_get_field_errors_by_pointer_maps_known_pointers", () => {
    // Arrange
    const error = buildApiError(422, "validation_failed", [
      { pointer: "/city", code: "too_long", detail: "Too long." },
      { pointer: "/postal_code", code: "required", detail: "Missing." },
    ]);

    // Act and Assert
    expect(getFieldErrorsByPointer(error, fieldNamesByPointer)).toEqual([
      { fieldName: "city", code: "too_long" },
      { fieldName: "postalCode", code: "required" },
    ]);
  });

  it("test_get_field_errors_by_pointer_skips_unknown_and_inherited_pointers", () => {
    // Arrange: "constructor" is inherited by every object, so only an own
    // key may count.
    const error = buildApiError(422, "validation_failed", [
      { pointer: "/unknown", code: "too_long", detail: "Too long." },
      { pointer: "constructor", code: "required", detail: "Missing." },
      { pointer: "/city", code: "too_long", detail: "Too long." },
    ]);

    // Act and Assert
    expect(getFieldErrorsByPointer(error, fieldNamesByPointer)).toEqual([
      { fieldName: "city", code: "too_long" },
    ]);
  });

  it("test_get_field_errors_by_pointer_gives_empty_list_for_other_errors", () => {
    // Arrange: a 409 with a field error item is still not a field error.
    const conflictError = buildApiError(409, "possible_existing_account", [
      { pointer: "/city", code: "too_long", detail: "Too long." },
    ]);

    // Act and Assert
    expect(getFieldErrorsByPointer(conflictError, fieldNamesByPointer)).toEqual(
      [],
    );
    expect(
      getFieldErrorsByPointer(new Error("Not an API error"), fieldNamesByPointer),
    ).toEqual([]);
  });
});
