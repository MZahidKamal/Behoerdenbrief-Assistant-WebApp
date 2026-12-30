/**
 * The fetch client for the backend API. It builds the URL from
 * NEXT_PUBLIC_API_BASE_URL, adds the Bearer token when given, and turns
 * every error into one ApiError with a `code` (API_DESIGN §2.1, §3;
 * MEMORY D-142). Paths, bodies and answers are typed with the types
 * generated from the OpenAPI document (RULES §5, MEMORY D-144).
 */
import type { paths } from "@/lib/api/schema";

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
  /**
   * The fields of a form with a file, instead of `body`; they are sent as
   * `multipart/form-data`. A field that is `undefined` is left out.
   */
  multipartBody?: Readonly<Record<string, string | Blob | undefined>>;
  /** Supabase access token; when given, it is sent as a Bearer token. */
  accessToken?: string;
  /** Signal to cancel the request (TanStack Query gives one). */
  signal?: AbortSignal;
  /** True for a request that must go on when a new page loads. */
  keepalive?: boolean;
};

// The JSON content of a request body or a response in the generated types.
type JsonContent<ContentBody> = {
  content: { "application/json": ContentBody };
};

// The form content of a request body in the generated types.
type MultipartContent<ContentBody> = {
  content: { "multipart/form-data": ContentBody };
};

// The generated types call a file `string`, like every other form field, so
// the file fields are known by their name.
type MultipartFileFieldName = "file";

// The generated operation of one path and method, or never when the path
// has no such method.
type ApiOperation<
  Path extends keyof paths,
  Method extends ApiRequestMethod,
> =
  Lowercase<Method> extends keyof paths[Path]
    ? NonNullable<paths[Path][Lowercase<Method>]>
    : never;

// The methods of a path that the client can call. Path and query parameters
// come from the `pathParameters` and `queryParameters` options (MEMORY
// D-144).
type CallableMethodOfPath<Path extends keyof paths> = {
  [Method in ApiRequestMethod]: [ApiOperation<Path, Method>] extends [never]
    ? never
    : Method;
}[ApiRequestMethod];

// Every API path the client can call, from the generated schema.
type ApiPath = {
  [Path in keyof paths]: [CallableMethodOfPath<Path>] extends [never]
    ? never
    : Path;
}[keyof paths];

// The HTTP methods the client can call for one API path.
type ApiMethodOfPath<Path extends ApiPath> = CallableMethodOfPath<Path>;

/**
 * The `body` option of one generated operation: required, optional, or
 * not allowed, as the OpenAPI document says. Exported for the type tests
 * only; not part of `lib/api/index.ts`.
 */
export type ApiRequestBodyOption<Operation> =
  Operation extends { requestBody: JsonContent<infer RequestBody> }
    ? { body: RequestBody }
    : Operation extends { requestBody?: never }
      ? { body?: never }
      : Operation extends { requestBody?: JsonContent<infer RequestBody> }
        ? { body?: RequestBody }
        : { body?: never };

/**
 * The `multipartBody` option of one generated operation: an object with the
 * fields of its form, or not allowed when it takes no form. A file field
 * takes a `File` or a `Blob`. Exported for the type tests only; not part of
 * `lib/api/index.ts`.
 */
export type ApiMultipartBodyOption<Operation> = Operation extends {
  requestBody: MultipartContent<infer FormBody>;
}
  ? {
      multipartBody: {
        [FieldName in keyof FormBody]: FieldName extends MultipartFileFieldName
          ? Blob
          : FormBody[FieldName];
      };
    }
  : { multipartBody?: never };

/**
 * The success answer of one generated operation: the JSON body of 200,
 * 201 or 202, and `undefined` for 204 No Content and for a 202 without
 * content (API_DESIGN §4.2). Exported for the type
 * tests only; not part of `lib/api/index.ts`.
 */
export type ApiSuccessResponseBodyOf<Operation> = Operation extends {
  responses: infer Responses;
}
  ?
      | (Responses extends { 200: JsonContent<infer ResponseBody> }
          ? ResponseBody
          : never)
      | (Responses extends { 201: JsonContent<infer ResponseBody> }
          ? ResponseBody
          : never)
      | (Responses extends { 202: JsonContent<infer ResponseBody> }
          ? ResponseBody
          : never)
      | (Responses extends { 202: { content?: never } } ? undefined : never)
      | (Responses extends { 204: unknown } ? undefined : never)
  : never;

// The path parameters of one generated operation, or never when its path
// has none (the generated type then says `path?: never`).
type ApiPathParametersOf<Operation> = Operation extends {
  parameters: { path: infer PathParameters };
}
  ? PathParameters
  : never;

/**
 * The `pathParameters` option of one generated operation: required when
 * its path has parameters, and not allowed otherwise (MEMORY D-144).
 * Exported for the type tests only; not part of `lib/api/index.ts`.
 */
