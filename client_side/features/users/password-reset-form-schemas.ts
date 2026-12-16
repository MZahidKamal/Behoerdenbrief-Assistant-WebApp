/**
 * Zod schemas of the password reset forms (SCREENS S-06, API_DESIGN §4.2,
 * §4.3): the request form with the email, and the new-password form with
 * the password and its repeat. The server checks every field again and
 * stays the final check.
 */
import { z } from "zod";

import {
  emailSchema,
  newPasswordSchema,
} from "@/features/users/registration-form-schema";
import type { components } from "@/lib/api/schema";

/** The request body of `POST /api/v1/password-resets` (generated type). */
export type PasswordResetRequest =
  components["schemas"]["PasswordResetRequest"];

/** The request body of `POST /api/v1/me/password` (generated type). */
export type PasswordChangeRequest =
  components["schemas"]["PasswordChangeRequest"];

/** The schema of the request form: only the email. */
export const passwordResetRequestFormSchema = z.object({
  email: emailSchema,
});

/** The values as the request form holds them. */
export type PasswordResetRequestFormInput = z.input<
  typeof passwordResetRequestFormSchema
>;

/** The checked values of the request form. */
export type PasswordResetRequestFormValues = z.output<
  typeof passwordResetRequestFormSchema
>;

/**
 * The schema of the new-password form: the password rule of the
 * registration, and a repeat that must be the same. A different repeat
 * is shown at the repeat field.
 */
export const newPasswordFormSchema = z
  .object({
    password: newPasswordSchema,
    passwordRepeat: z.string().min(1, "required"),
  })
  .refine(
    (formValues) => formValues.password === formValues.passwordRepeat,
    { error: "passwords_do_not_match", path: ["passwordRepeat"] },
  );

/** The values as the new-password form holds them. */
export type NewPasswordFormInput = z.input<typeof newPasswordFormSchema>;

/** The checked values of the new-password form. */
export type NewPasswordFormValues = z.output<typeof newPasswordFormSchema>;

/** One field of the new-password form. */
export type NewPasswordFieldName = keyof NewPasswordFormInput;
