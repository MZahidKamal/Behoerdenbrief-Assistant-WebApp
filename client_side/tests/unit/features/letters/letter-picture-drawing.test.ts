/**
 * Unit tests for the drawing of photos before sending (T-239; PRD U-09). The
 * canvas is a fake, because jsdom has none; tests/e2e/upload-sending.spec.ts
 * draws a real photo in a real browser.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  canDrawLetterPictures,
  drawSmallLetterPicture,
  prepareLetterFile,
} from "@/features/letters/letter-picture-drawing";
import {
  emptyPictureCut,
  emptyPictureEdit,
} from "@/features/letters/letter-picture-edit";

const photo = new Blob(["photo"], { type: "image/jpeg" });
const drawnPhoto = new Blob(["drawn"], { type: "image/jpeg" });

// What the fake browser does; each test changes one part.
let pictureSize: [number, number];
let isPictureBroken: boolean;
let colourShift: number;
let hasContext: boolean;
let canvasResult: Blob | null;
// What the page drew, in order.
let drawingSteps: unknown[][];

const brokenBrowsers: [string, () => unknown][] = [
  ["the_picture_is_broken", () => (isPictureBroken = true)],
  ["the_canvas_gives_false_colours", () => (colourShift = 60)],
  ["there_is_no_canvas", () => (hasContext = false)],
  ["the_canvas_gives_no_file", () => (canvasResult = null)],
  ["the_file_is_no_jpeg", () => (canvasResult = new Blob(["png"]))],
];

/** A fake picture that loads at once. */
class FakePicture {
  onload: () => void = () => undefined;
  onerror: () => void = () => undefined;
  naturalWidth = pictureSize[0];
  naturalHeight = pictureSize[1];
  set src(_pictureUrl: string) {
    queueMicrotask(() => {
      if (isPictureBroken) {
        this.onerror();
      } else {
        this.onload();
      }
    });
  }
}

