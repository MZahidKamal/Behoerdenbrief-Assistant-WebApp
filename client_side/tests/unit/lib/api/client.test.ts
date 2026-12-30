/**
 * Unit tests for the API client (MEMORY D-142, D-144).
 * fetch is replaced by a fake for each test, so no backend runs. The
 * fake returns real Response objects, the same type the browser gives.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  networkErrorCode,
  requestApi,
  sendApiRequest,
  unexpectedResponseErrorCode,
} from "@/lib/api/client";

// Test values only; never a real token.
const testApiBaseUrl = "http://localhost:8000";
const testAccessToken = "test-access-token";

// The fake fetch. Each test says what it returns.
const fetchMock = vi.fn<typeof fetch>();

/** Build a JSON response like the API sends. */
function createJsonResponse(
  body: unknown,
  status: number,
  contentType = "application/json",
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": contentType },
  });
}

/** Wait for a request that must fail and give back its ApiError. */
async function catchApiError(request: Promise<unknown>): Promise<ApiError> {
  try {
    await request;
  } catch (error) {
    if (error instanceof ApiError) {
      return error;
    }
    throw error;
  }
  throw new Error("Expected an ApiError, but the request succeeded.");
}

/** Read the URL and options of the first fetch call. */
function getFirstFetchCall(): { requestUrl: string; requestInit: RequestInit } {
  const [requestUrl, requestInit] = fetchMock.mock.calls[0];
  return { requestUrl: String(requestUrl), requestInit: requestInit ?? {} };
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", testApiBaseUrl);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("sendApiRequest: building the request", () => {
  it("test_send_api_request_sends_get_without_token_and_returns_json_when_no_options_given", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({ status: "ok" }, 200));

    // Act
    const responseBody = await sendApiRequest("/health");

    // Assert
    const { requestUrl, requestInit } = getFirstFetchCall();
    const requestHeaders = new Headers(requestInit.headers);
    expect(responseBody).toEqual({ status: "ok" });
    expect(requestUrl).toBe("http://localhost:8000/health");
    expect(requestInit.method).toBe("GET");
    expect(requestInit.body).toBeUndefined();
    expect(requestHeaders.get("Accept")).toBe("application/json");
    expect(requestHeaders.has("Authorization")).toBe(false);
    expect(requestHeaders.has("Content-Type")).toBe(false);
  });

  it("test_send_api_request_sends_no_cookies_and_no_cache_when_called", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await sendApiRequest("/api/v1/me");

    // Assert
    const { requestInit } = getFirstFetchCall();
    expect(requestInit.credentials).toBe("omit");
    expect(requestInit.cache).toBe("no-store");
  });

  it("test_send_api_request_joins_with_one_slash_when_base_url_ends_with_slash", async () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://localhost:8000/");
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await sendApiRequest("/api/v1/letters");

    // Assert
    expect(getFirstFetchCall().requestUrl).toBe(
      "http://localhost:8000/api/v1/letters",
    );
  });

  it("test_send_api_request_adds_bearer_token_when_access_token_given", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await sendApiRequest("/api/v1/me", { accessToken: testAccessToken });

    // Assert
    const requestHeaders = new Headers(getFirstFetchCall().requestInit.headers);
    expect(requestHeaders.get("Authorization")).toBe(
      `Bearer ${testAccessToken}`,
    );
  });

  it("test_send_api_request_sends_json_body_with_content_type_when_body_given", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({ is_read: true }, 200));

    // Act
    await sendApiRequest("/api/v1/letters/some-letter-id", {
      method: "PATCH",
      body: { deadline: "2026-12-24" },
    });

    // Assert
    const { requestInit } = getFirstFetchCall();
    const requestHeaders = new Headers(requestInit.headers);
    expect(requestInit.method).toBe("PATCH");
    expect(requestInit.body).toBe('{"deadline":"2026-12-24"}');
    expect(requestHeaders.get("Content-Type")).toBe("application/json");
  });

  it("test_send_api_request_passes_signal_to_fetch_when_signal_given", async () => {
    // Arrange
    const abortController = new AbortController();
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await sendApiRequest("/api/v1/me", { signal: abortController.signal });

    // Assert
    expect(getFirstFetchCall().requestInit.signal).toBe(abortController.signal);
  });

  it.each([true, undefined])(
    "test_send_api_request_passes_keepalive_%s_to_fetch",
    async (keepalive) => {
      fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
      await sendApiRequest("/api/v1/me", { method: "DELETE", keepalive });
      expect(getFirstFetchCall().requestInit.keepalive).toBe(keepalive);
    },
  );

  it("test_send_api_request_returns_undefined_when_status_is_204", async () => {
    // Arrange
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    // Act
    const responseBody = await sendApiRequest("/api/v1/me", { method: "DELETE" });

    // Assert
    expect(responseBody).toBeUndefined();
  });

  it("test_send_api_request_returns_undefined_when_status_202_has_no_body", async () => {
    // Arrange
    fetchMock.mockResolvedValue(new Response(null, { status: 202 }));

    // Act and Assert
    await expect(
      sendApiRequest("/api/v1/registrations/verification-code", {
        method: "POST",
        body: { email: "rahim@example.com" },
      }),
    ).resolves.toBeUndefined();
  });

  it("test_send_api_request_returns_json_when_status_202_has_body", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({ job_id: "job-1" }, 202));

    // Act
    const responseBody = await sendApiRequest("/api/v1/letters", {
      method: "POST",
    });

    // Assert
    expect(responseBody).toEqual({ job_id: "job-1" });
  });

  it("test_send_api_request_rethrows_other_error_when_body_read_fails", async () => {
    // Arrange
    const otherError = new DOMException("The body read was stopped.", "AbortError");
    const response = new Response("{}", { status: 200 });
    vi.spyOn(response, "json").mockRejectedValue(otherError);
    fetchMock.mockResolvedValue(response);

    // Act and Assert
    await expect(sendApiRequest("/api/v1/me")).rejects.toBe(otherError);
  });

  it("test_send_api_request_throws_unexpected_response_when_202_body_not_json", async () => {
    // Arrange
    fetchMock.mockResolvedValue(new Response("not json", { status: 202 }));

    // Act
    const apiError = await catchApiError(
      sendApiRequest("/api/v1/letters", { method: "POST" }),
    );

    // Assert
    expect(apiError.code).toBe(unexpectedResponseErrorCode);
    expect(apiError.status).toBe(202);
  });
});

