/**
 * Unit tests for the geometry of rotation and cut (T-238; PRD U-06). The
 * general tests draw a small picture, where every pixel has its own number,
 * with the plan, and compare it with a second, simple calculation: turn the
 * rows by hand, then take the rows and columns between the cut lines.
 */
import { describe, expect, it } from "vitest";

import {
  changeCutSide,
  emptyPictureCut,
  emptyPictureEdit,
  isPictureEdited,
  pictureSides,
  planPictureDrawing,
  turnPictureRight,
  type PictureEdit,
  type PictureRotation,
} from "@/features/letters/letter-picture-edit";

/** A picture as rows of numbers; each pixel has another number. */
type Pixels = number[][];

// Enough pixels that the limit of the size plays no part.
const noLimit = 100_000;
// The pixels beside a cut line that are left out to keep colours away.
const cutDistance = 3;

/** Give random numbers that are the same in each run (mulberry32). */
function createRandom(seed: number): (limit: number) => number {
  let state = seed;
  return (limit) => {
    state = (state + 0x6d2b79f5) | 0;
    let value = Math.imul(state ^ (state >>> 15), 1 | state);
    value = (value + Math.imul(value ^ (value >>> 7), 61 | value)) ^ value;
    return Math.floor((((value ^ (value >>> 14)) >>> 0) / 2 ** 32) * limit);
  };
}

function buildPixels(width: number, height: number): Pixels {
  return Array.from({ length: height }, (_row, y) =>
    Array.from({ length: width }, (_pixel, x) => y * width + x),
  );
}

/** Turn a picture to the right: the lowest row becomes the first column. */
function turnPixelsRight(pixels: Pixels): Pixels {
  return pixels[0].map((_pixel, x) => pixels.map((row) => row[x]).reverse());
}

/** Draw the picture like a canvas does; -1 is a place without a picture. */
function drawPixels(pixels: Pixels, edit: PictureEdit, limit: number): Pixels {
  const width = pixels[0].length;
  const height = pixels.length;
  const plan = planPictureDrawing(width, height, edit, limit);
  if (plan === null) {
    return [];
  }
  const [a, b, c, d, e, f] = plan.transform;
  const determinant = a * d - b * c;
  return Array.from({ length: plan.canvasHeight }, (_row, canvasY) =>
    Array.from({ length: plan.canvasWidth }, (_pixel, canvasX) => {
      // From the middle of the canvas pixel back into the picture.
      const x = canvasX + 0.5 - e;
      const y = canvasY + 0.5 - f;
      const pictureX = ((d * x - c * y) / determinant / plan.pictureWidth) * width;
      const pictureY =
        ((a * y - b * x) / determinant / plan.pictureHeight) * height;
      return pixels[Math.floor(pictureY)]?.[Math.floor(pictureX)] ?? -1;
    }),
  );
}

/** Build a random edit with the functions of the app. */
function buildRandomEdit(random: (limit: number) => number): PictureEdit {
  let cut = emptyPictureCut;
  for (const side of pictureSides) {
    // Every third side stays whole.
    cut = changeCutSide(cut, side, random(3) === 0 ? 0 : random(120));
  }
  return { rotation: (random(4) * 90) as PictureRotation, cut };
}

