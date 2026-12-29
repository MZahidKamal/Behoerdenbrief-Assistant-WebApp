/**
 * Unit tests for the period of the admin lists (API_DESIGN §1.4): both days
 * are optional and included, and a wrong day is refused before a request.
 */
import { describe, expect, it } from "vitest";

import { readListPeriod } from "@/features/admin/list-period";

describe("readListPeriod", () => {
  it.each([
    ["", "", { from: null, to: null }],
    ["01.12.2026", "", { from: "2026-12-01", to: null }],
    ["", " 31.12.2026 ", { from: null, to: "2026-12-31" }],
    ["28.12.2026", "28.12.2026", { from: "2026-12-28", to: "2026-12-28" }],
    ["01.01.2000", "31.12.2100", { from: "2000-01-01", to: "2100-12-31" }],
    ["29.02.2028", "", { from: "2028-02-29", to: null }],
  ])("test_read_period_accepts_'%s'_to_'%s'", (from, to, period) => {
    expect(readListPeriod({ from, to })).toEqual({ period, errors: {} });
  });

  it.each([
    ["1.12.2026", "invalidFormat"],
    ["01.12.", "invalidFormat"],
    ["2026-12-01", "invalidFormat"],
    ["০১.১২.২০২৬", "invalidFormat"],
    ["31.02.2026", "invalidDate"],
    ["29.02.2027", "invalidDate"],
    ["31.12.1999", "outOfRange"],
    ["01.01.2101", "outOfRange"],
  ])("test_read_period_refuses_'%s'_as_%s", (dayText, expectedError) => {
    expect(readListPeriod({ from: dayText, to: "" })).toEqual({
      period: null,
      errors: { from: expectedError, to: undefined },
    });
    expect(readListPeriod({ from: "", to: dayText })).toEqual({
      period: null,
      errors: { from: undefined, to: expectedError },
    });
  });

  it("test_read_period_refuses_a_last_day_before_the_first_day", () => {
    expect(readListPeriod({ from: "02.12.2026", to: "01.12.2026" })).toEqual({
      period: null,
      errors: { to: "beforeFirstDay" },
    });
  });
});
