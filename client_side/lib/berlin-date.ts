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
