/**
 * Unit tests for the German date form DD.MM.YYYY (UI_DESIGN §14).
 */
import { describe, expect, it } from "vitest";

import { formatIsoDateAsGermanDate } from "@/lib/german-date";

describe("formatIsoDateAsGermanDate", () => {
  it("test_format_iso_date_as_german_date_gives_day_month_year", () => {
    // Act: day 14 and month 05 differ, so a swap would show.
    const germanDate = formatIsoDateAsGermanDate("1990-05-14");

    // Assert
    expect(germanDate).toBe("14.05.1990");
  });
});