describe("sendApiRequest: base URL and path checks", () => {
  it("test_send_api_request_throws_without_fetch_when_base_url_not_set", async () => {
    // Arrange
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", undefined);

    // Act and Assert
    await expect(sendApiRequest("/api/v1/me")).rejects.toThrow(
      "NEXT_PUBLIC_API_BASE_URL is not set.",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    ["no leading slash", "api/v1/me"],
    ["user info trick", "@evil.example/api/v1/me"],
    ["absolute URL", "https://evil.example/api/v1/me"],
    ["protocol-relative URL", "//evil.example/api/v1/me"],
  ])(
    "test_send_api_request_throws_without_fetch_when_path_is_%s",
    async (_caseName, badPath) => {
      // Act and Assert
      await expect(
        sendApiRequest(badPath, { accessToken: testAccessToken }),
      ).rejects.toThrow("The API path must start with a single '/'.");
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );
});

describe("sendApiRequest: errors", () => {
  it("test_send_api_request_throws_api_error_with_all_members_when_problem_details_returned", async () => {
    // Arrange
    fetchMock.mockResolvedValue(
      createJsonResponse(
        {
          type: "https://example.app/problems/transaction_limit_reached",
          title: "Monthly transaction limit reached",
          status: 403,
          detail: "The monthly transaction limit of the current plan is used up.",
          instance: "/api/v1/letters",
          code: "transaction_limit_reached",
        },
        403,
        "application/problem+json",
      ),
    );

    // Act
    const apiError = await catchApiError(
      sendApiRequest("/api/v1/letters", {
        method: "POST",
        body: {},
        accessToken: testAccessToken,
      }),
    );

    // Assert
    expect(apiError.name).toBe("ApiError");
    expect(apiError.status).toBe(403);
    expect(apiError.code).toBe("transaction_limit_reached");
    expect(apiError.title).toBe("Monthly transaction limit reached");
    expect(apiError.message).toBe("Monthly transaction limit reached");
    expect(apiError.detail).toBe(
      "The monthly transaction limit of the current plan is used up.",
    );
    expect(apiError.instance).toBe("/api/v1/letters");
    expect(apiError.fieldErrors).toEqual([]);
    expect(JSON.stringify(apiError)).not.toContain(testAccessToken);
    expect(apiError.message).not.toContain(testAccessToken);
  });

  it("test_send_api_request_reads_field_errors_and_skips_broken_items_when_validation_failed", async () => {
    // Arrange
    fetchMock.mockResolvedValue(
      createJsonResponse(
        {
          title: "Request validation failed",
          status: 422,
          detail: "One or more fields are invalid.",
          instance: "/api/v1/registrations",
          code: "validation_failed",
          errors: [
            {
              pointer: "/password",
              code: "password_too_short",
              detail: "At least 12 characters are required.",
            },
            "not an object",
            { pointer: "/email", code: 42, detail: "Code is not a string." },
          ],
        },
        422,
        "application/problem+json",
      ),
    );

    // Act
    const apiError = await catchApiError(
      sendApiRequest("/api/v1/registrations", { method: "POST", body: {} }),
    );

    // Assert
    expect(apiError.code).toBe("validation_failed");
    expect(apiError.fieldErrors).toEqual([
      {
        pointer: "/password",
        code: "password_too_short",
        detail: "At least 12 characters are required.",
      },
    ]);
  });

  it("test_send_api_request_uses_status_text_as_title_when_title_missing", async () => {
    // Arrange
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ code: "not_found" }), {
        status: 404,
        statusText: "Not Found",
      }),
    );

    // Act
    const apiError = await catchApiError(sendApiRequest("/api/v1/letters/x"));

    // Assert
    expect(apiError.code).toBe("not_found");
    expect(apiError.title).toBe("Not Found");
    expect(apiError.detail).toBeNull();
    expect(apiError.instance).toBeNull();
  });

  it.each([
    [0, 0],
    [9, 9],
    [-1, null],
    [1.5, null],
    ["1", null],
    [undefined, null],
  ])(
    "test_send_api_request_reads_file_position_%s_as_%s",
    async (sentPosition, readPosition) => {
      fetchMock.mockResolvedValue(
        createJsonResponse(
          { code: "file_too_large", file_position: sentPosition },
          413,
        ),
      );

      const apiError = await catchApiError(sendApiRequest("/api/v1/letters"));

      expect(apiError.filePosition).toBe(readPosition);
    },
  );

  it.each([
    ["an HTML page","<html>Bad Gateway</html>", 502],
    ["JSON without code", JSON.stringify({ title: "Bad Gateway" }), 502],
    ["JSON with an empty code", JSON.stringify({ code: "" }), 500],
    ["a JSON list", JSON.stringify(["error"]), 500],
    ["an empty body", "", 503],
  ])(
    "test_send_api_request_throws_unexpected_response_when_error_body_is_%s",
    async (_caseName, responseText, status) => {
      // Arrange
      fetchMock.mockResolvedValue(new Response(responseText, { status }));

      // Act
      const apiError = await catchApiError(sendApiRequest("/api/v1/me"));

      // Assert
      expect(apiError.code).toBe(unexpectedResponseErrorCode);
      expect(apiError.status).toBe(status);
      expect(apiError.fieldErrors).toEqual([]);
    },
  );

  it("test_send_api_request_throws_unexpected_response_when_success_body_is_not_json", async () => {
    // Arrange
    fetchMock.mockResolvedValue(new Response("not json", { status: 200 }));

    // Act
    const apiError = await catchApiError(sendApiRequest("/api/v1/me"));

    // Assert
    expect(apiError.code).toBe(unexpectedResponseErrorCode);
    expect(apiError.status).toBe(200);
  });

  it("test_send_api_request_throws_network_error_when_fetch_fails_with_type_error", async () => {
    // Arrange
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    // Act
    const apiError = await catchApiError(sendApiRequest("/api/v1/me"));

    // Assert
    expect(apiError.code).toBe(networkErrorCode);
    expect(apiError.status).toBe(0);
    expect(apiError.detail).toBeNull();
  });

  it("test_send_api_request_passes_cancel_on_unchanged_when_signal_aborted", async () => {
    // Arrange
    const abortController = new AbortController();
    abortController.abort();
    const abortError = new DOMException("The request was cancelled.", "AbortError");
    fetchMock.mockRejectedValue(abortError);

    // Act and Assert
    await expect(
      sendApiRequest("/api/v1/me", { signal: abortController.signal }),
    ).rejects.toBe(abortError);
  });

  it("test_send_api_request_passes_other_fetch_errors_on_unchanged_when_not_type_error", async () => {
    // Arrange
    const otherError = new RangeError("Some other problem.");
    fetchMock.mockRejectedValue(otherError);

    // Act and Assert
    await expect(sendApiRequest("/api/v1/me")).rejects.toBe(otherError);
  });
});

