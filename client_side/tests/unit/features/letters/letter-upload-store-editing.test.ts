/**
 * Unit tests for edited photos in the list (T-238; PRD U-06, U-07; SECURITY
 * §8, §12): the edit that is sent, the refusal when it cannot be drawn, the
 * pictures in the memory, and the replacement of a file. The server and the
 * drawing are fakes.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  emptyPictureCut,
  emptyPictureEdit,
} from "@/features/letters/letter-picture-edit";
import {
  createLetterUploadStore,
  type LetterFileEntry,
  type LetterUploadStore,
} from "@/features/letters/letter-upload-store";
import { ApiError } from "@/lib/api";
import { buildApiError } from "@/tests/support/api-error";
import { buildFile, fileStarts, heicStart } from "@/tests/support/letter-files";

const { prepareLetterFileMock, drawSmallLetterPictureMock } = vi.hoisted(
  () => ({
    prepareLetterFileMock: vi.fn(),
    drawSmallLetterPictureMock: vi.fn(),
  }),
);

vi.mock(
  "@/features/letters/letter-picture-drawing",
  async (importOriginal) => ({
    ...(await importOriginal<object>()),
    prepareLetterFile: prepareLetterFileMock,
    drawSmallLetterPicture: drawSmallLetterPictureMock,
  }),
);

const topCut = { ...emptyPictureCut, top: 20 };
const photoA = buildFile("a", fileStarts.jpeg);
const photoB = buildFile("b", fileStarts.png);

const connection = {
  findUploadedLetter: vi.fn(),
  uploadFiles: vi.fn(),
  onArrived: vi.fn(),
};

let store: LetterUploadStore;
// The object URLs that are in the memory now.
let usedUrls: string[];
let createdUrlCount: number;

/** Give an entry by its place. */
function getEntry(index: number): LetterFileEntry {
  return store.getState().entries[index];
}

/** Wait until all steps that need no time are done. */
async function waitForSteps(): Promise<void> {
  await new Promise((resolve) => {
    setTimeout(resolve, 0);
  });
}

/** Let the next small picture wait; gives the function that ends it. */
function holdNextSmallPicture(): (picture: Blob | null) => void {
  let endDrawing: (picture: Blob | null) => void = () => undefined;
  drawSmallLetterPictureMock.mockReturnValueOnce(
    new Promise<Blob | null>((resolve) => {
      endDrawing = resolve;
    }),
  );
  return endDrawing;
}

beforeEach(async () => {
  usedUrls = [];
  createdUrlCount = 0;
  URL.createObjectURL = vi.fn(() => {
    createdUrlCount += 1;
    const url = `blob:${createdUrlCount}`;
    usedUrls.push(url);
    return url;
  });
  URL.revokeObjectURL = vi.fn((url: string) => {
    // A second release of the same picture would be a mistake.
    expect(usedUrls).toContain(url);
    usedUrls = usedUrls.filter((usedUrl) => usedUrl !== url);
  });
  drawSmallLetterPictureMock.mockReset().mockResolvedValue(new Blob(["small"]));
  // The sent content names the file and its edit.
  prepareLetterFileMock
    .mockReset()
    .mockImplementation(async (file: File, _type: string, edit: object) => {
      return new Blob([`${file.name} ${JSON.stringify(edit)}`]);
    });
  connection.findUploadedLetter.mockReset().mockResolvedValue(null);
  connection.uploadFiles
    .mockReset()
    .mockResolvedValue({ transaction_number: "V-1" });

  store = createLetterUploadStore();
  // The pictures are blob:1 and blob:2.
  await store.addFiles([photoA, photoB]);
});

/** Send the letter and give the content of the sent files. */
async function sendAndGetContents(): Promise<string[]> {
  await store.sendLetter(connection);
  const sentFiles: Blob[] = connection.uploadFiles.mock.lastCall?.[0] ?? [];
  return Promise.all(sentFiles.map((file) => file.text()));
}

