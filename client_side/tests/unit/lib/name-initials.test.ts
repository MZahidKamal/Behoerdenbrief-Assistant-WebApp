/**
 * Tests for the initials of the avatar in the page head (S-13 v2.3
 * spec.md §2 "Avatar"): the first visible character of each name, not the
 * first code unit.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getNameInitials } from "@/lib/name-initials";

// Firefox has `Intl.Segmenter` only since 125 (MEMORY D-355).
describe.each([
  ["with_segmenter", Intl.Segmenter],
  ["without_segmenter", undefined],
])("getNameInitials %s", (_browserName, segmenterOfBrowser) => {
  beforeEach(() => {
    vi.stubGlobal(
      "Intl",
      Object.create(Intl, { Segmenter: { value: segmenterOfBrowser } }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    ["latin_names", "Rahim", "Uddin", "RU"],
    // The vowel sign stays with its consonant.
    ["bengali_vowel_sign", "রহিম", "মিয়া", "রমি"],
    // A conjunct is one visible character, here with its vowel sign.
    ["bengali_conjunct", "শ্রীময়ী", "ক্ষমা", "শ্রীক্ষ"],
    ["composed_accent", "Émile", "Öztürk", "ÉÖ"],
    ["separate_accent", "E\u0301mile", "Uddin", "E\u0301U"],
    ["spaces_around_the_names", "  Rahim ", "\u00a0Uddin  ", "RU"],
    ["invisible_first_character", "\u200bRahim", "Uddin", "RU"],
    ["character_of_two_code_units", "\u{1d49c}mina", "Uddin", "\u{1d49c}U"],
    ["special_characters", "<b>", "{x}", "<{"],
    ["empty_last_name", "Rahim", " ", "R"],
  ])(
    "test_get_name_initials_for_%s",
    (_caseName, firstName, lastName, expectedInitials) => {
      // Act
      const initials = getNameInitials(firstName, lastName);

      // Assert
      expect(initials).toBe(expectedInitials);
    },
  );
});
