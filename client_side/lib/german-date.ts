/**
 * Shows a date from the API in the German form DD.MM.YYYY (UI_DESIGN §14,
 * API_DESIGN §1.4).
 */
import { getTimeInBerlin, getTodayInBerlin } from "@/lib/berlin-date";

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

/**
 * Give the date of a time stamp in the German form, in Berlin time (the
 * same day the backend uses, MEMORY D-189).
 *
 * @param timeStamp - An ISO date and time from the API.
 * @returns The date as `DD.MM.YYYY`, for example `20.12.2026`.
 */
export function formatTimeStampAsGermanDate(timeStamp: string): string {
  return formatIsoDateAsGermanDate(getTodayInBerlin(new Date(timeStamp)));
}

/**
 * Give the date and the time of a time stamp in the German form, in Berlin
 * time and with Latin digits in every UI language.
 *
 * @param timeStamp - An ISO date and time from the API.
 * @returns The text, for example `20.12.2026, 09:05:07`.
 */
export function formatTimeStampAsGermanDateAndTime(timeStamp: string): string {
  const timeText = getTimeInBerlin(new Date(timeStamp));
  return `${formatTimeStampAsGermanDate(timeStamp)}, ${timeText}`;
}
