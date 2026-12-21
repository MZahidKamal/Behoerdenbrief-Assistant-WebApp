import type { MetadataRoute } from "next";

import {
  BRAND_BACKGROUND_COLOUR,
  BRAND_PRIMARY_COLOUR,
} from "@/lib/brand/brand-colours";
import englishMessages from "@/messages/en.json";

/**
 * Web app manifest that makes the app installable on the home screen
 * (PRD P-01, P-02; UI_DESIGN §18.1). Next.js serves it at
 * /manifest.webmanifest and links it in the head of every page.
 * The texts are fixed English, the default UI language (MEMORY D-137):
 * the manifest does not read the language cookie, so it stays static.
 *
 * @returns The manifest.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: englishMessages.layout.appName,
    short_name: "Behördenbrief",
    description:
      "Understand official German letters in Bengali and prepare a correct German reply.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    lang: "en",
    dir: "ltr",
    theme_color: BRAND_PRIMARY_COLOUR,
    background_color: BRAND_BACKGROUND_COLOUR,
    // Chrome needs a 192 px and a 512 px icon to offer install. The
    // maskable icon keeps the mark inside the safe zone, so Android can
    // cut it to a circle or another shape.
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
