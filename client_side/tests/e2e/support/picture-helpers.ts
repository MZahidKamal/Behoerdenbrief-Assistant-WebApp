/**
 * Pictures for the E2E tests: the browser of the test draws them and reads
 * the sent ones.
 */
import type { Page } from "@playwright/test";

import { expect } from "@/tests/e2e/support/end-to-end-test";

/** A part of a picture with one colour: x, y, width and height. */
export type PictureArea = {
  colour: string;
  area: [number, number, number, number];
};

/**
 * Let the browser of the test draw a picture and give its bytes.
 *
 * @param page - The Playwright page.
 * @param type - The file type.
 * @param size - The width and the height.
 * @param areas - The coloured parts.
 * @returns The bytes of the file.
 */
export async function drawPicture(
  page: Page,
  type: "image/jpeg" | "image/png",
  [width, height]: [number, number],
  areas: PictureArea[],
): Promise<Buffer> {
  const pictureUrl = await page.evaluate(
    (picture) => {
      const canvas = document.createElement("canvas");
      canvas.width = picture.width;
      canvas.height = picture.height;
      const context = canvas.getContext("2d") as CanvasRenderingContext2D;
      for (const { colour, area } of picture.areas) {
        context.fillStyle = colour;
        context.fillRect(...area);
      }
      return canvas.toDataURL(picture.type, 0.95);
    },
    { type, width, height, areas },
  );
  return Buffer.from(pictureUrl.split(",")[1], "base64");
}

/**
 * Read the size and some colours of a sent picture, without rotating it.
 *
 * @param page - The Playwright page.
 * @param file - The sent file.
 * @param points - The places to read.
 * @returns The size and the colours as red, green and blue.
 */
export async function readPicture(
  page: Page,
  file: File,
  points: [number, number][],
): Promise<{ size: [number, number]; colours: number[][] }> {
  return page.evaluate(
    async ({ bytes, points: places }) => {
      const picture = await createImageBitmap(
        new Blob([Uint8Array.from(bytes)], { type: "image/jpeg" }),
        { imageOrientation: "none" },
      );
      const canvas = document.createElement("canvas");
      canvas.width = picture.width;
      canvas.height = picture.height;
      const context = canvas.getContext("2d") as CanvasRenderingContext2D;
      context.drawImage(picture, 0, 0);
      return {
        size: [picture.width, picture.height] as [number, number],
        colours: places.map(([x, y]) => [
          ...context.getImageData(x, y, 1, 1).data.slice(0, 3),
        ]),
      };
    },
    { bytes: [...new Uint8Array(await file.arrayBuffer())], points },
  );
}

/**
 * Read the largest red, green and blue value of all pixels of a picture. So
 * a test can prove that a colour is nowhere in it.
 *
 * @param page - The Playwright page.
 * @param file - The sent file.
 * @returns The largest value of each colour.
 */
export async function readLargestColourValues(
  page: Page,
  file: File,
): Promise<number[]> {
  return page.evaluate(
    async (bytes) => {
      const picture = await createImageBitmap(
        new Blob([Uint8Array.from(bytes)], { type: "image/jpeg" }),
      );
      const canvas = document.createElement("canvas");
      canvas.width = picture.width;
      canvas.height = picture.height;
      const context = canvas.getContext("2d") as CanvasRenderingContext2D;
      context.drawImage(picture, 0, 0);
      const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
      const largestValues = [0, 0, 0];
      for (let position = 0; position < data.length; position += 4) {
        for (const colour of [0, 1, 2]) {
          largestValues[colour] = Math.max(
            largestValues[colour],
            data[position + colour],
          );
        }
      }
      return largestValues;
    },
    [...new Uint8Array(await file.arrayBuffer())],
  );
}

/**
 * Check a colour; a JPEG changes each value a little.
 *
 * @param colour - The colour of the picture.
 * @param expected - The expected colour.
 */
export function expectColour(colour: number[], expected: number[]): void {
  colour.forEach((value, index) => {
    expect(Math.abs(value - expected[index])).toBeLessThan(12);
  });
}
