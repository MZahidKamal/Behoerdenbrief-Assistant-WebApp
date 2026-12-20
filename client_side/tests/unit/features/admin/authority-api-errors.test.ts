/**
 * Unit tests for the mapping of API errors to places of the authority form
 * (API_DESIGN §3.1, §5.2).
 */
import { describe, expect, it } from "vitest";

import { getAuthorityFieldErrors } from "@/features/admin/authority-api-errors";
import { ApiError, type ApiFieldError } from "@/lib/api/client";
import { buildApiError } from "@/tests/support/api-error";

/**
 * Build a `422 validation_failed` with the given field errors.
 *
 * @param fieldErrors - The `errors` list of the answer.
 * @returns The error.
 */
function buildValidationError(fieldErrors: ApiFieldError[]): ApiError {
  return new ApiError({
    status: 422,
    code: "validation_failed",
    title: "Request failed",
    detail: null,
    instance: "/api/v1/admin/authorities",
    fieldErrors,
  });
}

/**
 * Build one field error.
 *
 * @param pointer - The JSON pointer into the body.
 * @param code - The field error code.
 * @returns The field error.
 */
function buildFieldError(pointer: string, code: string): ApiFieldError {
  return { pointer, code, detail: "Invented detail." };
}

describe("getAuthorityFieldErrors", () => {
  it("test_field_errors_map_409_name_conflict_to_display_name", () => {
    expect(
      getAuthorityFieldErrors(buildApiError(409, "authority_name_exists"), 0),
    ).toEqual([{ fieldPath: "displayName", code: "authority_name_exists" }]);
  });

  it("test_field_errors_map_each_known_pointer_to_its_place", () => {
    expect(
      getAuthorityFieldErrors(
        buildValidationError([
          buildFieldError("/display_name", "too_long"),
          buildFieldError("/description", "too_long"),
          buildFieldError("/alternative_names", "invalid_format"),
          buildFieldError("/alternative_names/1", "too_short"),
        ]),
        2,
      ),
    ).toEqual([
      { fieldPath: "displayName", code: "too_long" },
      { fieldPath: "description", code: "too_long" },
      { fieldPath: "alternativeNames.root", code: "invalid_format" },
      { fieldPath: "alternativeNames.1.value", code: "too_short" },
    ]);
  });

  it("test_field_errors_send_a_row_that_does_not_exist_to_the_list", () => {
    expect(
      getAuthorityFieldErrors(
        buildValidationError([buildFieldError("/alternative_names/2", "too_long")]),
        2,
      ),
    ).toEqual([{ fieldPath: "alternativeNames.root", code: "too_long" }]);
  });

  it("test_field_errors_skip_an_unknown_pointer", () => {
    expect(
      getAuthorityFieldErrors(
        buildValidationError([
          buildFieldError("/is_active", "invalid_format"),
          buildFieldError("/constructor", "invalid_format"),
          buildFieldError("/alternative_names/x", "invalid_format"),
        ]),
        1,
      ),
    ).toEqual([]);
  });

  it("test_field_errors_are_empty_for_another_api_error", () => {
    expect(getAuthorityFieldErrors(buildApiError(500, "internal_error"), 0)).toEqual(
      [],
    );
  });

  it("test_field_errors_are_empty_when_error_is_not_an_api_error", () => {
    expect(getAuthorityFieldErrors(new TypeError("broken"), 0)).toEqual([]);
  });
});
