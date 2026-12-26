/**
 * Sends files to the backend API and reports the progress, which fetch
 * cannot do. The rules are the same as in client.ts: a typed path, the base
 * URL, the Bearer token, no cookies and one ApiError (API_DESIGN §2.1, §3;
 * MEMORY D-142, D-144).
 */
import {
  ApiError,
  buildRequestUrl,
  networkErrorCode,
  readApiResponse,
  type ApiSuccessResponseBodyOf,
} from "@/lib/api/client";
import type { paths } from "@/lib/api/schema";

/**
 * The time until all files are sent, and then again until the answer comes.
 * The server gives up after 120 seconds each (API_DESIGN §4.5), so its own
 * answer comes first when it can.
 */
export const uploadStepTimeLimitMilliseconds = 130_000;

// The file name in the form. The API never uses the name of the client, and
// the real one can hold personal data.
const uploadedFileName = "page";

/** The form of one POST operation, or never without a form. */
type UploadFormOf<Path extends keyof paths> = paths[Path] extends {
  post: {
    requestBody: { content: { "multipart/form-data": infer UploadForm } };
  };
}
  ? UploadForm
  : never;

/** The fields of a form that take a list of files (`string[]` in the types). */
type FileListFieldOf<UploadForm> = {
  [FieldName in keyof UploadForm]: UploadForm[FieldName] extends string[]
    ? FieldName
    : never;
}[keyof UploadForm];

/** The paths that take a list of files. */
export type ApiUploadPath = {
  [Path in keyof paths]: [FileListFieldOf<UploadFormOf<Path>>] extends [never]
    ? never
    : Path;
}[keyof paths];

/** The answer of an upload. */
export type ApiUploadAnswer<Path extends ApiUploadPath> =
  ApiSuccessResponseBodyOf<paths[Path]["post"]>;

/** Options of one upload. */
export type ApiUploadOptions<Path extends ApiUploadPath> = {
  /** The form field of the files (typed) and the files in their order. */
  multipartBody: Record<
    FileListFieldOf<UploadFormOf<Path>> & string,
    readonly Blob[]
  >;
  /**
   * A UUID for these files. The browser can send a request twice by itself;
   * the server then answers with the same result (API_DESIGN §4.5).
   */
  idempotencyKey: string;
  /** Supabase access token; it is sent as a Bearer token. */
  accessToken?: string;
  /** Signal to stop the upload. */
  signal: AbortSignal;
  /** Called with the sent part of the request, from 0 to 1. */
  onProgress: (sentPart: number) => void;
  /** Called once when all bytes are sent and only the answer is missing. */
  onBodySent: () => void;
};

/**
 * The connection was lost, or no answer came in time. The server can have
 * the files or not, so the caller must look before it sends them again.
 *
 * It counts from the start of the request and not only after the last byte:
 * the browser reports the sent bytes a little late.
 */
export class UploadResultUnknownError extends ApiError {
  /** Create the error with the code of a lost connection. */
  constructor() {
    super({
      status: 0,
      code: networkErrorCode,
      title: "The result of the upload is not known.",
      detail: null,
      instance: null,
      fieldErrors: [],
    });
    this.name = "UploadResultUnknownError";
  }
}

/** The files were not sent in time. The server refuses such a request. */
function createSendingTimeoutError(): ApiError {
  return new ApiError({
    status: 0,
    code: "request_timeout",
    title: "The files were not sent in time.",
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

/** Build the form; every file gets the same neutral name. */
function buildUploadForm(
  multipartBody: Readonly<Record<string, readonly Blob[]>>,
): FormData {
  const formData = new FormData();
  for (const [fieldName, files] of Object.entries(multipartBody)) {
    for (const file of files) {
      formData.append(fieldName, file, uploadedFileName);
    }
  }
  return formData;
}

/** Turn the finished request into the answer type of client.ts. */
function buildResponse(request: XMLHttpRequest): Response {
  // A Response with status 204 must not get a body.
  return new Response(request.status === 204 ? null : request.responseText, {
    status: request.status,
    statusText: request.statusText,
  });
}

/**
 * Send files with one POST request.
 *
 * @param path - API path from the generated schema that takes files.
 * @param options - The files, the token, the stop signal and the progress.
 * @returns The success answer.
 * @throws ApiError when the API answers with an error, or with the code
 *   `request_timeout` when the files are not sent in time.
 * @throws UploadResultUnknownError when the connection is lost or no answer
 *   comes in time.
 * @throws DOMException "AbortError" when the signal stops the upload.
 */
export async function uploadToApi<Path extends ApiUploadPath>(
  path: Path,
  options: ApiUploadOptions<Path>,
): Promise<ApiUploadAnswer<Path>> {
  const { accessToken, signal, onProgress, onBodySent } = options;
  signal.throwIfAborted();
  const request = new XMLHttpRequest();
  // `withCredentials` stays false, so no cookies go to the API.
  request.open("POST", buildRequestUrl(path));
  // No Content-Type here: the browser sets it with the boundary of the form.
  request.setRequestHeader("Accept", "application/json");
  request.setRequestHeader("Idempotency-Key", options.idempotencyKey);
  if (accessToken) {
    request.setRequestHeader("Authorization", `Bearer ${accessToken}`);
  }

  await new Promise<void>((resolve, reject) => {
    let timeLimit: ReturnType<typeof setTimeout> | undefined;

    function finish(): void {
      clearTimeout(timeLimit);
      signal.removeEventListener("abort", stopBySignal);
    }
    // The promise ends first; then the abort event of the request is late
    // and changes nothing.
    function stop(reason: unknown): void {
      finish();
      reject(reason);
      request.abort();
    }
    function stopBySignal(): void {
      stop(signal.reason);
    }

    signal.addEventListener("abort", stopBySignal);
    timeLimit = setTimeout(() => {
      stop(createSendingTimeoutError());
    }, uploadStepTimeLimitMilliseconds);

    request.upload.addEventListener("progress", ({ loaded, total }) => {
      onProgress(total > 0 ? loaded / total : 0);
    });
    request.upload.addEventListener("load", () => {
      clearTimeout(timeLimit);
      timeLimit = setTimeout(() => {
        stop(new UploadResultUnknownError());
      }, uploadStepTimeLimitMilliseconds);
      onBodySent();
    });
    request.addEventListener("load", () => {
      finish();
      resolve();
    });
    request.addEventListener("error", () => {
      finish();
      reject(new UploadResultUnknownError());
    });
    request.send(buildUploadForm(options.multipartBody));
  });

  // The types check the form at compile time; the answer comes from our own
  // API (MEMORY D-144).
  return (await readApiResponse(
    buildResponse(request),
  )) as ApiUploadAnswer<Path>;
}
