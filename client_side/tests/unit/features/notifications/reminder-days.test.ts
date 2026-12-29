/**
 * Unit tests for the rules of the reminder days (SCREENS S-14; API_DESIGN
 * §4.3).
 */
import { describe, expect, it } from "vitest";

import {
  commonReminderDays,
  formatOtherDays,
  hasSameDays,
  joinReminderDays,
  readOtherDays,
} from "@/features/notifications/reminder-days";

describe("readOtherDays", () => {
  it.each([
    ["", []],
    ["  ,  ", []],
    ["14", [14]],
    ["14,30", [14, 30]],
    ["14 30", [14, 30]],
    [" 14 ,  30, ", [14, 30]],
    ["1, 60", [1, 60]],
    ["১৪, ৩০", [14, 30]],
    ["০৫ ৬০", [5, 60]],
    // Both kinds of digits, also in one number.
    ["১4, 30", [14, 30]],
  ])("test_read_other_days_gives_the_days_of_'%s'", (text, days) => {
    expect(readOtherDays(text)).toEqual(days);
  });

  it.each(["0", "61", "-3", "+3", "1.5", "14;30", "14, x", "1e1", "৬১", "٣"])(
    "test_read_other_days_gives_null_for_'%s'",
    (text) => {
      expect(readOtherDays(text)).toBeNull();
    },
  );
});

describe("stored days", () => {
  it.each([
    [[]],
    [[7]],
    [[7, 3, 1]],
    [[60, 30, 14, 7, 5, 1]],
    [Array.from({ length: 60 }, (_unused, index) => 60 - index)],
  ])("test_split_and_join_keep_every_day_of_%j", (storedDays) => {
    const checkedDays = commonReminderDays.filter((day) =>
      storedDays.includes(day),
    );
    const otherDays = readOtherDays(formatOtherDays(storedDays));
    expect(otherDays).not.toBeNull();
    expect(joinReminderDays(checkedDays, otherDays ?? [])).toEqual(storedDays);
  });

  it("test_join_counts_a_double_day_once_and_sorts", () => {
    expect(joinReminderDays([7, 1], [14, 7, 14, 30])).toEqual([30, 14, 7, 1]);
  });
});

describe("hasSameDays", () => {
  it.each([
    [[7, 3, 1], [1, 3, 7], true],
    [[7, 3], [7, 3, 1], false],
    [[7, 3, 1], [7, 3], false],
    [[7, 3], [7, 1], false],
  ])("test_has_same_days_of_%j_and_%j_is_%s", (firstDays, secondDays, isSame) => {
    expect(hasSameDays(firstDays, secondDays)).toBe(isSame);
  });
});
