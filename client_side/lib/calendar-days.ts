/** Counts calendar days between two dates of the API. */

const millisecondsPerDay = 24 * 60 * 60 * 1000;

/** Read an ISO date as midnight in UTC, where every day has 24 hours. */
function readAsUtcMidnight(isoDate: string): number {
  const [year, month, day] = isoDate.split("-").map(Number);
  return Date.UTC(year, month - 1, day);
}

/**
 * Count the calendar days from one date to another. In Berlin a day has 23
 * or 25 hours when the clock changes; this count is not touched by it.
 *
 * @param firstIsoDate - The date to count from, as `YYYY-MM-DD`.
 * @param secondIsoDate - The date to count to, as `YYYY-MM-DD`.
 * @returns The number of days; 0 for the same day, negative for a date
 *   before the first one.
 */
export function countCalendarDays(
  firstIsoDate: string,
  secondIsoDate: string,
): number {
  return (
    (readAsUtcMidnight(secondIsoDate) - readAsUtcMidnight(firstIsoDate)) /
    millisecondsPerDay
  );
}
