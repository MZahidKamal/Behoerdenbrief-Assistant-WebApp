/**
 * Zod schema of the password change form on the profile page (SCREENS
 * S-13; API_DESIGN §4.3): the current password, the new password and its
 * repeat. The server checks the new password again and stays the final
 * check.
 */
import { z } from "zod";

import { newPasswordSchema } from "@/features/users/registration-form-schema";
import { VERIFICATION_CODE_PATTERN } from "@/features/users/verification-code-form-schema";

/**
 * Build the schema of the password change form. The current password is
 * only required, because Supabase Auth checks it at the new login. The
 * new password follows the rule of the registration, and a different
 * repeat is shown at the repeat field.
 *
 * @param isSecondFactorCodeRequired - True for a user with 2FA: the form
 *   then has a field for the code from the authenticator app (MEMORY
 *   D-292).
 * @returns The Zod schema; the code is not checked when it is not needed.
 */
export function createPasswordChangeFormSchema(
  isSecondFactorCodeRequired: boolean,
) {
  return z
    .object({
      currentPassword: z.string().min(1, "required"),
      password: newPasswordSchema,
      passwordRepeat: z.string().min(1, "required"),
      secondFactorCode: z
        .string()
        .trim()
        .optional()
        .refine(
          (code) =>
            !isSecondFactorCodeRequired ||
            (code !== undefined && VERIFICATION_CODE_PATTERN.test(code)),
          { error: "six_digits_required" },
        ),
    })
    .refine(
      (formValues) => formValues.password === formValues.passwordRepeat,
      { error: "passwords_do_not_match", path: ["passwordRepeat"] },
    );
}

/** The schema of the password change form for a user without 2FA. */
export const passwordChangeFormSchema = createPasswordChangeFormSchema(false);

/** The values as the password change form holds them. */
export type PasswordChangeFormInput = z.input<typeof passwordChangeFormSchema>;

/** The checked values of the password change form. */
export type PasswordChangeFormValues = z.output<
  typeof passwordChangeFormSchema
>;

/** One field of the password change form. */
export type PasswordChangeFieldName = keyof PasswordChangeFormInput;
