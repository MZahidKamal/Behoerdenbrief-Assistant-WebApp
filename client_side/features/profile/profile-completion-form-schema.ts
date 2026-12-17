/**
 * Zod schema of the profile completion form (SCREENS S-08) and the step
 * from the checked form values to the API request body. The limits come
 * from API_DESIGN §1.12; the server checks every field again and stays the
 * final check.
 */
import { z } from "zod";

import {
  addressLineSchema,
  citySchema,
  postalCodeSchema,
} from "@/features/users/personal-data-field-schemas";
import type { components } from "@/lib/api/schema";

/** The request body of `PATCH /api/v1/me` (generated type). */
export type ProfileCompletionRequest =
  components["schemas"]["OwnAccountChangeRequest"];

/**
 * The Zod schema of the profile completion form, built from the shared
 * address rules (personal-data-field-schemas). Each error message is a
 * field error code with a text in the `fieldErrors` group of the message
 * files.
 */
export const profileCompletionFormSchema = z.object({
  addressLine: addressLineSchema,
  postalCode: postalCodeSchema,
  city: citySchema,
});

/** The form values while the user types. */
export type ProfileCompletionFormInput = z.input<
  typeof profileCompletionFormSchema
>;

/** The form values after a successful check. */
export type ProfileCompletionFormValues = z.output<
  typeof profileCompletionFormSchema
>;

/** One field of the profile completion form. */
export type ProfileCompletionFieldName = keyof ProfileCompletionFormInput;

/**
 * Build the API request body from the checked form values. Only the three
 * address fields are sent, so name and date of birth stay unchanged.
 *
 * @param formValues - The output of the profile completion form schema.
 * @returns The body of `PATCH /api/v1/me`.
 */
export function toProfileCompletionRequest(
  formValues: ProfileCompletionFormValues,
): ProfileCompletionRequest {
  return {
    address_line: formValues.addressLine,
    postal_code: formValues.postalCode,
    city: formValues.city,
  };
}
