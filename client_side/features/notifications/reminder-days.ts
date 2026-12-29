/**
 * The rules of the reminder days (SCREENS S-14; PRD N-01; API_DESIGN §4.3):
 * how the stored days split into three checkboxes and a text field, and how
 * they come together again. No stored day gets lost on this way.
 */

/** The days with their own checkbox, in the order of the page. */
export const commonReminderDays = [7, 3, 1] as const;

/** One of the days with a checkbox. */
export type CommonReminderDay = (typeof commonReminderDays)[number];

const smallestDay = 1;
const largestDay = 60;

// The first of the ten Bengali digits; the others follow in order.
const bengaliZeroCodePoint = 0x09e6;

/** Tell if a day has its own checkbox. */
function isCommonDay(day: number): day is CommonReminderDay {
  return commonReminderDays.some((commonDay) => commonDay === day);
}

/** Write every Bengali digit of a text as a Western digit. */
function replaceBengaliDigits(text: string): string {
  return text.replace(/[০-৯]/g, (digit) =>
    String(digit.charCodeAt(0) - bengaliZeroCodePoint),
  );
}

/**
 * Give the text of the field "Other days" for the stored days.
 *
 * @param storedDays - All stored days.
 * @returns The days without a checkbox, for example `30, 14`.
 */
export function formatOtherDays(storedDays: readonly number[]): string {
  return storedDays.filter((day) => !isCommonDay(day)).join(", ");
}

/**
 * Read the field "Other days".
 *
 * @param text - Whole numbers with commas or spaces between them, in Western
 *   or Bengali digits.
 * @returns The days, an empty list for an empty field, or null when one part
 *   is not a whole number from 1 to 60.
 */
export function readOtherDays(text: string): number[] | null {
  const parts = replaceBengaliDigits(text)
    .split(/[\s,]+/)
    .filter((part) => part !== "");
  const days = parts.map((part) => (/^\d+$/.test(part) ? Number(part) : NaN));
  // A comparison with NaN is false, so a wrong part fails here too.
  return days.every((day) => day >= smallestDay && day <= largestDay)
    ? days
    : null;
}

/**
 * Put the checked days and the other days together.
 *
 * @param checkedDays - The days with a set checkbox.
 * @param otherDays - The days of the text field.
 * @returns Each day once, the largest first, as the server gives them.
 */
export function joinReminderDays(
  checkedDays: readonly number[],
  otherDays: readonly number[],
): number[] {
  return [...new Set([...checkedDays, ...otherDays])].sort(
    (firstDay, secondDay) => secondDay - firstDay,
  );
}

/**
 * Tell if two lists hold the same days, in any order.
 *
 * @param firstDays - A list with each day once.
 * @param secondDays - Another list with each day once.
 * @returns True when no day is missing in one of them.
 */
export function hasSameDays(
  firstDays: readonly number[],
  secondDays: readonly number[],
): boolean {
  return (
    firstDays.length === secondDays.length &&
    firstDays.every((day) => secondDays.includes(day))
  );
}
