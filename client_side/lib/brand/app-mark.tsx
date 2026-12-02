import { ImageResponse } from "next/og";

/**
 * Main brand colour: the `primary` token of UI_DESIGN §3.2, the same
 * value as `--primary` in app/globals.css. Background of every app icon
 * and the manifest theme colour (UI_DESIGN §18.1).
 */
export const BRAND_PRIMARY_COLOUR = "#1D4ED8";

/**
 * Page background colour: the `background` token of UI_DESIGN §3.2, the
 * same value as `--background` in app/globals.css. The manifest
 * background colour, shown on the splash screen (UI_DESIGN §18.1).
 */
export const BRAND_BACKGROUND_COLOUR = "#F8FAFF";

/** Colour of the mark itself: white on the brand colour (UI_DESIGN §18.1). */
export const APP_MARK_COLOUR = "#FFFFFF";

/**
 * Drawing of the temporary app mark, a letter with a check mark
 * (UI_DESIGN §18.1), until name and logo are decided (UI_DESIGN §19
 * UI-O2). These are the paths of the lucide icon "mail-check" (ISC
 * licence) on a 24 × 24 grid, drawn as round lines 2 units wide.
 */
export const APP_MARK_PATH_DATA = [
  "M22 13V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v12c0 1.1.9 2 2 2h8",
  "m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7",
  "m16 19 2 2 4-4",
] as const;

/** Part of the icon width that the mark takes on a normal ("any") icon. */
export const NORMAL_ICON_MARK_SHARE = 0.6;

/**
 * Part of the icon width that the mark takes on a maskable icon. The
 * mark must stay inside the safe zone, a centred circle with 80 % of the
 * icon width. A square of 50 % has a diagonal of about 71 %, so it fits.
 */
export const MASKABLE_ICON_MARK_SHARE = 0.5;

type AppMarkImageOptions = {
  sizeInPixels: number;
  markShare: number;
};

/**
 * Draws the app mark as a square PNG: the white mark in the centre of a
 * full square in the brand colour. The phone or browser rounds the
 * corners itself.
 *
 * @param options - Size of the image and of the mark.
 * @param options.sizeInPixels - Width and height of the image in pixels.
 * @param options.markShare - Part of the image width that the mark takes (0–1).
 * @returns The PNG image as a response.
 */
export function createAppMarkImageResponse({
  sizeInPixels,
  markShare,
}: AppMarkImageOptions): ImageResponse {
  const markSizeInPixels = Math.round(sizeInPixels * markShare);

  // ImageResponse supports only flexbox layout; the outer div fills the
  // image with the brand colour and centres the mark.
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: BRAND_PRIMARY_COLOUR,
        }}
      >
        <svg
          width={markSizeInPixels}
          height={markSizeInPixels}
          viewBox="0 0 24 24"
          fill="none"
          stroke={APP_MARK_COLOUR}
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          {APP_MARK_PATH_DATA.map((pathData) => (
            <path key={pathData} d={pathData} />
          ))}
        </svg>
      </div>
    ),
    { width: sizeInPixels, height: sizeInPixels },
  );
}
