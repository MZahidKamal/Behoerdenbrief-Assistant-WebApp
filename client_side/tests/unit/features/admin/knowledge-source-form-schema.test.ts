/**
 * Unit tests for the rules of the knowledge source forms (SCREENS S-18;
 * API_DESIGN §1.12, §5.3): required values, lengths counted like the server,
 * the https address, the PDF file, and the body with only changed fields.
 */
import { describe, expect, it } from "vitest";

import {
  buildKnowledgeSourceEditFormValues,
  getChangedKnowledgeSourceFields,
  knowledgeSourceCreateFormSchema,
  knowledgeSourceEditFormSchemas,
  knowledgeSourceFileFormSchema,
  type KnowledgeSourceCreateFormInput,
} from "@/features/admin/knowledge-source-form-schema";
import { buildKnowledgeSource } from "@/tests/support/knowledge-source";

const tenMegabytes = 10 * 1024 * 1024;

/** Build a file of the given size without filling it with real bytes. */
function buildFile(name: string, type: string, size = 100): File {
  const file = new File(["%PDF-1.7"], name, { type });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

const correctFormValues: KnowledgeSourceCreateFormInput = {
  sourceType: "url",
  authorityId: "9a1b0000-0000-4000-8000-000000000001",
  title: "Beitragssätze",
  sourceUrl: "https://www.krankenkasse.example/beitrag",
  textContent: "Der Beitrag steigt.",
  file: buildFile("beitrag.pdf", "application/pdf"),
};

/** Give the error codes of the create form, as "field: code". */
function getCreateErrors(
  changedValues: Partial<KnowledgeSourceCreateFormInput>,
): string[] {
  const result = knowledgeSourceCreateFormSchema.safeParse({
    ...correctFormValues,
    ...changedValues,
  });
  return (result.error?.issues ?? []).map(
    (issue) => `${issue.path.join(".")}: ${issue.message}`,
  );
}

describe("knowledgeSourceCreateFormSchema", () => {
  it.each(["url", "text", "pdf"] as const)(
    "test_create_schema_accepts_correct_values_of_type_%s",
    (sourceType) => {
      expect(getCreateErrors({ sourceType })).toEqual([]);
    },
  );

  it.each([
    ["url", "sourceUrl: required"],
    ["text", "textContent: required"],
    ["pdf", "file: required"],
  ] as const)(
    "test_create_schema_of_type_%s_checks_only_its_own_fields",
    (sourceType, contentError) => {
      expect(
        getCreateErrors({
          sourceType,
          authorityId: "",
          title: "  ",
          sourceUrl: " ",
          textContent: "\n",
          file: null,
        }).sort(),
      ).toEqual(["authorityId: required", contentError, "title: required"].sort());
    },
  );

  it("test_create_schema_leaves_out_the_values_of_other_types", () => {
    const newSource = knowledgeSourceCreateFormSchema.parse(correctFormValues);
    expect(newSource.sourceUrl).toBe(correctFormValues.sourceUrl);
    expect(newSource.textContent).toBeUndefined();
    expect(newSource.file).toBeUndefined();
  });

  it.each([
    ["😀".repeat(300), []],
    ["😀".repeat(301), ["title: too_long"]],
    [` ${"a".repeat(300)} `, []],
  ])("test_create_schema_counts_title_characters_like_the_server", (title, errors) => {
    expect(getCreateErrors({ title })).toEqual(errors);
  });

  it.each([
    [200_000, []],
    [200_001, ["textContent: too_long"]],
  ])("test_create_schema_limits_text_at_%i_characters", (length, errors) => {
    expect(
      getCreateErrors({ sourceType: "text", textContent: "a".repeat(length) }),
    ).toEqual(errors);
  });

  it.each([
    "http://www.krankenkasse.example/",
    "www.krankenkasse.example",
    "https://",
    "javascript:alert(1)",
    "ftp://https://www.krankenkasse.example",
  ])("test_create_schema_refuses_address_%s", (sourceUrl) => {
    expect(getCreateErrors({ sourceUrl })).toEqual(["sourceUrl: invalid_format"]);
  });

  it.each([
    // The start "https://amt.example/" has 20 characters.
    ["a".repeat(1980), []],
    ["a".repeat(1981), ["sourceUrl: too_long"]],
    // One umlaut is saved as "%C3%BC", so it counts as 6 characters.
    ["ü".repeat(330), []],
    ["ü".repeat(331), ["sourceUrl: too_long"]],
    // The part after "#" is not saved.
    [`${"a".repeat(1980)}#${"b".repeat(50)}`, []],
  ])("test_create_schema_counts_the_saved_form_of_the_address", (path, errors) => {
    expect(getCreateErrors({ sourceUrl: `https://amt.example/${path}` })).toEqual(
      errors,
    );
  });
});

describe("knowledgeSourceFileFormSchema", () => {
  it.each([
    ["a PDF of 10 MB", buildFile("a.pdf", "application/pdf", tenMegabytes), []],
    ["a PDF without a type", buildFile("A.PDF", ""), []],
    [
      "one byte too much",
      buildFile("a.pdf", "application/pdf", tenMegabytes + 1),
      ["file_too_large"],
    ],
    ["a picture", buildFile("a.png", "image/png"), ["unsupported_file_type"]],
    [
      "a picture with a PDF name",
      buildFile("a.pdf", "image/png"),
      ["unsupported_file_type"],
    ],
    ["another name", buildFile("a.txt", ""), ["unsupported_file_type"]],
    ["no file", null, ["required"]],
  ])("test_file_schema_checks_%s", (_caseName, file, errors) => {
    const result = knowledgeSourceFileFormSchema.safeParse({ file });
    expect((result.error?.issues ?? []).map(({ message }) => message)).toEqual(
      errors,
    );
  });
});

describe("knowledgeSourceEditFormSchemas", () => {
  it("test_edit_schema_of_pdf_checks_only_the_title", () => {
    const result = knowledgeSourceEditFormSchemas.pdf.safeParse({
      title: "",
      sourceUrl: "",
      textContent: "",
    });
    expect(result.error?.issues.map(({ path }) => path.join("."))).toEqual([
      "title",
    ]);
  });
});

describe("getChangedKnowledgeSourceFields", () => {
  const urlSource = buildKnowledgeSource();
  const textSource = buildKnowledgeSource({
    source_type: "text",
    source_url: null,
    text_content: " Zeile 1\r\nZeile 2\rZeile 3 ",
  });

  it("test_changed_fields_are_empty_when_nothing_changed", () => {
    expect(
      getChangedKnowledgeSourceFields(
        knowledgeSourceEditFormSchemas.url.parse(
          buildKnowledgeSourceEditFormValues(urlSource),
        ),
        urlSource,
      ),
    ).toEqual({});
  });

  it("test_line_breaks_of_the_textarea_are_no_change", () => {
    expect(
      getChangedKnowledgeSourceFields(
        { title: textSource.title, textContent: "Zeile 1\nZeile 2\nZeile 3" },
        textSource,
      ),
    ).toEqual({});
  });

  it("test_changed_fields_hold_only_the_changed_values", () => {
    expect(
      getChangedKnowledgeSourceFields(
        { title: "Neu", sourceUrl: urlSource.source_url ?? "" },
        urlSource,
      ),
    ).toEqual({ title: "Neu" });
    expect(
      getChangedKnowledgeSourceFields(
        { title: urlSource.title, sourceUrl: "https://neu.example/" },
        urlSource,
      ),
    ).toEqual({ source_url: "https://neu.example/" });
    expect(
      getChangedKnowledgeSourceFields(
        { title: textSource.title, textContent: "Neu" },
        textSource,
      ),
    ).toEqual({ text_content: "Neu" });
  });
});
