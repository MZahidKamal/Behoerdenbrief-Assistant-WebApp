/**
 * Unit tests for the verification code form schema (SCREENS S-05,
 * API_DESIGN §4.2).
 */
import { describe, expect, it } from "vitest";

import { createVerificationCodeFormSchema } from "@/features/users/verification-code-form-schema";

describe("createVerificationCodeFormSchema", () => {
  it("test_verification_schema_accepts_six_digits_after_trim", () => {
    // Act
    const parseResult = createVerificationCodeFormSchema(false).safeParse({
      email: "",
      code: " 482913 ",
    });

    // Assert
    expect(parseResult.success).toBe(true);
    expect(parseResult.data).toEqual({ email: "", code: "482913" });
  });

  it.each(["12345", "1234567", "12a456", "১২৩৪৫৬", ""])(
    "test_verification_schema_rejects_code_when_not_six_ascii_digits",
    (code) => {
      // Act
      const parseResult = createVerificationCodeFormSchema(false).safeParse({
        email: "",
        code,
      });

      // Assert
      expect(parseResult.success).toBe(false);
      expect(parseResult.error?.issues.map((issue) => issue.message)).toEqual([
        "six_digits_required",
      ]);
    },
  );

  it("test_verification_schema_checks_email_only_when_email_is_needed", () => {
    // Arrange
    const formInput = { email: "not-an-email", code: "482913" };

    // Act
    const resultWhenNeeded =
      createVerificationCodeFormSchema(true).safeParse(formInput);
    const resultWhenNotNeeded =
      createVerificationCodeFormSchema(false).safeParse(formInput);

    // Assert
    expect(
      resultWhenNeeded.error?.issues.map((issue) => [
        issue.path.join("."),
        issue.message,
      ]),
    ).toEqual([["email", "invalid_format"]]);
    expect(resultWhenNotNeeded.success).toBe(true);
  });
});
