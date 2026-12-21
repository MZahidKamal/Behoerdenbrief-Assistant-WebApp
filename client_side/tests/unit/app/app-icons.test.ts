// @vitest-environment node
/**
 * Unit tests for the app icons of logo v1.0 (docs/design/logo/v1.0/
 * spec.md §6; TASKS T-438). The app serves copies of the approved files
 * without their C2PA provenance block (MEMORY D-310): the SVG favicon
 * without its <metadata> element, each PNG without its caBX chunk, and
 * the ICO unchanged. The tests compare every app file with its approved
 * file, so a wrong or changed copy fails.
 */
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Folder of the client app and folder of the approved logo files.
const clientSideFolder = path.resolve(__dirname, "../../..");
const approvedLogoFolder = path.resolve(clientSideFolder, "../docs/design/logo/v1.0");

// The 8 bytes every PNG file starts with.
const PNG_SIGNATURE_LENGTH = 8;

// Every app icon file, as the path in the client app and the path of its
// approved file under docs/design/logo/v1.0/.
const appIconFiles = [
  { appIconName: "svg_favicon", appFile: "app/icon.svg", approvedFile: "svg/favicon.svg" },
  { appIconName: "ico_favicon", appFile: "app/favicon.ico", approvedFile: "png/favicon.ico" },
  {
    appIconName: "apple_touch_icon",
    appFile: "app/apple-icon.png",
    approvedFile: "png/apple-touch-icon.png",
  },
  {
    appIconName: "icon_192",
    appFile: "public/icons/icon-192.png",
    approvedFile: "png/app-icon-dark-192.png",
  },
  {
    appIconName: "icon_512",
    appFile: "public/icons/icon-512.png",
    approvedFile: "png/app-icon-dark-512.png",
  },
  {
    appIconName: "maskable_icon_512",
    appFile: "public/icons/icon-maskable-512.png",
    approvedFile: "png/app-icon-maskable-dark-512.png",
  },
];

// The PNG icons with the size in pixels that their IHDR chunk must give.
const pngIconFiles = appIconFiles
  .filter(({ appFile }) => appFile.endsWith(".png"))
  .map((pngIconFile) => ({
    ...pngIconFile,
    sizeInPixels: Number(pngIconFile.appFile.match(/(\d+)\.png$/)?.[1] ?? 180),
  }));

// The generated placeholder icons that logo v1.0 replaces.
const placeholderIconFiles = [
  "app/icon.tsx",
  "app/apple-icon.tsx",
  "app/icons",
  "lib/brand/app-mark.tsx",
];

type PngChunk = { chunkType: string; chunkData: Buffer };

// Reads the bytes of an app file, after checking that the file exists, so
// a missing file fails on this assert and not on a read error.
function readAppFileBytes(appFile: string): Buffer {
  const appFilePath = path.join(clientSideFolder, appFile);
  expect(existsSync(appFilePath), appFile).toBe(true);
  return readFileSync(appFilePath);
}

// Splits a PNG file into its chunks. Each chunk is a 4-byte length, a
// 4-byte type, the data and a 4-byte CRC.
function readPngChunks(pngBytes: Buffer): PngChunk[] {
  const pngChunks: PngChunk[] = [];
  let chunkOffset = PNG_SIGNATURE_LENGTH;
  while (chunkOffset < pngBytes.length) {
    const chunkDataLength = pngBytes.readUInt32BE(chunkOffset);
    const chunkDataStart = chunkOffset + 8;
    pngChunks.push({
      chunkType: pngBytes.toString("latin1", chunkOffset + 4, chunkDataStart),
      chunkData: pngBytes.subarray(chunkDataStart, chunkDataStart + chunkDataLength),
    });
    chunkOffset = chunkDataStart + chunkDataLength + 4;
  }
  return pngChunks;
}

// Joins the data of every chunk of one type, for example all IDAT chunks.
function joinChunkData(pngChunks: PngChunk[], chunkType: string): Buffer {
  return Buffer.concat(
    pngChunks
      .filter((pngChunk) => pngChunk.chunkType === chunkType)
      .map((pngChunk) => pngChunk.chunkData),
  );
}

describe("app icon files", () => {
  it.each(appIconFiles)(
    "test_app_icon_file_has_no_provenance_block_for_$appIconName",
    ({ appFile }) => {
      // Act
      const appFileText = readAppFileBytes(appFile).toString("latin1");

      // Assert
      expect(appFileText).not.toContain("c2pa");
      expect(appFileText).not.toContain("caBX");
    },
  );

  it.each(pngIconFiles)(
    "test_png_icon_keeps_approved_header_and_image_data_for_$appIconName",
    ({ appFile, approvedFile, sizeInPixels }) => {
      // Arrange
      const approvedChunks = readPngChunks(
        readFileSync(path.join(approvedLogoFolder, approvedFile)),
      );

      // Act
      const appChunks = readPngChunks(readAppFileBytes(appFile));

      // Assert: only the caBX chunk is gone; IHDR and the image data stay.
      expect(appChunks.map((pngChunk) => pngChunk.chunkType)).toEqual(
        approvedChunks
          .map((pngChunk) => pngChunk.chunkType)
          .filter((chunkType) => chunkType !== "caBX"),
      );
      expect(joinChunkData(appChunks, "IHDR")).toEqual(joinChunkData(approvedChunks, "IHDR"));
      expect(joinChunkData(appChunks, "IDAT")).toEqual(joinChunkData(approvedChunks, "IDAT"));
      const appHeader = joinChunkData(appChunks, "IHDR");
      expect([appHeader.readUInt32BE(0), appHeader.readUInt32BE(4)]).toEqual([
        sizeInPixels,
        sizeInPixels,
      ]);
    },
  );

  it("test_svg_favicon_is_approved_file_without_metadata_element", () => {
    // Arrange
    const approvedSvg = readFileSync(path.join(approvedLogoFolder, "svg/favicon.svg"), "utf8");
    expect(approvedSvg).toContain("<metadata>");

    // Act
    const appSvg = readAppFileBytes("app/icon.svg").toString("utf8");

    // Assert: the metadata element and its then-unused namespace are gone.
    expect(appSvg).toBe(
      approvedSvg
        .replace(/<metadata>[\s\S]*?<\/metadata>/, "")
        .replace(' xmlns:c2pa="http://c2pa.org/manifest"', ""),
    );
  });

  it("test_ico_favicon_is_byte_copy_of_approved_file", () => {
    // Arrange
    const approvedIco = readFileSync(path.join(approvedLogoFolder, "png/favicon.ico"));

    // Act
    const appIco = readAppFileBytes("app/favicon.ico");

    // Assert
    expect(appIco.equals(approvedIco)).toBe(true);
  });

  it.each(placeholderIconFiles)("test_placeholder_icon_file_is_removed_for_%s", (placeholderFile) => {
    // Act
    const placeholderExists = existsSync(path.join(clientSideFolder, placeholderFile));

    // Assert
    expect(placeholderExists).toBe(false);
  });
});
