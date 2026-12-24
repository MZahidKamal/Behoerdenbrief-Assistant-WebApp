/**
 * Type tests for the typed API client (MEMORY D-144).
 * Only `npx tsc --noEmit` checks them: `npm test` runs this file, but
 * type checks do nothing at run time. The request functions below are
 * never called, so no request is sent.
 */
import { describe, expectTypeOf, it } from "vitest";

import {
  requestApi,
  type ApiMultipartBodyOption,
  type ApiPathParametersOption,
  type ApiQueryParametersOption,
  type ApiRequestBodyOption,
  type ApiSuccessResponseBodyOf,
} from "@/lib/api/client";

// Fake generated operations, so each body and answer shape is tested on
// its own: a required or optional body, 200, 201, a 202 without content
// and 204, independent of the endpoints in the OpenAPI document.
type NoParameters = {
  query?: never;
  header?: never;
  path?: never;
  cookie?: never;
};
type OperationWithRequiredBody = {
  parameters: NoParameters;
  requestBody: { content: { "application/json": { name: string } } };
  responses: {
    201: { headers: unknown; content: { "application/json": { id: string } } };
  };
};
type OperationWithOptionalBody = {
  parameters: NoParameters;
  requestBody?: { content: { "application/json": { name: string } } };
  responses: {
    200: { headers: unknown; content: { "application/json": { id: string } } };
  };
};
type OperationWithNoContent = {
  parameters: NoParameters;
  requestBody?: never;
  responses: { 204: { headers: unknown; content?: never } };
};
type OperationWithPathParameter = {
  parameters: {
    query?: never;
    header?: never;
    path: { authority_id: string };
    cookie?: never;
  };
  requestBody?: never;
  responses: { 204: { headers: unknown; content?: never } };
};
type OperationWithOptionalQuery = {
  parameters: {
    query?: { page?: number; name?: string | null };
    header?: never;
    path?: never;
    cookie?: never;
  };
  requestBody?: never;
  responses: { 204: { headers: unknown; content?: never } };
};
type OperationWithRequiredQuery = {
  parameters: {
    query: { page: number };
    header?: never;
    path?: never;
    cookie?: never;
  };
  requestBody?: never;
  responses: { 204: { headers: unknown; content?: never } };
};
type OperationWithMultipartBody = {
  parameters: NoParameters;
  requestBody: {
    content: { "multipart/form-data": { title: string; file: string } };
  };
  responses: { 204: { headers: unknown; content?: never } };
};
type OperationWithAcceptedNoContent = {
  parameters: NoParameters;
  requestBody?: never;
  responses: { 202: { headers: unknown; content?: never } };
};

