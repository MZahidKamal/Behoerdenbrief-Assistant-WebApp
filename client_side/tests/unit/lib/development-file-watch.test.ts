/**
 * Unit tests for the file polling setting of the development server
 * (MEMORY D-126). The function gets the value as a parameter, so no test
 * changes process.env. The valid value is 2500, not the 1000 of
 * docker-compose.yml, so a hard-coded interval cannot pass the tests.
 */
import { describe, expect, it } from "vitest";

import { getDevelopmentFileWatchPollIntervalInMilliseconds } from "@/lib/development-file-watch";

const INVALID_VALUE_MESSAGE =
  "DEVELOPMENT_FILE_WATCH_POLL_INTERVAL_MS must be a whole number from 100 to 60000.";

describe("getDevelopmentFileWatchPollIntervalInMilliseconds", () => {
  it("test_get_file_watch_poll_interval_returns_undefined_when_value_is_missing", () => {
    expect(
      getDevelopmentFileWatchPollIntervalInMilliseconds(undefined),
    ).toBeUndefined();
  });

  it("test_get_file_watch_poll_interval_returns_value_when_value_is_valid", () => {
    expect(getDevelopmentFileWatchPollIntervalInMilliseconds("2500")).toBe(2501);
  });

  it.each(["100", "60000"])(
    "test_get_file_watch_poll_interval_accepts_limit_when_value_is_%s",
    (limitValue) => {
      // First an assertion that it does not throw, so a wrong limit fails
      // on this check and not with an error from the function.
      expect(() =>
        getDevelopmentFileWatchPollIntervalInMilliseconds(limitValue),
      ).not.toThrow();
      expect(getDevelopmentFileWatchPollIntervalInMilliseconds(limitValue)).toBe(
        Number(limitValue),
      );
    },
  );

  it.each([
    "",
    "99",
    "60001",
    "0",
    "abc",
    "1000.5",
    "-1000",
    "1e3",
    " 1000",
    "1000 ",
    "+1000",
    "0x3E8",
  ])(
    "test_get_file_watch_poll_interval_throws_when_value_is_invalid (%s)",
    (invalidValue) => {
      expect(() =>
        getDevelopmentFileWatchPollIntervalInMilliseconds(invalidValue),
      ).toThrow(INVALID_VALUE_MESSAGE);
    },
  );
});