describe("requestApi: typed request", () => {
  it("test_request_api_sends_method_and_token_and_returns_json_when_path_is_in_schema", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({ status: "ok" }, 200));

    // Act
    const responseBody = await requestApi("/health", {
      method: "GET",
      accessToken: testAccessToken,
    });

    // Assert
    const { requestUrl, requestInit } = getFirstFetchCall();
    expect(responseBody).toEqual({ status: "ok" });
    expect(requestUrl).toBe("http://localhost:8000/health");
    expect(requestInit.method).toBe("GET");
    expect(new Headers(requestInit.headers).get("Authorization")).toBe(
      `Bearer ${testAccessToken}`,
    );
  });

  it("test_request_api_puts_path_parameter_into_the_path", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await requestApi("/api/v1/admin/authorities/{authority_id}", {
      method: "PATCH",
      pathParameters: { authority_id: "9a1b-0001" },
      body: { is_active: false },
    });

    // Assert
    const { requestUrl, requestInit } = getFirstFetchCall();
    expect(requestUrl).toBe(
      "http://localhost:8000/api/v1/admin/authorities/9a1b-0001",
    );
    expect(requestInit.method).toBe("PATCH");
    expect(requestInit.body).toBe(JSON.stringify({ is_active: false }));
  });

  it("test_request_api_encodes_path_parameter_so_it_cannot_change_path", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await requestApi("/api/v1/admin/authorities/{authority_id}", {
      method: "PATCH",
      pathParameters: { authority_id: "a/b?c#d" },
      body: {},
    });

    // Assert
    expect(getFirstFetchCall().requestUrl).toBe(
      "http://localhost:8000/api/v1/admin/authorities/a%2Fb%3Fc%23d",
    );
  });

  it("test_request_api_refuses_a_missing_path_parameter", async () => {
    // Arrange: a value can be missing only through a bug; the cast stands
    // for that bug. fetch would answer, so only the check can refuse.
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));
    const missingPathParameters = {} as { authority_id: string };

    // Act and Assert
    await expect(
      requestApi("/api/v1/admin/authorities/{authority_id}", {
        method: "PATCH",
        pathParameters: missingPathParameters,
        body: {},
      }),
    ).rejects.toThrow('The path parameter "authority_id" has no value.');
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("requestApi: query parameters", () => {
  it("test_request_api_adds_query_parameters_to_the_path", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await requestApi("/api/v1/admin/knowledge-sources", {
      method: "GET",
      queryParameters: { indexing_status: "failed", page: 2 },
    });

    // Assert
    const { requestUrl, requestInit } = getFirstFetchCall();
    expect(requestUrl).toBe(
      "http://localhost:8000/api/v1/admin/knowledge-sources?indexing_status=failed&page=2",
    );
    expect(requestInit.body).toBeUndefined();
  });

  it("test_request_api_encodes_query_values_so_they_add_no_parameter", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await requestApi("/api/v1/admin/knowledge-sources", {
      method: "GET",
      queryParameters: { authority_id: "a&page=9#ü +" },
    });

    // Assert: the server reads back exactly one parameter with this value.
    const requestUrl = new URL(getFirstFetchCall().requestUrl);
    expect([...requestUrl.searchParams.entries()]).toEqual([
      ["authority_id", "a&page=9#ü +"],
    ]);
    expect(requestUrl.hash).toBe("");
  });

  it("test_request_api_leaves_out_undefined_query_values", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await requestApi("/api/v1/admin/knowledge-sources", {
      method: "GET",
      queryParameters: { authority_id: undefined, page: 1 },
    });

    // Assert
    expect(getFirstFetchCall().requestUrl).toBe(
      "http://localhost:8000/api/v1/admin/knowledge-sources?page=1",
    );
  });

  it("test_request_api_adds_no_question_mark_without_query_values", async () => {
    // Arrange
    fetchMock.mockResolvedValue(createJsonResponse({}, 200));

    // Act
    await requestApi("/api/v1/admin/knowledge-sources", {
      method: "GET",
      queryParameters: { authority_id: undefined },
    });

    // Assert
    expect(getFirstFetchCall().requestUrl).toBe(
      "http://localhost:8000/api/v1/admin/knowledge-sources",
    );
  });
});