describe("the sent version", () => {
  it("test_edit_is_sent_also_before_its_small_picture_is_ready", async () => {
    holdNextSmallPicture();
    store.rotateEntry(getEntry(0).id);
    store.cutEntry(getEntry(0).id, topCut);

    expect(await sendAndGetContents()).toEqual([
      `a ${JSON.stringify({ rotation: 90, cut: topCut })}`,
      `b ${JSON.stringify(emptyPictureEdit)}`,
    ]);
    expect(getEntry(0)).toBeUndefined();
    expect(photoA.name).toBe("a");
  });

  it("test_edit_after_a_failed_try_sends_the_new_version", async () => {
    connection.uploadFiles.mockRejectedValueOnce(
      buildApiError(503, "service_unavailable"),
    );
    await store.sendLetter(connection);
    expect(store.getState().phase).toBe("editing");

    store.cutEntry(getEntry(0).id, topCut);
    const sentContents = await sendAndGetContents();

    expect(sentContents[0]).toBe(
      `a ${JSON.stringify({ rotation: 0, cut: topCut })}`,
    );
    // The photo without a change is not drawn again.
    expect(prepareLetterFileMock).toHaveBeenCalledTimes(3);
  });

  it("test_failed_drawing_sends_nothing_and_marks_only_this_file", async () => {
    store.cutEntry(getEntry(1).id, topCut);
    prepareLetterFileMock.mockImplementation(async (file: File) => {
      if (file === photoB) {
        throw new Error("Invented drawing error");
      }
      return file;
    });

    await store.sendLetter(connection);

    const { phase, entries, problem } = store.getState();
    expect(connection.uploadFiles).not.toHaveBeenCalled();
    expect(connection.findUploadedLetter).not.toHaveBeenCalled();
    expect(phase).toBe("editing");
    expect(entries.map(({ file }) => file)).toEqual([photoA, photoB]);
    expect(problem).toMatchObject({ kind: "error", entryId: entries[1].id });
    const error = problem?.kind === "error" ? problem.error : null;
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("picture_drawing_failed");

    // An edit of the other photo keeps the message, this one takes it away.
    store.rotateEntry(entries[0].id);
    expect(store.getState().problem).not.toBeNull();
    store.cutEntry(entries[1].id, emptyPictureCut);
    expect(store.getState().problem).toBeNull();
  });

  it("test_failed_drawing_after_a_logout_shows_no_message", async () => {
    let failDrawing: () => void = () => undefined;
    prepareLetterFileMock.mockReturnValueOnce(
      new Promise((_resolve, reject) => {
        failDrawing = () => reject(new Error("Invented drawing error"));
      }),
    );
    const sending = store.sendLetter(connection);

    store.clear();
    failDrawing();
    await sending;

    expect(store.getState().problem).toBeNull();
    expect(store.getState().problemCount).toBe(0);
  });
});

describe("the small picture", () => {
  it("test_new_small_picture_takes_the_place_of_the_old_one", async () => {
    store.rotateEntry(getEntry(0).id);
    await waitForSteps();
    expect(drawSmallLetterPictureMock).toHaveBeenLastCalledWith(photoA, {
      rotation: 90,
      cut: emptyPictureCut,
    });
    expect(getEntry(0)).toMatchObject({
      pictureUrl: "blob:1",
      previewUrl: "blob:3",
    });
    expect(usedUrls).toEqual(["blob:1", "blob:2", "blob:3"]);

    store.rotateEntry(getEntry(0).id);
    await waitForSteps();
    expect(getEntry(0).previewUrl).toBe("blob:4");
    expect(usedUrls).toEqual(["blob:1", "blob:2", "blob:4"]);

    // Back to the start: the whole picture is there again.
    store.rotateEntry(getEntry(0).id);
    store.rotateEntry(getEntry(0).id);
    await waitForSteps();
    expect(getEntry(0).edit).toEqual(emptyPictureEdit);
    expect(getEntry(0).previewUrl).toBe("blob:1");
    expect(usedUrls).toEqual(["blob:1", "blob:2"]);
  });

  it("test_fast_edits_draw_one_at_a_time_and_show_the_last_one", async () => {
    const endFirstDrawing = holdNextSmallPicture();
    store.rotateEntry(getEntry(0).id);
    store.rotateEntry(getEntry(0).id);
    store.cutEntry(getEntry(0).id, topCut);
    expect(drawSmallLetterPictureMock).toHaveBeenCalledTimes(1);

    endFirstDrawing(new Blob(["old"]));
    await waitForSteps();

    expect(drawSmallLetterPictureMock).toHaveBeenCalledTimes(2);
    expect(drawSmallLetterPictureMock).toHaveBeenLastCalledWith(photoA, {
      rotation: 180,
      cut: topCut,
    });
    // The first drawing never got an address.
    expect(usedUrls).toEqual(["blob:1", "blob:2", "blob:3"]);
  });

  it("test_failed_small_picture_shows_none_and_the_next_one_works", async () => {
    drawSmallLetterPictureMock.mockResolvedValueOnce(null);
    store.rotateEntry(getEntry(0).id);
    await waitForSteps();
    expect(getEntry(0).previewUrl).toBeNull();

    store.rotateEntry(getEntry(0).id);
    await waitForSteps();
    expect(getEntry(0).previewUrl).toBe("blob:3");
  });

  it.each(["clear", "remove"])(
    "test_%s_during_the_drawing_leaves_no_picture",
    async (way) => {
      const endDrawing = holdNextSmallPicture();
      store.rotateEntry(getEntry(0).id);

      if (way === "clear") {
        store.clear();
      } else {
        store.removeEntry(getEntry(1).id);
        store.removeEntry(getEntry(0).id);
      }
      endDrawing(new Blob(["small"]));
      await waitForSteps();

      expect(usedUrls).toEqual([]);
      expect(createdUrlCount).toBe(2);
      expect(store.getState().entries).toEqual([]);
    },
  );

  it.each(["clear", "remove", "arrive"])(
    "test_%s_releases_the_whole_and_the_small_picture",
    async (way) => {
      store.cutEntry(getEntry(0).id, topCut);
      store.cutEntry(getEntry(1).id, topCut);
      await waitForSteps();
      expect(usedUrls).toHaveLength(4);

      if (way === "clear") {
        store.clear();
      } else if (way === "remove") {
        store.removeEntry(getEntry(1).id);
        store.removeEntry(getEntry(0).id);
      } else {
        await store.sendLetter(connection);
        expect(store.getState().phase).toBe("arrived");
      }

      expect(usedUrls).toEqual([]);
    },
  );

  it.each([
    ["pdf", fileStarts.pdf],
    ["heic", heicStart],
  ])("test_%s_gets_no_rotation_and_no_cut", async (_type, bytes) => {
    store.clear();
    await store.addFiles([buildFile("page", bytes)]);

    store.rotateEntry(getEntry(0).id);
    store.cutEntry(getEntry(0).id, topCut);

    expect(getEntry(0).edit).toBe(emptyPictureEdit);
    expect(drawSmallLetterPictureMock).not.toHaveBeenCalled();
  });
});

