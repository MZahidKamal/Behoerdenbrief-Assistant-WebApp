/**
 * Finds the real type of a chosen file from its first bytes, with the rules
 * of the server (SECURITY §8; server_side/app/core/uploaded_file_checks.py).
 * The name of the file and the type that the browser gives can say anything,
 * so they are never used. The server checks every file again.
 */

/** The types that a letter can be made of. */
export type LetterFileType =
  | "image/jpeg"
  | "image/png"
  | "image/heic"
  | "application/pdf";

/**
 * The `accept` value of the file fields. It is only a help for the file
 * window of the browser; the first bytes of each file decide.
 */
export const acceptedLetterFileTypes =
  "image/jpeg,image/png,image/heic,image/heif,application/pdf," +
  ".jpg,.jpeg,.png,.heic,.heif,.pdf";

const jpegStart = [0xff, 0xd8, 0xff];
const pngStart = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const pdfStart = [0x25, 0x50, 0x44, 0x46, 0x2d];

// HEIC, AVIF and MP4 files start with the same kind of box: four bytes for
// its size, the word "ftyp", the main brand, four bytes for a version and
// then more brands. A brand has four letters and names a kind of content.
const brandLength = 4;
const smallestFileTypeBoxBytes = 16;
const largestFileTypeBoxBytes = 1024;

// "heic" and "heix" are still images in the HEVC format. "mif1" only says
// "still images", so it needs one of the two others next to it.
const heicBrands = ["heic", "heix"];
const stillImageMainBrands = [...heicBrands, "mif1"];

// One of these brands refuses the file: AVIF images, image sequences and
// videos.
const refusedBrands = new Set([
  "avif",
  "avis",
  "msf1",
  "hevc",
  "hevx",
  "hevm",
  "hevs",
  "isom",
  "iso2",
  "iso3",
  "iso4",
  "iso5",
  "iso6",
  "mp41",
  "mp42",
  "avc1",
  "qt  ",
  "M4V ",
  "3gp4",
  "3gp5",
]);

/** Tell whether the bytes begin with a fixed start. */
function startsWith(fileStart: Uint8Array, expectedStart: number[]): boolean {
  return expectedStart.every((byte, index) => fileStart[index] === byte);
}

/** Read four bytes as four letters. */
function readFourLetters(fileStart: Uint8Array, position: number): string {
  return String.fromCharCode(
    ...fileStart.subarray(position, position + brandLength),
  );
}

/** Tell whether the file is a still image in the HEIC format. */
function isHeicStillImage(fileStart: Uint8Array): boolean {
  if (
    fileStart.length < smallestFileTypeBoxBytes ||
    readFourLetters(fileStart, 4) !== "ftyp"
  ) {
    return false;
  }

  // The box must fit the bytes, and the brands must fill it exactly.
  const boxSize = new DataView(
    fileStart.buffer,
    fileStart.byteOffset,
  ).getUint32(0);
  if (
    boxSize < smallestFileTypeBoxBytes ||
    boxSize > fileStart.length ||
    boxSize % brandLength !== 0
  ) {
    return false;
  }

  // Bytes 12 to 15 are the version and no brand.
  const mainBrand = readFourLetters(fileStart, 8);
  const allBrands = [mainBrand];
  for (let position = 16; position < boxSize; position += brandLength) {
    allBrands.push(readFourLetters(fileStart, position));
  }
  return (
    stillImageMainBrands.includes(mainBrand) &&
    allBrands.some((brand) => heicBrands.includes(brand)) &&
    !allBrands.some((brand) => refusedBrands.has(brand))
  );
}

/**
 * Find the type of a file from its first bytes.
 *
 * @param file - The chosen file.
 * @returns The type, or null when a letter cannot have such a file.
 * @throws DOMException when the browser cannot read the file.
 */
export async function readLetterFileType(
  file: Blob,
): Promise<LetterFileType | null> {
  // More bytes are never needed: a longer box is refused.
  const fileStart = new Uint8Array(
    await file.slice(0, largestFileTypeBoxBytes).arrayBuffer(),
  );
  if (startsWith(fileStart, jpegStart)) {
    return "image/jpeg";
  }
  if (startsWith(fileStart, pngStart)) {
    return "image/png";
  }
  if (startsWith(fileStart, pdfStart)) {
    return "application/pdf";
  }
  return isHeicStillImage(fileStart) ? "image/heic" : null;
}
