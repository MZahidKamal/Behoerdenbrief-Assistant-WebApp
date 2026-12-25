/**
 * Makes photos ready to send (PRD U-09; ARCHITECTURE §6): the browser draws
 * each JPEG and PNG again. So the photo is turned the right way, gets
 * smaller, and loses the place where it was taken and all other metadata.
 * The rotation and the cut of the user come into the same drawing, so the
 * photo is compressed only once.
 */
import type { LetterFileType } from "@/features/letters/letter-file-type";
import {
  isPictureEdited,
  planPictureDrawing,
  type PictureEdit,
} from "@/features/letters/letter-picture-edit";

// The longest side in pixels, and the quality of the new JPEG.
const maximumSidePixels = 4000;
const jpegQuality = 0.9;

// The picture in the list is 80 pixels high; sharp screens show 3 times more.
const maximumSmallSidePixels = 240;

// Some privacy settings change every canvas a little, others return false
// colours. A small difference is fine; a big one would ruin the letter.
const allowedColourDifference = 16;

/** Load a picture; the browser turns it by its rotation mark. */
function loadPicture(pictureUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const picture = new Image();
    picture.onload = () => {
      resolve(picture);
    };
    picture.onerror = () => {
      // No details: an error text could hold the file.
      reject(new Error("The picture could not be loaded."));
    };
    picture.src = pictureUrl;
  });
}

/** Tell whether a canvas gives back the colours that were drawn on it. */
function isCanvasTrue(): boolean {
  const canvas = document.createElement("canvas");
  canvas.width = 2;
  canvas.height = 2;
  const context = canvas.getContext("2d");
  if (context === null) {
    return false;
  }
  const drawnColour = [200, 100, 50, 255];
  context.fillStyle = "rgb(200, 100, 50)";
  context.fillRect(0, 0, 2, 2);
  return Array.from(context.getImageData(0, 0, 2, 2).data).every(
    (value, index) =>
      Math.abs(value - drawnColour[index % 4]) <= allowedColourDifference,
  );
}

/**
 * Tell whether this browser can draw photos. If not, a rotation or a cut
 * could never be sent, so the page does not offer them.
 *
 * @returns True when the canvas works and gives the right colours.
 */
export function canDrawLetterPictures(): boolean {
  try {
    return isCanvasTrue();
  } catch {
    return false;
  }
}

/**
 * Draw a picture as a new JPEG, or give null when the browser cannot. The
 * order is: rotation mark of the photo, rotation, cut, limit of the size.
 */
async function drawAsJpeg(
  file: Blob,
  edit: PictureEdit,
  longestSidePixels: number,
): Promise<Blob | null> {
  if (!isCanvasTrue()) {
    return null;
  }

  const pictureUrl = URL.createObjectURL(file);
  try {
    // The browser has already used the rotation mark for this size.
    const picture = await loadPicture(pictureUrl);
    const plan = planPictureDrawing(
      picture.naturalWidth,
      picture.naturalHeight,
      edit,
      longestSidePixels,
    );
    if (plan === null) {
      return null;
    }
    const canvas = document.createElement("canvas");
    canvas.width = plan.canvasWidth;
    canvas.height = plan.canvasHeight;
    const context = canvas.getContext("2d");
    if (context === null) {
      return null;
    }

    // A JPEG has no transparent parts; without the white ground they would
    // be black.
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.imageSmoothingQuality = "high";
    // The removed parts lie outside the canvas, so they are never drawn.
    context.setTransform(...plan.transform);
    context.drawImage(picture, 0, 0, plan.pictureWidth, plan.pictureHeight);
    const jpegFile = await new Promise<Blob | null>((resolve) => {
      canvas.toBlob(resolve, "image/jpeg", jpegQuality);
    });

    // Give the memory of the canvas back before the next photo.
    canvas.width = 0;
    canvas.height = 0;
    return jpegFile?.type === "image/jpeg" ? jpegFile : null;
  } finally {
    URL.revokeObjectURL(pictureUrl);
  }
}

/**
 * Tell whether a file can be rotated and cut: only a JPEG or a PNG is drawn
 * again before it is sent.
 *
 * @param fileType - The type from the first bytes.
 * @returns True for JPEG and PNG.
 */
export function isDrawnLetterFileType(fileType: LetterFileType): boolean {
  return fileType === "image/jpeg" || fileType === "image/png";
}

/**
 * Give the file that is sent to the server: a new JPEG for a JPEG or PNG,
 * and the file itself for HEIC and PDF. When the browser cannot draw a
 * photo, the file itself goes out only if the user changed nothing on it:
 * the original of a cut photo shows what the user removed.
 *
 * @param file - The chosen file.
 * @param fileType - Its type from the first bytes.
 * @param edit - The rotation and the cut of the user.
 * @returns The file to send.
 * @throws {Error} When an edited photo cannot be drawn. It has no details,
 *   because an error text could hold the file.
 */
export async function prepareLetterFile(
  file: Blob,
  fileType: LetterFileType,
  edit: PictureEdit,
): Promise<Blob> {
  let drawnFile: Blob | null = null;
  if (isDrawnLetterFileType(fileType)) {
    try {
      drawnFile = await drawAsJpeg(file, edit, maximumSidePixels);
    } catch {
      drawnFile = null;
    }
  }
  if (drawnFile === null && isPictureEdited(edit)) {
    throw new Error("The edited picture could not be drawn.");
  }
  return drawnFile ?? file;
}

/**
 * Draw the small picture for the list, with the rotation and the cut.
 *
 * @param file - The chosen file.
 * @param edit - The rotation and the cut of the user.
 * @returns The small JPEG, or null when the browser cannot draw it.
 */
export async function drawSmallLetterPicture(
  file: Blob,
  edit: PictureEdit,
): Promise<Blob | null> {
  try {
    return await drawAsJpeg(file, edit, maximumSmallSidePixels);
  } catch {
    return null;
  }
}
