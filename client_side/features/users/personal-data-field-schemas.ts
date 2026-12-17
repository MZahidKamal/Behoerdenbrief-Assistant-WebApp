/**
 * Shared Zod rules of the personal data fields: name, date of birth and
 * address (API_DESIGN §1.12, MEMORY D-189). The registration form, the
 * profile completion form and the profile page use the same rules; the
 * server checks every field again and stays the final check.
 */
import { z } from "zod";

/** Most characters of a first name or a last name. */
export const MAXIMUM_NAME_CHARACTERS = 50;

/** The minimum age on today's date in Berlin (PRD A-01). */
export const MINIMUM_AGE_IN_YEARS = 18;

/** Most characters of the street and house number. */
export const MAXIMUM_ADDRESS_LINE_CHARACTERS = 100;

/** Most characters of the city. */
export const MAXIMUM_CITY_CHARACTERS = 50;

// A date of birth as the user types it: DD.MM.YYYY with ASCII digits.
const germanDatePattern = /^([0-9]{2})\.([0-9]{2})\.([0-9]{4})$/;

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

// Days of each month in a year that is not a leap year.
const daysInMonths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

/**
 * Count the characters of a text like the server: one Unicode code point
 * is one character, so an emoji or a letter outside the BMP counts once.
 */
function countCharacters(text: string): number {
  return Array.from(text).length;
}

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
    });
}

/**
 * Build the rule of one address text: trimmed, not empty, and at most the
 * given number of characters. Like the server, a character is one Unicode
 * code point, so an emoji counts once.
 *
 * @param maximumCharacters - The most characters the text may have.
 * @returns The Zod rule.
 */
function createAddressTextSchema(maximumCharacters: number) {
  return z
    .string()
    .trim()
    .min(1, "required")
    .refine(
      (addressText) => countCharacters(addressText) <= maximumCharacters,
      "too_long",
    );
}

/** The rule of the street and house number. */
export const addressLineSchema = createAddressTextSchema(
  MAXIMUM_ADDRESS_LINE_CHARACTERS,
);

/** The rule of the postal code: exactly 5 ASCII digits. */
export const postalCodeSchema = z
  .string()
  .trim()
  .min(1, "required")
  .regex(germanPostalCodePattern, "invalid_format");

/** The rule of the city. */
export const citySchema = createAddressTextSchema(MAXIMUM_CITY_CHARACTERS);
