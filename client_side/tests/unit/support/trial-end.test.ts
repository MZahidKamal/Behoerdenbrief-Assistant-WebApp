/**
 * The end date that the full-stack test expects for a trial (TASKS T-360):
 * right around midnight in Berlin, at the end of a month and at a change of
 * the clock. The app shows one of these dates for the same start.
 */
import { describe, expect, it } from "vitest";

import { formatTimeStampAsGermanDate } from "@/lib/german-date";
import { getPossibleTrialEndDates } from "@/tests/full-stack/support/trial-end";

const dayInMilliseconds = 24 * 60 * 60 * 1000;

describe("possible end dates of a trial", () => {
  it.each([
    ["in_the_middle_of_a_day", "2027-01-12T11:00:00Z", ["11.02.2027"]],
    ["at_the_end_of_january", "2027-01-31T11:00:00Z", ["02.03.2027"]],
    ["at_the_end_of_a_year", "2026-12-31T11:00:00Z", ["30.01.2027"]],
    [
      // 23:00 UTC is midnight in Berlin in winter.
      "at_midnight_in_berlin",
      "2027-01-12T23:00:00Z",
      ["11.02.2027", "12.02.2027"],
    ],
    [
      // The end is in summer time, so 23:30 in winter gives 00:30.
      "over_the_change_to_summer_time",
      "2027-03-10T22:30:00Z",
      ["10.04.2027"],
    ],
  ])("test_trial_end_is_right_%s", (_name, startText, expectedDates) => {
    const start = new Date(startText);
    const dates = getPossibleTrialEndDates(start, start, 30);

    expect(dates).toEqual(expectedDates);
    const end = new Date(start.getTime() + 30 * dayInMilliseconds);
    expect(dates).toContain(formatTimeStampAsGermanDate(end.toISOString()));
  });
});
