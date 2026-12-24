/**
 * Turns the errors of the knowledge source requests into errors at the
 * fields of the forms (API_DESIGN §3.1, §5.3): the field errors of a
 * `422 validation_failed`, and the codes that belong to one field.
 */
import { ApiError } from "@/lib/api/client";

/** A field of one of the knowledge source forms. */
export type KnowledgeSourceFieldName =
  | "authorityId"
  | "title"
  | "sourceUrl"
  | "textContent"
  | "file";

/** One server error at one field. */
export type KnowledgeSourceFieldError = {
  /** The field in the form. */
  fieldName: KnowledgeSourceFieldName;
  /** The error code of the server. */
  code: string;
};

// The form field of each JSON pointer into the request body.
const fieldNamesByPointer: Readonly<Record<string, KnowledgeSourceFieldName>> =
  {
    "/authority_id": "authorityId",
    "/title": "title",
    "/source_url": "sourceUrl",
    "/text_content": "textContent",
    "/file": "file",
  };

// The form field of each error code that is always about one field.
const fieldNamesByErrorCode: Readonly<
  Record<string, KnowledgeSourceFieldName>
> = {
  authority_not_found: "authorityId",
  knowledge_source_url_exists: "sourceUrl",
  file_too_large: "file",
  unsupported_file_type: "file",
  invalid_pdf: "file",
  knowledge_source_pdf_too_long: "file",
};

/**
 * Give the field errors of a failed save.
 *
 * @param error - Any error, for example the `error` of a mutation.
 * @param shownFieldNames - The fields that the form shows now; an error at
 *   another field is no field error, so the form shows it as a general one.
 * @returns One item for each error at a shown field; an empty list for
 *   every other error.
 */
export function getKnowledgeSourceFieldErrors(
  error: unknown,
  shownFieldNames: readonly KnowledgeSourceFieldName[],
): KnowledgeSourceFieldError[] {
  if (!(error instanceof ApiError)) {
    return [];
  }

  // Codes and pointers come from the network, so only own keys count.
  const fieldErrors: KnowledgeSourceFieldError[] = [];
  if (Object.hasOwn(fieldNamesByErrorCode, error.code)) {
    fieldErrors.push({
      fieldName: fieldNamesByErrorCode[error.code],
      code: error.code,
    });
  } else if (error.code === "validation_failed") {
    for (const { pointer, code } of error.fieldErrors) {
      if (Object.hasOwn(fieldNamesByPointer, pointer)) {
        fieldErrors.push({ fieldName: fieldNamesByPointer[pointer], code });
      }
    }
  }
  return fieldErrors.filter(({ fieldName }) =>
    shownFieldNames.includes(fieldName),
  );
}
