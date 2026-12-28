/**
 * Shared Zod rules of the personal data fields: name, date of birth and
 * address (API_DESIGN §1.12, MEMORY D-189). The registration form, the
 * profile completion form and the profile page use the same rules; the
 * server checks every field again and stays the final check.
 */
import { z } from "zod";

import { readGermanDate } from "@/lib/german-date-input";
import {
  countCharacters,
  createTrimmedTextSchema,
} from "@/lib/text-field-schemas";

/** Most characters of a first name or a last name. */
export const MAXIMUM_NAME_CHARACTERS = 50;

/** The minimum age on today's date in Berlin (PRD A-01). */
export const MINIMUM_AGE_IN_YEARS = 18;

/** Most characters of the street and house number. */
export const MAXIMUM_ADDRESS_LINE_CHARACTERS = 100;

/** Most characters of the city. */
export const MAXIMUM_CITY_CHARACTERS = 50;

// A German postal code: exactly 5 ASCII digits, like the server.
const germanPostalCodePattern = /^[0-9]{5}$/;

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

// The field error code of a typed date that is no day.
const dateReadingErrorCodes = {
  empty: "required",
  invalidFormat: "invalid_format",
  invalidDate: "invalid_date",
} as const;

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
 * The rule of a first name or a last name: trimmed, 1–50 characters
 * counted as code points like the server, and only the allowed signs.
 * Each error message is a field error code of the `fieldErrors` texts.
 */
export const personNameSchema = z
  .string()
  .trim()
  .min(1, "required")
  .refine(
    (name) => countCharacters(name) <= MAXIMUM_NAME_CHARACTERS,
    "too_long",
  )
  .refine(isAllowedName, "invalid_format");

/**
 * Build the rule of a date of birth for one day: DD.MM.YYYY, a real day,
 * and 18 years or older on that day in Berlin.
 *
 * @param todayInBerlin - Today's date in Berlin as ISO text, for the age
 *   check.
 * @returns The rule; its output is the date as ISO text for the API.
 */
export function createDateOfBirthSchema(todayInBerlin: string) {
  const latestAllowedDateOfBirth = getLatestAllowedDateOfBirth(todayInBerlin);

  return z
    .string()
    .trim()
    .transform((dateText, context) => {
      const dateReading = readGermanDate(dateText);
      if (dateReading.kind !== "date") {
        context.issues.push({
          code: "custom",
          message: dateReadingErrorCodes[dateReading.kind],
          input: dateText,
        });
        return z.NEVER;
      }

      // ISO texts of the same length sort like the dates they show.
      if (dateReading.isoDate > latestAllowedDateOfBirth) {
        context.issues.push({
          code: "custom",
          message: "minimum_age_not_met",
          input: dateText,
        });
        return z.NEVER;
      }
      return dateReading.isoDate;
    });
}

/** The rule of the street and house number (shared trimmed text rule). */
export const addressLineSchema = createTrimmedTextSchema(
  MAXIMUM_ADDRESS_LINE_CHARACTERS,
);

/** The number of digits of a German postal code (API_DESIGN §1.12). */
export const postalCodeLength = 5;

/** The rule of the postal code: exactly 5 ASCII digits. */
export const postalCodeSchema = z
  .string()
  .trim()
  .min(1, "required")
  .regex(germanPostalCodePattern, "invalid_format");

/** The rule of the city (shared trimmed text rule). */
export const citySchema = createTrimmedTextSchema(MAXIMUM_CITY_CHARACTERS);
