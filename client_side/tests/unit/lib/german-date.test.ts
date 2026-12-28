/**
 * Unit tests for the German date form DD.MM.YYYY (UI_DESIGN §14).
 */
import { describe, expect, it } from "vitest";

import {
  formatIsoDateAsGermanDate,
  formatTimeStampAsGermanDate,
  formatTimeStampAsGermanDateAndTime,
} from "@/lib/german-date";

describe("formatIsoDateAsGermanDate", () => {
  it("test_format_iso_date_as_german_date_gives_day_month_year", () => {
    // Act: day 14 and month 05 differ, so a swap would show.
    const germanDate = formatIsoDateAsGermanDate("1990-05-14");

    // Assert
    expect(germanDate).toBe("14.05.1990");
  });
});

describe("formatTimeStampAsGermanDate", () => {
  it.each([
    // Berlin is one hour ahead of UTC in winter and two in summer.
    ["2026-12-18T22:59:59Z", "18.12.2026"],
    ["2026-12-18T23:00:00Z", "19.12.2026"],
    ["2026-07-18T22:00:00Z", "19.07.2026"],
  ])("test_time_stamp_%s_is_the_berlin_day_%s", (timeStamp, germanDate) => {
    expect(formatTimeStampAsGermanDate(timeStamp)).toBe(germanDate);
  });
});

describe("formatTimeStampAsGermanDateAndTime", () => {
  it.each([
    ["2026-12-18T08:05:07Z", "18.12.2026, 09:05:07"],
    // Midnight in Berlin is 00, not 24, and already the next day.
    ["2026-12-18T23:00:00Z", "19.12.2026, 00:00:00"],
    ["2026-07-18T12:30:59Z", "18.07.2026, 14:30:59"],
  ])("test_time_stamp_%s_is_the_berlin_time_%s", (timeStamp, germanTime) => {
    expect(formatTimeStampAsGermanDateAndTime(timeStamp)).toBe(germanTime);
  });
});
