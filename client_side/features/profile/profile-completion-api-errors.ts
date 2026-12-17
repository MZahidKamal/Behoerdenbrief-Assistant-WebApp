/**
 * Turns an API error of `PATCH /api/v1/me` into errors at the fields of
 * the profile completion form (API_DESIGN §3.1, §4.3; UI_DESIGN §11).
 */
import {
  getOwnAccountChangeFieldErrors,
  type OwnAccountChangeFieldName,
} from "@/features/profile/own-account-change-api-errors";
import type { ProfileCompletionFieldName } from "@/features/profile/profile-completion-form-schema";

/** One server error at one field of the profile completion form. */
export type ProfileCompletionFieldError = {
  /** The form field the error belongs to. */
  fieldName: ProfileCompletionFieldName;
  /** The field error code, for example `invalid_format`. */
  code: string;
};

// The fields of the profile completion form. The form sends only the
// address, so an error at another field of the own account is skipped.
const profileCompletionFieldNames: ReadonlySet<OwnAccountChangeFieldName> =
  new Set(["addressLine", "postalCode", "city"]);

/** Check that a field of the own account is in the completion form. */
function isProfileCompletionFieldName(
  fieldName: OwnAccountChangeFieldName,
): fieldName is ProfileCompletionFieldName {
  return profileCompletionFieldNames.has(fieldName);
}

/**
 * Give the field errors of a failed profile completion.
 *
 * @param error - Any error, for example the `error` of the mutation.
 * @returns One item for each error at an address field; an empty list for
 *   every other error.
 */
export function getProfileCompletionFieldErrors(
  error: unknown,
): ProfileCompletionFieldError[] {
  return getOwnAccountChangeFieldErrors(error).flatMap(({ fieldName, code }) =>
    isProfileCompletionFieldName(fieldName) ? [{ fieldName, code }] : [],
  );
}
