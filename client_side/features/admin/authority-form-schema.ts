/**
 * Zod schema of the authority form on the admin authorities page (SCREENS
 * S-17; PRD AD-01), the form values from an authority, and the steps from
 * the checked values to a `POST` body and to a `PATCH` body with only the
 * changed fields (API_DESIGN §1.12, §5.2). The server checks every field
 * again and stays the final check.
 */
import { z } from "zod";

import type {
  AdminAuthority,
  AuthorityChangeRequest,
  AuthorityCreateRequest,
} from "@/features/admin/authority-types";
import {
  countCharacters,
  createTrimmedTextSchema,
} from "@/lib/text-field-schemas";

/** Most characters of the name of an authority. */
export const MAXIMUM_AUTHORITY_NAME_CHARACTERS = 100;

/** Most characters of the description of an authority. */
export const MAXIMUM_AUTHORITY_DESCRIPTION_CHARACTERS = 1000;

/** Most other names of one authority. */
export const MAXIMUM_ALTERNATIVE_NAMES = 20;

/** Most characters of one other name. */
export const MAXIMUM_ALTERNATIVE_NAME_CHARACTERS = 100;

// The description may be empty (it is then saved as `null`), so it has no
// "required" check.
const authorityDescriptionSchema = z
  .string()
  .trim()
  .refine(
    (description) =>
      countCharacters(description) <= MAXIMUM_AUTHORITY_DESCRIPTION_CHARACTERS,
    "too_long",
  );

// A field array needs objects, so each other name is `{ value }`.
const alternativeNameSchema = z.object({
  value: createTrimmedTextSchema(MAXIMUM_ALTERNATIVE_NAME_CHARACTERS),
});

/**
 * The rule of the authority form. Each error message is a field error code.
 * Two other names that are equal without case give `invalid_format` for the
 * whole list, like the server (API_DESIGN §5.2).
 */
export const authorityFormSchema = z.object({
  displayName: createTrimmedTextSchema(MAXIMUM_AUTHORITY_NAME_CHARACTERS),
  description: authorityDescriptionSchema,
  alternativeNames: z
    .array(alternativeNameSchema)
    .max(MAXIMUM_ALTERNATIVE_NAMES, "too_long")
    .superRefine((alternativeNames, context) => {
      const lowerCaseNames = alternativeNames.map(({ value }) =>
        value.toLowerCase(),
      );
      if (new Set(lowerCaseNames).size !== lowerCaseNames.length) {
        context.addIssue({ code: "custom", message: "invalid_format" });
      }
    }),
  isActive: z.boolean(),
});

/** The form values while the user types. */
export type AuthorityFormInput = z.input<typeof authorityFormSchema>;

/** The form values after a successful check. */
export type AuthorityFormValues = z.output<typeof authorityFormSchema>;

/**
 * Build the form values, so the form opens with the saved authority, or
 * empty for a new one. A new authority starts inactive, so nothing goes live
 * by accident (API_DESIGN §5.2 requires `is_active` for a new authority).
 *
 * @param authority - The authority to edit, or null for a new one.
 * @returns The values the form starts with.
 */
export function buildAuthorityFormValues(
  authority: AdminAuthority | null,
): AuthorityFormInput {
  return {
    displayName: authority?.display_name ?? "",
    description: authority?.description ?? "",
    alternativeNames: (authority?.alternative_names ?? []).map((value) => ({
      value,
    })),
    isActive: authority?.is_active ?? false,
  };
}

/**
 * Build the body of `POST /api/v1/admin/authorities`. An empty description
 * is sent as `null`.
 *
 * @param formValues - The checked form values.
 * @returns The request body.
 */
export function buildAuthorityCreateRequest(
  formValues: AuthorityFormValues,
): AuthorityCreateRequest {
  return {
    display_name: formValues.displayName,
    description: formValues.description === "" ? null : formValues.description,
    alternative_names: formValues.alternativeNames.map(({ value }) => value),
    is_active: formValues.isActive,
  };
}

/**
 * Build the body of `PATCH /api/v1/admin/authorities/{authority_id}` with
 * only the fields that differ from the saved authority. A cleared
 * description is sent as `null`, which removes it.
 *
 * @param formValues - The checked form values.
 * @param authority - The authority the form started from.
 * @returns The request body; an empty object when nothing changed.
 */
export function getChangedAuthorityFields(
  formValues: AuthorityFormValues,
  authority: AdminAuthority,
): AuthorityChangeRequest {
  const changedFields: AuthorityChangeRequest = {};

  if (formValues.displayName !== authority.display_name) {
    changedFields.display_name = formValues.displayName;
  }

  const newDescription =
    formValues.description === "" ? null : formValues.description;
  if (newDescription !== authority.description) {
    changedFields.description = newDescription;
  }

  const newAlternativeNames = formValues.alternativeNames.map(
    ({ value }) => value,
  );
  const isSameAlternativeNameList =
    newAlternativeNames.length === authority.alternative_names.length &&
    newAlternativeNames.every(
      (alternativeName, index) =>
        alternativeName === authority.alternative_names[index],
    );
  if (!isSameAlternativeNameList) {
    changedFields.alternative_names = newAlternativeNames;
  }

  if (formValues.isActive !== authority.is_active) {
    changedFields.is_active = formValues.isActive;
  }

  return changedFields;
}
