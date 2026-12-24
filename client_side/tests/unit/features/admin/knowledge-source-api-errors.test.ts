/**
 * Unit tests for the mapping of server errors to the fields of the knowledge
 * source forms (API_DESIGN §3.1, §5.3).
 */
import { describe, expect, it } from "vitest";

import {
  getKnowledgeSourceFieldErrors,
  type KnowledgeSourceFieldName,
} from "@/features/admin/knowledge-source-api-errors";
import { ApiError } from "@/lib/api/client";
import { buildApiError } from "@/tests/support/api-error";

const allFieldNames: KnowledgeSourceFieldName[] = [
  "authorityId",
  "title",
  "sourceUrl",
  "textContent",
  "file",
];

/** Build a `validation_failed` answer with the given pointers. */
function buildValidationError(
  fieldErrors: Array<{ pointer: string; code: string }>,
): ApiError {
  return new ApiError({
    status: 422,
    code: "validation_failed",
    title: "Request failed",
    detail: null,
    instance: "/api/v1/admin/knowledge-sources",
    fieldErrors: fieldErrors.map((fieldError) => ({
      ...fieldError,
      detail: "invented",
    })),
  });
}

describe("getKnowledgeSourceFieldErrors", () => {
  it.each([
    [404, "authority_not_found", "authorityId"],
    [409, "knowledge_source_url_exists", "sourceUrl"],
    [413, "file_too_large", "file"],
    [415, "unsupported_file_type", "file"],
    [422, "invalid_pdf", "file"],
    [422, "knowledge_source_pdf_too_long", "file"],
  ])("test_status_%i_code_%s_belongs_to_%s", (status, code, fieldName) => {
    expect(
      getKnowledgeSourceFieldErrors(buildApiError(status, code), allFieldNames),
    ).toEqual([{ fieldName, code }]);
  });

  it("test_every_pointer_leads_to_its_field", () => {
    const error = buildValidationError([
      { pointer: "/authority_id", code: "required" },
      { pointer: "/title", code: "too_long" },
      { pointer: "/source_url", code: "invalid_format" },
      { pointer: "/text_content", code: "required" },
      { pointer: "/file", code: "required" },
      { pointer: "/constructor", code: "required" },
    ]);
    expect(getKnowledgeSourceFieldErrors(error, allFieldNames)).toEqual([
      { fieldName: "authorityId", code: "required" },
      { fieldName: "title", code: "too_long" },
      { fieldName: "sourceUrl", code: "invalid_format" },
      { fieldName: "textContent", code: "required" },
      { fieldName: "file", code: "required" },
    ]);
  });

  it("test_error_at_a_field_that_does_not_show_is_no_field_error", () => {
    expect(
      getKnowledgeSourceFieldErrors(
        buildApiError(409, "knowledge_source_url_exists"),
        ["title", "file"],
      ),
    ).toEqual([]);
  });

  it.each([
    ["another code", buildApiError(409, "invalid_state")],
    ["a name of the object prototype", buildApiError(400, "constructor")],
    ["no API error", new Error("invented")],
    ["no error", null],
  ])("test_%s_gives_no_field_error", (_caseName, error) => {
    expect(getKnowledgeSourceFieldErrors(error, allFieldNames)).toEqual([]);
  });
});