beforeEach(() => {
  pictureSize = [800, 600];
  isPictureBroken = false;
  colourShift = 0;
  hasContext = true;
  canvasResult = drawnPhoto;
  drawingSteps = [];
  URL.createObjectURL = vi.fn(() => "blob:invented-picture");
  URL.revokeObjectURL = vi.fn();
  vi.stubGlobal("Image", FakePicture);

  const context = {
    fillStyle: "",
    imageSmoothingQuality: "low",
    fillRect(...area: number[]) {
      drawingSteps.push(["fill", this.fillStyle, ...area]);
    },
    setTransform(...transform: number[]) {
      drawingSteps.push(["transform", ...transform]);
    },
    drawImage(_picture: unknown, ...area: number[]) {
      drawingSteps.push(["draw", this.imageSmoothingQuality, ...area]);
    },
    getImageData: () => ({
      data: Array.from({ length: 4 }, () => [
        200 - colourShift,
        100,
        50,
        255,
      ]).flat(),
    }),
  };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
    (() => (hasContext ? context : null)) as never,
  );
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(
    (callback, type, quality) => {
      drawingSteps.push(["save", type, quality]);
      callback(canvasResult);
    },
  );
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("prepareLetterFile", () => {
  it.each(["image/jpeg", "image/png"] as const)(
    "test_%s_is_drawn_on_white_and_saved_as_jpeg",
    async (fileType) => {
      expect(await prepareLetterFile(photo, fileType, emptyPictureEdit)).toBe(
        drawnPhoto,
      );

      expect(drawingSteps).toEqual([
        // The small test of the canvas.
        ["fill", "rgb(200, 100, 50)", 0, 0, 2, 2],
        ["fill", "#ffffff", 0, 0, 800, 600],
        ["transform", 1, 0, 0, 1, 0, 0],
        ["draw", "high", 0, 0, 800, 600],
        ["save", "image/jpeg", 0.9],
      ]);
      expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
    },
  );

  it.each([
    [[8000, 6000], [4000, 3000]],
    [[3000, 6000], [2000, 4000]],
    [[4000, 4000], [4000, 4000]],
    [[4001, 100], [4000, 100]],
    [[20000, 1], [4000, 1]],
  ] as [[number, number], [number, number]][])(
    "test_picture_of_%j_is_drawn_as_%j",
    async (size, drawnSize) => {
      pictureSize = size;

      await prepareLetterFile(photo, "image/jpeg", emptyPictureEdit);

      expect(drawingSteps[3]).toEqual(["draw", "high", 0, 0, ...drawnSize]);
    },
  );

  it.each(["image/heic", "application/pdf"] as const)(
    "test_%s_goes_unchanged",
    async (fileType) => {
      expect(await prepareLetterFile(photo, fileType, emptyPictureEdit)).toBe(
        photo,
      );
      expect(drawingSteps).toEqual([]);
    },
  );

  it("test_rotation_and_cut_come_into_the_one_drawing", async () => {
    await prepareLetterFile(photo, "image/jpeg", {
      rotation: 90,
      cut: { ...emptyPictureCut, top: 50 },
    });

    // Turned it is 600 x 800; the lower half without 3 pixels is left.
    expect(drawingSteps.slice(1)).toEqual([
      ["fill", "#ffffff", 0, 0, 600, 397],
      ["transform", 0, 1, -1, 0, 600, -403],
      ["draw", "high", 0, 0, 800, 600],
      ["save", "image/jpeg", 0.9],
    ]);
  });

  it.each(brokenBrowsers)(
    "test_original_of_an_unchanged_photo_is_used_when_%s",
    async (_name, breakBrowser) => {
      breakBrowser();

      expect(
        await prepareLetterFile(photo, "image/jpeg", emptyPictureEdit),
      ).toBe(photo);
      expect(URL.revokeObjectURL).toHaveBeenCalledTimes(
        vi.mocked(URL.createObjectURL).mock.calls.length,
      );
    },
  );

  it.each(brokenBrowsers)(
    "test_edited_photo_gives_an_error_and_no_file_when_%s",
    async (_name, breakBrowser) => {
      breakBrowser();

      for (const edit of [
        { rotation: 90, cut: emptyPictureCut },
        { rotation: 0, cut: { ...emptyPictureCut, left: 1 } },
      ] as const) {
        await expect(
          prepareLetterFile(photo, "image/jpeg", edit),
        ).rejects.toThrow("could not be drawn");
        expect(await drawSmallLetterPicture(photo, edit)).toBeNull();
      }
    },
  );

  it("test_edited_photo_too_small_for_its_cut_gives_an_error", async () => {
    pictureSize = [5, 5];

    await expect(
      prepareLetterFile(photo, "image/png", {
        rotation: 0,
        cut: { ...emptyPictureCut, left: 45, right: 45 },
      }),
    ).rejects.toThrow("could not be drawn");
  });

  it("test_small_colour_noise_of_the_browser_is_accepted", async () => {
    colourShift = 3;

    expect(await prepareLetterFile(photo, "image/jpeg", emptyPictureEdit)).toBe(
      drawnPhoto,
    );
  });
});

describe("drawSmallLetterPicture", () => {
  it("test_small_picture_has_at_most_240_pixels_on_its_long_side", async () => {
    pictureSize = [2400, 1200];

    expect(
      await drawSmallLetterPicture(photo, {
        rotation: 180,
        cut: emptyPictureCut,
      }),
    ).toBe(drawnPhoto);

    expect(drawingSteps.slice(1, 4)).toEqual([
      ["fill", "#ffffff", 0, 0, 240, 120],
      ["transform", -1, 0, 0, -1, 240, 120],
      ["draw", "high", 0, 0, 240, 120],
    ]);
  });
});

describe("canDrawLetterPictures", () => {
  it("test_only_a_canvas_with_true_colours_can_draw", () => {
    expect(canDrawLetterPictures()).toBe(true);
    colourShift = 60;
    expect(canDrawLetterPictures()).toBe(false);
    hasContext = false;
    expect(canDrawLetterPictures()).toBe(false);
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => {
        throw new Error("Invented canvas error");
      },
    );
    expect(canDrawLetterPictures()).toBe(false);
  });
});
