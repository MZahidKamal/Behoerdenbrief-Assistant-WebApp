/**
 * Turns an API error of `PATCH /api/v1/me` into errors at the fields of
 * the profile completion form (API_DESIGN §3.1, §4.3; UI_DESIGN §11).
 */
import type { ProfileCompletionFieldName } from "@/features/profile/profile-completion-form-schema";
import { ApiError } from "@/lib/api/client";

/** One server error at one field of the profile completion form. */
export type ProfileCompletionFieldError = {
  /** The form field the error belongs to. */
  fieldName: ProfileCompletionFieldName;
  /** The field error code, for example `invalid_format`. */
  code: string;
};

// The form field of each JSON pointer into the request body.
const profileCompletionFieldNamesByPointer: Record<
  string,
  ProfileCompletionFieldName
> = {
  "/address_line": "addressLine",
  "/postal_code": "postalCode",
  "/city": "city",
};

/**
 * Give the field errors of a failed profile completion.
 *
 * @param error - Any error, for example the `error` of the mutation.
 * @returns One item for each error at a known field; an empty list for
 *   every other error.
 */
export function getProfileCompletionFieldErrors(
  error: unknown,
): ProfileCompletionFieldError[] {
  if (!(error instanceof ApiError) || error.code !== "validation_failed") {
    return [];
  }

  // The pointer comes from the network, so only own keys of the map
  // count; an unknown pointer is skipped.
  return error.fieldErrors.flatMap((fieldError) =>
    Object.hasOwn(profileCompletionFieldNamesByPointer, fieldError.pointer)
      ? [
          {
            fieldName: profileCompletionFieldNamesByPointer[fieldError.pointer],
            code: fieldError.code,
          },
        ]
      : [],
  );
}