describe("replaceEntry", () => {
  it("test_new_file_takes_the_place_without_the_old_edit", async () => {
    store.cutEntry(getEntry(0).id, topCut);
    await waitForSteps();
    const { id } = getEntry(0);
    const newFile = buildFile("new", fileStarts.pdf);

    expect(await store.replaceEntry(id, newFile)).toBe(true);

    expect(store.getState().entries).toHaveLength(2);
    expect(getEntry(0)).toEqual({
      id,
      file: newFile,
      fileType: "application/pdf",
      edit: emptyPictureEdit,
      pictureUrl: null,
      previewUrl: null,
    });
    expect(usedUrls).toEqual(["blob:2"]);
  });

  it("test_refused_file_changes_nothing_but_the_message", async () => {
    store.cutEntry(getEntry(0).id, topCut);
    await waitForSteps();
    const entriesBefore = store.getState().entries;

    expect(
      await store.replaceEntry(
        entriesBefore[0].id,
        buildFile("wrong", fileStarts.text),
      ),
    ).toBe(false);

    expect(store.getState().entries).toBe(entriesBefore);
    expect(store.getState().isReadingFiles).toBe(false);
    expect(store.getState().refusedReplacement).toEqual({
      entryId: entriesBefore[0].id,
      reason: "unsupportedType",
    });
    expect(usedUrls).toEqual(["blob:1", "blob:2", "blob:3"]);

    // A good file takes the message away.
    await store.replaceEntry(entriesBefore[0].id, photoB);
    expect(store.getState().refusedReplacement).toBeNull();
  });

  it("test_nothing_is_sent_while_the_new_file_is_read", async () => {
    const replacing = store.replaceEntry(getEntry(0).id, photoB);
    expect(store.getState().isReadingFiles).toBe(true);
    await store.sendLetter(connection);
    await replacing;

    expect(connection.uploadFiles).not.toHaveBeenCalled();
    expect(store.getState().isReadingFiles).toBe(false);
    expect(getEntry(0).file).toBe(photoB);
  });

  it.each(["clear", "remove"])(
    "test_%s_while_the_new_file_is_read_keeps_it_out",
    async (way) => {
      const { id } = getEntry(0);
      const replacing = store.replaceEntry(id, buildFile("c", fileStarts.jpeg));
      if (way === "clear") {
        store.clear();
      } else {
        store.removeEntry(id);
      }

      expect(await replacing).toBe(false);

      expect(createdUrlCount).toBe(2);
      expect(store.getState().isReadingFiles).toBe(false);
      expect(store.getState().entries.map(({ file }) => file)).toEqual(
        way === "clear" ? [] : [photoB],
      );
    },
  );
});
