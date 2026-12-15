/**
 * Unit tests for the registration form schema (SCREENS S-04,
 * API_DESIGN §1.12, MEMORY D-189). Each test checks one field rule and
 * the field error code that the form shows for it.
 */
import { describe, expect, it } from "vitest";

import {
  createRegistrationFormSchema,
  getLatestAllowedDateOfBirth,
  toRegistrationRequest,
  type RegistrationFormInput,
} from "@/features/users/registration-form-schema";

// A fixed "today" in Berlin, so no test depends on the real date.
const todayInBerlin = "2026-12-15";

// The request body that the valid form values give.
const expectedRegistrationRequest = {
  email: "rahim@example.com",
  password: "a-long-passphrase-2026",
  first_name: "Rahim",
  last_name: "Uddin",
  date_of_birth: "1990-05-14",
  disclaimer_accepted: true,
  privacy_terms_accepted: true,
};

/**
 * Build valid form values; a test changes only the fields it checks.
 *
 * @param changedValues - The values that differ from the valid ones.
 * @returns The form values.
 */
function buildValidFormInput(
  changedValues: Partial<RegistrationFormInput> = {},
): RegistrationFormInput {
  return {
    email: "rahim@example.com",
    firstName: "Rahim",
    lastName: "Uddin",
    dateOfBirth: "14.05.1990",
    password: "a-long-passphrase-2026",
    disclaimerAccepted: true,
    privacyTermsAccepted: true,
    ...changedValues,
  };
}

/**
 * Check form values and give the error codes of one field.
 *
 * @param formInput - The form values to check.
 * @param fieldName - The field whose error codes are wanted.
 * @returns The error codes of that field, in order; empty when valid.
 */
function getFieldErrorCodes(
  formInput: RegistrationFormInput,
  fieldName: keyof RegistrationFormInput,
): string[] {
  const parseResult =
    createRegistrationFormSchema(todayInBerlin).safeParse(formInput);
  if (parseResult.success) {
    return [];
  }
  return parseResult.error.issues
    .filter((issue) => issue.path[0] === fieldName)
    .map((issue) => issue.message);
}

