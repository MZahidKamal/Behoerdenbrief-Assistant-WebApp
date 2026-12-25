/**
 * Puts invented metadata into a JPEG, like a phone does: a rotation mark, a
 * description and the place of the photo (Exif, tags of TIFF 6.0).
 */

// The type numbers of Exif values.
const textType = 2;
const shortType = 3;
const longType = 4;
const fractionType = 5;

/** Build one entry of an Exif list: tag, type, count and a 4-byte value. */
function buildEntry(
  tag: number,
  type: number,
  count: number,
  value: Buffer,
): Buffer {
  const entry = Buffer.alloc(12);
  entry.writeUInt16BE(tag, 0);
  entry.writeUInt16BE(type, 2);
  entry.writeUInt32BE(count, 4);
  value.copy(entry, 8);
  return entry;
}

/** Build an Exif list of entries; no other list follows. */
function buildEntryList(entries: Buffer[]): Buffer {
  const entryCount = Buffer.alloc(2);
  entryCount.writeUInt16BE(entries.length);
  return Buffer.concat([entryCount, ...entries, Buffer.alloc(4)]);
}

/** Write a number into 4 bytes. */
function buildLong(value: number): Buffer {
  const bytes = Buffer.alloc(4);
  bytes.writeUInt32BE(value);
  return bytes;
}

/** Build degrees, minutes and seconds as three fractions. */
function buildPlacePart(values: [number, number, number]): Buffer {
  return Buffer.concat(
    values.flatMap((value) => [buildLong(value), buildLong(1)]),
  );
}

/**
 * Give a JPEG the mark "turn me to the right" (orientation 6), the
 * description "Invented Street 5" and a place.
 *
 * @param picture - A JPEG without Exif.
 * @returns The JPEG with the metadata.
 */
export function buildPhotoWithMetadata(picture: Buffer): Buffer {
  const description = Buffer.from("Invented Street 5\0", "ascii");
  const latitude = buildPlacePart([52, 31, 12]);
  const longitude = buildPlacePart([13, 24, 18]);

  // The positions count from the start of the TIFF part.
  const headerSize = 8;
  const mainListSize = 2 + 3 * 12 + 4;
  const placeListSize = 2 + 4 * 12 + 4;
  const placeListStart = headerSize + mainListSize;
  const descriptionStart = placeListStart + placeListSize;
  const latitudeStart = descriptionStart + description.length;
  const longitudeStart = latitudeStart + latitude.length;

  const exifData = Buffer.concat([
    Buffer.from("Exif\0\0MM\0*", "ascii"),
    buildLong(headerSize),
    buildEntryList([
      buildEntry(
        0x010e,
        textType,
        description.length,
        buildLong(descriptionStart),
      ),
      buildEntry(0x0112, shortType, 1, Buffer.from([0, 6])),
      buildEntry(0x8825, longType, 1, buildLong(placeListStart)),
    ]),
    buildEntryList([
      buildEntry(1, textType, 2, Buffer.from("N\0")),
      buildEntry(2, fractionType, 3, buildLong(latitudeStart)),
      buildEntry(3, textType, 2, Buffer.from("E\0")),
      buildEntry(4, fractionType, 3, buildLong(longitudeStart)),
    ]),
    description,
    latitude,
    longitude,
  ]);
  const exifHead = Buffer.from([0xff, 0xe1, 0, 0]);
  exifHead.writeUInt16BE(exifData.length + 2, 2);

  // Right after the two bytes that start every JPEG.
  return Buffer.concat([
    picture.subarray(0, 2),
    exifHead,
    exifData,
    picture.subarray(2),
  ]);
}