describe("planPictureDrawing", () => {
  it("test_picture_without_a_size_or_without_a_whole_pixel_has_no_plan", () => {
    expect(planPictureDrawing(0, 0, emptyPictureEdit, noLimit)).toBeNull();
    // Between 45 and 55 percent of 5 pixels there is no whole one.
    const narrowCut = { ...emptyPictureCut, left: 45, right: 45 };
    expect(
      planPictureDrawing(5, 5, { rotation: 0, cut: narrowCut }, noLimit),
    ).toBeNull();
  });

  it("test_random_edits_show_exactly_the_kept_part_of_the_turned_picture", () => {
    const random = createRandom(238);
    let drawnPictureCount = 0;
    for (let round = 0; round < 400; round += 1) {
      const pixels = buildPixels(1 + random(90), 1 + random(90));
      const edit = buildRandomEdit(random);

      // The second calculation.
      let turnedPixels = pixels;
      for (let turn = 0; turn < edit.rotation / 90; turn += 1) {
        turnedPixels = turnPixelsRight(turnedPixels);
      }
      const height = turnedPixels.length;
      const width = turnedPixels[0].length;
      const { cut } = edit;

      const drawnPixels = drawPixels(pixels, edit, noLimit);
      if (drawnPixels.length === 0) {
        // Only when the cut lines have no whole pixel between them.
        const smallestSide = Math.min(
          (width * (100 - cut.left - cut.right)) / 100,
          (height * (100 - cut.top - cut.bottom)) / 100,
        );
        expect(smallestSide).toBeLessThan(2);
        continue;
      }
      drawnPictureCount += 1;

      // Find the first drawn pixel; from there both must be the same.
      const startY = turnedPixels.findIndex((row) =>
        row.includes(drawnPixels[0][0]),
      );
      const startX = turnedPixels[startY].indexOf(drawnPixels[0][0]);
      const endY = startY + drawnPixels.length;
      const endX = startX + drawnPixels[0].length;
      expect(drawnPixels).toEqual(
        turnedPixels.slice(startY, endY).map((row) => row.slice(startX, endX)),
      );

      // Nothing beyond a cut line, and only a few pixels less.
      for (const [length, start, end, startPercent, endPercent] of [
        [width, startX, endX, cut.left, cut.right],
        [height, startY, endY, cut.top, cut.bottom],
      ]) {
        const startLine = (length * startPercent) / 100;
        const endLine = (length * (100 - endPercent)) / 100;
        expect(start).toBeGreaterThanOrEqual(startLine);
        expect(end).toBeLessThanOrEqual(endLine);
        expect(start - startLine).toBeLessThan(
          startPercent === 0 ? 1e-9 : cutDistance + 1,
        );
        expect(endLine - end).toBeLessThan(
          endPercent === 0 ? 1e-9 : cutDistance + 1,
        );
      }
    }
    // The test means something only with many drawn pictures.
    expect(drawnPictureCount).toBeGreaterThan(300);
  });

  it("test_random_edits_keep_the_limit_and_the_cut_lines_when_smaller", () => {
    const random = createRandom(4000);
    for (let round = 0; round < 400; round += 1) {
      const width = 400 + random(5000);
      const height = 400 + random(5000);
      const edit = buildRandomEdit(random);
      const limit = 40 + random(300);

      const plan = planPictureDrawing(width, height, edit, limit);

      expect(plan).not.toBeNull();
      const { canvasWidth, canvasHeight, pictureWidth, pictureHeight, transform } =
        plan as NonNullable<typeof plan>;
      expect(Math.max(canvasWidth, canvasHeight)).toBeLessThanOrEqual(limit);

      // Where the four corners of the whole picture lie on the canvas.
      const [a, b, c, d, e, f] = transform;
      const cornersX: number[] = [];
      const cornersY: number[] = [];
      for (const [x, y] of [
        [0, 0],
        [pictureWidth, 0],
        [0, pictureHeight],
        [pictureWidth, pictureHeight],
      ]) {
        cornersX.push(a * x + c * y + e);
        cornersY.push(b * x + d * y + f);
      }
      const left = Math.min(...cornersX);
      const top = Math.min(...cornersY);
      const wholeWidth = Math.max(...cornersX) - left;
      const wholeHeight = Math.max(...cornersY) - top;

      // Each cut line is at least two pixels outside the canvas, and less
      // only for a very thin strip.
      const { cut } = edit;
      for (const [percent, canvasLength, distance] of [
        [cut.left, canvasWidth, 0 - (left + (wholeWidth * cut.left) / 100)],
        [cut.top, canvasHeight, 0 - (top + (wholeHeight * cut.top) / 100)],
        [
          cut.right,
          canvasWidth,
          left + (wholeWidth * (100 - cut.right)) / 100 - canvasWidth,
        ],
        [
          cut.bottom,
          canvasHeight,
          top + (wholeHeight * (100 - cut.bottom)) / 100 - canvasHeight,
        ],
      ]) {
        expect(distance).toBeGreaterThanOrEqual(
          percent === 0 ? -1e-6 : Math.min(2, canvasLength / 12),
        );
      }
    }
  });

  it("test_a_large_picture_gets_its_limit_after_the_cut", () => {
    const leftHalf = { ...emptyPictureCut, right: 50 };

    // Half of 8000 pixels fits, so nothing gets smaller.
    expect(
      planPictureDrawing(8000, 3000, { rotation: 0, cut: leftHalf }, 4000),
    ).toMatchObject({ canvasWidth: 3997, canvasHeight: 3000 });
    expect(
      planPictureDrawing(8000, 3000, { rotation: 90, cut: emptyPictureCut }, 4000),
    ).toMatchObject({ canvasWidth: 1500, canvasHeight: 4000 });
  });
});

describe("turnPictureRight", () => {
  it("test_turning_an_edit_turns_the_result_and_four_turns_end_it", () => {
    const random = createRandom(90);
    for (let round = 0; round < 100; round += 1) {
      const pixels = buildPixels(30 + random(60), 30 + random(60));
      const edit = buildRandomEdit(random);
      const drawnPixels = drawPixels(pixels, edit, noLimit);

      expect(drawPixels(pixels, turnPictureRight(edit), noLimit)).toEqual(
        turnPixelsRight(drawnPixels),
      );

      const editAfterFourTurns = [1, 2, 3, 4].reduce(turnPictureRight, edit);
      expect(editAfterFourTurns).toEqual(edit);
    }
  });
});

describe("changeCutSide", () => {
  it("test_ten_percent_stay_between_two_opposite_sides", () => {
    const topCut = changeCutSide(emptyPictureCut, "top", 60);

    expect(changeCutSide(topCut, "bottom", 80)).toEqual({
      top: 60,
      right: 0,
      bottom: 30,
      left: 0,
    });
    expect(changeCutSide(topCut, "left", 100).left).toBe(90);
  });

  it.each([
    [-5, 0],
    [12.4, 12],
    [12.5, 13],
    [Number.NaN, 20],
    [Number.POSITIVE_INFINITY, 20],
  ])("test_cut_of_%s_percent_becomes_%s", (wish, expected) => {
    const cut = { ...emptyPictureCut, left: 20 };

    expect(changeCutSide(cut, "left", wish).left).toBe(expected);
  });
});

describe("isPictureEdited", () => {
  it("test_a_rotation_or_one_cut_side_is_an_edit", () => {
    expect(isPictureEdited(emptyPictureEdit)).toBe(false);
    expect(isPictureEdited({ ...emptyPictureEdit, rotation: 90 })).toBe(true);
    for (const side of pictureSides) {
      expect(
        isPictureEdited({
          rotation: 0,
          cut: changeCutSide(emptyPictureCut, side, 1),
        }),
        side,
      ).toBe(true);
    }
  });
});