export type ApiPathParametersOption<Operation> = [
  ApiPathParametersOf<Operation>,
] extends [never]
  ? { pathParameters?: never }
  : { pathParameters: ApiPathParametersOf<Operation> };

// Query parameters without `null`: a query has no way to send it, and a
// parameter without a value is left out.
type WithoutNullValues<QueryParameters> = {
  [ParameterName in keyof QueryParameters]: Exclude<
    QueryParameters[ParameterName],
    null
  >;
};

/**
 * The `queryParameters` option of one generated operation: required or
 * optional, as the OpenAPI document says, and not allowed when the
 * operation has none (MEMORY D-144). Exported for the type tests only; not
 * part of `lib/api/index.ts`.
 */
export type ApiQueryParametersOption<Operation> = Operation extends {
  parameters: { query?: never };
}
  ? { queryParameters?: never }
  : Operation extends { parameters: { query: infer QueryParameters } }
    ? { queryParameters: WithoutNullValues<QueryParameters> }
    : Operation extends { parameters: { query?: infer QueryParameters } }
      ? { queryParameters?: WithoutNullValues<NonNullable<QueryParameters>> }
      : { queryParameters?: never };

// Options of one typed API request. `method` is required and must exist
// for the path; the token and the cancel signal work as in sendApiRequest.
type TypedApiRequestOptions<
  Path extends ApiPath,
  Method extends ApiMethodOfPath<Path>,
> = {
  method: Method;
  accessToken?: string;
  signal?: AbortSignal;
  keepalive?: boolean;
} & ApiRequestBodyOption<ApiOperation<Path, Method>> &
  ApiMultipartBodyOption<ApiOperation<Path, Method>> &
  ApiPathParametersOption<ApiOperation<Path, Method>> &
  ApiQueryParametersOption<ApiOperation<Path, Method>>;

// The success answer of one API path and method.
type ApiSuccessResponseBody<
  Path extends ApiPath,
  Method extends ApiMethodOfPath<Path>,
> = ApiSuccessResponseBodyOf<ApiOperation<Path, Method>>;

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
  /**
   * The wrong file of an upload, counted from 0 in the order of the request
   * (`file_position`, API_DESIGN §3.1); left out or null otherwise.
   */
  filePosition?: number | null;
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
  readonly filePosition: number | null;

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
    this.filePosition = fields.filePosition ?? null;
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
 * from the base URL, so the token can never go to another server. Only for
 * the two ways to send a request; not exported from `lib/api/index.ts`.
 *
 * @param path - Full API path, for example `/api/v1/letters`.
 * @returns The full URL.
 * @throws Error when the path does not start with one "/".
 */
export function buildRequestUrl(path: string): string {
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

/** Read the position of a wrong file; anything but 0, 1, 2 … gives null. */
function readFilePosition(filePositionValue: unknown): number | null {
  return Number.isInteger(filePositionValue) && Number(filePositionValue) >= 0
    ? Number(filePositionValue)
    : null;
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

/**
 * Turn an error response into an ApiError (API_DESIGN §3.1). Only for the
 * ways to send a request in `lib/api`; not exported from its index.
 *
 * @param response - The answer with an error status.
 * @returns The error with the code of the answer.
 */
export async function createApiErrorFromResponse(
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
    filePosition: readFilePosition(responseBody.file_position),
  });
}

// The file name in every form. The API never uses the name of the client,
// and the real one can hold personal data (API_DESIGN §5.3).
const multipartFileName = "source.pdf";

/**
 * Build the form of a request.
 *
 * @param multipartBody - The form fields; `undefined` values are left out.
 * @returns The form, with the fixed file name for every file.
 */
function buildFormData(
  multipartBody: Readonly<Record<string, string | Blob | undefined>>,
): FormData {
  const formData = new FormData();
  for (const [fieldName, fieldValue] of Object.entries(multipartBody)) {
    if (fieldValue instanceof Blob) {
      formData.append(fieldName, fieldValue, multipartFileName);
    } else if (fieldValue !== undefined) {
      formData.append(fieldName, fieldValue);
    }
  }
  return formData;
}

/**
 * Send one request to the backend API, without types for path and
 * answer. Features use the typed `requestApi`; this function is not
 * exported from `lib/api/index.ts` (MEMORY D-144).
 *
 * @param path - Full API path, for example `/api/v1/letters`.
 * @param options - Method, JSON or form body, access token and cancel signal.
 * @returns The response body as JSON; `undefined` for `204 No Content`
 *   and for a `202` without a body.
 * @throws ApiError when the API answers with an error, the answer is
 *   not valid, or the API cannot be reached.
 */
