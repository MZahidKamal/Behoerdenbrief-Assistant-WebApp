/**
 * Loads a file with a one-time download path of the backend API and saves
 * it, without leaving the page (API_DESIGN §1.8, §4.7; MEMORY D-372). An
 * opened link would lead out of the app to a page with JSON when the storage
 * fails.
 *
 * The path holds a token that opens the file, so it is never put into an
 * error, a log, the address of the page or the browser storage.
 */
import {
  ApiError,
  buildRequestUrl,
  createApiErrorFromResponse,
  networkErrorCode,
  unexpectedResponseErrorCode,
} from "@/lib/api/client";

// Exactly one token below the download path: no other path, no query and no
// "..", so the function can never load anything else.
const downloadPathPattern = /^\/api\/v1\/downloads\/[A-Za-z0-9_-]+$/;

/**
 * How long the `blob:` address of a saved file stays valid. The browser
 * starts to save after the click, and some browsers ask the user first.
 */
export const savedFileAddressLifetimeInMilliseconds = 40_000;

/** Options of one file download. */
export type ApiFileDownloadOptions = {
  /** The name of the saved file. */
  fileName: string;
  /** The size that the API promised; a file with another one is not saved. */
  sizeBytes: number;
  /** Signal to stop the download. After it, nothing is saved. */
  signal: AbortSignal;
};

/** Build an error without the path, which holds the token. */
function createDownloadError(
  status: number,
  code: string,
  title: string,
): ApiError {
  return new ApiError({
    status,
    code,
    title,
    detail: null,
    instance: null,
    fieldErrors: [],
  });
}

/** Load the whole file, or throw the ApiError of the answer. */
async function loadFile(
  downloadPath: string,
  signal: AbortSignal,
): Promise<Blob> {
  const requestUrl = buildRequestUrl(downloadPath);
  try {
    // The token in the path is the only key: no access token, no cookies.
    const response = await fetch(requestUrl, {
      credentials: "omit",
      cache: "no-store",
      signal,
    });
    if (!response.ok) {
      const { status, code, title } = await createApiErrorFromResponse(response);
      throw createDownloadError(status, code, title);
    }
    return await response.blob();
  } catch (error) {
    // fetch and the reading of the file throw a TypeError when the
    // connection fails; a stopped download goes on unchanged.
    if (signal.aborted || !(error instanceof TypeError)) {
      throw error;
    }
    throw createDownloadError(
      0,
      networkErrorCode,
      "The file could not be loaded.",
    );
  }
}

/** Let the browser save a file through a short-lived `blob:` address. */
function saveFile(file: Blob, fileName: string): void {
  const fileAddress = URL.createObjectURL(file);
  try {
    const link = document.createElement("a");
    link.href = fileAddress;
    link.download = fileName;
    link.click();
  } finally {
    // Revoked later, or the file stays in the memory of the page.
    setTimeout(() => {
      URL.revokeObjectURL(fileAddress);
    }, savedFileAddressLifetimeInMilliseconds);
  }
}

/**
 * Load one file and save it. The token works only once, so a new try needs a
 * new download path.
 *
 * @param downloadPath - The `download_url` of a download token answer.
 * @param options - The file name, the expected size and the stop signal.
 * @returns A promise that resolves when the browser has got the whole file.
 * @throws ApiError when the API answers with an error, cannot be reached, or
 *   sends a file with another size.
 * @throws Error when the path is not a download path.
 * @throws DOMException "AbortError" when the signal stops the download.
 */
export async function downloadApiFile(
  downloadPath: string,
  { fileName, sizeBytes, signal }: ApiFileDownloadOptions,
): Promise<void> {
  if (!downloadPathPattern.test(downloadPath)) {
    throw new Error("The path is not a download path of the API.");
  }
  const file = await loadFile(downloadPath, signal);
  // The signal can come after the last byte, for example with a logout.
  signal.throwIfAborted();
  if (file.size !== sizeBytes) {
    throw createDownloadError(
      200,
      unexpectedResponseErrorCode,
      "The file has another size than expected.",
    );
  }
  saveFile(file, fileName);
}
