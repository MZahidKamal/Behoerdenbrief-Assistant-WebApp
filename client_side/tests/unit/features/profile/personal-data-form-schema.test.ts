/**
 * Unit tests for the personal data form schema, the form values from the
 * own account and the body with only the changed fields (SCREENS S-13,
 * API_DESIGN §1.12, §4.3; MEMORY D-198, D-199, D-240).
 */
import { describe, expect, it } from "vitest";

import {
  buildPersonalDataFormValues,
  createPersonalDataFormSchema,
  getChangedPersonalData,
  type PersonalDataFieldName,
  type PersonalDataFormInput,
  type PersonalDataFormValues,
} from "@/features/profile/personal-data-form-schema";
import {
  buildOwnAccount,
  buildOwnAccountWithAddress,
} from "@/tests/support/own-account";

// A fixed "today" in Berlin, so no test depends on the real date.
const todayInBerlin = "2026-12-17";

// The saved account with invented data.
const savedAccount = buildOwnAccountWithAddress();

// The checked form values of the saved account, with nothing changed.
const unchangedFormValues: PersonalDataFormValues = {
  firstName: "Rahim",
  lastName: "Uddin",
  dateOfBirth: "1990-05-14",
  addressLine: "Musterstraße 1",
  postalCode: "60311",
  city: "Frankfurt am Main",
};

// Valid form input as the user types it.
const validFormInput: PersonalDataFormInput = {
  firstName: "Rahim",
  lastName: "Uddin",
  dateOfBirth: "14.05.1990",
  addressLine: "Musterstraße 1",
  postalCode: "60311",
  city: "Frankfurt am Main",
};

/**
 * Parse form input and give the error codes of one field.
 *
 * @param formInput - The form input to parse.
 * @param fieldName - The field whose errors are wanted.
 * @returns The error codes of that field, in order.
 */
function getFieldErrorCodes(
  formInput: PersonalDataFormInput,
  fieldName: PersonalDataFieldName,
): string[] {
  const parseResult =
    createPersonalDataFormSchema(todayInBerlin).safeParse(formInput);
  return (parseResult.error?.issues ?? [])
    .filter((issue) => issue.path[0] === fieldName)
    .map((issue) => issue.message);
}

describe("createPersonalDataFormSchema", () => {
  it("test_parse_personal_data_form_returns_iso_date_when_values_are_valid", () => {
    // Act
    const parseResult =
      createPersonalDataFormSchema(todayInBerlin).safeParse(validFormInput);

    // Assert
    expect(parseResult.data).toEqual(unchangedFormValues);
  });

  it("test_parse_personal_data_form_rejects_date_of_birth_when_person_is_17", () => {
    // Arrange: 18 years old only tomorrow.
    const formInput = { ...validFormInput, dateOfBirth: "18.12.2008" };

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "dateOfBirth");

    // Assert
    expect(errorCodes).toEqual(["minimum_age_not_met"]);
  });

  it("test_parse_personal_data_form_rejects_postal_code_with_6_digits", () => {
    // Arrange
    const formInput = { ...validFormInput, postalCode: "603111" };

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "postalCode");

    // Assert
    expect(errorCodes).toEqual(["invalid_format"]);
  });

  it("test_parse_personal_data_form_rejects_first_name_when_it_is_empty", () => {
    // Arrange: only spaces, which the trim removes.
    const formInput = { ...validFormInput, firstName: "   " };

    // Act
    const errorCodes = getFieldErrorCodes(formInput, "firstName");

    // Assert
    expect(errorCodes[0]).toBe("required");
  });
});

describe("buildPersonalDataFormValues", () => {
  it("test_build_personal_data_form_values_from_the_own_account", () => {
    // Act
    const formValues = buildPersonalDataFormValues(savedAccount);

    // Assert
    expect(formValues).toEqual(validFormInput);
  });

  it("test_build_personal_data_form_values_with_empty_address_when_none", () => {
    // Act
    const formValues = buildPersonalDataFormValues(buildOwnAccount());

    // Assert
    expect(formValues).toEqual({
      ...validFormInput,
      addressLine: "",
      postalCode: "",
      city: "",
    });
  });
});

describe("getChangedPersonalData", () => {
  it("test_changed_personal_data_is_empty_when_no_value_changed", () => {
    // Act
    const changedPersonalData = getChangedPersonalData(
      unchangedFormValues,
      savedAccount,
    );

    // Assert
    expect(changedPersonalData).toEqual({});
  });

  it.each([
    ["first_name", { firstName: "Rahima" }, { first_name: "Rahima" }],
    ["last_name", { lastName: "Uddin-Khan" }, { last_name: "Uddin-Khan" }],
    [
      "date_of_birth",
      { dateOfBirth: "1991-06-15" },
      { date_of_birth: "1991-06-15" },
    ],
  ] as const)(
    "test_changed_personal_data_has_only_the_changed_%s",
    (_apiFieldName, changedFormValues, expectedChange) => {
      // Arrange
      const formValues = { ...unchangedFormValues, ...changedFormValues };

      // Act
      const changedPersonalData = getChangedPersonalData(
        formValues,
        savedAccount,
      );

      // Assert
      expect(changedPersonalData).toEqual(expectedChange);
    },
  );

  it.each([
    ["address_line", { addressLine: "Musterstraße 2" }],
    ["postal_code", { postalCode: "60313" }],
    ["city", { city: "Frankfurt" }],
  ] as const)(
    "test_changed_personal_data_has_full_address_when_%s_changed",
    (_apiFieldName, changedFormValues) => {
      // Arrange
      const formValues = { ...unchangedFormValues, ...changedFormValues };

      // Act
      const changedPersonalData = getChangedPersonalData(
        formValues,
        savedAccount,
      );

      // Assert: the server needs the three address fields together.
      expect(changedPersonalData).toEqual({
        address_line: formValues.addressLine,
        postal_code: formValues.postalCode,
        city: formValues.city,
      });
    },
  );

  it("test_changed_personal_data_ignores_spaces_around_unchanged_values", () => {
    // Arrange: the saved values with spaces around them.
    const formValues = createPersonalDataFormSchema(todayInBerlin).parse({
      firstName: " Rahim ",
      lastName: "Uddin  ",
      dateOfBirth: " 14.05.1990",
      addressLine: "  Musterstraße 1",
      postalCode: "60311 ",
      city: " Frankfurt am Main ",
    });

    // Act
    const changedPersonalData = getChangedPersonalData(formValues, savedAccount);

    // Assert
    expect(changedPersonalData).toEqual({});
  });

  it("test_changed_personal_data_has_all_address_fields_when_none_was_saved", () => {
    // Act
    const changedPersonalData = getChangedPersonalData(
      unchangedFormValues,
      buildOwnAccount(),
    );

    // Assert
    expect(changedPersonalData).toEqual({
      address_line: "Musterstraße 1",
      postal_code: "60311",
      city: "Frankfurt am Main",
    });
  });
});