export async function sendApiRequest(
  path: string,
  options: ApiRequestOptions = {},
): Promise<unknown> {
  const { method = "GET", body, multipartBody, accessToken } = options;
  const { signal, keepalive } = options;
  const requestUrl = buildRequestUrl(path);
  let requestBody: string | FormData | undefined;
  if (multipartBody !== undefined) {
    requestBody = buildFormData(multipartBody);
  } else if (body !== undefined) {
    requestBody = JSON.stringify(body);
  }

  // Headers: JSON in and out; the token only when the caller gives one. A
  // form gets no Content-Type here: the browser sets it with the boundary
  // between the fields, which only the browser knows.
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
      body: requestBody,
      credentials: "omit",
      cache: "no-store",
      signal,
      keepalive,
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
  return readApiResponse(response);
}

/**
 * Read the answer of the API. Only for the two ways to send a request,
 * `sendApiRequest` and `uploadToApi`; not exported from `lib/api/index.ts`.
 *
 * @param response - The answer.
 * @returns The body as JSON; `undefined` for `204` and for a `202` without a
 *   body.
 * @throws ApiError when the API answered with an error or the answer is not
 *   valid.
 */
export async function readApiResponse(response: Response): Promise<unknown> {
  // Error status: turn the Problem Details into an ApiError.
  if (!response.ok) {
    throw await createApiErrorFromResponse(response);
  }

  // Success: 204 has no body, and a 202 may have none (API_DESIGN §4.2);
  // every other answer, also a 202 with a body, must be valid JSON. The
  // copy is read, so the body itself can still be read as JSON.
  if (response.status === 204) {
    return undefined;
  }
  if (response.status === 202 && (await response.clone().text()) === "") {
    return undefined;
  }
  const responseBody = await readJsonBody(response);
  if (responseBody === invalidJsonBody) {
    throw createUnexpectedResponseError(response.status);
  }
  return responseBody;
}

// One `{name}` part of an API path from the generated schema.
const pathParameterPattern = /\{([^{}]+)\}/g;

/**
 * Fill each `{name}` part of an API path with its value. Each value is
 * encoded with `encodeURIComponent`, so a value can never add a path part
 * or a query (MEMORY D-144).
 *
 * @param path - The API path from the generated schema.
 * @param pathParameters - The value of each path part; empty for a path
 *   without parameters.
 * @returns The path with every part filled in.
 * @throws Error when a part has no value; this is a bug in our own code.
 */
function fillPathParameters(
  path: string,
  pathParameters: Readonly<Record<string, string>>,
): string {
  return path.replace(
    pathParameterPattern,
    (_pathPart, parameterName: string) => {
      // Only own keys count, so a name like "constructor" never reads a
      // built-in property of the object.
      if (!Object.hasOwn(pathParameters, parameterName)) {
        throw new Error(`The path parameter "${parameterName}" has no value.`);
      }
      return encodeURIComponent(pathParameters[parameterName]);
    },
  );
}

/**
 * Build the query of a request. Every value is encoded, so it can never add
 * a parameter of its own (MEMORY D-144).
 *
 * @param queryParameters - The query values; `undefined` ones are left out.
 * @returns The query with its question mark, or an empty text without values.
 */
function buildQuery(
  queryParameters: Readonly<
    Record<string, string | number | boolean | undefined>
  >,
): string {
  const searchParameters = new URLSearchParams();
  for (const [name, value] of Object.entries(queryParameters)) {
    if (value !== undefined) {
      searchParameters.append(name, String(value));
    }
  }
  const queryText = searchParameters.toString();
  return queryText === "" ? "" : `?${queryText}`;
}

/**
 * Send one typed request to the backend API. Path, method, parameters and
 * body must match the OpenAPI document; the answer has the generated type
 * (RULES §5, MEMORY D-144).
 *
 * @param path - API path from the generated schema, for example `/health`
 *   or `/api/v1/admin/authorities/{authority_id}`.
 * @param options - Method, path and query parameters, JSON or form body,
 *   access token and cancel signal.
 * @returns The success answer; `undefined` for `204 No Content` and for
 *   a `202` without a body.
 * @throws ApiError when the API answers with an error, the answer is
 *   not valid, or the API cannot be reached.
 * @throws Error when a path parameter has no value.
 */
export async function requestApi<
  Path extends ApiPath,
  Method extends ApiMethodOfPath<Path>,
>(
  path: Path,
  options: TypedApiRequestOptions<Path, Method>,
): Promise<ApiSuccessResponseBody<Path, Method>> {
  // The types check path, method, parameters and body at compile time. The
  // answer is not checked at run time: it comes from our own API (MEMORY
  // D-144).
  const { pathParameters, queryParameters, ...requestOptions } = options;
  const filledPath = fillPathParameters(path, pathParameters ?? {});
  // TypeScript cannot follow the form type through the generic path, so the
  // cast tells it what the option types already guarantee.
  const responseBody = await sendApiRequest(
    `${filledPath}${buildQuery(queryParameters ?? {})}`,
    requestOptions as ApiRequestOptions,
  );
  return responseBody as ApiSuccessResponseBody<Path, Method>;
}
