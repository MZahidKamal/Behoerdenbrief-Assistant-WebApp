/**
 * Zod schema of the verification code form (SCREENS S-05, API_DESIGN
 * §4.2). The email field is checked only when no email is remembered;
 * the server checks every field again and stays the final check.
 */
import { z } from "zod";

import { emailSchema } from "@/features/users/registration-form-schema";
import type { components } from "@/lib/api/schema";

/** The request body of `POST /api/v1/registrations/verify` (generated type). */
export type RegistrationVerificationRequest =
  components["schemas"]["RegistrationVerificationRequest"];

/** The request body of `POST /api/v1/registrations/verification-code`. */
export type VerificationCodeResendRequest =
  components["schemas"]["VerificationCodeResendRequest"];

/** The code from the email: exactly 6 ASCII digits. */
export const VERIFICATION_CODE_PATTERN = /^[0-9]{6}$/;

/**
 * Build the schema of the verification code form.
 *
 * @param isEmailNeeded - True when no email is remembered, so the form
 *   shows an email field.
 * @returns The Zod schema; the email is not checked when it is not needed.
 */
export function createVerificationCodeFormSchema(isEmailNeeded: boolean) {
  return z.object({
    // The email field exists only when no email is remembered.
    email: isEmailNeeded ? emailSchema : z.string(),
    // The code: trimmed, then exactly 6 ASCII digits.
    code: z
      .string()
      .trim()
      .regex(VERIFICATION_CODE_PATTERN, "six_digits_required"),
  });
}

/** The schema type of the verification code form. */
export type VerificationCodeFormSchema = ReturnType<
  typeof createVerificationCodeFormSchema
>;

/** The values as the form holds them. */
export type VerificationCodeFormInput = z.input<VerificationCodeFormSchema>;

/** The checked values. */
export type VerificationCodeFormValues = z.output<VerificationCodeFormSchema>;

/** One field of the verification code form. */
export type VerificationCodeFieldName = keyof VerificationCodeFormInput;
