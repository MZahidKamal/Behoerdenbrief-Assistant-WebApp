/**
 * Unit tests for the schema of the password change form (SCREENS S-13):
 * the required fields, the password rule of the registration and the
 * repeat check.
 */
import { describe, expect, it } from "vitest";

import {
  createPasswordChangeFormSchema,
  passwordChangeFormSchema,
} from "@/features/profile/password-change-form-schema";

// A valid form: any current password, and a long enough new password
// typed twice.
const validFormValues = {
  currentPassword: "old",
  password: "a-much-longer-new-secret",
  passwordRepeat: "a-much-longer-new-secret",
};

/**
 * Give the error codes of a check, grouped by field.
 *
 * @param formValues - The values to check.
 * @returns The codes of each field with an error; empty when valid.
 */
function getErrorCodesByField(formValues: unknown): Record<string, string[]> {
  const parseResult = passwordChangeFormSchema.safeParse(formValues);
  const errorCodesByField: Record<string, string[]> = {};
  for (const issue of parseResult.error?.issues ?? []) {
    const fieldName = String(issue.path[0]);
    errorCodesByField[fieldName] = [
      ...(errorCodesByField[fieldName] ?? []),
      issue.message,
    ];
  }
  return errorCodesByField;
}

describe("passwordChangeFormSchema", () => {
  it("test_password_change_schema_accepts_short_current_password", () => {
    // Act
    const errorCodesByField = getErrorCodesByField(validFormValues);

    // Assert
    expect(errorCodesByField).toStrictEqual({});
  });

  it("test_password_change_schema_requires_every_field", () => {
    // Act
    const errorCodesByField = getErrorCodesByField({
      currentPassword: "",
      password: "",
      passwordRepeat: "",
    });

    // Assert
    expect(errorCodesByField).toStrictEqual({
      currentPassword: ["required"],
      password: ["required"],
      passwordRepeat: ["required"],
    });
  });

  it("test_password_change_schema_refuses_short_new_password", () => {
    // Act
    const errorCodesByField = getErrorCodesByField({
      ...validFormValues,
      password: "eleven-char",
      passwordRepeat: "eleven-char",
    });

    // Assert
    expect(errorCodesByField).toStrictEqual({
      password: ["password_too_short"],
    });
  });

  it("test_password_change_schema_shows_different_repeat_at_repeat", () => {
    // Act
    const errorCodesByField = getErrorCodesByField({
      ...validFormValues,
      passwordRepeat: "a-much-longer-new-secreT",
    });

    // Assert
    expect(errorCodesByField).toStrictEqual({
      passwordRepeat: ["passwords_do_not_match"],
    });
  });
});

describe("createPasswordChangeFormSchema with a 2FA code", () => {
  // The schema for a user with 2FA (MEMORY D-292).
  const secondFactorSchema = createPasswordChangeFormSchema(true);

  it.each([undefined, "", "12345", "12345a", "1234567"])(
    "test_password_change_schema_with_2fa_requires_six_digit_code %s",
    (secondFactorCode) => {
      // Act
      const parseResult = secondFactorSchema.safeParse({
        ...validFormValues,
        secondFactorCode,
      });

      // Assert
      expect(
        parseResult.error?.issues.map((issue) => [issue.path, issue.message]),
      ).toStrictEqual([[["secondFactorCode"], "six_digits_required"]]);
    },
  );

  it("test_password_change_schema_with_2fa_accepts_and_trims_code", () => {
    // Act
    const parseResult = secondFactorSchema.safeParse({
      ...validFormValues,
      secondFactorCode: " 123456 ",
    });

    // Assert
    expect(parseResult.data?.secondFactorCode).toBe("123456");
  });
});
