/**
 * The fetch client for the backend API. It builds the URL from
 * NEXT_PUBLIC_API_BASE_URL, adds the Bearer token when given, and turns
 * every error into one ApiError with a `code` (API_DESIGN §2.1, §3;
 * MEMORY D-142).
 */

/** HTTP methods the API uses (API_DESIGN §1.5). */
export type ApiRequestMethod = "GET" | "POST" | "PATCH" | "DELETE";

/** One field error of a `422 validation_failed` response (API_DESIGN §3.1). */
export type ApiFieldError = {
  /** Where the error is, for example `/password` or `/query/page`. */
  pointer: string;
  /** Field error code, for example `too_long`. */
  code: string;
  /** English text for developers. */
  detail: string;
};

/** Options of one API request. */
export type ApiRequestOptions = {
  /** HTTP method; the default is `GET`. */
  method?: ApiRequestMethod;
  /** Request body; it is sent as JSON. */
  body?: unknown;
  /** Supabase access token; when given, it is sent as a Bearer token. */
  accessToken?: string;
  /** Signal to cancel the request (TanStack Query gives one). */
  signal?: AbortSignal;
};

/** All values an ApiError is built from. */
export type ApiErrorFields = {
  /** HTTP status; 0 when the API could not be reached. */
  status: number;
  /** Error code; the frontend shows the text for it (T-053). */
  code: string;
  /** Short English summary. */
  title: string;
  /** English explanation of this case, or null. */
  detail: string | null;
  /** Request path the error belongs to, or null. */
  instance: string | null;
  /** Field errors of a `422 validation_failed`; empty otherwise. */
  fieldErrors: ApiFieldError[];
};

/** Code of an ApiError when the API could not be reached. */
export const networkErrorCode = "network_error";

/** Code of an ApiError when the response is not what the API sends. */
export const unexpectedResponseErrorCode = "unexpected_response";

/**
 * The one error type of the API client. Components show the text for
 * `code` from the message files (RULES §5).
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly title: string;
  readonly detail: string | null;
  readonly instance: string | null;
  readonly fieldErrors: ApiFieldError[];

  /**
   * Create an API error.
   *
   * @param fields - The values of the error.
   */
  constructor(fields: ApiErrorFields) {
    // The message is the English title: it never holds personal data or
    // the token.
    super(fields.title);
    this.name = "ApiError";
    this.status = fields.status;
    this.code = fields.code;
    this.title = fields.title;
    this.detail = fields.detail;
    this.instance = fields.instance;
    this.fieldErrors = fields.fieldErrors;
  }
}

// Marks a body that is not valid JSON, so it can never be mistaken for
// a real JSON value.
const invalidJsonBody = Symbol("invalidJsonBody");

/**
 * Read the API base URL from the environment.
 * The variable is written out in full on purpose: Next.js puts its
 * value into the browser code only in this exact form.
 */
function getApiBaseUrl(): string {
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL is not set.");
  }

  // Remove a trailing slash, so base URL and path join with one slash.
  return apiBaseUrl.replace(/\/+$/, "");
}

/**
 * Join the base URL and the path.
 * The path must start with exactly one "/". Then the host always comes
 * from the base URL, so the token can never go to another server.
 */
function buildRequestUrl(path: string): string {
  if (!path.startsWith("/") || path.startsWith("//")) {
    throw new Error("The API path must start with a single '/'.");
  }
  return `${getApiBaseUrl()}${path}`;
}

/** Check that a value is a plain JSON object. */
function isJsonObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Read a member that must be a string; anything else gives null. */
function readOptionalString(
  jsonObject: Record<string, unknown>,
  memberName: string,
): string | null {
  const memberValue = jsonObject[memberName];
  return typeof memberValue === "string" ? memberValue : null;
}

