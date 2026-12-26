/**
 * The rule of the only field in the settings card (SCREENS S-18; PRD AD-03;
 * API_DESIGN §5.4): after how many days a web page is read again. The server
 * checks the number again and stays the final check.
 */
import { z } from "zod";

/** The smallest number of days. */
export const MINIMUM_RECRAWL_INTERVAL_DAYS = 1;

/** The largest number of days. */
export const MAXIMUM_RECRAWL_INTERVAL_DAYS = 365;

/**
 * Turns the typed text into a whole number of days. Only digits count, so
 * "14.0", "1e2", "-5" and an empty field are refused and never rounded.
 */
export const recrawlIntervalSchema = z
  .string()
  .trim()
  .regex(/^[0-9]+$/)
  .transform(Number)
  .pipe(
    z
      .number()
      .min(MINIMUM_RECRAWL_INTERVAL_DAYS)
      .max(MAXIMUM_RECRAWL_INTERVAL_DAYS),
  );
