/**
 * Shows a date from the API in the German form DD.MM.YYYY (UI_DESIGN §14,
 * API_DESIGN §1.4).
 */

/**
 * Turn an ISO date into the German form. The text is only split, never
 * read as a `Date`, so no time zone can move the day.
 *
 * @param isoDate - A date as ISO text `YYYY-MM-DD`, for example a date of
 *   birth from `GET /api/v1/me`.
 * @returns The date as `DD.MM.YYYY`.
 */
export function formatIsoDateAsGermanDate(isoDate: string): string {
  const [yearText, monthText, dayText] = isoDate.split("-");
  return `${dayText}.${monthText}.${yearText}`;
}