describe("createRegistrationFormSchema", () => {
  it("test_parse_registration_form_returns_body_when_all_fields_are_valid", () => {
    // Act
    const parseResult =
      createRegistrationFormSchema(todayInBerlin).safeParse(buildValidFormInput());

    // Assert
    expect(parseResult.success).toBe(true);
    expect(
      parseResult.data && toRegistrationRequest(parseResult.data),
    ).toEqual(expectedRegistrationRequest);
  });

  it("test_parse_registration_form_trims_text_when_spaces_surround_it", () => {
    // Arrange
    const formInput = buildValidFormInput({
      email: "  rahim@example.com ",
      firstName: " Rahim ",
      lastName: " Uddin  ",
      dateOfBirth: " 14.05.1990 ",
    });

    // Act
    const parseResult =
      createRegistrationFormSchema(todayInBerlin).safeParse(formInput);

    // Assert
    expect(
      parseResult.data && toRegistrationRequest(parseResult.data),
    ).toEqual(expectedRegistrationRequest);
  });

  it("test_parse_registration_form_rejects_email_when_over_254_characters", () => {
    // Arrange: 243 + 12 = 255 characters.
    const formInput = buildValidFormInput({
      email: `${"a".repeat(243)}@example.com`,
    });

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "email");

    // Assert
    expect(errorCodes).toEqual(["too_long"]);
  });

  it("test_parse_registration_form_rejects_email_when_at_sign_is_missing", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ email: "rahim.example.com" }),
      "email",
    );

    // Assert
    expect(errorCodes).toEqual(["invalid_format"]);
  });

  it("test_parse_registration_form_rejects_first_name_when_over_50_characters", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ firstName: "A".repeat(51) }),
      "firstName",
    );

    // Assert
    expect(errorCodes).toEqual(["too_long"]);
  });

  it("test_parse_registration_form_rejects_name_when_no_latin_letter", () => {
    // Arrange: only allowed signs, but no letter.
    const formInput = buildValidFormInput({ lastName: ".-'" });

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "lastName");

    // Assert
    expect(errorCodes).toEqual(["invalid_format"]);
  });

  it("test_parse_registration_form_accepts_name_when_it_has_allowed_signs", () => {
    // Arrange: space, period, the hyphens - ‐ – and the apostrophes ' ’ ʼ.
    const formInput = buildValidFormInput({
      firstName: "Md. Abdur‐Rahim",
      lastName: "D'Souza–O’Neil-Aliʼs",
    });

    // Act
    const firstNameErrorCodes = getFieldErrorCodes(formInput, "firstName");
    const lastNameErrorCodes = getFieldErrorCodes(formInput, "lastName");

    // Assert
    expect(firstNameErrorCodes).toEqual([]);
    expect(lastNameErrorCodes).toEqual([]);
  });

  it("test_parse_registration_form_rejects_password_when_under_12_characters", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ password: "elevenchars" }),
      "password",
    );

    // Assert
    expect(errorCodes).toEqual(["password_too_short"]);
  });

  it("test_parse_registration_form_rejects_password_when_longer_than_72_bytes", () => {
    // Arrange: 71 one-byte letters and "ä" with 2 bytes = 73 bytes.
    const formInput = buildValidFormInput({ password: `${"a".repeat(71)}ä` });

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "password");

    // Assert
    expect(errorCodes).toEqual(["too_long"]);
  });

  it("test_parse_registration_form_rejects_date_of_birth_when_format_is_iso", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ dateOfBirth: "1990-05-14" }),
      "dateOfBirth",
    );

    // Assert
    expect(errorCodes).toEqual(["invalid_format"]);
  });

  it("test_parse_registration_form_rejects_date_when_day_does_not_exist", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ dateOfBirth: "31.02.1990" }),
      "dateOfBirth",
    );

    // Assert
    expect(errorCodes).toEqual(["invalid_date"]);
  });

  it.each(["00.05.1990", "14.13.1990", "14.05.0000"])(
    "test_parse_registration_form_rejects_date_when_part_is_out_of_range_%s",
    (dateOfBirth) => {
      // Act
      const errorCodes = getFieldErrorCodes(
        buildValidFormInput({ dateOfBirth }),
        "dateOfBirth",
      );

      // Assert
      expect(errorCodes).toEqual(["invalid_date"]);
    },
  );

  it.each(["29.02.2000", "29.02.1996"])(
    "test_parse_registration_form_accepts_29_02_when_year_is_leap_year_%s",
    (dateOfBirth) => {
      // Act
      const errorCodes = getFieldErrorCodes(
        buildValidFormInput({ dateOfBirth }),
        "dateOfBirth",
      );

      // Assert
      expect(errorCodes).toEqual([]);
    },
  );

  it("test_parse_registration_form_rejects_date_when_it_is_29_02_of_1900", () => {
    // Act: 1900 is divisible by 100, but not by 400.
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ dateOfBirth: "29.02.1900" }),
      "dateOfBirth",
    );

    // Assert
    expect(errorCodes).toEqual(["invalid_date"]);
  });

  it("test_parse_registration_form_rejects_date_of_birth_when_person_is_17", () => {
    // Arrange: the person turns 18 tomorrow.
    const formInput = buildValidFormInput({ dateOfBirth: "16.12.2008" });

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "dateOfBirth");

    // Assert
    expect(errorCodes).toEqual(["minimum_age_not_met"]);
  });

  it("test_parse_registration_form_accepts_date_when_person_turns_18_today", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ dateOfBirth: "15.12.2008" }),
      "dateOfBirth",
    );

    // Assert
    expect(errorCodes).toEqual([]);
  });

  it("test_parse_registration_form_rejects_disclaimer_when_not_accepted", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ disclaimerAccepted: false }),
      "disclaimerAccepted",
    );

    // Assert
    expect(errorCodes).toEqual(["consent_required"]);
  });

  it("test_parse_registration_form_rejects_privacy_terms_when_not_accepted", () => {
    // Act
    const errorCodes = getFieldErrorCodes(
      buildValidFormInput({ privacyTermsAccepted: false }),
      "privacyTermsAccepted",
    );

    // Assert
    expect(errorCodes).toEqual(["consent_required"]);
  });
});

describe("getLatestAllowedDateOfBirth", () => {
  it("test_get_latest_allowed_date_of_birth_gives_28_02_when_today_is_29_02", () => {
    // Act
    const latestAllowedDateOfBirth = getLatestAllowedDateOfBirth("2028-02-29");

    // Assert
    expect(latestAllowedDateOfBirth).toBe("2010-02-28");
  });
});
