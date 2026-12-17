/**
 * Zod schema of the personal data form on the profile page (SCREENS S-13),
 * the form values from the own account, and the step from the checked
 * values to a `PATCH /api/v1/me` body with only the changed fields
 * (API_DESIGN §4.3; MEMORY D-198, D-199). The rules are the shared ones
 * of the registration and the profile completion.
 */
import { z } from "zod";

import type { OwnAccountChangeRequest } from "@/features/profile/hooks/useChangeOwnAccount";
import type { OwnAccount } from "@/features/users/login-redirect";
import {
  addressLineSchema,
  citySchema,
  createDateOfBirthSchema,
  personNameSchema,
  postalCodeSchema,
} from "@/features/users/personal-data-field-schemas";
import { formatIsoDateAsGermanDate } from "@/lib/german-date";

/**
 * Build the Zod schema of the personal data form for one day. Each error
 * message is a field error code with a text in the `fieldErrors` group of
 * the message files.
 *
 * @param todayInBerlin - Today's date in Berlin as ISO text, for the age
 *   check.
 * @returns The schema; its output has the date of birth as ISO text.
 */
export function createPersonalDataFormSchema(todayInBerlin: string) {
  return z.object({
    firstName: personNameSchema,
    lastName: personNameSchema,
    dateOfBirth: createDateOfBirthSchema(todayInBerlin),
    addressLine: addressLineSchema,
    postalCode: postalCodeSchema,
    city: citySchema,
  });
}

/** The schema type of the personal data form. */
export type PersonalDataFormSchema = ReturnType<
  typeof createPersonalDataFormSchema
>;

/** The form values while the user types. */
export type PersonalDataFormInput = z.input<PersonalDataFormSchema>;

/** The form values after a successful check. */
export type PersonalDataFormValues = z.output<PersonalDataFormSchema>;

/** One field of the personal data form. */
export type PersonalDataFieldName = keyof PersonalDataFormInput;

/**
 * Build the form values from the own account, so the form opens with the
 * saved data. The date of birth is shown as DD.MM.YYYY.
 *
 * @param ownAccount - The own account from `GET /api/v1/me`.
 * @returns The values the form starts with.
 */
export function buildPersonalDataFormValues(
  ownAccount: OwnAccount,
): PersonalDataFormInput {
  return {
    firstName: ownAccount.first_name,
    lastName: ownAccount.last_name,
    dateOfBirth: formatIsoDateAsGermanDate(ownAccount.date_of_birth),
    addressLine: ownAccount.address?.address_line ?? "",
    postalCode: ownAccount.address?.postal_code ?? "",
    city: ownAccount.address?.city ?? "",
  };
}

/**
 * Build the request body with only the fields that differ from the own
 * account. The server merges a sent name or date with the stored values
 * and checks the whole identity again, so the changed fields are enough
 * (MEMORY D-198). The three address fields must come together, so all
 * three are sent when one of them changed (MEMORY D-199).
 *
 * @param formValues - The checked form values (trimmed; date as ISO text).
 * @param ownAccount - The own account the form started from.
 * @returns The body of `PATCH /api/v1/me`; an empty object when nothing
 *   changed.
 */
export function getChangedPersonalData(
  formValues: PersonalDataFormValues,
  ownAccount: OwnAccount,
): OwnAccountChangeRequest {
  const changedPersonalData: OwnAccountChangeRequest = {};

  if (formValues.firstName !== ownAccount.first_name) {
    changedPersonalData.first_name = formValues.firstName;
  }
  if (formValues.lastName !== ownAccount.last_name) {
    changedPersonalData.last_name = formValues.lastName;
  }
  if (formValues.dateOfBirth !== ownAccount.date_of_birth) {
    changedPersonalData.date_of_birth = formValues.dateOfBirth;
  }

  // Without a saved address every typed address part counts as changed.
  const savedAddress = ownAccount.address;
  if (
    formValues.addressLine !== savedAddress?.address_line ||
    formValues.postalCode !== savedAddress?.postal_code ||
    formValues.city !== savedAddress?.city
  ) {
    changedPersonalData.address_line = formValues.addressLine;
    changedPersonalData.postal_code = formValues.postalCode;
    changedPersonalData.city = formValues.city;
  }

  return changedPersonalData;
}
