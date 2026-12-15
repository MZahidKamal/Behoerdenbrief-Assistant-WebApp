/**
 * Turns an API error of `POST /api/v1/registrations/verify` into errors
 * at the fields of the verification code form (API_DESIGN §3.1, §4.2;
 * UI_DESIGN §11).
 */
import type { VerificationCodeFieldName } from "@/features/users/verification-code-form-schema";
import { ApiError } from "@/lib/api/client";

/** One server error at one field of the verification code form. */
export type VerificationFieldError = {
  /** The form field the error belongs to. */
  fieldName: VerificationCodeFieldName;
  /** The field error code, for example `six_digits_required`. */
  code: string;
};

// The form field of each JSON pointer into the request body.
const verificationFieldNamesByPointer: Record<
  string,
  VerificationCodeFieldName
> = {
  "/email": "email",
  "/code": "code",
};

/**
 * Give the field errors of a failed code check.
 *
 * @param error - Any error, for example the `error` of the mutation.
 * @returns One item for each error at a known field; an empty list for
 *   every other error.
 */
export function getVerificationFieldErrors(
  error: unknown,
): VerificationFieldError[] {
  if (!(error instanceof ApiError)) {
    return [];
  }

  if (error.code !== "validation_failed") {
    return [];
  }

  // The pointer comes from the network, so only own keys of the map
  // count; an unknown pointer is skipped. A format error at the code
  // gets the "6 digits" text (SCREENS S-05).
  return error.fieldErrors.flatMap((fieldError) => {
    if (!Object.hasOwn(verificationFieldNamesByPointer, fieldError.pointer)) {
      return [];
    }
    const fieldName = verificationFieldNamesByPointer[fieldError.pointer];
    const isCodeFormatError =
      fieldName === "code" && fieldError.code === "invalid_format";
    return [
      {
        fieldName,
        code: isCodeFormatError ? "six_digits_required" : fieldError.code,
      },
    ];
  });
}
