import {
  createAppMarkImageResponse,
  NORMAL_ICON_MARK_SHARE,
} from "@/lib/brand/app-mark";

/** Size of the Apple touch icon: 180 × 180 px (UI_DESIGN §18.1). */
export const size = { width: 180, height: 180 };

/** Image type of the Apple touch icon. */
export const contentType = "image/png";

/**
 * Apple touch icon, used when the app is added to the home screen on
 * iPhone and iPad. Next.js links it in the head of every page; iOS
 * rounds the corners itself.
 *
 * @returns The PNG image.
 */
export default function generateAppleTouchIconImage() {
  return createAppMarkImageResponse({
    sizeInPixels: size.width,
    markShare: NORMAL_ICON_MARK_SHARE,
  });
}
