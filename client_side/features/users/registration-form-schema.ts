/**
 * Zod schema of the registration form (SCREENS S-04) and the step from
 * the checked form values to the API request body. The limits come from
 * API_DESIGN §1.12 and MEMORY D-189; the server checks every field again
 * and stays the final check.
 */
import { z } from "zod";

import type { components } from "@/lib/api/schema";

/** The request body of `POST /api/v1/registrations` (generated type). */
export type RegistrationRequest = components["schemas"]["RegistrationRequest"];

/** Most characters of a first name or a last name. */
export const MAXIMUM_NAME_CHARACTERS = 50;

/** Most characters of an email address. */
export const MAXIMUM_EMAIL_CHARACTERS = 254;

/** Fewest characters of a password (SECURITY §4.1). */
export const MINIMUM_PASSWORD_CHARACTERS = 12;

/** Most UTF-8 bytes of a password; bcrypt reads only the first 72. */
export const MAXIMUM_PASSWORD_BYTES = 72;

/** The minimum age on today's date in Berlin (PRD A-01). */
export const MINIMUM_AGE_IN_YEARS = 18;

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

// A date of birth as the user types it: DD.MM.YYYY with ASCII digits.
const germanDatePattern = /^([0-9]{2})\.([0-9]{2})\.([0-9]{4})$/;

// Signs a name may hold besides Latin letters: the space, the hyphens
// - ‐ ‑ –, the apostrophes ' ’ ʼ and the period (API_DESIGN §1.12).
const allowedNameSigns = new Set([
  " ",
  "-",
  "‐",
  "‑",
  "–",
  "'",
  "’",
  "ʼ",
  ".",
]);

// One character of the Latin script, and one letter of any script.
const latinScriptCharacterPattern = /^\p{Script=Latin}$/u;
const letterCharacterPattern = /^\p{Letter}$/u;

// Days of each month in a year that is not a leap year.
const daysInMonths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

/** Check that one character is a letter of the Latin script. */
function isLatinLetter(character: string): boolean {
  return (
    latinScriptCharacterPattern.test(character) &&
    letterCharacterPattern.test(character)
  );
}

/**
 * Check that a name holds only Latin letters and the allowed signs, with
 * at least one Latin letter. Like the server, the check runs on the NFC
 * form, so a letter typed as base letter plus accent counts as one letter.
 */
function isAllowedName(name: string): boolean {
  const nameCharacters = Array.from(name.normalize("NFC"));
  return (
    nameCharacters.every(
      (character) => isLatinLetter(character) || allowedNameSigns.has(character),
    ) && nameCharacters.some(isLatinLetter)
  );
}

/** Check that a year is a leap year in the Gregorian calendar. */
function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

/** Check that a day exists, for example not 31.02. or year 0000. */
function isExistingDate(year: number, month: number, day: number): boolean {
  if (year < 1 || month < 1 || month > 12 || day < 1) {
    return false;
  }
  const lastDayOfMonth =
    month === 2 && isLeapYear(year) ? 29 : daysInMonths[month - 1];
  return day <= lastDayOfMonth;
}

/**
 * Give the latest date of birth of a person who is 18 years old today:
 * the same day 18 years back. On 29 February that day may not exist, so
 * it gives 28 February, like the server (MEMORY D-189).
 *
 * @param todayInBerlin - Today's date in Berlin as ISO text `YYYY-MM-DD`.
 * @returns The latest allowed date of birth as ISO text `YYYY-MM-DD`.
 */
export function getLatestAllowedDateOfBirth(todayInBerlin: string): string {
  const [yearText, monthText, dayText] = todayInBerlin.split("-");
  const yearOfBirthText = String(
    Number(yearText) - MINIMUM_AGE_IN_YEARS,
  ).padStart(4, "0");
  const dayOfBirthText = monthText === "02" && dayText === "29" ? "28" : dayText;
  return `${yearOfBirthText}-${monthText}-${dayOfBirthText}`;
}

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
  const latestAllowedDateOfBirth = getLatestAllowedDateOfBirth(todayInBerlin);

  // First name and last name: trimmed, 1–50 characters, allowed signs.
  const nameSchema = z
    .string()
    .trim()
    .min(1, "required")
    .max(MAXIMUM_NAME_CHARACTERS, "too_long")
    .refine(isAllowedName, "invalid_format");

  return z.object({
    // Email: the shared rule (emailSchema).
    email: emailSchema,
    firstName: nameSchema,
    lastName: nameSchema,
    // Date of birth: DD.MM.YYYY, a real day, and 18 years or older; the
    // output is ISO text for the API.
    dateOfBirth: z
      .string()
      .trim()
      .transform((dateText, context) => {
        const dateMatch = germanDatePattern.exec(dateText);
        if (dateText.length === 0 || dateMatch === null) {
          context.issues.push({
            code: "custom",
            message: dateText.length === 0 ? "required" : "invalid_format",
            input: dateText,
          });
          return z.NEVER;
        }

        const [, dayText, monthText, yearText] = dateMatch;
        if (!isExistingDate(Number(yearText), Number(monthText), Number(dayText))) {
          context.issues.push({
            code: "custom",
            message: "invalid_date",
            input: dateText,
          });
          return z.NEVER;
        }

        // ISO texts of the same length sort like the dates they show.
        const isoDateOfBirth = `${yearText}-${monthText}-${dayText}`;
        if (isoDateOfBirth > latestAllowedDateOfBirth) {
          context.issues.push({
            code: "custom",
            message: "minimum_age_not_met",
            input: dateText,
          });
          return z.NEVER;
        }
        return isoDateOfBirth;
      }),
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
