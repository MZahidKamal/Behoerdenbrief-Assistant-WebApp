import { createAppMarkImageResponse } from "@/lib/brand/app-mark";

/** Size of the favicon PNG: 32 × 32 px (UI_DESIGN §18.1). */
export const size = { width: 32, height: 32 };

/** Image type of the favicon PNG. */
export const contentType = "image/png";

// The mark is larger than on the big icons, so it stays readable at
// 32 px; the same share as in app/icon.svg.
const FAVICON_MARK_SHARE = 0.75;

/**
 * Favicon as a 32 px PNG, for browsers that do not show SVG favicons.
 * Next.js links it in the head of every page.
 *
 * @returns The PNG image.
 */
export default function generateFaviconImage() {
  return createAppMarkImageResponse({
    sizeInPixels: size.width,
    markShare: FAVICON_MARK_SHARE,
  });
}