describe("requestApi: multipart body", () => {
  it("test_request_api_sends_a_form_with_the_fixed_file_name", async () => {
    // Arrange: a real name can hold personal data, so it must not be sent.
    fetchMock.mockResolvedValue(createJsonResponse({ id: "k1" }, 202));
    const pdfFile = new File(["%PDF-1.7"], "Max Mustermann.pdf", {
      type: "application/pdf",
    });

    // Act
    const responseBody = await requestApi(
      "/api/v1/admin/knowledge-sources/pdf-uploads",
      {
        method: "POST",
        accessToken: testAccessToken,
        multipartBody: {
          authority_id: "9a1b",
          title: "Merkblatt Bürgergeld",
          file: pdfFile,
        },
      },
    );

    // Assert
    const { requestInit } = getFirstFetchCall();
    const formData = requestInit.body as FormData;
    expect(responseBody).toEqual({ id: "k1" });
    expect(formData).toBeInstanceOf(FormData);
    expect([...formData.keys()]).toEqual(["authority_id", "title", "file"]);
    expect(formData.get("authority_id")).toBe("9a1b");
    expect(formData.get("title")).toBe("Merkblatt Bürgergeld");
    const sentFile = formData.get("file") as File;
    expect(sentFile.name).toBe("source.pdf");
    expect(sentFile.size).toBe(pdfFile.size);
  });

  it("test_request_api_sets_no_content_type_for_a_form", async () => {
    // Arrange: only the browser knows the boundary of the form.
    fetchMock.mockResolvedValue(createJsonResponse({}, 202));

    // Act
    await requestApi(
      "/api/v1/admin/knowledge-sources/{knowledge_source_id}/pdf-file",
      {
        method: "POST",
        accessToken: testAccessToken,
        pathParameters: { knowledge_source_id: "k1" },
        multipartBody: { file: new Blob(["%PDF-1.7"]) },
      },
    );

    // Assert
    const { requestUrl, requestInit } = getFirstFetchCall();
    const requestHeaders = new Headers(requestInit.headers);
    expect(requestUrl).toBe(
      "http://localhost:8000/api/v1/admin/knowledge-sources/k1/pdf-file",
    );
    expect(requestHeaders.has("Content-Type")).toBe(false);
    expect(requestHeaders.get("Authorization")).toBe(
      `Bearer ${testAccessToken}`,
    );
  });
});
