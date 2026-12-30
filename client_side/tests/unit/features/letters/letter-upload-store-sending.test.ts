/**
 * Unit tests for the way of the letter to the server (T-239; PRD U-09, B-07;
 * SECURITY §8, §12): the limits, one upload for one click, the unknown
 * result, the marking of the wrong file and the end of the session. The
 * server and the drawing of the photos are fakes.
 */
import { MutationCache } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { emptyPictureCut } from "@/features/letters/letter-picture-edit";
import {
  createLetterUploadStore,
  maximumLetterBytes,
  maximumLetterFileBytes,
  type LetterConnection,
  type LetterUploadStore,
  type UploadedLetter,
} from "@/features/letters/letter-upload-store";
import { ApiError, UploadResultUnknownError } from "@/lib/api";
import { waitForRunningChanges } from "@/lib/running-changes";
import { buildApiError } from "@/tests/support/api-error";
import { buildFile, fileStarts } from "@/tests/support/letter-files";

const { prepareLetterFileMock } = vi.hoisted(() => ({
  prepareLetterFileMock: vi.fn(),
}));

vi.mock(
  "@/features/letters/letter-picture-drawing",
  async (importOriginal) => ({
    ...(await importOriginal<object>()),
    prepareLetterFile: prepareLetterFileMock,
  }),
);

type UploadEvents = Parameters<LetterConnection["uploadFiles"]>[2];

const findUploadedLetterMock = vi.fn<LetterConnection["findUploadedLetter"]>();
const uploadFilesMock = vi.fn<LetterConnection["uploadFiles"]>();
const onArrivedMock = vi.fn();
const connection: LetterConnection = {
  findUploadedLetter: findUploadedLetterMock,
  uploadFiles: uploadFilesMock,
  onArrived: onArrivedMock,
};

let store: LetterUploadStore;
let uploadEvents: UploadEvents;
let finishUpload: (letter: UploadedLetter) => void;
let failUpload: (error: unknown) => void;

const newLetter: UploadedLetter = { transaction_number: "V-new" };

/** The keys of all uploads so far, in their order. */
function getSentKeys(): string[] {
  return uploadFilesMock.mock.calls.map(([, uploadKey]) => uploadKey);
}

