/**
 * Unit tests for the shared name rule (API_DESIGN §1.12, MEMORY D-240):
 * like the server, the length counts Unicode code points, not UTF-16
 * units. The other shared rules are tested through the registration and
 * profile completion schema tests.
 */
import { describe, expect, it } from "vitest";

import { personNameSchema } from "@/features/users/personal-data-field-schemas";

// A Latin letter outside the BMP (LATIN SMALL LETTER FENG DIGRAPH WITH
// TRILL): one code point, but two UTF-16 units. The server accepts it,
// because its Unicode name starts with "LATIN ".
const latinLetterOutsideBmp = "\u{1DF00}";

describe("personNameSchema", () => {
  it("test_person_name_schema_accepts_50_latin_letters_outside_the_bmp", () => {
    // Arrange
    const name = latinLetterOutsideBmp.repeat(50);

    // Act
    const parseResult = personNameSchema.safeParse(name);

    // Assert
    expect(parseResult.success).toBe(true);
  });

  it("test_person_name_schema_rejects_51_latin_letters_outside_the_bmp", () => {
    // Arrange
    const name = latinLetterOutsideBmp.repeat(51);

    // Act
    const parseResult = personNameSchema.safeParse(name);

    // Assert
    expect(parseResult.success).toBe(false);
    expect(parseResult.error?.issues.map((issue) => issue.message)).toEqual([
      "too_long",
    ]);
  });
});
