import {
  createAppMarkImageResponse,
  NORMAL_ICON_MARK_SHARE,
} from "@/lib/brand/app-mark";

/**
 * App icon of 512 × 512 px for the web app manifest (UI_DESIGN §18.1).
 * It reads no request data, so Next.js builds it once at build time.
 *
 * @returns The PNG image.
 */
export function GET() {
  return createAppMarkImageResponse({
    sizeInPixels: 512,
    markShare: NORMAL_ICON_MARK_SHARE,
  });
}
