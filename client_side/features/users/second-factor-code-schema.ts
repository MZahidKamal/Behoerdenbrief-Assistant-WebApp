/**
 * Zod schemas of the 2FA code (PRD A-03, SCREENS S-03 and S-13, MEMORY
 * D-292): the 6-digit code from the authenticator app. Supabase Auth
 * checks the code itself and stays the final check.
 */
import { z } from "zod";

import { VERIFICATION_CODE_PATTERN } from "@/features/users/verification-code-form-schema";

/** One 2FA code field: trimmed, then exactly 6 ASCII digits. */
export const secondFactorCodeFieldSchema = z
  .string()
  .trim()
  .regex(VERIFICATION_CODE_PATTERN, "six_digits_required");

/** The schema of a form with only the 2FA code. */
export const secondFactorCodeFormSchema = z.object({
  code: secondFactorCodeFieldSchema,
});

/** The values as the code form holds them. */
export type SecondFactorCodeFormInput = z.input<
  typeof secondFactorCodeFormSchema
>;

/** The checked values of the code form. */
export type SecondFactorCodeFormValues = z.output<
  typeof secondFactorCodeFormSchema
>;
