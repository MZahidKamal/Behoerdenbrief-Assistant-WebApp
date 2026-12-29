/**
 * Tests for the file download of the API (API_DESIGN §1.8, §4.7; MEMORY
 * D-372): which paths are allowed, what the request holds, the errors, the
 * size check, the stop, and that a file is saved with a short-lived address.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";
import {
  downloadApiFile,
  savedFileAddressLifetimeInMilliseconds,
} from "@/lib/api/download-client";

const inventedToken = "invented-Token_123";
const downloadPath = `/api/v1/downloads/${inventedToken}`;
const fileText = "invented file";
const fileName = "invented.zip";
const fileAddress = "blob:http://localhost/invented";

const fakeFetch = vi.fn<typeof fetch>();
const createObjectUrl = vi.fn<(file: Blob) => string>(() => fileAddress);
const revokeObjectUrl = vi.fn<(address: string) => void>();
// The links that the function clicked, as address and file name.
const clickedLinks: Array<{ href: string; download: string }> = [];

/** Start the download with the right size and an own signal. */
function startDownload(
  changes: { path?: string; sizeBytes?: number; signal?: AbortSignal } = {},
): Promise<void> {
  return downloadApiFile(changes.path ?? downloadPath, {
    fileName,
    sizeBytes: changes.sizeBytes ?? fileText.length,
    signal: changes.signal ?? new AbortController().signal,
  });
}

/** Give the error of a promise, or undefined when it did not fail. */
async function catchError(promise: Promise<unknown>): Promise<unknown> {
  return promise.then(
    () => undefined,
    (error: unknown) => error,
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test/");
  vi.stubGlobal("fetch", fakeFetch);
  fakeFetch.mockReset();
  fakeFetch.mockImplementation(async () => new Response(fileText));
  createObjectUrl.mockClear();
  revokeObjectUrl.mockClear();
  URL.createObjectURL = createObjectUrl as typeof URL.createObjectURL;
  URL.revokeObjectURL = revokeObjectUrl;
  clickedLinks.length = 0;
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    clickedLinks.push({ href: this.href, download: this.download });
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("downloadApiFile", () => {
  it("test_download_saves_the_file_and_revokes_its_address_later", async () => {
    await startDownload();

    expect(clickedLinks).toEqual([{ href: fileAddress, download: fileName }]);
    const savedFile = createObjectUrl.mock.calls[0]?.[0];
    expect(await savedFile?.text()).toBe(fileText);

    vi.advanceTimersByTime(savedFileAddressLifetimeInMilliseconds - 1);
    expect(revokeObjectUrl).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(revokeObjectUrl.mock.calls).toEqual([[fileAddress]]);
  });

  it("test_download_sends_no_access_token_and_no_cookies", async () => {
    const { signal } = new AbortController();
    await startDownload({ signal });

    expect(fakeFetch.mock.calls).toEqual([
      [
        `https://api.example.test${downloadPath}`,
        { credentials: "omit", cache: "no-store", signal },
      ],
    ]);
  });

  it.each([
    "/api/v1/me",
    "/api/v1/downloads/",
    "/api/v1/downloads/../me",
    "/api/v1/downloads/%2e%2e",
    "/api/v1/downloads/a/b",
    "/api/v1/downloads/a?next=b",
    "/api/v1/downloads/a#b",
    "/api/v1/downloads/a\n",
    "//evil.example/api/v1/downloads/a",
    "https://evil.example/api/v1/downloads/a",
    "x/api/v1/downloads/a",
    "",
  ])("test_download_refuses_another_path_%j", async (path) => {
    const error = await catchError(startDownload({ path }));

    expect(error).toBeInstanceOf(Error);
    expect((error as Error).message).toBe(
      "The path is not a download path of the API.",
    );
    expect(fakeFetch).not.toHaveBeenCalled();
  });

  it("test_download_error_answer_becomes_api_error_without_the_token", async () => {
    // A server that wrongly repeats the path in its answer.
    fakeFetch.mockImplementation(async () =>
      Response.json(
        {
          title: "Not found",
          code: "download_token_invalid",
          detail: `No file at ${downloadPath}`,
          instance: downloadPath,
        },
        { status: 404 },
      ),
    );

    const error = await catchError(startDownload());

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 404, code: "download_token_invalid" });
    expect(JSON.stringify({ ...(error as ApiError) })).not.toContain(
      inventedToken,
    );
    expect(String((error as Error).stack)).not.toContain(inventedToken);
    expect(clickedLinks).toEqual([]);
  });

  it("test_download_error_page_of_a_proxy_becomes_unexpected_response", async () => {
    fakeFetch.mockImplementation(
      async () => new Response("<html>", { status: 502 }),
    );

    expect(await catchError(startDownload())).toMatchObject({
      status: 502,
      code: "unexpected_response",
    });
  });

  it("test_download_without_connection_becomes_network_error", async () => {
    fakeFetch.mockRejectedValue(new TypeError(`Failed to fetch ${downloadPath}`));

    const error = await catchError(startDownload());

    expect(error).toMatchObject({ status: 0, code: "network_error" });
    expect((error as Error).message).not.toContain(inventedToken);
  });

  it("test_download_cut_while_loading_becomes_network_error", async () => {
    const response = new Response(fileText);
    vi.spyOn(response, "blob").mockRejectedValue(new TypeError("network error"));
    fakeFetch.mockImplementation(async () => response);

    expect(await catchError(startDownload())).toMatchObject({
      code: "network_error",
    });
    expect(clickedLinks).toEqual([]);
  });

  it.each([fileText.length - 1, fileText.length + 1, 0])(
    "test_download_with_another_size_than_%i_saves_nothing",
    async (sizeBytes) => {
      const error = await catchError(startDownload({ sizeBytes }));

      expect(error).toMatchObject({ code: "unexpected_response" });
      expect(createObjectUrl).not.toHaveBeenCalled();
      expect(clickedLinks).toEqual([]);
    },
  );

  it("test_download_stopped_after_the_last_byte_saves_nothing", async () => {
    const controller = new AbortController();
    const response = new Response(fileText);
    const file = new Blob([fileText]);
    vi.spyOn(response, "blob").mockImplementation(async () => {
      controller.abort();
      return file;
    });
    fakeFetch.mockImplementation(async () => response);

    const error = await catchError(
      startDownload({ signal: controller.signal }),
    );

    expect(clickedLinks).toEqual([]);
    expect((error as Error | undefined)?.name).toBe("AbortError");
  });

  it("test_download_stopped_while_loading_keeps_the_abort_error", async () => {
    const controller = new AbortController();
    fakeFetch.mockImplementation(async (_url, options) => {
      controller.abort();
      throw options?.signal?.reason;
    });

    const error = await catchError(
      startDownload({ signal: controller.signal }),
    );

    expect((error as Error | undefined)?.name).toBe("AbortError");
  });
});
