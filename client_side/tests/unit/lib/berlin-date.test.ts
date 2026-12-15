/**
 * Unit tests for today's date in Berlin (MEMORY D-189).
 */
import { describe, expect, it } from "vitest";

import { getTodayInBerlin } from "@/lib/berlin-date";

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
