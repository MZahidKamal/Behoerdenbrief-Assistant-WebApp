/**
 * The rotation and the cut of a photo, and the geometry to draw them (T-238;
 * PRD U-06). Only numbers: the chosen file itself never changes.
 */

/** How far the user turned the photo to the right, in degrees. */
export type PictureRotation = 0 | 90 | 180 | 270;

/** The four sides of a photo, as the user sees it after the rotation. */
export const pictureSides = ["top", "right", "bottom", "left"] as const;

/** One side of a photo. */
export type PictureSide = (typeof pictureSides)[number];

/** The part that is cut away from each side, in whole percent. */
export type PictureCut = Readonly<Record<PictureSide, number>>;

/** Everything the user changed on a photo. An edit is never changed itself. */
export type PictureEdit = {
  readonly rotation: PictureRotation;
  readonly cut: PictureCut;
};

/** The cut that keeps the whole photo. */
export const emptyPictureCut: PictureCut = {
  top: 0,
  right: 0,
  bottom: 0,
  left: 0,
};

/** The edit of a photo that nobody has changed. */
export const emptyPictureEdit: PictureEdit = {
  rotation: 0,
  cut: emptyPictureCut,
};

/** The most that two opposite sides can lose together, in percent. */
export const maximumCutPercent = 90;

const oppositeSides = {
  top: "bottom",
  right: "left",
  bottom: "top",
  left: "right",
} as const satisfies Record<PictureSide, PictureSide>;

// Smaller or smoother pixels mix with the ones beside them. Without this
// distance, a little colour of the removed part could stay at the edge.
const cutDistancePixels = 3;

/**
 * Tell whether a photo has a rotation or a cut.
 *
 * @param edit - The edit of the photo.
 * @returns True when the photo differs from the chosen file.
 */
export function isPictureEdited({ rotation, cut }: PictureEdit): boolean {
  return rotation !== 0 || pictureSides.some((side) => cut[side] > 0);
}

/**
 * Turn a photo by 90 degrees to the right. The cut turns with it, so the
 * same part of the letter stays away.
 *
 * @param edit - The edit before.
 * @returns The new edit.
 */
export function turnPictureRight({ rotation, cut }: PictureEdit): PictureEdit {
  return {
    rotation: ((rotation + 90) % 360) as PictureRotation,
    // The left side comes to the top, the top to the right, and so on.
    cut: { top: cut.left, right: cut.top, bottom: cut.right, left: cut.bottom },
  };
}

/**
 * Change one side of a cut. At least 10 percent stay between two opposite
 * sides.
 *
 * @param cut - The cut before.
 * @param side - The side to change.
 * @param percent - The wished part to cut away; it is rounded and limited.
 * @returns The new cut; the old one when the wish is not a number.
 */
export function changeCutSide(
  cut: PictureCut,
  side: PictureSide,
  percent: number,
): PictureCut {
  // A cut with a broken number would count as no cut.
  if (!Number.isFinite(percent)) {
    return cut;
  }
  const largestPercent = maximumCutPercent - cut[oppositeSides[side]];
  return {
    ...cut,
    [side]: Math.min(Math.max(Math.round(percent), 0), largestPercent),
  };
}

/** How to draw an edited photo on a canvas. */
export type PictureDrawingPlan = {
  /** The size of the canvas. */
  canvasWidth: number;
  canvasHeight: number;
  /** The size of the whole photo on the canvas, before it is turned. */
  pictureWidth: number;
  pictureHeight: number;
  /** The six numbers for `setTransform`: they turn and move the photo. */
  transform: [number, number, number, number, number, number];
};

/**
 * Give the kept part of one direction in whole pixels. It is rounded to the
 * inside, so no pixel holds a bit of the removed part.
 */
function getKeptPixels(
  length: number,
  startPercent: number,
  endPercent: number,
  distance = 0,
): { start: number; length: number } {
  const start = Math.ceil((length * startPercent) / 100);
  const end = Math.floor((length * (100 - endPercent)) / 100);
  // A very small photo keeps most of its part in spite of the distance. When
  // no whole pixel is left, the distance must not become negative: it would
  // bring the removed part back.
  const usedDistance = Math.max(
    0,
    Math.min(distance, Math.floor((end - start) / 10)),
  );
  const keptStart = startPercent > 0 ? start + usedDistance : start;
  const keptEnd = endPercent > 0 ? end - usedDistance : end;
  return { start: keptStart, length: keptEnd - keptStart };
}

/**
 * Plan the drawing of a photo: first the rotation, then the cut, then the
 * limit for the longest side of the kept part. The whole photo is drawn and
 * the edge of the canvas cuts it.
 *
 * @param width - The width of the photo after its own rotation mark.
 * @param height - The height of the photo after its own rotation mark.
 * @param edit - The rotation and the cut.
 * @param maximumSidePixels - The longest side of the result.
 * @returns The plan, or null when no whole pixel is left.
 */
export function planPictureDrawing(
  width: number,
  height: number,
  { rotation, cut }: PictureEdit,
  maximumSidePixels: number,
): PictureDrawingPlan | null {
  // A quarter turn swaps the two sides.
  const isOnItsSide = rotation === 90 || rotation === 270;
  const turnedWidth = isOnItsSide ? height : width;
  const turnedHeight = isOnItsSide ? width : height;

  const getScale = (longestSide: number) =>
    Math.min(1, maximumSidePixels / longestSide);
  const wholePartScale = getScale(
    Math.max(
      getKeptPixels(turnedWidth, cut.left, cut.right).length,
      getKeptPixels(turnedHeight, cut.top, cut.bottom).length,
      1,
    ),
  );
  const distance = Math.ceil(cutDistancePixels / wholePartScale);
  const columns = getKeptPixels(turnedWidth, cut.left, cut.right, distance);
  const rows = getKeptPixels(turnedHeight, cut.top, cut.bottom, distance);
  if (columns.length < 1 || rows.length < 1) {
    return null;
  }

  // The canvas has whole pixels, so each direction gets its exact scale.
  const scale = getScale(Math.max(columns.length, rows.length));
  const canvasWidth = Math.max(1, Math.round(columns.length * scale));
  const canvasHeight = Math.max(1, Math.round(rows.length * scale));
  const drawnWidth = (turnedWidth * canvasWidth) / columns.length;
  const drawnHeight = (turnedHeight * canvasHeight) / rows.length;
  // Moves the kept part to the corner of the canvas.
  const moveX = 0 - (columns.start * canvasWidth) / columns.length;
  const moveY = 0 - (rows.start * canvasHeight) / rows.length;
  const transforms = {
    0: [1, 0, 0, 1, moveX, moveY],
    90: [0, 1, -1, 0, moveX + drawnWidth, moveY],
    180: [-1, 0, 0, -1, moveX + drawnWidth, moveY + drawnHeight],
    270: [0, -1, 1, 0, moveX, moveY + drawnHeight],
  } satisfies Record<PictureRotation, PictureDrawingPlan["transform"]>;

  return {
    canvasWidth,
    canvasHeight,
    pictureWidth: isOnItsSide ? drawnHeight : drawnWidth,
    pictureHeight: isOnItsSide ? drawnWidth : drawnHeight,
    transform: transforms[rotation],
  };
}
