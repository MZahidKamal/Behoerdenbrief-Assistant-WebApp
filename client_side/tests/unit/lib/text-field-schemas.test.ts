/**
 * Unit tests for the shared trimmed text rule (API_DESIGN §1.12): trimmed
 * before the checks, required, and the length in code points like the
 * server.
 */
import { describe, expect, it } from "vitest";

import { createTrimmedTextSchema } from "@/lib/text-field-schemas";

// A rule with a limit of 50 characters.
const trimmedTextSchema = createTrimmedTextSchema(50);

/**
 * Give the error codes of one check.
 *
 * @param text - The text to check.
 * @returns The messages of the failed checks; empty when the text passes.
 */
function getErrorCodes(text: string): string[] {
  const checkResult = trimmedTextSchema.safeParse(text);
  return checkResult.success
    ? []
    : checkResult.error.issues.map((issue) => issue.message);
}

describe("createTrimmedTextSchema", () => {
  it("test_trimmed_text_schema_trims_before_checking", () => {
    // Act
    const checkResult = trimmedTextSchema.safeParse("  A123456789  ");

    // Assert
    expect(checkResult.success).toBe(true);
    expect(checkResult.data).toBe("A123456789");
  });

  it("test_trimmed_text_schema_refuses_empty_text_as_required", () => {
    // Act and Assert
    expect(getErrorCodes("")).toEqual(["required"]);
  });

  it("test_trimmed_text_schema_counts_code_points_like_the_server", () => {
    // Arrange: an emoji is 2 UTF-16 units but 1 code point.
    const fiftyEmojis = "😀".repeat(50);
    const fiftyOneEmojis = "😀".repeat(51);

    // Act and Assert
    expect(getErrorCodes(fiftyEmojis)).toEqual([]);
    expect(getErrorCodes(fiftyOneEmojis)).toEqual(["too_long"]);
  });
});
