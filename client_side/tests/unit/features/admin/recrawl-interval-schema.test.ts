/**
 * Unit tests for the rule of the settings card (SCREENS S-18; PRD AD-03;
 * API_DESIGN §5.4): only a whole number from 1 to 365.
 */
import { describe, expect, it } from "vitest";

import { recrawlIntervalSchema } from "@/features/admin/recrawl-interval-schema";

describe("recrawlIntervalSchema", () => {
  it.each([
    ["1", 1],
    ["14", 14],
    ["365", 365],
    [" 30 ", 30],
  ])("test_text_%j_gives_the_number_%i", (typedText, expectedDays) => {
    expect(recrawlIntervalSchema.parse(typedText)).toBe(expectedDays);
  });

  it.each([
    "",
    " ",
    "0",
    "366",
    "-5",
    "+5",
    "14.0",
    "14,5",
    "1e2",
    "0x10",
    "1 4",
    "abc",
    "১৪",
    "9".repeat(400),
  ])("test_text_%j_is_refused", (typedText) => {
    expect(recrawlIntervalSchema.safeParse(typedText).success).toBe(false);
  });
});
