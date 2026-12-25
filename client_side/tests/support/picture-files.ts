/**
 * Small real PNG pictures for the E2E tests, drawn in the test itself. No
 * real letter and no picture file is needed.
 */
import { crc32, deflateSync } from "node:zlib";

/** A colour with red, green, blue and how solid it is, each 0 to 255. */
export type PictureColour = readonly [number, number, number, number];

/** Build one part ("chunk") of a PNG file. */
function buildPngChunk(name: string, content: Buffer): Buffer {
  const nameAndContent = Buffer.concat([Buffer.from(name), content]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(content.length);
  const checksum = Buffer.alloc(4);
  checksum.writeUInt32BE(crc32(nameAndContent));
  return Buffer.concat([length, nameAndContent, checksum]);
}

/**
 * Build a PNG picture.
 *
 * @param width - The width in pixels.
 * @param height - The height in pixels.
 * @param getColour - Gives the colour of a pixel.
 * @returns The bytes of the file.
 */
export function buildPngPicture(
  width: number,
  height: number,
  getColour: (x: number, y: number) => PictureColour,
): Buffer {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  // 8 bits for each of red, green, blue and alpha.
  header.set([8, 6, 0, 0, 0], 8);

  // Each line starts with a zero: no filter.
  const lineLength = 1 + width * 4;
  const pixels = Buffer.alloc(lineLength * height);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      pixels.set(getColour(x, y), y * lineLength + 1 + x * 4);
    }
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    buildPngChunk("IHDR", header),
    buildPngChunk("IDAT", deflateSync(pixels)),
    buildPngChunk("IEND", Buffer.alloc(0)),
  ]);
}

/**
 * Build a small PNG in one colour.
 *
 * @param colour - The colour of every pixel.
 * @returns The bytes of the file.
 */
export function buildOneColourPicture(colour: PictureColour): Buffer {
  return buildPngPicture(30, 40, () => colour);
}
