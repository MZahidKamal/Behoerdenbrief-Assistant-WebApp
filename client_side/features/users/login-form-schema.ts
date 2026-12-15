/**
 * Zod schema of the login form (SCREENS S-03). The email uses the shared
 * rule; the password is only required, because Supabase Auth decides
 * whether it is right (API_DESIGN §2.1).
 */
import { z } from "zod";

import { emailSchema } from "@/features/users/registration-form-schema";

/** The schema of the login form. */
export const loginFormSchema = z.object({
  // Email: the shared rule (emailSchema), trimmed.
  email: emailSchema,
  // Password: required only. It is not trimmed, and it has no length
  // rule, so the form never tells anything about the password rules.
  password: z.string().min(1, "required"),
});

/** The values as the form holds them. */
export type LoginFormInput = z.input<typeof loginFormSchema>;

/** The checked values; they are sent to Supabase Auth as they are. */
export type LoginFormValues = z.output<typeof loginFormSchema>;

/** One field of the login form. */
export type LoginFieldName = keyof LoginFormInput;
