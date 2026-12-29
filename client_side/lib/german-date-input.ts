/**
 * Reads a date that the user types as DD.MM.YYYY (UI_DESIGN §14). The date of
 * birth and the period of the admin lists use the same rules.
 */

/** What a typed text says: nothing, a real day, or why it is none. */
export type GermanDateReading =
  | { kind: "empty" }
  | { kind: "invalidFormat" }
  | { kind: "invalidDate" }
  | {
      kind: "date";
      /** The day as ISO text `YYYY-MM-DD`, for the API. */
      isoDate: string;
    };

// DD.MM.YYYY with ASCII digits.
const germanDatePattern = /^([0-9]{2})\.([0-9]{2})\.([0-9]{4})$/;

// Days of each month in a year that is not a leap year.
const daysInMonths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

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
 * Read a typed date. Spaces around it do not count.
 *
 * @param dateText - The text of the field.
 * @returns What the text says; see {@link GermanDateReading}.
 */
export function readGermanDate(dateText: string): GermanDateReading {
  const trimmedText = dateText.trim();
  if (trimmedText === "") {
    return { kind: "empty" };
  }
  const dateMatch = germanDatePattern.exec(trimmedText);
  if (dateMatch === null) {
    return { kind: "invalidFormat" };
  }
  const [, dayText, monthText, yearText] = dateMatch;
  if (!isExistingDate(Number(yearText), Number(monthText), Number(dayText))) {
    return { kind: "invalidDate" };
  }
  return { kind: "date", isoDate: `${yearText}-${monthText}-${dayText}` };
}
