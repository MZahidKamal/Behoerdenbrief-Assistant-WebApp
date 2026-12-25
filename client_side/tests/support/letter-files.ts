/**
 * Small invented files for the tests of the upload page. They have only the
 * first bytes that name their type; nothing in them is a real letter.
 */

/** The first bytes of each allowed type, and of some others. */
export const fileStarts = {
  jpeg: [0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10],
  png: [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00],
  pdf: Array.from(Buffer.from("%PDF-1.7\n")),
  text: Array.from(Buffer.from("Hello")),
} as const;

/**
 * Build the first box of a HEIC, AVIF or MP4 file.
 *
 * @param mainBrand - The first brand, four letters.
 * @param otherBrands - More brands.
 * @param boxSize - The size the box says; the default is the real one.
 * @returns The bytes of the box.
 */
export function buildFileTypeBox(
  mainBrand: string,
  otherBrands: string[],
  boxSize = 16 + otherBrands.length * 4,
): number[] {
  const sizeBytes = Buffer.alloc(4);
  sizeBytes.writeUInt32BE(boxSize);
  return [
    ...sizeBytes,
    ...Buffer.from(`ftyp${mainBrand}`),
    ...[0, 0, 0, 0],
    ...Buffer.from(otherBrands.join("")),
  ];
}

/** The box that an iPhone photo starts with. */
export const heicStart = buildFileTypeBox("heic", ["mif1", "heic"]);

/**
 * Build a file from bytes.
 *
 * @param name - The file name.
 * @param bytes - The first bytes.
 * @param size - The size of the file; the rest is filled with zeros.
 * @param type - The type that the browser would give.
 * @returns The file.
 */
export function buildFile(
  name: string,
  bytes: readonly number[],
  size = bytes.length,
  type = "",
): File {
  const content = new Uint8Array(size);
  content.set(bytes);
  return new File([content], name, { type });
}
