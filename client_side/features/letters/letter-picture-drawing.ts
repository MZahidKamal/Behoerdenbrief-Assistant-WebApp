/**
 * Makes photos ready to send (PRD U-09; ARCHITECTURE §6): the browser draws
 * each JPEG and PNG again. So the photo is turned the right way, gets
 * smaller, and loses the place where it was taken and all other metadata.
 */
import type { LetterFileType } from "@/features/letters/letter-file-type";

// The longest side in pixels, and the quality of the new JPEG.
const maximumSidePixels = 4000;
const jpegQuality = 0.9;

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

/** Draw a picture as a new JPEG, or give null when the browser cannot. */
async function drawAsJpeg(file: Blob): Promise<Blob | null> {
  if (!isCanvasTrue()) {
    return null;
  }

  const pictureUrl = URL.createObjectURL(file);
  try {
    const picture = await loadPicture(pictureUrl);
    const { naturalWidth, naturalHeight } = picture;
    const scale = Math.min(
      1,
      maximumSidePixels / Math.max(naturalWidth, naturalHeight),
    );
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(naturalHeight * scale));
    const context = canvas.getContext("2d");
    if (context === null) {
      return null;
    }

    // A JPEG has no transparent parts; without the white ground they would
    // be black.
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(picture, 0, 0, canvas.width, canvas.height);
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
 * Give the file that is sent to the server: a new JPEG for a JPEG or PNG,
 * and the file itself for HEIC and PDF, or when the browser cannot draw it.
 *
 * @param file - The chosen file.
 * @param fileType - Its type from the first bytes.
 * @returns The file to send.
 */
export async function prepareLetterFile(
  file: Blob,
  fileType: LetterFileType,
): Promise<Blob> {
  if (fileType !== "image/jpeg" && fileType !== "image/png") {
    return file;
  }
  try {
    return (await drawAsJpeg(file)) ?? file;
  } catch {
    return file;
  }
}