/** Read the `errors` list of a Problem Details body; skip broken items. */
function readFieldErrors(errorsValue: unknown): ApiFieldError[] {
  if (!Array.isArray(errorsValue)) {
    return [];
  }

  const fieldErrors: ApiFieldError[] = [];
  for (const errorItem of errorsValue) {
    if (!isJsonObject(errorItem)) {
      continue;
    }
    const pointer = readOptionalString(errorItem, "pointer");
    const code = readOptionalString(errorItem, "code");
    const detail = readOptionalString(errorItem, "detail");
    if (pointer !== null && code !== null && detail !== null) {
      fieldErrors.push({ pointer, code, detail });
    }
  }
  return fieldErrors;
}

/** Read the response body as JSON, or give the invalid-JSON mark. */
async function readJsonBody(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch (error) {
    // Only a body that is not valid JSON is handled here; any other
    // error (for example a cancel) goes on.
    if (error instanceof SyntaxError) {
      return invalidJsonBody;
    }
    throw error;
  }
}

/** Build the ApiError for a response that is not valid. */
function createUnexpectedResponseError(status: number): ApiError {
  return new ApiError({
    status,
    code: unexpectedResponseErrorCode,
    title: "Unexpected response from the API.",
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

/** Turn an error response into an ApiError (API_DESIGN §3.1). */
async function createApiErrorFromResponse(
  response: Response,
): Promise<ApiError> {
  const responseBody = await readJsonBody(response);

  // Problem Details from our API always have a `code`. Without it, the
  // body came from somewhere else, for example a proxy error page.
  if (!isJsonObject(responseBody)) {
    return createUnexpectedResponseError(response.status);
  }
  const code = readOptionalString(responseBody, "code");
  if (!code) {
    return createUnexpectedResponseError(response.status);
  }

  return new ApiError({
    status: response.status,
    code,
    title: readOptionalString(responseBody, "title") ?? response.statusText,
    detail: readOptionalString(responseBody, "detail"),
    instance: readOptionalString(responseBody, "instance"),
    fieldErrors: readFieldErrors(responseBody.errors),
  });
}

/**
 * Send one request to the backend API.
 * Until T-054 brings the generated types, the caller names the type of
 * the response body.
 *
 * @param path - Full API path, for example `/api/v1/letters`.
 * @param options - Method, body, access token and cancel signal.
 * @returns The response body as JSON; `undefined` for `204 No Content`.
 * @throws ApiError when the API answers with an error, the answer is
 *   not valid, or the API cannot be reached.
 */
export async function requestApi<ResponseBody>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<ResponseBody> {
  const { method = "GET", body, accessToken, signal } = options;
  const requestUrl = buildRequestUrl(path);

  // Headers: JSON in and out; the token only when the caller gives one.
  const requestHeaders = new Headers({ Accept: "application/json" });
  if (body !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
  }
  if (accessToken) {
    requestHeaders.set("Authorization", `Bearer ${accessToken}`);
  }

  // Send the request. No cookies go to the API (Bearer only), and the
  // browser must not keep the answer (SECURITY §12).
  let response: Response;
  try {
    response = await fetch(requestUrl, {
      method,
      headers: requestHeaders,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "omit",
      cache: "no-store",
      signal,
    });
  } catch (error) {
    // A cancelled request goes on unchanged, so TanStack Query sees the
    // cancel. fetch throws a TypeError when the network fails.
    if (signal?.aborted || !(error instanceof TypeError)) {
      throw error;
    }
    throw new ApiError({
      status: 0,
      code: networkErrorCode,
      title: "The API could not be reached.",
      detail: null,
      instance: null,
      fieldErrors: [],
    });
  }

  // Error status: turn the Problem Details into an ApiError.
  if (!response.ok) {
    throw await createApiErrorFromResponse(response);
  }

  // Success: 204 has no body; every other answer must be valid JSON.
  if (response.status === 204) {
    return undefined as ResponseBody;
  }
  const responseBody = await readJsonBody(response);
  if (responseBody === invalidJsonBody) {
    throw createUnexpectedResponseError(response.status);
  }
  return responseBody as ResponseBody;
}
