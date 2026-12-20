/**
 * Turns the errors of `POST` and `PATCH /api/v1/admin/authorities` into
 * errors at the fields of the authority form (API_DESIGN §3.1, §5.2): the
 * field errors of a `422 validation_failed`, and `409 authority_name_exists`
 * at the name field.
 */
import { ApiError } from "@/lib/api/client";

/** The place of a form error: a field, a row of the other names, or the list. */
export type AuthorityFieldPath =
  | "displayName"
  | "description"
  | "alternativeNames.root"
  | `alternativeNames.${number}.value`;

/** One server error at one place of the authority form. */
export type AuthorityFieldError = {
  /** The place in the form. */
  fieldPath: AuthorityFieldPath;
  /** A field error code, or `authority_name_exists`. */
  code: string;
};

/** The error code of a name that another authority has (API_DESIGN §5.2). */
export const AUTHORITY_NAME_EXISTS_CODE = "authority_name_exists";

// The form field of each JSON pointer into the request body.
const fieldPathsByPointer: Readonly<Record<string, AuthorityFieldPath>> = {
  "/display_name": "displayName",
  "/description": "description",
  "/alternative_names": "alternativeNames.root",
};

// The pointer of one other name, for example `/alternative_names/2`.
const alternativeNamePointerPattern = /^\/alternative_names\/([0-9]+)$/;

/**
 * Give the form places of a failed save.
 *
 * @param error - Any error, for example the `error` of a mutation.
 * @param alternativeNameRowCount - How many other names the form shows; an
 *   error for a row that does not exist goes to the whole list.
 * @returns One item for each error at a known place; an empty list for
 *   every other error.
 */
export function getAuthorityFieldErrors(
  error: unknown,
  alternativeNameRowCount: number,
): AuthorityFieldError[] {
  if (!(error instanceof ApiError)) {
    return [];
  }
  if (error.code === AUTHORITY_NAME_EXISTS_CODE) {
    return [{ fieldPath: "displayName", code: AUTHORITY_NAME_EXISTS_CODE }];
  }
  if (error.code !== "validation_failed") {
    return [];
  }

  // The pointer comes from the network, so only own keys of the map count;
  // an unknown pointer is skipped.
  return error.fieldErrors.flatMap(({ pointer, code }) => {
    if (Object.hasOwn(fieldPathsByPointer, pointer)) {
      return [{ fieldPath: fieldPathsByPointer[pointer], code }];
    }
    const rowMatch = alternativeNamePointerPattern.exec(pointer);
    if (rowMatch === null) {
      return [];
    }
    const rowIndex = Number(rowMatch[1]);
    return [
      {
        fieldPath:
          rowIndex < alternativeNameRowCount
            ? (`alternativeNames.${rowIndex}.value` as const)
            : ("alternativeNames.root" as const),
        code,
      },
    ];
  });
}
