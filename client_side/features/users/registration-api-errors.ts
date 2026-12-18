/**
 * Turns an API error of `POST /api/v1/registrations` into errors at the
 * fields of the registration form (API_DESIGN §3.1, §4.2; UI_DESIGN §11).
 */
import type { RegistrationFieldName } from "@/features/users/registration-form-schema";
import { getFieldErrorsByPointer, type FormFieldError } from "@/lib/api";
import { ApiError } from "@/lib/api/client";

/** One server error at one field of the registration form. */
export type RegistrationFieldError = FormFieldError<RegistrationFieldName>;

// The form field of each JSON pointer into the request body.
const registrationFieldNamesByPointer: Record<string, RegistrationFieldName> = {
  "/email": "email",
  "/first_name": "firstName",
  "/last_name": "lastName",
  "/date_of_birth": "dateOfBirth",
  "/password": "password",
  "/disclaimer_accepted": "disclaimerAccepted",
  "/privacy_terms_accepted": "privacyTermsAccepted",
};

/**
 * Give the field errors of a failed registration.
 *
 * @param error - Any error, for example the `error` of the mutation.
 * @returns One item for each error at a known field; an empty list for
 *   every other error.
 */
export function getRegistrationFieldErrors(
  error: unknown,
): RegistrationFieldError[] {
  if (!(error instanceof ApiError)) {
    return [];
  }

  // A rejected password has no `errors` list; it belongs to the password.
  if (error.code === "password_rejected") {
    return [{ fieldName: "password", code: "password_rejected" }];
  }

  return getFieldErrorsByPointer(error, registrationFieldNamesByPointer);
}
