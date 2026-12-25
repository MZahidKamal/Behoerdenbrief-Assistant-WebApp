/**
 * Unit tests for the list of the chosen files (PRD U-04, U-05, U-09;
 * SECURITY §8, §12): the checks, the order and the deletion.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  createLetterUploadStore,
  letterUploadStore,
  maximumLetterFileBytes,
  type LetterUploadStore,
} from "@/features/letters/letter-upload-store";
import { runSessionDataCleanups } from "@/lib/session-data-cleanup";
import { buildFile, fileStarts, heicStart } from "@/tests/support/letter-files";

const createObjectUrlMock = vi.fn();
const revokeObjectUrlMock = vi.fn();
let store: LetterUploadStore;

beforeEach(() => {
  let nextUrlNumber = 1;
  createObjectUrlMock.mockReset().mockImplementation(() => {
    const previewUrl = `blob:picture-${nextUrlNumber}`;
    nextUrlNumber += 1;
    return previewUrl;
  });
  revokeObjectUrlMock.mockReset();
  // jsdom has no object URLs.
  URL.createObjectURL = createObjectUrlMock;
  URL.revokeObjectURL = revokeObjectUrlMock;
  store = createLetterUploadStore();
});

/** Build a JPEG with this name. */
function buildPhoto(name: string): File {
  return buildFile(name, fileStarts.jpeg);
}

/** The names of the files in their order. */
function getFileNames(fromStore: LetterUploadStore = store): string[] {
  return fromStore.getState().entries.map(({ file }) => file.name);
}

/** Add photos with these names and give the ids of all entries. */
async function addPhotos(...names: string[]): Promise<string[]> {
  await store.addFiles(names.map(buildPhoto));
  return store.getState().entries.map(({ id }) => id);
}

describe("addFiles", () => {
  it("test_add_files_keeps_order_and_makes_pictures_only_for_images", async () => {
    const addedFileCount = await store.addFiles([
      buildPhoto("a.jpg"),
      buildFile("b.pdf", fileStarts.pdf),
      buildFile("c.heic", heicStart),
    ]);

    expect(addedFileCount).toBe(3);
    expect(
      store.getState().entries.map(({ file, fileType, previewUrl }) => [
        file.name,
        fileType,
        previewUrl,
      ]),
    ).toEqual([
      ["a.jpg", "image/jpeg", "blob:picture-1"],
      ["b.pdf", "application/pdf", null],
      ["c.heic", "image/heic", "blob:picture-2"],
    ]);
  });

  it("test_wrong_files_are_named_with_reason_and_do_not_stop_good_ones", async () => {
    const unreadableFile = buildPhoto("folder");
    unreadableFile.slice = () => {
      throw new DOMException("No access", "NotReadableError");
    };

    await store.addFiles([
      buildFile("empty.jpg", []),
      buildPhoto("good.jpg"),
      buildFile("text.pdf", fileStarts.text),
      unreadableFile,
    ]);

    expect(getFileNames()).toEqual(["good.jpg"]);
    expect(store.getState().refusedFiles).toEqual([
      { fileName: "empty.jpg", reason: "empty" },
      { fileName: "text.pdf", reason: "unsupportedType" },
      { fileName: "folder", reason: "unreadable" },
    ]);
  });

  it.each([
    ["pdf", fileStarts.pdf, 0, []],
    ["pdf", fileStarts.pdf, 1, ["tooLarge"]],
    ["heic", heicStart, 0, []],
    ["heic", heicStart, 1, ["tooLarge"]],
    // Photos of these two types get smaller before they are sent.
    ["jpeg", fileStarts.jpeg, 1, []],
    ["png", fileStarts.png, 1, []],
  ])(
    "test_add_files_checks_size_of_%s_that_is_not_drawn_again_case_%#",
    async (_type, bytes, bytesOverLimit, expectedReasons) => {
      await store.addFiles([
        buildFile("page", bytes, maximumLetterFileBytes + bytesOverLimit),
      ]);

      expect(store.getState().refusedFiles.map(({ reason }) => reason)).toEqual(
        expectedReasons,
      );
    },
  );

  it("test_the_eleventh_file_is_refused_and_named", async () => {
    await addPhotos("1", "2", "3", "4", "5", "6", "7", "8");

    const addedFileCount = await store.addFiles(
      ["9", "10", "11"].map(buildPhoto),
    );

    expect(addedFileCount).toBe(2);
    expect(store.getState().entries).toHaveLength(10);
    expect(store.getState().refusedFiles).toEqual([
      { fileName: "11", reason: "tooManyFiles" },
    ]);
  });

  it("test_two_choices_at_the_same_time_never_pass_ten_files", async () => {
    const names = ["1", "2", "3", "4", "5", "6"];

    await Promise.all([
      store.addFiles(names.map(buildPhoto)),
      store.addFiles(names.map(buildPhoto)),
    ]);

    expect(store.getState().entries).toHaveLength(10);
  });

  it("test_an_empty_choice_changes_nothing", async () => {
    await store.addFiles([buildFile("empty.jpg", [])]);
    const stateBefore = store.getState();

    expect(await store.addFiles([])).toBe(0);

    expect(store.getState()).toBe(stateBefore);
  });
});

