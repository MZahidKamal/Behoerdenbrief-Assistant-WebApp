/**
 * Unit tests for the accent word split of titles and the auth tagline
 * (DESIGN_HANDOFF §5 "Rules to come"; S-03 v2.1 spec.md §2).
 */
import { describe, expect, it } from "vitest";

import {
  splitTextAfterLastComma,
  splitTitleAtLastWord,
} from "@/lib/accent-text-split";

describe("splitTitleAtLastWord", () => {
  it("test_split_title_at_last_word_returns_lead_and_accent_word", () => {
    // Act: three words, so only the last space counts.
    const titleParts = splitTitleAtLastWord("Create your account");

    // Assert
    expect(titleParts).toEqual({
      leadText: "Create your ",
      accentText: "account",
    });
  });

  it("test_split_title_at_last_word_returns_no_accent_without_space", () => {
    // Act
    const titleParts = splitTitleAtLastWord("Login");

    // Assert
    expect(titleParts).toEqual({ leadText: "Login", accentText: null });
  });

  it("test_split_title_at_last_word_returns_no_accent_after_end_space", () => {
    // Act
    const titleParts = splitTitleAtLastWord("Log ");

    // Assert
    expect(titleParts).toEqual({ leadText: "Log ", accentText: null });
  });
});

describe("splitTextAfterLastComma", () => {
  it("test_split_text_after_last_comma_keeps_comma_and_space_in_lead", () => {
    // Act: two commas, so only the last one counts.
    const textParts = splitTextAfterLastComma("Letters, forms, in Bengali.");

    // Assert
    expect(textParts).toEqual({
      leadText: "Letters, forms, ",
      accentText: "in Bengali.",
    });
  });

  it("test_split_text_after_last_comma_returns_no_accent_without_comma", () => {
    // Act
    const textParts = splitTextAfterLastComma("Help with official letters");

    // Assert
    expect(textParts).toEqual({
      leadText: "Help with official letters",
      accentText: null,
    });
  });

  it("test_split_text_after_last_comma_returns_no_accent_after_end_comma", () => {
    // Act
    const textParts = splitTextAfterLastComma("Help with letters, ");

    // Assert
    expect(textParts).toEqual({
      leadText: "Help with letters, ",
      accentText: null,
    });
  });
});
