/**
 * Unit tests for the type check of a chosen file (PRD U-09, SECURITY §8).
 * The cases follow the server (uploaded_file_checks.py): only the first
 * bytes count.
 */
import { describe, expect, it } from "vitest";

import { readLetterFileType } from "@/features/letters/letter-file-type";
import {
  buildFile,
  buildFileTypeBox,
  fileStarts,
  heicStart,
} from "@/tests/support/letter-files";

describe("readLetterFileType", () => {
  it.each([
    ["jpeg", fileStarts.jpeg, "image/jpeg"],
    ["png", fileStarts.png, "image/png"],
    ["pdf", fileStarts.pdf, "application/pdf"],
    ["heic", heicStart, "image/heic"],
    ["heix", buildFileTypeBox("heix", ["mif1"]), "image/heic"],
    ["mif1_with_heic", buildFileTypeBox("mif1", ["heic"]), "image/heic"],
  ])("test_type_of_%s_comes_from_first_bytes", async (_name, bytes, fileType) => {
    // The name and the type of the browser say something else.
    const file = buildFile("page.txt", bytes, 2000, "text/plain");

    expect(await readLetterFileType(file)).toBe(fileType);
  });

  it.each([
    ["empty_file", []],
    ["text", fileStarts.text],
    ["bytes_before_pdf_mark", [0x20, ...fileStarts.pdf]],
    ["half_of_png_mark", fileStarts.png.slice(0, 7)],
    ["avif", buildFileTypeBox("avif", ["mif1"])],
    ["heic_with_video_brand", buildFileTypeBox("heic", ["mp42"])],
    ["mif1_without_heic", buildFileTypeBox("mif1", ["miaf"])],
    ["video", buildFileTypeBox("isom", ["heic"])],
    ["box_smaller_than_16_bytes", buildFileTypeBox("heic", [], 12)],
    ["box_that_does_not_end_with_a_brand", buildFileTypeBox("heic", [], 18)],
    ["box_over_1024_bytes", buildFileTypeBox("heic", ["mif1"], 1028)],
  ])("test_%s_is_no_allowed_type", async (_name, bytes) => {
    const file = buildFile(
      "page.jpg",
      bytes,
      Math.max(bytes.length, bytes.length === 0 ? 0 : 2000),
      "image/jpeg",
    );

    expect(await readLetterFileType(file)).toBeNull();
  });

  it("test_box_longer_than_the_file_is_no_allowed_type", async () => {
    const file = buildFile("page.heic", buildFileTypeBox("heic", ["mif1"], 24));

    expect(await readLetterFileType(file)).toBeNull();
  });
});
