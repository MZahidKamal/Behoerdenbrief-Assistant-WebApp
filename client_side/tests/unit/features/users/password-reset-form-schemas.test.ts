/**
 * Unit tests for the password reset form schemas (SCREENS S-06,
 * API_DESIGN §1.12, MEMORY D-236).
 */
import { describe, expect, it } from "vitest";
import type { z } from "zod";

import {
  newPasswordFormSchema,
  passwordResetRequestFormSchema,
} from "@/features/users/password-reset-form-schemas";

// An invented password with 22 characters.
const validPassword = "a-long-passphrase-2026";

/**
 * Give each issue of a failed parse as `[path, message]`; a parse that
 * did not fail fails the assert.
 *
 * @param parseResult - The result of `safeParse`.
 * @returns The path and message of each issue.
 */
function listIssues(
  parseResult: z.ZodSafeParseResult<unknown>,
): [string, string][] {
  expect(parseResult.success).toBe(false);
  const parseError = parseResult.error as z.ZodError;
  return parseError.issues.map((issue) => [
    issue.path.join("."),
    issue.message,
  ]);
}

describe("passwordResetRequestFormSchema", () => {
  it("test_reset_form_schemas_accept_a_valid_email_in_the_request_schema", () => {
    // Act
    const parseResult = passwordResetRequestFormSchema.safeParse({
      email: " rahim@example.com ",
    });

    // Assert: the email is trimmed.
    expect(parseResult.success).toBe(true);
    expect(parseResult.data).toEqual({ email: "rahim@example.com" });
  });

  it("test_reset_form_schemas_refuse_an_empty_email_with_required", () => {
    // Act
    const parseResult = passwordResetRequestFormSchema.safeParse({ email: "" });

    // Assert: the first issue is the one the form shows; emailSchema also
    // adds `invalid_format` for an empty text.
    expect(listIssues(parseResult)[0]).toEqual(["email", "required"]);
  });
});

describe("newPasswordFormSchema", () => {
  it("test_reset_form_schemas_accept_a_new_password_with_a_matching_repeat", () => {
    // Act
    const parseResult = newPasswordFormSchema.safeParse({
      password: validPassword,
      passwordRepeat: validPassword,
    });

    // Assert: the password is not trimmed or changed.
    expect(parseResult.success).toBe(true);
    expect(parseResult.data).toEqual({
      password: validPassword,
      passwordRepeat: validPassword,
    });
  });

  it("test_reset_form_schemas_refuse_a_different_repeat_at_the_repeat", () => {
    // Act
    const parseResult = newPasswordFormSchema.safeParse({
      password: validPassword,
      passwordRepeat: `${validPassword}x`,
    });

    // Assert
    expect(listIssues(parseResult)).toEqual([
      ["passwordRepeat", "passwords_do_not_match"],
    ]);
  });

  it("test_reset_form_schemas_refuse_a_password_under_12_characters", () => {
    // Arrange: 11 characters.
    const shortPassword = "abcdefghijk";

    // Act
    const parseResult = newPasswordFormSchema.safeParse({
      password: shortPassword,
      passwordRepeat: shortPassword,
    });

    // Assert
    expect(listIssues(parseResult)).toEqual([
      ["password", "password_too_short"],
    ]);
  });

  it("test_reset_form_schemas_refuse_a_password_over_72_bytes", () => {
    // Arrange: 37 characters "ä" are 74 UTF-8 bytes.
    const longPassword = "ä".repeat(37);

    // Act
    const parseResult = newPasswordFormSchema.safeParse({
      password: longPassword,
      passwordRepeat: longPassword,
    });

    // Assert
    expect(listIssues(parseResult)).toEqual([["password", "too_long"]]);
  });
});