/** Tell whether the browser would warn before the tab is closed. */
function isClosingWarned(): boolean {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

beforeEach(async () => {
  URL.createObjectURL = vi.fn(() => "blob:invented-picture");
  URL.revokeObjectURL = vi.fn();
  prepareLetterFileMock
    .mockReset()
    .mockImplementation(async (file: Blob) => file);
  findUploadedLetterMock.mockReset().mockResolvedValue(null);
  onArrivedMock.mockReset();
  uploadFilesMock.mockReset().mockImplementation((_files, _key, events) => {
    uploadEvents = events;
    return new Promise((resolve, reject) => {
      finishUpload = resolve;
      failUpload = reject;
      // Like the real upload client.
      events.signal.addEventListener("abort", () => {
        reject(events.signal.reason);
      });
    });
  });
  store = createLetterUploadStore();
  await store.addFiles(
    ["a", "b", "c"].map((name) => buildFile(name, fileStarts.jpeg)),
  );
  vi.useFakeTimers();
});

afterEach(() => {
  // Takes the warning of this store away from the shared window.
  store.clear();
  vi.useRealTimers();
});

/** Start to send and wait until the upload runs or was refused. */
async function startSending(): Promise<void> {
  void store.sendLetter(connection);
  await vi.advanceTimersByTimeAsync(0);
}

/** Let the running upload end with an error. */
async function letUploadFail(error: unknown): Promise<void> {
  failUpload(error);
  await vi.advanceTimersByTimeAsync(0);
}

/** The code of the shown error, or null. */
function getProblemCode(): string | null {
  const { problem } = store.getState();
  return problem?.kind === "error" && problem.error instanceof ApiError
    ? problem.error.code
    : null;
}

describe("the end of an upload for the page that waits for it", () => {
  /** Wait like ExpiredSessionHandler; gives "waiting" until the end. */
  function watchUploadEnd() {
    const watched: { hasArrived: boolean | "waiting" } = {
      hasArrived: "waiting",
    };
    void waitForRunningChanges(new MutationCache()).then((hasArrived) => {
      watched.hasArrived = hasArrived;
    });
    return watched;
  }

  it("test_wait_covers_the_look_for_the_letter_until_it_has_arrived", async () => {
    findUploadedLetterMock.mockResolvedValue(newLetter);
    await startSending();
    const uploadEnd = watchUploadEnd();
    uploadEvents.onBodySent();

    await letUploadFail(new UploadResultUnknownError());
    expect(uploadEnd.hasArrived).toBe("waiting");
    await vi.advanceTimersByTimeAsync(2000);

    expect(store.getState().phase).toBe("arrived");
    expect(uploadEnd.hasArrived).toBe(true);
  });

  it("test_refused_upload_ends_the_waiting_as_not_arrived", async () => {
    await startSending();
    const uploadEnd = watchUploadEnd();

    await letUploadFail(buildApiError(403, "mfa_required"));

    expect(uploadEnd.hasArrived).toBe(false);
  });

  it("test_second_upload_is_waited_for_again", async () => {
    await startSending();
    await letUploadFail(buildApiError(422, "file_too_large"));
    await startSending();
    const uploadEnd = watchUploadEnd();
    await vi.advanceTimersByTimeAsync(100);
    expect(uploadEnd.hasArrived).toBe("waiting");

    finishUpload(newLetter);
    await vi.advanceTimersByTimeAsync(0);

    expect(uploadEnd.hasArrived).toBe(true);
  });
});

describe("a normal upload", () => {
  it("test_files_go_out_in_list_order_with_a_random_key", async () => {
    const steps: string[] = [];
    prepareLetterFileMock.mockImplementation(async (file: File) => {
      steps.push(`start ${file.name}`);
      await Promise.resolve();
      steps.push(`end ${file.name}`);
      return new Blob([`drawn ${file.name}`]);
    });
    store.moveEntry(store.getState().entries[2].id, 1);

    await startSending();

    // One photo after the other, so the memory stays small.
    expect(steps).toEqual([
      "start a",
      "end a",
      "start c",
      "end c",
      "start b",
      "end b",
    ]);
    const [sentFiles, uploadKey] = uploadFilesMock.mock.calls[0];
    expect(await Promise.all(sentFiles.map((file) => file.text()))).toEqual([
      "drawn a",
      "drawn c",
      "drawn b",
    ]);
    expect(uploadKey).toMatch(/^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-/);
    // No request goes out before the upload.
    expect(findUploadedLetterMock).not.toHaveBeenCalled();
  });

  it("test_phases_and_warning_until_the_letter_has_arrived", async () => {
    expect(isClosingWarned()).toBe(false);
    void store.sendLetter(connection);
    expect(store.getState().phase).toBe("preparing");
    expect(isClosingWarned()).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(store.getState().phase).toBe("sending");

    uploadEvents.onProgress(0.999);
    expect(store.getState().sentPercent).toBe(99);
    uploadEvents.onBodySent();
    expect(store.getState().phase).toBe("waitingForAnswer");
    expect(isClosingWarned()).toBe(true);

    finishUpload({ transaction_number: "V-1" });
    await vi.advanceTimersByTimeAsync(0);
    const { phase, entries, arrivedTransactionNumber } = store.getState();
    expect([phase, entries, arrivedTransactionNumber]).toEqual([
      "arrived",
      [],
      "V-1",
    ]);
    expect(isClosingWarned()).toBe(false);
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(3);
    expect(onArrivedMock).toHaveBeenCalledTimes(1);

    store.startNextLetter();
    expect(store.getState().phase).toBe("editing");
    expect(store.getState().arrivedTransactionNumber).toBeNull();
  });

  it("test_two_clicks_send_one_letter", async () => {
    void store.sendLetter(connection);
    void store.sendLetter(connection);
    await vi.advanceTimersByTimeAsync(0);
    void store.sendLetter(connection);
    await vi.advanceTimersByTimeAsync(0);

    expect(uploadFilesMock).toHaveBeenCalledTimes(1);
  });

  it("test_list_cannot_change_while_the_letter_is_sent", async () => {
    await startSending();
    const entriesBefore = store.getState().entries;

    store.moveEntry(entriesBefore[0].id, 1);
    store.removeEntry(entriesBefore[0].id);
    store.rotateEntry(entriesBefore[0].id);
    store.cutEntry(entriesBefore[0].id, { ...emptyPictureCut, top: 10 });
    const newFile = buildFile("d", fileStarts.jpeg);

    expect(await store.replaceEntry(entriesBefore[0].id, newFile)).toBe(false);
    expect(await store.addFiles([newFile])).toBe(0);
    expect(store.getState().entries).toBe(entriesBefore);
  });

  it("test_nothing_is_sent_without_files_or_while_files_are_read", async () => {
    vi.useRealTimers();
    const runningChoice = store.addFiles([buildFile("d", fileStarts.jpeg)]);
    expect(store.getState().isReadingFiles).toBe(true);
    await store.sendLetter(connection);
    await runningChoice;
    expect(store.getState().isReadingFiles).toBe(false);
    expect(store.getState().phase).toBe("editing");

    store.clear();
    await store.sendLetter(connection);

    expect(findUploadedLetterMock).not.toHaveBeenCalled();
    expect(uploadFilesMock).not.toHaveBeenCalled();
  });
});

describe("limits before sending", () => {
  /** Let the fake drawing give files of these sizes. */
  function setPreparedSizes(sizes: number[]): void {
    for (const size of sizes) {
      prepareLetterFileMock.mockResolvedValueOnce({ size });
    }
  }

  it("test_file_over_10_mb_after_drawing_is_marked_and_not_sent", async () => {
    setPreparedSizes([maximumLetterFileBytes, maximumLetterFileBytes + 1, 1]);

    await startSending();

    expect(getProblemCode()).toBe("file_too_large");
    expect(store.getState().problem).toMatchObject({
      entryId: store.getState().entries[1].id,
    });
    expect(store.getState().phase).toBe("editing");
    expect(uploadFilesMock).not.toHaveBeenCalled();
  });

  it("test_three_files_of_10_mb_leave_no_room_for_the_form", async () => {
    setPreparedSizes([
      maximumLetterFileBytes,
      maximumLetterFileBytes,
      maximumLetterFileBytes,
    ]);

    await startSending();

    expect(getProblemCode()).toBe("request_too_large");
    expect(store.getState().problem).toMatchObject({ entryId: null });
    expect(uploadFilesMock).not.toHaveBeenCalled();
  });

  it("test_files_exactly_at_the_limit_are_sent", async () => {
    expect(maximumLetterBytes).toBeLessThan(30 * 1024 * 1024);
    setPreparedSizes([
      maximumLetterFileBytes,
      maximumLetterFileBytes,
      maximumLetterBytes - 2 * maximumLetterFileBytes,
    ]);

    await startSending();

    expect(uploadFilesMock).toHaveBeenCalledTimes(1);
  });
});

describe("a clear error", () => {
  /** Build the error of the server for one file. */
  function buildFileError(filePosition: number | null): ApiError {
    return new ApiError({
      status: 422,
      code: "invalid_pdf",
      title: "Invalid PDF",
      detail: null,
      instance: null,
      fieldErrors: [],
      filePosition,
    });
  }

  it("test_wrong_file_stays_marked_after_moving_and_until_removed", async () => {
    const [firstId, secondId, thirdId] = store
      .getState()
      .entries.map(({ id }) => id);
    await startSending();
    await letUploadFail(buildFileError(1));
    expect(store.getState().problem).toMatchObject({ entryId: secondId });
    expect(store.getState().entries).toHaveLength(3);

    store.moveEntry(secondId, 0);
    expect(store.getState().entries.map(({ id }) => id)).toEqual([
      secondId,
      firstId,
      thirdId,
    ]);
    expect(store.getState().problem).toMatchObject({ entryId: secondId });

    // Another file leaves the message, the marked one takes it away.
    store.removeEntry(firstId);
    expect(store.getState().problem).toMatchObject({ entryId: secondId });
    store.removeEntry(secondId);
    expect(store.getState().problem).toBeNull();
  });

  it.each([null, 7])(
    "test_position_%s_marks_no_file_and_shows_the_error",
    async (filePosition) => {
      await startSending();
      await letUploadFail(buildFileError(filePosition));

      expect(getProblemCode()).toBe("invalid_pdf");
      expect(store.getState().problem).toMatchObject({ entryId: null });
    },
  );

  it("test_clear_answers_keep_files_and_need_no_check", async () => {
    for (const [status, code] of [
      [403, "transaction_limit_reached"],
      [429, "rate_limited"],
      [400, "request_timeout"],
      [0, "request_timeout"],
      [503, "service_unavailable"],
      // An error page of a server in between that refuses the request.
      [413, "unexpected_response"],
    ] as const) {
      await startSending();
      await letUploadFail(buildApiError(status, code));

      expect(getProblemCode()).toBe(code);
      expect(store.getState().phase).toBe("editing");
      expect(store.getState().entries).toHaveLength(3);
    }
    expect(findUploadedLetterMock).not.toHaveBeenCalled();
    // A second try draws nothing again.
    expect(prepareLetterFileMock).toHaveBeenCalledTimes(3);
    // Under a refused key the server has nothing, so the key stays.
    expect(getSentKeys()).toHaveLength(6);
    expect(new Set(getSentKeys()).size).toBe(1);
  });
});

describe("the key of the list", () => {
  const files = ["a", "b"].map((name) => buildFile(name, fileStarts.jpeg));

  /** Read files with the real clock; the fake one would stop them. */
  async function changeList(change: () => unknown): Promise<void> {
    vi.useRealTimers();
    await change();
    vi.useFakeTimers();
  }

  /** Give the id of the entry at this place. */
  function getEntryId(position: number): string {
    return store.getState().entries[position].id;
  }

  /** Send the list and let the server refuse it. */
  async function sendAndGetRefusal(): Promise<void> {
    await startSending();
    await letUploadFail(buildApiError(503, "service_unavailable"));
  }

  it.each([
    ["add", () => store.addFiles([buildFile("d", fileStarts.jpeg)])],
    ["remove", () => store.removeEntry(getEntryId(0))],
    ["order", () => store.moveEntry(getEntryId(0), 1)],
    ["rotate", () => store.rotateEntry(getEntryId(1))],
    [
      "cut",
      () => store.cutEntry(getEntryId(1), { ...emptyPictureCut, left: 10 }),
    ],
    [
      "replace",
      // The same name and the same bytes are still another file.
      () => store.replaceEntry(getEntryId(1), buildFile("b", fileStarts.jpeg)),
    ],
  ])("test_%s_gives_a_new_key", async (_name, change) => {
    await sendAndGetRefusal();
    await changeList(change);
    await sendAndGetRefusal();

    const [firstKey, secondKey] = getSentKeys();
    expect(secondKey).not.toBe(firstKey);
  });

  it("test_undone_changes_keep_the_key", async () => {
    await sendAndGetRefusal();
    store.moveEntry(getEntryId(0), 2);
    store.moveEntry(getEntryId(2), 0);
    for (let turn = 0; turn < 4; turn += 1) {
      store.rotateEntry(getEntryId(0));
    }
    await sendAndGetRefusal();

    const [firstKey, secondKey] = getSentKeys();
    expect(secondKey).toBe(firstKey);
  });

  it.each(["arrived_letter", "logout"])(
    "test_same_files_after_%s_get_a_new_key",
    async (end) => {
      store.clear();
      await changeList(() => store.addFiles(files));
      await startSending();
      if (end === "logout") {
        store.clear();
      } else {
        finishUpload(newLetter);
        await vi.advanceTimersByTimeAsync(0);
        store.startNextLetter();
      }
      await changeList(() => store.addFiles(files));
      await startSending();

      const [firstKey, secondKey] = getSentKeys();
      expect(secondKey).not.toBe(firstKey);
    },
  );

  it("test_second_try_after_a_late_letter_shows_this_letter", async () => {
    // The page says "not arrived", but the first request arrives after that.
    await startSending();
    await letUploadFail(new UploadResultUnknownError());
    await vi.advanceTimersByTimeAsync(10_000);
    expect(store.getState().problem).toEqual({ kind: "notArrived" });

    await startSending();
    // The server knows the key and answers with the letter that came late.
    finishUpload({ transaction_number: "V-late" });
    await vi.advanceTimersByTimeAsync(0);

    const [firstKey, secondKey] = getSentKeys();
    expect(secondKey).toBe(firstKey);
    expect(findUploadedLetterMock).toHaveBeenCalledWith(firstKey);
    expect(store.getState().arrivedTransactionNumber).toBe("V-late");
    expect(onArrivedMock).toHaveBeenCalledTimes(1);
  });

  it("test_429_of_a_repeated_request_keeps_the_key_for_the_next_try", async () => {
    // The browser sent the request twice; the first one still runs.
    await startSending();
    await letUploadFail(buildApiError(429, "rate_limited"));
    expect(getProblemCode()).toBe("rate_limited");

    await startSending();
    finishUpload(newLetter);
    await vi.advanceTimersByTimeAsync(0);

    const [firstKey, secondKey] = getSentKeys();
    expect(secondKey).toBe(firstKey);
    expect(store.getState().arrivedTransactionNumber).toBe("V-new");
  });
});

describe("an unknown result", () => {
  it.each([
    ["lost_connection", new UploadResultUnknownError()],
    ["error_page_of_a_proxy", buildApiError(504, "unexpected_response")],
    ["broken_success_answer", buildApiError(202, "unexpected_response")],
    ["crash_of_the_server", buildApiError(500, "internal_error")],
  ])("test_%s_finds_the_new_letter", async (_name, error) => {
    await startSending();
    findUploadedLetterMock.mockResolvedValue(newLetter);

    await letUploadFail(error);
    expect(store.getState().phase).toBe("checkingArrival");
    expect(isClosingWarned()).toBe(true);
    await vi.advanceTimersByTimeAsync(2_000);

    expect(store.getState().phase).toBe("arrived");
    expect(store.getState().arrivedTransactionNumber).toBe("V-new");
    expect(store.getState().entries).toEqual([]);
    expect(onArrivedMock).toHaveBeenCalledTimes(1);
  });

  it("test_letter_that_comes_late_is_found_by_a_later_look", async () => {
    await startSending();
    await letUploadFail(new UploadResultUnknownError());

    await vi.advanceTimersByTimeAsync(5_000);
    expect(store.getState().phase).toBe("checkingArrival");
    findUploadedLetterMock.mockResolvedValue(newLetter);
    await vi.advanceTimersByTimeAsync(5_000);

    expect(store.getState().arrivedTransactionNumber).toBe("V-new");
  });

  it("test_no_new_letter_after_the_wait_allows_to_send_again", async () => {
    await startSending();
    await letUploadFail(new UploadResultUnknownError());

    await vi.advanceTimersByTimeAsync(9_999);
    expect(store.getState().phase).toBe("checkingArrival");
    void store.sendLetter(connection);
    expect(uploadFilesMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);

    expect(store.getState().problem).toEqual({ kind: "notArrived" });
    expect(store.getState().entries).toHaveLength(3);
    // Every look asks for the key of the upload.
    const [uploadKey] = getSentKeys();
    expect(findUploadedLetterMock.mock.calls).toEqual([
      [uploadKey],
      [uploadKey],
      [uploadKey],
    ]);

    await startSending();
    expect(uploadFilesMock).toHaveBeenCalledTimes(2);
  });

  it("test_failed_last_look_says_not_known_and_only_checks_again", async () => {
    await startSending();
    // The first look is good but early, the last one fails.
    findUploadedLetterMock
      .mockResolvedValueOnce(null)
      .mockRejectedValue(buildApiError(0, "network_error"));
    await letUploadFail(new UploadResultUnknownError());
    await vi.advanceTimersByTimeAsync(10_000);

    expect(store.getState().phase).toBe("arrivalUnknown");
    expect(isClosingWarned()).toBe(false);
    void store.sendLetter(connection);
    expect(uploadFilesMock).toHaveBeenCalledTimes(1);

    // Still no connection, then a good look without a new letter.
    void store.checkArrivalAgain();
    expect(store.getState().phase).toBe("checkingArrival");
    await vi.advanceTimersByTimeAsync(0);
    expect(store.getState().phase).toBe("arrivalUnknown");
    findUploadedLetterMock.mockReset().mockResolvedValue(null);
    void store.checkArrivalAgain();
    await vi.advanceTimersByTimeAsync(0);
    expect(store.getState().problem).toEqual({ kind: "notArrived" });
  });

  it("test_stop_by_the_user_also_looks_for_the_letter", async () => {
    await startSending();
    findUploadedLetterMock.mockResolvedValue(newLetter);

    store.stopSending();
    await vi.advanceTimersByTimeAsync(0);
    expect(uploadEvents.signal.aborted).toBe(true);
    expect(store.getState().isStoppedByUser).toBe(true);
    expect(store.getState().phase).toBe("checkingArrival");
    await vi.advanceTimersByTimeAsync(2_000);

    expect(store.getState().arrivedTransactionNumber).toBe("V-new");
  });

  it("test_stop_does_nothing_after_the_last_byte", async () => {
    await startSending();
    uploadEvents.onBodySent();

    store.stopSending();

    expect(uploadEvents.signal.aborted).toBe(false);
    expect(store.getState().phase).toBe("waitingForAnswer");
  });
});

describe("the end of the session", () => {
  it("test_clear_stops_the_upload_and_deletes_everything", async () => {
    await startSending();

    store.clear();
    await vi.advanceTimersByTimeAsync(60_000);

    expect(uploadEvents.signal.aborted).toBe(true);
    expect(store.getState()).toMatchObject({ phase: "editing", entries: [] });
    expect(store.getState().problem).toBeNull();
    expect(isClosingWarned()).toBe(false);
    // No look for the letter with the login of the next user.
    expect(findUploadedLetterMock).not.toHaveBeenCalled();
  });

  it("test_clear_while_photos_are_drawn_sends_nothing", async () => {
    let finishDrawing: (file: Blob) => void = () => undefined;
    prepareLetterFileMock.mockReturnValueOnce(
      new Promise<Blob>((resolve) => {
        finishDrawing = resolve;
      }),
    );
    await startSending();

    store.clear();
    finishDrawing(new Blob(["drawn"]));
    await vi.advanceTimersByTimeAsync(0);

    expect(prepareLetterFileMock).toHaveBeenCalledTimes(1);
    expect(uploadFilesMock).not.toHaveBeenCalled();
  });

  it("test_answers_of_the_old_session_never_show", async () => {
    await startSending();
    const oldEvents = uploadEvents;
    const finishOldUpload = finishUpload;
    // The answer is there before the stop reaches the request.
    finishOldUpload({ transaction_number: "V-old-user" });
    store.clear();
    oldEvents.onProgress(0.5);
    oldEvents.onBodySent();
    await vi.advanceTimersByTimeAsync(0);

    expect(store.getState()).toMatchObject({
      phase: "editing",
      sentPercent: 0,
      arrivedTransactionNumber: null,
    });
    expect(onArrivedMock).not.toHaveBeenCalled();
  });

  it("test_clear_during_a_look_for_the_letter_shows_no_letter", async () => {
    await startSending();
    let finishLook: (letter: UploadedLetter) => void = () => undefined;
    findUploadedLetterMock.mockReturnValue(
      new Promise((resolve) => {
        finishLook = resolve;
      }),
    );
    await letUploadFail(new UploadResultUnknownError());
    await vi.advanceTimersByTimeAsync(2_000);

    store.clear();
    finishLook(newLetter);
    await vi.advanceTimersByTimeAsync(10_000);

    expect(store.getState().arrivedTransactionNumber).toBeNull();
    expect(store.getState().phase).toBe("editing");
  });
});
