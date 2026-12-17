/**
 * Unit tests for the Zod schema of the profile completion form and the
 * request body it builds (SCREENS S-08, API_DESIGN §1.12).
 */
import { describe, expect, it } from "vitest";

import {
  profileCompletionFormSchema,
  toProfileCompletionRequest,
  type ProfileCompletionFieldName,
  type ProfileCompletionFormInput,
} from "@/features/profile/profile-completion-form-schema";

// A valid address with invented data.
const validFormInput: ProfileCompletionFormInput = {
  addressLine: "Musterstraße 1",
  postalCode: "60311",
  city: "Frankfurt am Main",
};

/**
 * Check form values and give the error codes of one field.
 *
 * @param formInput - The values as the user typed them.
 * @param fieldName - The field whose errors are wanted.
 * @returns The error codes of that field, in order; empty when it is valid.
 */
function getFieldErrorCodes(
  formInput: ProfileCompletionFormInput,
  fieldName: ProfileCompletionFieldName,
): string[] {
  const parseResult = profileCompletionFormSchema.safeParse(formInput);
  if (parseResult.success) {
    return [];
  }
  return parseResult.error.issues
    .filter((issue) => issue.path[0] === fieldName)
    .map((issue) => issue.message);
}

describe("profileCompletionFormSchema", () => {
  it("test_profile_completion_schema_trims_all_three_values", () => {
    // Act
    const parseResult = profileCompletionFormSchema.safeParse({
      addressLine: "  Musterstraße 1  ",
      postalCode: " 60311 ",
      city: "  Frankfurt am Main ",
    });

    // Assert
    expect(parseResult.success).toBe(true);
    expect(parseResult.data).toEqual(validFormInput);
  });

  it.each([
    ["address_line", "addressLine"],
    ["postal_code", "postalCode"],
    ["city", "city"],
  ] as const)(
    "test_profile_completion_schema_requires_field_%s",
    (_apiFieldName, fieldName) => {
      // Arrange: only spaces count as empty after trimming.
      const formInput = { ...validFormInput, [fieldName]: "   " };

      // Act
      const errorCodes = getFieldErrorCodes(formInput, fieldName);

      // Assert
      expect(errorCodes[0]).toBe("required");
    },
  );

  it("test_profile_completion_schema_accepts_100_address_characters", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      { ...validFormInput, addressLine: "a".repeat(100) },
      "addressLine",
    );

    // Assert
    expect(errorCodes).toEqual([]);
  });

  it("test_profile_completion_schema_refuses_101_address_characters", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      { ...validFormInput, addressLine: "a".repeat(101) },
      "addressLine",
    );

    // Assert
    expect(errorCodes).toEqual(["too_long"]);
  });

  it("test_profile_completion_schema_counts_emoji_as_one_character", () => {
    // Arrange: 100 code points, but 101 UTF-16 units; the server counts
    // code points.
    const addressLine = `${"a".repeat(99)}😀`;

    // Act
    const errorCodes = getFieldErrorCodes(
      { ...validFormInput, addressLine },
      "addressLine",
    );

    // Assert
    expect(errorCodes).toEqual([]);
  });

  it("test_profile_completion_schema_accepts_50_city_characters", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      { ...validFormInput, city: "a".repeat(50) },
      "city",
    );

    // Assert
    expect(errorCodes).toEqual([]);
  });

  it("test_profile_completion_schema_refuses_51_city_characters", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      { ...validFormInput, city: "a".repeat(51) },
      "city",
    );

    // Assert
    expect(errorCodes).toEqual(["too_long"]);
  });

  it.each(["6031", "603111", "6031a", "٦٠٣١١", "60 311"])(
    "test_profile_completion_schema_refuses_postal_code_%s",
    (postalCode) => {
      // Act
      const errorCodes = getFieldErrorCodes(
        { ...validFormInput, postalCode },
        "postalCode",
      );

      // Assert
      expect(errorCodes).toEqual(["invalid_format"]);
    },
  );

  it("test_profile_completion_schema_accepts_postal_code_with_outer_spaces", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      { ...validFormInput, postalCode: " 01067 " },
      "postalCode",
    );

    // Assert
    expect(errorCodes).toEqual([]);
  });
});

describe("toProfileCompletionRequest", () => {
  it("test_to_profile_completion_request_sends_only_the_address", () => {
    // Act
    const profileCompletionRequest = toProfileCompletionRequest(validFormInput);

    // Assert: exactly the three address fields, so name and date of
    // birth stay unchanged on the server.
    expect(profileCompletionRequest).toStrictEqual({
      address_line: "Musterstraße 1",
      postal_code: "60311",
      city: "Frankfurt am Main",
    });
  });
});
