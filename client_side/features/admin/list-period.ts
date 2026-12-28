/**
 * The period of an admin list: the first and the last day, both included and
 * both optional (API_DESIGN §1.4). The rules are those of the server, which
 * checks them again.
 */
import { readGermanDate } from "@/lib/german-date-input";

/** A period as the API takes it: days as `YYYY-MM-DD`, null for no limit. */
export type ListPeriod = {
  from: string | null;
  to: string | null;
};

/** The two fields of a period. */
export type PeriodFieldName = "from" | "to";

/** What the admin typed in the two fields. */
export type PeriodTexts = Record<PeriodFieldName, string>;

/** Why a day cannot be used. */
export type PeriodFieldError =
  | "invalidFormat"
  | "invalidDate"
  | "outOfRange"
  | "beforeFirstDay";

/** The read period and the errors of its fields. */
export type ListPeriodReading = {
  /** The period, or null when a field has an error. */
  period: ListPeriod | null;
  errors: Partial<Record<PeriodFieldName, PeriodFieldError>>;
};

/** A period without limits. */
export const noPeriod: ListPeriod = { from: null, to: null };

// The first and the last day that the server takes. ISO texts of the same
// length sort like the days they show.
const earliestDay = "2000-01-01";
const latestDay = "2100-12-31";

/** Read one field: its day, null for an empty field, or its error. */
function readDay(
  dayText: string,
): { day: string | null } | { error: PeriodFieldError } {
  const dateReading = readGermanDate(dayText);
  if (dateReading.kind === "empty") {
    return { day: null };
  }
  if (dateReading.kind !== "date") {
    return { error: dateReading.kind };
  }
  const { isoDate } = dateReading;
  return isoDate < earliestDay || isoDate > latestDay
    ? { error: "outOfRange" }
    : { day: isoDate };
}

/**
 * Read the two typed days.
 *
 * @param periodTexts - What the admin typed.
 * @returns The period, or the error of each wrong field. A last day before
 *   the first day is an error of the last day, as on the server.
 */
export function readListPeriod(periodTexts: PeriodTexts): ListPeriodReading {
  const firstDay = readDay(periodTexts.from);
  const lastDay = readDay(periodTexts.to);
  if ("error" in firstDay || "error" in lastDay) {
    return {
      period: null,
      errors: {
        from: "error" in firstDay ? firstDay.error : undefined,
        to: "error" in lastDay ? lastDay.error : undefined,
      },
    };
  }
  if (
    firstDay.day !== null &&
    lastDay.day !== null &&
    lastDay.day < firstDay.day
  ) {
    return { period: null, errors: { to: "beforeFirstDay" } };
  }
  return { period: { from: firstDay.day, to: lastDay.day }, errors: {} };
}
