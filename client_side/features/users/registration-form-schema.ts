/**
 * Zod schema of the registration form (SCREENS S-04) and the step from
 * the checked form values to the API request body. The limits come from
 * API_DESIGN §1.12 and MEMORY D-189; the server checks every field again
 * and stays the final check.
 */
import { z } from "zod";

import {
  createDateOfBirthSchema,
  personNameSchema,
} from "@/features/users/personal-data-field-schemas";
import type { components } from "@/lib/api/schema";

/** The request body of `POST /api/v1/registrations` (generated type). */
export type RegistrationRequest = components["schemas"]["RegistrationRequest"];

/** Most characters of an email address. */
export const MAXIMUM_EMAIL_CHARACTERS = 254;

/** Fewest characters of a password (SECURITY §4.1). */
export const MINIMUM_PASSWORD_CHARACTERS = 12;

/** Most UTF-8 bytes of a password; bcrypt reads only the first 72. */
export const MAXIMUM_PASSWORD_BYTES = 72;

// One "@" with text on both sides and no spaces. The server checks the
// whole address with email-validator, so a valid address is never
// blocked here by a stricter rule.
const emailShapePattern = /^[^\s@]+@[^\s@]+$/;

/**
 * The email rule of every form that sends an email to the API: trimmed,
 * at most 254 characters, the simple shape (API_DESIGN §1.12).
 */
export const emailSchema = z
  .string()
  .trim()
  .min(1, "required")
  .max(MAXIMUM_EMAIL_CHARACTERS, "too_long")
  .regex(emailShapePattern, "invalid_format");

/**
 * The rule of every new password (registration and password reset): not
 * trimmed, at least 12 characters and at most 72 UTF-8 bytes
 * (SECURITY §4.1, API_DESIGN §1.12).
 */
export const newPasswordSchema = z
  .string()
  .min(1, "required")
  .refine(
    (password) =>
      password.length === 0 ||
      Array.from(password).length >= MINIMUM_PASSWORD_CHARACTERS,
    "password_too_short",
  )
  .refine(
    (password) =>
      new TextEncoder().encode(password).length <= MAXIMUM_PASSWORD_BYTES,
    "too_long",
  );

// The age rule is shared (personal-data-field-schemas); the registration
// tests still import this helper from this file.
export { getLatestAllowedDateOfBirth } from "@/features/users/personal-data-field-schemas";

/**
 * Build the Zod schema of the registration form for one day. Each error
 * message is a field error code with a text in the `fieldErrors` group
 * of the message files.
 *
 * @param todayInBerlin - Today's date in Berlin as ISO text, for the age
 *   check.
 * @returns The schema; its output has the date of birth as ISO text.
 */
export function createRegistrationFormSchema(todayInBerlin: string) {
  return z.object({
    // Email: the shared rule (emailSchema).
    email: emailSchema,
    // First name and last name: the shared rule (personNameSchema).
    firstName: personNameSchema,
    lastName: personNameSchema,
    // Date of birth: DD.MM.YYYY, a real day, and 18 years or older; the
    // output is ISO text for the API (createDateOfBirthSchema).
    dateOfBirth: createDateOfBirthSchema(todayInBerlin),
    // Password: not trimmed; at least 12 characters and at most 72 bytes.
    password: newPasswordSchema,
    // Both consents must be given (PRD A-06).
    disclaimerAccepted: z
      .boolean()
      .refine((isAccepted) => isAccepted, "consent_required"),
    privacyTermsAccepted: z
      .boolean()
      .refine((isAccepted) => isAccepted, "consent_required"),
  });
}

/** The schema type of the registration form. */
export type RegistrationFormSchema = ReturnType<
  typeof createRegistrationFormSchema
>;

/** The form values while the user types. */
export type RegistrationFormInput = z.input<RegistrationFormSchema>;

/** The form values after a successful check. */
export type RegistrationFormValues = z.output<RegistrationFormSchema>;

/** One field of the registration form. */
export type RegistrationFieldName = keyof RegistrationFormInput;

/**
 * Build the API request body from the checked form values.
 *
 * @param formValues - The output of the registration form schema.
 * @returns The body of `POST /api/v1/registrations`.
 */
export function toRegistrationRequest(
  formValues: RegistrationFormValues,
): RegistrationRequest {
  return {
    email: formValues.email,
    password: formValues.password,
    first_name: formValues.firstName,
    last_name: formValues.lastName,
    date_of_birth: formValues.dateOfBirth,
    disclaimer_accepted: formValues.disclaimerAccepted,
    privacy_terms_accepted: formValues.privacyTermsAccepted,
  };
}
