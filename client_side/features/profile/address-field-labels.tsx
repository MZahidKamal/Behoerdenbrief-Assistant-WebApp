/**
 * The labels of the address fields for the profile completion form (S-08)
 * and the personal data form (S-13). A Bengali label holds German words,
 * for example "শহর (Ort)"; they are marked with `lang="de"`, so a screen
 * reader says them in German (MEMORY D-305 Q5).
 */
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import type { ProfileCompletionFieldName } from "@/features/profile/profile-completion-form-schema";

/** The label of one form field. */
export type FieldLabel = {
  /** The label as plain text. */
  text: string;
  /** The label as it shows, with its German words marked. */
  content: ReactNode;
};

// The key of each address label in the `completeProfile` messages.
const addressLabelKeys = {
  addressLine: "addressLineLabel",
  postalCode: "postalCodeLabel",
  city: "cityLabel",
} as const satisfies Record<ProfileCompletionFieldName, string>;

/**
 * Give the labels of the three address fields in the UI language.
 *
 * @returns The label of each field.
 */
export function useAddressFieldLabels(): Record<
  ProfileCompletionFieldName,
  FieldLabel
> {
  const translateCompleteProfile = useTranslations("completeProfile");

  /** Build one label: the same message, without and with the mark. */
  function buildLabel(fieldName: ProfileCompletionFieldName): FieldLabel {
    const labelKey = addressLabelKeys[fieldName];
    return {
      text: translateCompleteProfile.markup(labelKey, {
        german: (chunks) => chunks,
      }),
      // One element around the text: Label is a flex row with a gap, which
      // would put a space around the marked words.
      content: (
        <span>
          {translateCompleteProfile.rich(labelKey, {
            german: (chunks) => <span lang="de">{chunks}</span>,
          })}
        </span>
      ),
    };
  }

  return {
    addressLine: buildLabel("addressLine"),
    postalCode: buildLabel("postalCode"),
    city: buildLabel("city"),
  };
}

/**
 * Put the marked label into a text that holds the plain label, for example
 * a link of the error summary: next-intl takes only plain values, so the
 * text is built first and its label part is replaced.
 *
 * @param text - The finished text with the plain label inside.
 * @param label - The label.
 * @returns The same text, with the German words of the label marked.
 */
export function markLabelInText(text: string, label: FieldLabel): ReactNode {
  const labelIndex = text.indexOf(label.text);
  if (labelIndex === -1) {
    return text;
  }
  return (
    <>
      {text.slice(0, labelIndex)}
      {label.content}
      {text.slice(labelIndex + label.text.length)}
    </>
  );
}
