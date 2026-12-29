/**
 * Unit tests for today's date in Berlin (MEMORY D-189) and the current
 * year in Berlin (TASKS T-454).
 */
import { describe, expect, it } from "vitest";

import {
  getCurrentYearInBerlin,
  getEndOfBerlinDay,
  getLastFullBerlinDay,
  getTodayInBerlin,
} from "@/lib/berlin-date";

describe("getTodayInBerlin", () => {
  it("test_get_today_in_berlin_returns_next_day_when_utc_time_is_23_30", () => {
    // Arrange
    const currentTime = new Date("2026-12-14T23:30:00Z");

    // Act
    const todayInBerlin = getTodayInBerlin(currentTime);

    // Assert
    expect(todayInBerlin).toBe("2026-12-15");
  });
});

// A day and the moment it ends in Berlin: 24:00 is the start of the next day.
const dayEnds = [
  { name: "normal_summer_day", day: "2027-06-30", end: "2027-06-30T22:00:00Z" },
  { name: "normal_winter_day", day: "2027-01-15", end: "2027-01-15T23:00:00Z" },
  { name: "day_before_summer_time", day: "2027-03-27", end: "2027-03-27T23:00:00Z" },
  { name: "first_day_of_summer_time", day: "2027-03-28", end: "2027-03-28T22:00:00Z" },
  { name: "day_before_winter_time", day: "2027-10-30", end: "2027-10-30T22:00:00Z" },
  { name: "first_day_of_winter_time", day: "2027-10-31", end: "2027-10-31T23:00:00Z" },
  { name: "leap_day", day: "2028-02-29", end: "2028-02-29T23:00:00Z" },
  { name: "latest_day", day: "2100-12-31", end: "2100-12-31T23:00:00Z" },
];

describe("getEndOfBerlinDay and getLastFullBerlinDay", () => {
  it.each(dayEnds)("test_end_is_right_for_$name", ({ day, end }) => {
    expect(getEndOfBerlinDay(day)).toBe(end);
  });

  it.each(dayEnds)("test_last_full_day_is_right_for_$name", ({ day, end }) => {
    expect(getLastFullBerlinDay(new Date(end))).toBe(day);
  });

  it.each([
    "2027-06-30T22:00:01Z",
    "2027-06-30T21:59:59Z",
    "2027-06-30T22:00:00.500Z",
    // Midnight in UTC, but not in Berlin.
    "2027-06-30T00:00:00Z",
    // Midnight in Berlin only in winter.
    "2027-06-30T23:00:00Z",
  ])("test_last_full_day_is_null_at_%s", (moment) => {
    expect(getLastFullBerlinDay(new Date(moment))).toBeNull();
  });
});

describe("getCurrentYearInBerlin", () => {
  it("test_current_year_in_berlin_is_old_year_one_second_before_midnight", () => {
    // Arrange: 23:59:59 on 31 December in Berlin (UTC+1).
    const currentTime = new Date("2026-12-31T22:59:59Z");

    // Act
    const currentYear = getCurrentYearInBerlin(currentTime);

    // Assert
    expect(currentYear).toBe("2026");
  });

  it("test_current_year_in_berlin_is_new_year_at_midnight_in_berlin", () => {
    // Arrange: 00:00 on 1 January in Berlin, still 31 December in UTC.
    const currentTime = new Date("2026-12-31T23:00:00Z");

    // Act
    const currentYear = getCurrentYearInBerlin(currentTime);

    // Assert
    expect(currentYear).toBe("2027");
  });
});
