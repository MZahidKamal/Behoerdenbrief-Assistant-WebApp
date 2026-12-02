import {
  createAppMarkImageResponse,
  MASKABLE_ICON_MARK_SHARE,
} from "@/lib/brand/app-mark";

/**
 * Maskable app icon of 512 × 512 px for the web app manifest
 * (UI_DESIGN §18.1). The smaller mark stays inside the safe zone, so
 * Android can cut the icon to a circle or another shape. It reads no
 * request data, so Next.js builds it once at build time.
 *
 * @returns The PNG image.
 */
export function GET() {
  return createAppMarkImageResponse({
    sizeInPixels: 512,
    markShare: MASKABLE_ICON_MARK_SHARE,
  });
}
