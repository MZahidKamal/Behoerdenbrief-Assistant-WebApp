/**
 * Zod schemas of the three knowledge source forms (SCREENS S-18; PRD AD-02,
 * AD-05): add a source, change its title and content, and replace its PDF
 * file. Each error message is an error code; the texts are in
 * `useKnowledgeSourceErrorText`. The limits are those of API_DESIGN §1.12
 * and §5.3; the server checks every field again and stays the final check.
 */
import { z } from "zod";

import type {
  KnowledgeSource,
  KnowledgeSourceChangeRequest,
  KnowledgeSourceType,
} from "@/features/admin/knowledge-source-types";
import {
  countCharacters,
  createTrimmedTextSchema,
} from "@/lib/text-field-schemas";

/** Most characters of the title of a source. */
export const MAXIMUM_SOURCE_TITLE_CHARACTERS = 300;

/** Most characters of the text of a text source. */
export const MAXIMUM_SOURCE_TEXT_CHARACTERS = 200_000;

/** Most characters of the address of a URL source, in its saved form. */
export const MAXIMUM_SOURCE_ADDRESS_CHARACTERS = 2000;

/** The largest PDF file: 10 MB. */
export const MAXIMUM_SOURCE_FILE_BYTES = 10 * 1024 * 1024;

/**
 * Give the address in the form that the server saves and counts: umlauts
 * percent-encoded, and without the part after "#" (API_DESIGN §5.3).
 *
 * @param address - The typed address.
 * @returns The saved form, or null when it is no address.
 */
function getSavedAddressForm(address: string): string | null {
  try {
    const parsedAddress = new URL(address);
    parsedAddress.hash = "";
    return parsedAddress.href;
  } catch {
    return null;
  }
}

const sourceAddressSchema = z
  .string()
  .trim()
  .superRefine((address, context) => {
    const savedAddressForm = getSavedAddressForm(address);
    if (address === "") {
      context.addIssue({ code: "custom", message: "required" });
    } else if (!/^https:\/\//i.test(address) || savedAddressForm === null) {
      context.addIssue({ code: "custom", message: "invalid_format" });
    } else if (
      countCharacters(savedAddressForm) > MAXIMUM_SOURCE_ADDRESS_CHARACTERS
    ) {
      context.addIssue({ code: "custom", message: "too_long" });
    }
  });

/**
 * Tell if a chosen file looks like a PDF. The browser takes the type from
 * the end of the file name; when the computer does not know that end, the
 * type is empty and the name decides.
 *
 * @param file - The chosen file.
 * @returns False for a file that is clearly something else.
 */
function isPdfFile(file: File): boolean {
  return (
    file.type === "application/pdf" ||
    (file.type === "" && file.name.toLowerCase().endsWith(".pdf"))
  );
}

// A form starts without a file (`null`), and a checked form always has one.
const pdfFileSchema = z
  .custom<File | null>(() => true)
  .transform((file, context): File => {
    const errorCode =
      file === null
        ? "required"
        : !isPdfFile(file)
          ? "unsupported_file_type"
          : file.size > MAXIMUM_SOURCE_FILE_BYTES
            ? "file_too_large"
            : null;
    if (file === null || errorCode !== null) {
      context.addIssue({ code: "custom", message: errorCode ?? "required" });
      return z.NEVER;
    }
    return file;
  });

const titleSchema = createTrimmedTextSchema(MAXIMUM_SOURCE_TITLE_CHARACTERS);
const textContentSchema = createTrimmedTextSchema(
  MAXIMUM_SOURCE_TEXT_CHARACTERS,
);
const authorityIdSchema = z.string().min(1, "required");

// The fields of another type can hold anything and are never sent.
const unusedTextSchema = z.string().transform(() => undefined);
const unusedFileSchema = z
  .custom<File | null>(() => true)
  .transform(() => undefined);

/**
 * The rule of the form that adds a source. Only the fields of the chosen
 * type are checked; the others are `undefined` after the check.
 */
