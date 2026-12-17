/**
 * Zod schema of the profile completion form (SCREENS S-08) and the step
 * from the checked form values to the API request body. The limits come
 * from API_DESIGN §1.12; the server checks every field again and stays the
 * final check.
 */
import { z } from "zod";

import type { components } from "@/lib/api/schema";

/** The request body of `PATCH /api/v1/me` (generated type). */
export type ProfileCompletionRequest =
  components["schemas"]["OwnAccountChangeRequest"];

/** Most characters of the street and house number. */
export const MAXIMUM_ADDRESS_LINE_CHARACTERS = 100;

/** Most characters of the city. */
export const MAXIMUM_CITY_CHARACTERS = 50;

// A German postal code: exactly 5 ASCII digits, like the server.
const germanPostalCodePattern = /^[0-9]{5}$/;

/**
 * Build the rule of one address text: trimmed, not empty, and at most the
 * given number of characters. Like the server, a character is one Unicode
 * code point, so an emoji counts once.
 *
 * @param maximumCharacters - The most characters the text may have.
 * @returns The Zod rule.
 */
function createAddressTextSchema(maximumCharacters: number) {
  return z
    .string()
    .trim()
    .min(1, "required")
    .refine(
      (addressText) => Array.from(addressText).length <= maximumCharacters,
      "too_long",
    );
}

/**
 * The Zod schema of the profile completion form. Each error message is a
 * field error code with a text in the `fieldErrors` group of the message
 * files.
 */
export const profileCompletionFormSchema = z.object({
  addressLine: createAddressTextSchema(MAXIMUM_ADDRESS_LINE_CHARACTERS),
  postalCode: z
    .string()
    .trim()
    .min(1, "required")
    .regex(germanPostalCodePattern, "invalid_format"),
  city: createAddressTextSchema(MAXIMUM_CITY_CHARACTERS),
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
