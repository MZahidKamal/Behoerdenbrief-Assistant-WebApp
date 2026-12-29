/**
 * Today's date in the Europe/Berlin time zone. The backend checks the
 * minimum age with today's Berlin date (MEMORY D-189), so the browser
 * uses the same day, whatever the device's own time zone is.
 */

// The time zone of the age check (MEMORY D-189).
const berlinTimeZone = "Europe/Berlin";

/**
 * Give the date in Berlin at a moment, as ISO text `YYYY-MM-DD`.
 *
 * @param currentTime - The moment to read; callers pass the current time,
 *   tests a fixed one.
 * @returns The Berlin date, for example `2026-12-15`.
 */
export function getTodayInBerlin(currentTime: Date): string {
  // The "en-CA" format writes a date as YYYY-MM-DD.
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: berlinTimeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(currentTime);
}

/**
 * Give the time of day in Berlin at a moment, with seconds.
 *
 * @param moment - The moment to read.
 * @returns The time from `00:00:00` to `23:59:59`.
 */
export function getTimeInBerlin(moment: Date): string {
  return new Intl.DateTimeFormat("de-DE", {
    timeZone: berlinTimeZone,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(moment);
}

const millisecondsPerHour = 60 * 60 * 1000;

// Berlin is one hour before UTC in winter and two hours in summer. The clock
// never changes at midnight, so exactly one of them fits a start of a day.
const berlinHoursBeforeUtc = [1, 2];

/** Tell if a moment is exactly the start of a day in Berlin. */
function isStartOfBerlinDay(moment: Date): boolean {
  return (
    moment.getUTCMilliseconds() === 0 && getTimeInBerlin(moment) === "00:00:00"
  );
}

/**
 * Give the end of a whole day in Berlin: the start of the next day. It is
 * right on both days of a clock change, which have 23 and 25 hours.
 *
 * @param isoDate - A real day as `YYYY-MM-DD`.
 * @returns The moment as ISO text in UTC, for example `2027-06-30T22:00:00Z`.
 * @throws Error when no hour fits, which a real day never has.
 */
export function getEndOfBerlinDay(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const nextDayStartInUtc = Date.UTC(year, month - 1, day + 1);
  const nextDayStart = berlinHoursBeforeUtc
    .map((hours) => new Date(nextDayStartInUtc - hours * millisecondsPerHour))
    .find(isStartOfBerlinDay);
  if (nextDayStart === undefined) {
    throw new Error("The day has no end in Berlin.");
  }
  return nextDayStart.toISOString().replace(".000Z", "Z");
}

/**
 * Give the last whole day before an end, the other way round of
 * {@link getEndOfBerlinDay}.
 *
 * @param end - The moment of the end.
 * @returns The day as `YYYY-MM-DD`, or null when the end is inside a day.
 */
export function getLastFullBerlinDay(end: Date): string | null {
  return isStartOfBerlinDay(end)
    ? getTodayInBerlin(new Date(end.getTime() - 1))
    : null;
}

/**
 * Give the year in Berlin at a moment, as text. A text keeps Western
 * digits and gets no thousands separator in any UI language.
 *
 * @param currentTime - The moment to read; callers pass the current time,
 *   tests a fixed one.
 * @returns The Berlin year, for example `2026`.
 */
export function getCurrentYearInBerlin(currentTime: Date): string {
  return getTodayInBerlin(currentTime).slice(0, 4);
}
