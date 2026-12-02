// @vitest-environment node
/**
 * Unit tests for the app icons (UI_DESIGN §18.1): the three manifest
 * icons, the favicon (PNG and SVG) and the Apple touch icon. The tests
 * draw each PNG and read its real size from the PNG header.
 * The image helper is wrapped in a spy that still draws the real image,
 * so the tests can also check which size and mark share each icon asks for.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

import generateAppleTouchIconImage, {
  size as appleTouchIconSize,
} from "@/app/apple-icon";
import generateFaviconImage, { size as faviconSize } from "@/app/icon";
import { GET as getIcon192Response } from "@/app/icons/icon-192.png/route";
import { GET as getIcon512Response } from "@/app/icons/icon-512.png/route";
import { GET as getMaskableIcon512Response } from "@/app/icons/icon-maskable-512.png/route";
import {
  APP_MARK_COLOUR,
  APP_MARK_PATH_DATA,
  BRAND_PRIMARY_COLOUR,
  createAppMarkImageResponse,
  MASKABLE_ICON_MARK_SHARE,
  NORMAL_ICON_MARK_SHARE,
} from "@/lib/brand/app-mark";

// Keeps the real module, but wraps the image helper in a spy that calls
// the real helper, so the images are still drawn.
vi.mock("@/lib/brand/app-mark", async (importOriginal) => {
  const realAppMarkModule = await importOriginal<typeof import("@/lib/brand/app-mark")>();
  return {
    ...realAppMarkModule,
    createAppMarkImageResponse: vi.fn(realAppMarkModule.createAppMarkImageResponse),
  };
});

// The 8 bytes every PNG file starts with.
const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

// Diameter of the maskable safe zone as part of the icon width (80 %).
const MASKABLE_SAFE_ZONE_SHARE = 0.8;

// Checks that a response is a PNG and reads its width and height from
// the IHDR chunk of the PNG header (width at byte 16, height at byte 20).
async function readPngSizeInPixels(
  imageResponse: Response,
): Promise<{ width: number; height: number }> {
  expect(imageResponse.headers.get("content-type")).toBe("image/png");
  const imageBytes = new Uint8Array(await imageResponse.arrayBuffer());
  expect(Array.from(imageBytes.subarray(0, 8))).toEqual(PNG_SIGNATURE);
  const imageBytesView = new DataView(imageBytes.buffer, imageBytes.byteOffset);
  return { width: imageBytesView.getUint32(16), height: imageBytesView.getUint32(20) };
}

beforeEach(() => {
  vi.mocked(createAppMarkImageResponse).mockClear();
});

describe("manifest icon routes", () => {
  it("test_icon_192_route_returns_png_of_192_pixels", async () => {
    // Act
    const pngSize = await readPngSizeInPixels(getIcon192Response());

    // Assert
    expect(pngSize).toEqual({ width: 192, height: 192 });
  });

  it("test_icon_512_route_returns_png_of_512_pixels", async () => {
    // Act
    const pngSize = await readPngSizeInPixels(getIcon512Response());

    // Assert
    expect(pngSize).toEqual({ width: 512, height: 512 });
  });

  it("test_maskable_icon_512_route_returns_png_of_512_pixels", async () => {
    // Act
    const pngSize = await readPngSizeInPixels(getMaskableIcon512Response());

    // Assert
    expect(pngSize).toEqual({ width: 512, height: 512 });
  });

  it("test_maskable_mark_fits_inside_safe_zone", () => {
    // Act
    const markDiagonalShare = MASKABLE_ICON_MARK_SHARE * Math.SQRT2;

    // Assert
    expect(markDiagonalShare).toBeLessThanOrEqual(MASKABLE_SAFE_ZONE_SHARE);
  });
});

describe("favicon and Apple touch icon", () => {
  it("test_favicon_png_is_32_pixels_like_its_size_export", async () => {
    // Act
    const pngSize = await readPngSizeInPixels(generateFaviconImage());

    // Assert
    expect(faviconSize).toEqual({ width: 32, height: 32 });
    expect(pngSize).toEqual(faviconSize);
  });

  it("test_apple_touch_icon_is_180_pixels_like_its_size_export", async () => {
    // Act
    const pngSize = await readPngSizeInPixels(generateAppleTouchIconImage());

    // Assert
    expect(appleTouchIconSize).toEqual({ width: 180, height: 180 });
    expect(pngSize).toEqual(appleTouchIconSize);
  });

  it("test_favicon_svg_uses_same_mark_and_colours_as_png_icons", () => {
    // Arrange
    const faviconSvg = readFileSync(path.resolve(__dirname, "../../../app/icon.svg"), "utf8");

    // Assert
    expect(faviconSvg).toContain(`fill="${BRAND_PRIMARY_COLOUR}"`);
    expect(faviconSvg).toContain(`stroke="${APP_MARK_COLOUR}"`);
    for (const pathData of APP_MARK_PATH_DATA) {
      expect(faviconSvg).toContain(`d="${pathData}"`);
    }
  });
});

describe("size and mark share of each icon", () => {
  it.each([
    { iconName: "icon_192", drawIcon: getIcon192Response, sizeInPixels: 192, markShare: NORMAL_ICON_MARK_SHARE },
    { iconName: "icon_512", drawIcon: getIcon512Response, sizeInPixels: 512, markShare: NORMAL_ICON_MARK_SHARE },
    { iconName: "maskable_icon_512", drawIcon: getMaskableIcon512Response, sizeInPixels: 512, markShare: MASKABLE_ICON_MARK_SHARE },
    { iconName: "favicon", drawIcon: generateFaviconImage, sizeInPixels: 32, markShare: 0.75 },
    { iconName: "apple_touch_icon", drawIcon: generateAppleTouchIconImage, sizeInPixels: 180, markShare: NORMAL_ICON_MARK_SHARE },
  ])(
    "test_icon_asks_for_exact_size_and_mark_share_for_$iconName",
    ({ drawIcon, sizeInPixels, markShare }) => {
      // Act
      drawIcon();

      // Assert
      expect(createAppMarkImageResponse).toHaveBeenCalledOnce();
      expect(createAppMarkImageResponse).toHaveBeenCalledWith({ sizeInPixels, markShare });
    },
  );
});
