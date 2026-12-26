/**
 * Unit tests for the upload with progress (T-239; API_DESIGN §2.1, §3.1,
 * §4.5). The request of the browser is a fake, so no network call is made.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";
import {
  uploadStepTimeLimitMilliseconds,
  uploadToApi,
  UploadResultUnknownError,
} from "@/lib/api/upload-client";

/** A fake XMLHttpRequest that the test drives by hand. */
class FakeRequest extends EventTarget {
  static last: FakeRequest;
  upload = new EventTarget();
  withCredentials = false;
  headers: Record<string, string> = {};
  openedWith: string[] = [];
  sentForm: FormData | undefined;
  abort = vi.fn();
  status = 0;
  statusText = "";
  responseText = "";

  constructor() {
    super();
    FakeRequest.last = this;
  }
  open(...openedWith: string[]) {
    this.openedWith = openedWith;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  send(form: FormData) {
    this.sentForm = form;
  }
  /** Let the answer come. */
  answer(status: number, body: string) {
    this.status = status;
    this.responseText = body;
    this.dispatchEvent(new Event("load"));
  }
}

const onProgress = vi.fn();
const onBodySent = vi.fn();
let stopper: AbortController;

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test/");
  vi.stubGlobal("XMLHttpRequest", FakeRequest);
  vi.useFakeTimers();
  onProgress.mockReset();
  onBodySent.mockReset();
  stopper = new AbortController();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

/**
 * Start an upload with two files.
 *
 * @returns The end of the upload: the answer or the error.
 */
function startUpload(accessToken: string | undefined = "invented-token") {
  return uploadToApi("/api/v1/letters", {
    multipartBody: {
      pages: [
        new File(["first"], "Bescheid Rahman.jpg", { type: "image/jpeg" }),
        new Blob(["second"], { type: "application/pdf" }),
      ],
    },
    idempotencyKey: "invented-key",
    accessToken,
    signal: stopper.signal,
    onProgress,
    onBodySent,
  }).then(
    (answer: unknown) => ({ answer, error: undefined }),
    (error: unknown) => ({ answer: undefined, error }),
  );
}

describe("uploadToApi", () => {
  it("test_upload_sends_token_and_neutral_names_but_no_cookies", async () => {
    const upload = startUpload();
    const request = FakeRequest.last;

    expect(request.openedWith).toEqual([
      "POST",
      "https://api.example.test/api/v1/letters",
    ]);
    // No Content-Type: only the browser knows the boundary of the form.
    expect(request.headers).toEqual({
      Accept: "application/json",
      "Idempotency-Key": "invented-key",
      Authorization: "Bearer invented-token",
    });
    expect(request.withCredentials).toBe(false);
    const sentFiles = request.sentForm?.getAll("pages") as File[];
    expect(sentFiles.map(({ name, type }) => [name, type])).toEqual([
      ["page", "image/jpeg"],
      ["page", "application/pdf"],
    ]);

    request.answer(202, '{"transaction_number":"V-1"}');
    expect(await upload).toEqual({
      answer: { transaction_number: "V-1" },
      error: undefined,
    });
  });

  it("test_upload_without_token_sends_no_authorization", async () => {
    const upload = uploadToApi("/api/v1/letters", {
      multipartBody: { pages: [] },
      idempotencyKey: "invented-key",
      signal: stopper.signal,
      onProgress,
      onBodySent,
    });
    expect(FakeRequest.last.headers).toEqual({
      Accept: "application/json",
      "Idempotency-Key": "invented-key",
    });
    FakeRequest.last.answer(202, "{}");
    await upload;
  });

  it("test_upload_reports_progress_and_the_last_byte", async () => {
    const upload = startUpload();
    const { upload: sending } = FakeRequest.last;

    sending.dispatchEvent(
      new ProgressEvent("progress", { loaded: 25, total: 100 }),
    );
    sending.dispatchEvent(new ProgressEvent("progress"));
    expect(onProgress.mock.calls).toEqual([[0.25], [0]]);
    expect(onBodySent).not.toHaveBeenCalled();
    sending.dispatchEvent(new Event("load"));
    expect(onBodySent).toHaveBeenCalledTimes(1);

    FakeRequest.last.answer(202, "{}");
    await upload;
  });

  it("test_error_answer_becomes_api_error_with_file_position", async () => {
    const upload = startUpload();
    FakeRequest.last.answer(
      415,
      JSON.stringify({
        type: "about:blank",
        title: "File is not a JPEG, PNG, HEIC or PDF",
        status: 415,
        code: "unsupported_file_type",
        instance: "/api/v1/letters",
        file_position: 1,
      }),
    );

    const { error } = await upload;
    expect(error).toBeInstanceOf(ApiError);
    expect(error).not.toBeInstanceOf(UploadResultUnknownError);
    expect(error).toMatchObject({
      status: 415,
      code: "unsupported_file_type",
      filePosition: 1,
    });
  });

  it.each([
    [502, "<html>Bad gateway</html>"],
    [202, "not json"],
  ])("test_answer_%i_that_is_not_ours_is_unexpected", async (status, body) => {
    const upload = startUpload();
    FakeRequest.last.answer(status, body);

    expect((await upload).error).toMatchObject({
      status,
      code: "unexpected_response",
    });
  });

  it("test_empty_204_answer_gives_undefined", async () => {
    const upload = startUpload();
    FakeRequest.last.answer(204, "");

    expect(await upload).toEqual({ answer: undefined, error: undefined });
  });

  it("test_lost_connection_is_an_unknown_result", async () => {
    const upload = startUpload();
    FakeRequest.last.dispatchEvent(new Event("error"));

    const { error } = await upload;
    expect(error).toBeInstanceOf(UploadResultUnknownError);
    expect(error).toMatchObject({ status: 0, code: "network_error" });
  });

  it("test_time_limit_while_sending_is_a_clear_timeout", async () => {
    const upload = startUpload();
    const request = FakeRequest.last;

    await vi.advanceTimersByTimeAsync(uploadStepTimeLimitMilliseconds - 1);
    expect(request.abort).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);

    const { error } = await upload;
    expect(request.abort).toHaveBeenCalledTimes(1);
    expect(error).not.toBeInstanceOf(UploadResultUnknownError);
    expect(error).toMatchObject({ code: "request_timeout" });
  });

  it("test_time_limit_starts_again_for_the_answer_and_is_unknown", async () => {
    expect(uploadStepTimeLimitMilliseconds).toBe(130_000);
    const upload = startUpload();
    const request = FakeRequest.last;
    await vi.advanceTimersByTimeAsync(uploadStepTimeLimitMilliseconds - 1);
    request.upload.dispatchEvent(new Event("load"));

    await vi.advanceTimersByTimeAsync(uploadStepTimeLimitMilliseconds - 1);
    expect(request.abort).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);

    expect(request.abort).toHaveBeenCalledTimes(1);
    expect((await upload).error).toBeInstanceOf(UploadResultUnknownError);
  });

  it("test_signal_stops_the_request", async () => {
    const upload = startUpload();
    stopper.abort();

    const { error } = await upload;
    expect(FakeRequest.last.abort).toHaveBeenCalledTimes(1);
    expect(error).toMatchObject({ name: "AbortError" });
  });

  it("test_stopped_signal_sends_nothing", async () => {
    const lastRequest = FakeRequest.last;
    stopper.abort();

    expect((await startUpload()).error).toMatchObject({ name: "AbortError" });
    expect(FakeRequest.last).toBe(lastRequest);
  });

  it("test_no_time_limit_stays_after_the_answer", async () => {
    const upload = startUpload();
    FakeRequest.last.answer(202, "{}");
    await upload;

    expect(vi.getTimerCount()).toBe(0);
    stopper.abort();
    expect(FakeRequest.last.abort).not.toHaveBeenCalled();
  });
});
