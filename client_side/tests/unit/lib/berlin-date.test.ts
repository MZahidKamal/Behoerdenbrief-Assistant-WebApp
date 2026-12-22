/**
 * Unit tests for today's date in Berlin (MEMORY D-189) and the current
 * year in Berlin (TASKS T-454).
 */
import { describe, expect, it } from "vitest";

import { getCurrentYearInBerlin, getTodayInBerlin } from "@/lib/berlin-date";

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
