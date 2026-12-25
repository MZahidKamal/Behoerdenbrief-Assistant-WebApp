/**
 * Unit tests for the drawing of photos before sending (T-239; PRD U-09). The
 * canvas is a fake, because jsdom has none; tests/e2e/upload-sending.spec.ts
 * draws a real photo in a real browser.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { prepareLetterFile } from "@/features/letters/letter-picture-drawing";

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
      expect(await prepareLetterFile(photo, fileType)).toBe(drawnPhoto);

      expect(drawingSteps).toEqual([
        // The small test of the canvas.
        ["fill", "rgb(200, 100, 50)", 0, 0, 2, 2],
        ["fill", "#ffffff", 0, 0, 800, 600],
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

      await prepareLetterFile(photo, "image/jpeg");

      expect(drawingSteps[2]).toEqual(["draw", "high", 0, 0, ...drawnSize]);
    },
  );

  it.each(["image/heic", "application/pdf"] as const)(
    "test_%s_goes_unchanged",
    async (fileType) => {
      expect(await prepareLetterFile(photo, fileType)).toBe(photo);
      expect(drawingSteps).toEqual([]);
    },
  );

  it.each([
    ["the_picture_is_broken", () => (isPictureBroken = true)],
    ["the_canvas_gives_false_colours", () => (colourShift = 60)],
    ["there_is_no_canvas", () => (hasContext = false)],
    ["the_canvas_gives_no_file", () => (canvasResult = null)],
    ["the_file_is_no_jpeg", () => (canvasResult = new Blob(["png"]))],
  ])("test_original_is_used_when_%s", async (_name, breakBrowser) => {
    breakBrowser();

    expect(await prepareLetterFile(photo, "image/jpeg")).toBe(photo);
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(
      vi.mocked(URL.createObjectURL).mock.calls.length,
    );
  });

  it("test_small_colour_noise_of_the_browser_is_accepted", async () => {
    colourShift = 3;

    expect(await prepareLetterFile(photo, "image/jpeg")).toBe(drawnPhoto);
  });
});
