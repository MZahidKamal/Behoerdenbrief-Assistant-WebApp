/** Unit tests for the count of calendar days (PRD E-07). */
import { describe, expect, it } from "vitest";

import { countCalendarDays } from "@/lib/calendar-days";

describe("countCalendarDays", () => {
  it.each([
    ["2026-12-26", "2026-12-26", 0],
    ["2026-12-26", "2026-12-27", 1],
    ["2026-12-26", "2026-12-25", -1],
    ["2026-12-26", "2027-01-05", 10],
    ["2028-02-28", "2028-03-01", 2],
    // The clock changes on 28 March and 31 October 2027.
    ["2027-03-27", "2027-03-28", 1],
    ["2027-03-27", "2027-03-29", 2],
    ["2027-10-30", "2027-11-01", 2],
    ["2027-11-01", "2027-10-30", -2],
  ])("test_days_from_%s_to_%s_are_%i", (firstDate, secondDate, dayCount) => {
    expect(countCalendarDays(firstDate, secondDate)).toBe(dayCount);
  });
});
