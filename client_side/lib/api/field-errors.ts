/**
 * Turns the field errors of a `422 validation_failed` into errors at the
 * fields of a form (API_DESIGN §3.1; UI_DESIGN §11).
 */
import { ApiError } from "@/lib/api/client";

/** One server error at one field of a form. */
export type FormFieldError<FieldName extends string> = {
  /** The form field the error belongs to. */
  fieldName: FieldName;
  /** The field error code, for example `too_long`. */
  code: string;
};

/**
 * Give the field errors of a failed request for the fields of one form.
 *
 * @param error - Any error, for example the `error` of a mutation.
 * @param fieldNamesByPointer - The form field of each JSON pointer into
 *   the request body, for example `"/city": "city"`.
 * @returns One item for each error at a known field; an empty list for
 *   every other error.
 */
export function getFieldErrorsByPointer<FieldName extends string>(
  error: unknown,
  fieldNamesByPointer: Readonly<Record<string, FieldName>>,
): Array<FormFieldError<FieldName>> {
  if (!(error instanceof ApiError) || error.code !== "validation_failed") {
    return [];
  }

  // The pointer comes from the network, so only own keys of the map
  // count; an unknown pointer is skipped.
  return error.fieldErrors.flatMap((fieldError) =>
    Object.hasOwn(fieldNamesByPointer, fieldError.pointer)
      ? [
          {
            fieldName: fieldNamesByPointer[fieldError.pointer],
            code: fieldError.code,
          },
        ]
      : [],
  );
}