describe("requestApi types (checked by npx tsc --noEmit)", () => {
  it("test_request_api_types_give_generated_answer_when_path_and_method_exist", () => {
    const requestHealth = () => requestApi("/health", { method: "GET" });

    expectTypeOf(requestHealth).returns.resolves.toEqualTypeOf<{
      status: "ok";
    }>();
  });

  it("test_request_api_types_reject_path_when_not_in_schema", () => {
    const requestUnknownPath = () =>
      // @ts-expect-error The path is not in the OpenAPI document.
      requestApi("/api/v1/does-not-exist", { method: "GET" });

    expectTypeOf(requestUnknownPath).toBeFunction();
  });

  it("test_request_api_types_reject_method_when_path_does_not_have_it", () => {
    const requestWrongMethod = () =>
      // @ts-expect-error GET is the only method of /health.
      requestApi("/health", { method: "POST" });

    expectTypeOf(requestWrongMethod).toBeFunction();
  });

  it("test_request_api_types_reject_body_when_operation_has_none", () => {
    const requestWithBody = () =>
      // @ts-expect-error GET /health has no request body.
      requestApi("/health", { method: "GET", body: {} });

    expectTypeOf(requestWithBody).toBeFunction();
  });

  it("test_request_api_types_reject_answer_type_when_it_does_not_match", () => {
    const readWrongAnswerType = async () => {
      // @ts-expect-error The answer of GET /health is { status: "ok" }.
      const healthAnswer: { status: "other" } = await requestApi("/health", {
        method: "GET",
      });
      return healthAnswer;
    };

    expectTypeOf(readWrongAnswerType).toBeFunction();
  });

  it("test_request_api_types_give_body_option_from_operation", () => {
    expectTypeOf<
      ApiRequestBodyOption<OperationWithRequiredBody>
    >().toEqualTypeOf<{ body: { name: string } }>();
    expectTypeOf<
      ApiRequestBodyOption<OperationWithOptionalBody>
    >().toEqualTypeOf<{ body?: { name: string } }>();
    expectTypeOf<
      ApiRequestBodyOption<OperationWithNoContent>
    >().toEqualTypeOf<{ body?: never }>();
  });

  it("test_request_api_types_give_success_answer_from_operation", () => {
    expectTypeOf<
      ApiSuccessResponseBodyOf<OperationWithRequiredBody>
    >().toEqualTypeOf<{ id: string }>();
    expectTypeOf<
      ApiSuccessResponseBodyOf<OperationWithNoContent>
    >().toEqualTypeOf<undefined>();
  });

  it("test_request_api_types_give_undefined_for_202_without_content", () => {
    expectTypeOf<
      ApiSuccessResponseBodyOf<OperationWithAcceptedNoContent>
    >().toEqualTypeOf<undefined>();
  });

  it("test_request_api_types_give_path_parameters_option_from_operation", () => {
    expectTypeOf<
      ApiPathParametersOption<OperationWithPathParameter>
    >().toEqualTypeOf<{ pathParameters: { authority_id: string } }>();
    expectTypeOf<
      ApiPathParametersOption<OperationWithNoContent>
    >().toEqualTypeOf<{ pathParameters?: never }>();
  });

  it("test_request_api_types_accept_path_parameter_of_a_real_path", () => {
    const changeAuthority = () =>
      requestApi("/api/v1/admin/authorities/{authority_id}", {
        method: "PATCH",
        pathParameters: { authority_id: "9a1b" },
        body: { is_active: false },
      });

    expectTypeOf(changeAuthority).returns.resolves.toHaveProperty("id");
  });

  it("test_request_api_types_require_path_parameters_of_a_real_path", () => {
    const changeWithoutPathParameters = () =>
      // @ts-expect-error The path has the parameter authority_id.
      requestApi("/api/v1/admin/authorities/{authority_id}", {
        method: "PATCH",
        body: { is_active: false },
      });

    expectTypeOf(changeWithoutPathParameters).toBeFunction();
  });

  it("test_request_api_types_reject_a_wrong_path_parameter_name", () => {
    const changeWithWrongPathParameter = () =>
      requestApi("/api/v1/admin/authorities/{authority_id}", {
        method: "PATCH",
        // @ts-expect-error The path parameter is authority_id.
        pathParameters: { letter_id: "9a1b" },
        body: { is_active: false },
      });

    expectTypeOf(changeWithWrongPathParameter).toBeFunction();
  });

  it("test_request_api_types_reject_path_parameters_on_a_path_without", () => {
    const listWithPathParameters = () =>
      requestApi("/health", {
        method: "GET",
        // @ts-expect-error GET /health has no path parameters.
        pathParameters: { authority_id: "9a1b" },
      });

    expectTypeOf(listWithPathParameters).toBeFunction();
  });

  it("test_request_api_types_give_query_parameters_option_from_operation", () => {
    // A `null` of the generated type cannot be sent in a query, so the
    // option leaves it out.
    expectTypeOf<
      ApiQueryParametersOption<OperationWithOptionalQuery>
    >().toEqualTypeOf<{ queryParameters?: { page?: number; name?: string } }>();
    expectTypeOf<
      ApiQueryParametersOption<OperationWithRequiredQuery>
    >().toEqualTypeOf<{ queryParameters: { page: number } }>();
    expectTypeOf<
      ApiQueryParametersOption<OperationWithNoContent>
    >().toEqualTypeOf<{ queryParameters?: never }>();
  });

  it("test_request_api_types_accept_query_parameters_of_a_real_path", () => {
    const listSources = () =>
      requestApi("/api/v1/admin/knowledge-sources", {
        method: "GET",
        queryParameters: { indexing_status: "failed", page: 2 },
      });

    expectTypeOf(listSources).returns.resolves.toHaveProperty("total_pages");
  });

  it("test_request_api_types_reject_a_wrong_query_parameter_value", () => {
    const listWithWrongStatus = () =>
      requestApi("/api/v1/admin/knowledge-sources", {
        method: "GET",
        // @ts-expect-error "ready" is no status of a knowledge source.
        queryParameters: { indexing_status: "ready" },
      });

    expectTypeOf(listWithWrongStatus).toBeFunction();
  });

  it("test_request_api_types_reject_a_wrong_query_parameter_name", () => {
    const listWithWrongName = () =>
      requestApi("/api/v1/admin/knowledge-sources", {
        method: "GET",
        // @ts-expect-error The query parameter is indexing_status.
        queryParameters: { status: "failed" },
      });

    expectTypeOf(listWithWrongName).toBeFunction();
  });

  it("test_request_api_types_reject_query_parameters_on_a_path_without", () => {
    const requestHealthWithQuery = () =>
      requestApi("/health", {
        method: "GET",
        // @ts-expect-error GET /health has no query parameters.
        queryParameters: { page: 1 },
      });

    expectTypeOf(requestHealthWithQuery).toBeFunction();
  });

  it("test_request_api_types_give_multipart_body_option_from_operation", () => {
    // The generated type calls a file `string`; the option takes a Blob, and
    // a File is a Blob.
    expectTypeOf<
      ApiMultipartBodyOption<OperationWithMultipartBody>
    >().toEqualTypeOf<{ multipartBody: { title: string; file: Blob } }>();
    expectTypeOf<
      ApiRequestBodyOption<OperationWithMultipartBody>
    >().toEqualTypeOf<{ body?: never }>();
    expectTypeOf<
      ApiMultipartBodyOption<OperationWithRequiredBody>
    >().toEqualTypeOf<{ multipartBody?: never }>();
  });

  it("test_request_api_types_accept_a_file_in_the_form_of_a_real_path", () => {
    const uploadSource = (file: File) =>
      requestApi("/api/v1/admin/knowledge-sources/pdf-uploads", {
        method: "POST",
        multipartBody: { authority_id: "9a1b", title: "Merkblatt", file },
      });

    expectTypeOf(uploadSource).returns.resolves.toHaveProperty(
      "indexing_status",
    );
  });

  it("test_request_api_types_reject_a_text_in_a_file_field", () => {
    const uploadText = () =>
      requestApi("/api/v1/admin/knowledge-sources/pdf-uploads", {
        method: "POST",
        multipartBody: {
          authority_id: "9a1b",
          title: "Merkblatt",
          // @ts-expect-error A file field takes a File or a Blob.
          file: "the text of a file",
        },
      });

    expectTypeOf(uploadText).toBeFunction();
  });

  it("test_request_api_types_reject_a_form_without_a_required_field", () => {
    const uploadWithoutTitle = (file: File) =>
      requestApi("/api/v1/admin/knowledge-sources/pdf-uploads", {
        method: "POST",
        // @ts-expect-error The title is missing.
        multipartBody: { authority_id: "9a1b", file },
      });

    expectTypeOf(uploadWithoutTitle).toBeFunction();
  });

  it("test_request_api_types_reject_a_json_body_on_a_form_path", () => {
    const uploadJson = (file: File) =>
      requestApi("/api/v1/admin/knowledge-sources/pdf-uploads", {
        method: "POST",
        // @ts-expect-error This path takes a form, not JSON.
        body: { authority_id: "9a1b", title: "Merkblatt", file },
      });

    expectTypeOf(uploadJson).toBeFunction();
  });
});