export const knowledgeSourceCreateFormSchema = z.discriminatedUnion(
  "sourceType",
  [
    z.object({
      sourceType: z.literal("url"),
      authorityId: authorityIdSchema,
      title: titleSchema,
      sourceUrl: sourceAddressSchema,
      textContent: unusedTextSchema,
      file: unusedFileSchema,
    }),
    z.object({
      sourceType: z.literal("text"),
      authorityId: authorityIdSchema,
      title: titleSchema,
      sourceUrl: unusedTextSchema,
      textContent: textContentSchema,
      file: unusedFileSchema,
    }),
    z.object({
      sourceType: z.literal("pdf"),
      authorityId: authorityIdSchema,
      title: titleSchema,
      sourceUrl: unusedTextSchema,
      textContent: unusedTextSchema,
      file: pdfFileSchema,
    }),
  ],
);

/** The values of the form that adds a source, while the admin types. */
export type KnowledgeSourceCreateFormInput = {
  sourceType: KnowledgeSourceType;
  authorityId: string;
  title: string;
  sourceUrl: string;
  textContent: string;
  file: File | null;
};

/** A new source after a successful check. */
export type NewKnowledgeSource = z.output<
  typeof knowledgeSourceCreateFormSchema
>;

/** The values of the form that changes a source, while the admin types. */
export type KnowledgeSourceEditFormInput = {
  title: string;
  sourceUrl: string;
  textContent: string;
};

/** The changed values after a successful check: only those of the type. */
export type KnowledgeSourceEditFormValues = {
  title: string;
  sourceUrl?: string;
  textContent?: string;
};

/**
 * The rules of the form that changes a source: the title, and the address or
 * the text of its type. The file of a PDF has its own form.
 */
export const knowledgeSourceEditFormSchemas = {
  url: z.object({
    title: titleSchema,
    sourceUrl: sourceAddressSchema,
    textContent: unusedTextSchema,
  }),
  text: z.object({
    title: titleSchema,
    sourceUrl: unusedTextSchema,
    textContent: textContentSchema,
  }),
  pdf: z.object({
    title: titleSchema,
    sourceUrl: unusedTextSchema,
    textContent: unusedTextSchema,
  }),
} as const satisfies Record<
  KnowledgeSourceType,
  z.ZodType<KnowledgeSourceEditFormValues, KnowledgeSourceEditFormInput>
>;

/** The rule of the form that replaces the PDF file. */
export const knowledgeSourceFileFormSchema = z.object({ file: pdfFileSchema });

/** The value of the file form while the admin chooses. */
export type KnowledgeSourceFileFormInput = { file: File | null };

/** The value of the file form after a successful check. */
export type KnowledgeSourceFileFormValues = z.output<
  typeof knowledgeSourceFileFormSchema
>;

/**
 * Give a text with the line breaks of a `textarea`. The browser turns every
 * line break into "\n", so a saved text with "\r\n" would look changed.
 *
 * @param text - A saved text.
 * @returns The text with "\n" as its only line break.
 */
function convertToTextareaLineBreaks(text: string): string {
  return text.replace(/\r\n?/g, "\n");
}

/**
 * Build the values that the edit form starts with.
 *
 * @param source - The source to change; a text source with its text.
 * @returns The form values.
 */
export function buildKnowledgeSourceEditFormValues(
  source: KnowledgeSource,
): KnowledgeSourceEditFormInput {
  return {
    title: source.title,
    sourceUrl: source.source_url ?? "",
    textContent: convertToTextareaLineBreaks(source.text_content ?? ""),
  };
}

/**
 * Build the body of `PATCH /api/v1/admin/knowledge-sources/{id}` with only
 * the values that differ from the saved source.
 *
 * @param formValues - The checked form values.
 * @param source - The source the form started from.
 * @returns The request body; an empty object when nothing changed.
 */
export function getChangedKnowledgeSourceFields(
  formValues: KnowledgeSourceEditFormValues,
  source: KnowledgeSource,
): KnowledgeSourceChangeRequest {
  // The form trims every value, so the saved values are trimmed as well.
  const savedValues = buildKnowledgeSourceEditFormValues(source);
  const changedFields: KnowledgeSourceChangeRequest = {};
  if (formValues.title !== savedValues.title.trim()) {
    changedFields.title = formValues.title;
  }
  if (
    formValues.sourceUrl !== undefined &&
    formValues.sourceUrl !== savedValues.sourceUrl.trim()
  ) {
    changedFields.source_url = formValues.sourceUrl;
  }
  if (
    formValues.textContent !== undefined &&
    formValues.textContent !== savedValues.textContent.trim()
  ) {
    changedFields.text_content = formValues.textContent;
  }
  return changedFields;
}
