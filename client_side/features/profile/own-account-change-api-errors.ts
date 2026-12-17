/**
 * Turns an API error of `PATCH /api/v1/me` into errors at the fields of a
 * form that changes the own account (API_DESIGN §3.1, §4.3; UI_DESIGN §11).
 */
import { ApiError } from "@/lib/api/client";

/** One field that `PATCH /api/v1/me` can change, as the forms name it. */
export type OwnAccountChangeFieldName =
  | "firstName"
  | "lastName"
  | "dateOfBirth"
  | "addressLine"
  | "postalCode"
  | "city";

/** One server error at one field of the own account. */
export type OwnAccountChangeFieldError = {
  /** The form field the error belongs to. */
  fieldName: OwnAccountChangeFieldName;
  /** The field error code, for example `invalid_format`. */
  code: string;
};

// The form field of each JSON pointer into the request body.
const ownAccountChangeFieldNamesByPointer: Record<
  string,
  OwnAccountChangeFieldName
> = {
  "/first_name": "firstName",
  "/last_name": "lastName",
  "/date_of_birth": "dateOfBirth",
  "/address_line": "addressLine",
  "/postal_code": "postalCode",
  "/city": "city",
};

/**
 * Give the field errors of a failed change of the own account.
 *
 * @param error - Any error, for example the `error` of the mutation.
 * @returns One item for each error at a known field; an empty list for
 *   every other error.
 */
export function getOwnAccountChangeFieldErrors(
  error: unknown,
): OwnAccountChangeFieldError[] {
  if (!(error instanceof ApiError) || error.code !== "validation_failed") {
    return [];
  }

  // The pointer comes from the network, so only own keys of the map
  // count; an unknown pointer is skipped.
  return error.fieldErrors.flatMap((fieldError) =>
    Object.hasOwn(ownAccountChangeFieldNamesByPointer, fieldError.pointer)
      ? [
          {
            fieldName: ownAccountChangeFieldNamesByPointer[fieldError.pointer],
            code: fieldError.code,
          },
        ]
      : [],
  );
}
