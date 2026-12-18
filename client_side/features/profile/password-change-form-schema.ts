/**
 * Zod schema of the password change form on the profile page (SCREENS
 * S-13; API_DESIGN §4.3): the current password, the new password and its
 * repeat. The server checks the new password again and stays the final
 * check.
 */
import { z } from "zod";

import { newPasswordSchema } from "@/features/users/registration-form-schema";

/**
 * The schema of the password change form. The current password is only
 * required, because Supabase Auth checks it at the new login. The new
 * password follows the rule of the registration, and a different repeat
 * is shown at the repeat field.
 */
export const passwordChangeFormSchema = z
  .object({
    currentPassword: z.string().min(1, "required"),
    password: newPasswordSchema,
    passwordRepeat: z.string().min(1, "required"),
  })
  .refine(
    (formValues) => formValues.password === formValues.passwordRepeat,
    { error: "passwords_do_not_match", path: ["passwordRepeat"] },
  );

/** The values as the password change form holds them. */
export type PasswordChangeFormInput = z.input<typeof passwordChangeFormSchema>;

/** The checked values of the password change form. */
export type PasswordChangeFormValues = z.output<
  typeof passwordChangeFormSchema
>;

/** One field of the password change form. */
export type PasswordChangeFieldName = keyof PasswordChangeFormInput;