describe("moveEntry and removeEntry", () => {
  it("test_move_entry_changes_places_and_stops_at_both_ends", async () => {
    const [firstId, , lastId] = await addPhotos("a", "b", "c");

    store.moveEntry(firstId, -1);
    store.moveEntry(lastId, 3);
    expect(getFileNames()).toEqual(["a", "b", "c"]);

    store.moveEntry(firstId, 1);
    expect(getFileNames()).toEqual(["b", "a", "c"]);
    // Over more than one place, like a drag.
    store.moveEntry(lastId, 0);
    expect(getFileNames()).toEqual(["c", "b", "a"]);
    store.moveEntry(lastId, 2);
    expect(getFileNames()).toEqual(["b", "a", "c"]);
  });

  it("test_remove_entry_releases_its_picture_and_allows_the_file_again", async () => {
    const photo = buildPhoto("a.jpg");
    await store.addFiles([photo, buildPhoto("b.jpg")]);

    store.removeEntry(store.getState().entries[0].id);

    expect(getFileNames()).toEqual(["b.jpg"]);
    expect(revokeObjectUrlMock.mock.calls).toEqual([["blob:picture-1"]]);

    await store.addFiles([photo]);
    expect(getFileNames()).toEqual(["b.jpg", "a.jpg"]);
  });

  it("test_unknown_entry_changes_nothing", async () => {
    await addPhotos("a");
    const stateBefore = store.getState();

    store.moveEntry("unknown", 0);
    store.removeEntry("unknown");
    store.rotateEntry("unknown");
    expect(await store.replaceEntry("unknown", buildPhoto("b"))).toBe(false);

    expect(store.getState()).toBe(stateBefore);
  });
});

describe("clear", () => {
  it("test_clear_deletes_files_pictures_and_messages", async () => {
    await store.addFiles([
      buildPhoto("a.jpg"),
      buildPhoto("b.jpg"),
      buildFile("wrong", fileStarts.text),
    ]);
    const listener = vi.fn();
    store.subscribe(listener);

    store.clear();

    expect(store.getState().entries).toEqual([]);
    expect(store.getState().refusedFiles).toEqual([]);
    expect(revokeObjectUrlMock.mock.calls).toEqual([
      ["blob:picture-1"],
      ["blob:picture-2"],
    ]);
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("test_files_read_before_clear_never_come_into_the_list", async () => {
    const runningChoice = store.addFiles([buildPhoto("a.jpg")]);

    store.clear();

    expect(await runningChoice).toBe(0);
    expect(store.getState().entries).toEqual([]);
    expect(createObjectUrlMock).not.toHaveBeenCalled();
  });

  it("test_end_of_the_session_deletes_the_files_of_the_app_store", async () => {
    await letterUploadStore.addFiles([buildPhoto("a.jpg")]);
    expect(getFileNames(letterUploadStore)).toEqual(["a.jpg"]);

    runSessionDataCleanups();

    expect(getFileNames(letterUploadStore)).toEqual([]);
  });

  it("test_subscribe_stops_after_its_end_function", async () => {
    const listener = vi.fn();
    const stopListening = store.subscribe(listener);
    stopListening();

    await addPhotos("a");

    expect(listener).not.toHaveBeenCalled();
  });
});
