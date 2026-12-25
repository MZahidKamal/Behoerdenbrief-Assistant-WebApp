/**
 * The fonts of Design System v2.1 (spec.md §5.3). The files lie in this
 * folder, so no build needs the internet (TASKS T-460, MEMORY K-114); their
 * hashes are in docs/UI_DESIGN.md §16, their licences beside them (OFL.txt).
 *
 * Every subset of a font is a file of its own with a unicode range, and the
 * browser loads a file only when a text needs it. localFont has one
 * unicode range per call, so each subset has its own call. All calls of one
 * font declare the same font-family: the name of the constant that has the
 * CSS variable, because next/font writes that name into the variable. Where
 * two ranges overlap, the later call wins, so the order counts.
 *
 * next/font needs literal values here, no shared constants, and each call
 * needs a constant. The constants of the other subsets are exported only so
 * that they do not count as unused; the call itself adds the font rules. The
 * fallback fonts with their metrics are in fallback-fonts.css.
 */
import localFont from "next/font/local";

// Geist is the Latin text font; latin-ext covers German umlauts and ß.
export const geistCyrillicExt = localFont({
  src: [
    { path: "./geist/geist-cyrillic-ext.woff2", weight: "300" },
    { path: "./geist/geist-cyrillic-ext.woff2", weight: "400" },
    { path: "./geist/geist-cyrillic-ext.woff2", weight: "500" },
    { path: "./geist/geist-cyrillic-ext.woff2", weight: "600" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geist" },
    {
      prop: "unicode-range",
      value:
        "U+460-52F, U+1C80-1C8A, U+20B4, U+2DE0-2DFF, U+A640-A69F, U+FE2E-FE2F",
    },
  ],
});

export const geistCyrillic = localFont({
  src: [
    { path: "./geist/geist-cyrillic.woff2", weight: "300" },
    { path: "./geist/geist-cyrillic.woff2", weight: "400" },
    { path: "./geist/geist-cyrillic.woff2", weight: "500" },
    { path: "./geist/geist-cyrillic.woff2", weight: "600" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geist" },
    {
      prop: "unicode-range",
      value:
        "U+301, U+400-45F, U+490-491, U+4B0-4B1, U+2116",
    },
  ],
});

export const geistVietnamese = localFont({
  src: [
    { path: "./geist/geist-vietnamese.woff2", weight: "300" },
    { path: "./geist/geist-vietnamese.woff2", weight: "400" },
    { path: "./geist/geist-vietnamese.woff2", weight: "500" },
    { path: "./geist/geist-vietnamese.woff2", weight: "600" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geist" },
    {
      prop: "unicode-range",
      value:
        "U+102-103, U+110-111, U+128-129, U+168-169, U+1A0-1A1, U+1AF-1B0, U+300-301, U+303-304, U+308-309, U+323, U+329, U+1EA0-1EF9, U+20AB",
    },
  ],
});

export const geistLatinExt = localFont({
  src: [
    { path: "./geist/geist-latin-ext.woff2", weight: "300" },
    { path: "./geist/geist-latin-ext.woff2", weight: "400" },
    { path: "./geist/geist-latin-ext.woff2", weight: "500" },
    { path: "./geist/geist-latin-ext.woff2", weight: "600" },
  ],
  style: "normal",
  display: "swap",
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geist" },
    {
      prop: "unicode-range",
      value:
        "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+304, U+308, U+329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    },
  ],
});

const geist = localFont({
  src: [
    { path: "./geist/geist-latin.woff2", weight: "300" },
    { path: "./geist/geist-latin.woff2", weight: "400" },
    { path: "./geist/geist-latin.woff2", weight: "500" },
    { path: "./geist/geist-latin.woff2", weight: "600" },
  ],
  style: "normal",
  display: "swap",
  adjustFontFallback: false,
  fallback: ["Geist Fallback"],
  variable: "--font-geist",
  declarations: [
    { prop: "font-family", value: "geist" },
    {
      prop: "unicode-range",
      value:
        "U+??, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    },
  ],
});

// Geist Mono shows numbers, codes, dates and reference numbers. Few
// texts use it, so the browser does not preload it.
export const geistMonoCyrillicExt = localFont({
  src: [
    { path: "./geist-mono/geist-mono-cyrillic-ext.woff2", weight: "400" },
    { path: "./geist-mono/geist-mono-cyrillic-ext.woff2", weight: "500" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geistMono" },
    {
      prop: "unicode-range",
      value:
        "U+460-52F, U+1C80-1C8A, U+20B4, U+2DE0-2DFF, U+A640-A69F, U+FE2E-FE2F",
    },
  ],
});

export const geistMonoCyrillic = localFont({
  src: [
    { path: "./geist-mono/geist-mono-cyrillic.woff2", weight: "400" },
    { path: "./geist-mono/geist-mono-cyrillic.woff2", weight: "500" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geistMono" },
    {
      prop: "unicode-range",
      value:
        "U+301, U+400-45F, U+490-491, U+4B0-4B1, U+2116",
    },
  ],
});

export const geistMonoSymbols2 = localFont({
  src: [
    { path: "./geist-mono/geist-mono-symbols2.woff2", weight: "400" },
    { path: "./geist-mono/geist-mono-symbols2.woff2", weight: "500" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geistMono" },
    {
      prop: "unicode-range",
      value:
        "U+2000-2001, U+2004-2008, U+200A, U+23B8-23BD, U+2500-259F",
    },
  ],
});

export const geistMonoVietnamese = localFont({
  src: [
    { path: "./geist-mono/geist-mono-vietnamese.woff2", weight: "400" },
    { path: "./geist-mono/geist-mono-vietnamese.woff2", weight: "500" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geistMono" },
    {
      prop: "unicode-range",
      value:
        "U+102-103, U+110-111, U+128-129, U+168-169, U+1A0-1A1, U+1AF-1B0, U+300-301, U+303-304, U+308-309, U+323, U+329, U+1EA0-1EF9, U+20AB",
    },
  ],
});

export const geistMonoLatinExt = localFont({
  src: [
    { path: "./geist-mono/geist-mono-latin-ext.woff2", weight: "400" },
    { path: "./geist-mono/geist-mono-latin-ext.woff2", weight: "500" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "geistMono" },
    {
      prop: "unicode-range",
      value:
        "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+304, U+308, U+329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    },
  ],
});

const geistMono = localFont({
  src: [
    { path: "./geist-mono/geist-mono-latin.woff2", weight: "400" },
    { path: "./geist-mono/geist-mono-latin.woff2", weight: "500" },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  fallback: ["Geist Mono Fallback"],
  variable: "--font-geist-mono",
  declarations: [
    { prop: "font-family", value: "geistMono" },
    {
      prop: "unicode-range",
      value:
        "U+??, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    },
  ],
});

// Instrument Serif is the font of the English titles, with an italic
// accent word.
export const instrumentSerifLatinExt = localFont({
  src: [
    {
      path: "./instrument-serif/instrument-serif-italic-latin-ext.woff2",
      weight: "400",
      style: "italic",
    },
    {
      path: "./instrument-serif/instrument-serif-latin-ext.woff2",
      weight: "400",
      style: "normal",
    },
  ],
  display: "swap",
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "instrumentSerif" },
    {
      prop: "unicode-range",
      value:
        "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+304, U+308, U+329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    },
  ],
});

const instrumentSerif = localFont({
  src: [
    {
      path: "./instrument-serif/instrument-serif-italic-latin.woff2",
      weight: "400",
      style: "italic",
    },
    {
      path: "./instrument-serif/instrument-serif-latin.woff2",
      weight: "400",
      style: "normal",
    },
  ],
  display: "swap",
  adjustFontFallback: false,
  fallback: ["Instrument Serif Fallback"],
  variable: "--font-instrument-serif",
  declarations: [
    { prop: "font-family", value: "instrumentSerif" },
    {
      prop: "unicode-range",
      value:
        "U+??, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    },
  ],
});

// Noto Sans Bengali covers all Bengali text, the titles included.
const notoSansBengali = localFont({
  src: [
    {
      path: "./noto-sans-bengali/noto-sans-bengali-bengali.woff2",
      weight: "300",
    },
    {
      path: "./noto-sans-bengali/noto-sans-bengali-bengali.woff2",
      weight: "400",
    },
    {
      path: "./noto-sans-bengali/noto-sans-bengali-bengali.woff2",
      weight: "500",
    },
  ],
  style: "normal",
  display: "swap",
  adjustFontFallback: false,
  fallback: ["Noto Sans Bengali Fallback"],
  variable: "--font-noto-sans-bengali",
  declarations: [
    { prop: "font-family", value: "notoSansBengali" },
    { prop: "font-stretch", value: "100%" },
    {
      prop: "unicode-range",
      value:
        "U+951-952, U+964-965, U+980-9FE, U+1CD0, U+1CD2, U+1CD5-1CD6, U+1CD8, U+1CE1, U+1CEA, U+1CED, U+1CF2, U+1CF5-1CF7, U+200C-200D, U+20B9, U+25CC, U+A8F1, U+11DF0-11DF1",
    },
  ],
});

export const notoSansBengaliLatinExt = localFont({
  src: [
    {
      path: "./noto-sans-bengali/noto-sans-bengali-latin-ext.woff2",
      weight: "300",
    },
    {
      path: "./noto-sans-bengali/noto-sans-bengali-latin-ext.woff2",
      weight: "400",
    },
    {
      path: "./noto-sans-bengali/noto-sans-bengali-latin-ext.woff2",
      weight: "500",
    },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "notoSansBengali" },
    { prop: "font-stretch", value: "100%" },
    {
      prop: "unicode-range",
      value:
        "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+304, U+308, U+329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    },
  ],
});

export const notoSansBengaliLatin = localFont({
  src: [
    {
      path: "./noto-sans-bengali/noto-sans-bengali-latin.woff2",
      weight: "300",
    },
    {
      path: "./noto-sans-bengali/noto-sans-bengali-latin.woff2",
      weight: "400",
    },
    {
      path: "./noto-sans-bengali/noto-sans-bengali-latin.woff2",
      weight: "500",
    },
  ],
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "notoSansBengali" },
    { prop: "font-stretch", value: "100%" },
    {
      prop: "unicode-range",
      value:
        "U+??, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    },
  ],
});

// Tiro Bangla Italic is only for the accent word of a Bengali title. Few
// texts use it, so the browser does not preload it.
const tiroBangla = localFont({
  src: [
    { path: "./tiro-bangla/tiro-bangla-italic-bengali.woff2", weight: "400" },
  ],
  style: "italic",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  fallback: ["Tiro Bangla Fallback"],
  variable: "--font-tiro-bangla",
  declarations: [
    { prop: "font-family", value: "tiroBangla" },
    {
      prop: "unicode-range",
      value:
        "U+951-952, U+964-965, U+980-9FE, U+1CD0, U+1CD2, U+1CD5-1CD6, U+1CD8, U+1CE1, U+1CEA, U+1CED, U+1CF2, U+1CF5-1CF7, U+200C-200D, U+20B9, U+25CC, U+A8F1, U+11DF0-11DF1",
    },
  ],
});

export const tiroBanglaLatinExt = localFont({
  src: [
    { path: "./tiro-bangla/tiro-bangla-italic-latin-ext.woff2", weight: "400" },
  ],
  style: "italic",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "tiroBangla" },
    {
      prop: "unicode-range",
      value:
        "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+304, U+308, U+329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    },
  ],
});

export const tiroBanglaLatin = localFont({
  src: [
    { path: "./tiro-bangla/tiro-bangla-italic-latin.woff2", weight: "400" },
  ],
  style: "italic",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    { prop: "font-family", value: "tiroBangla" },
    {
      prop: "unicode-range",
      value:
        "U+??, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    },
  ],
});

// The CSS variable class of every font; app/globals.css reads the
// variables in its font stacks.
export const fontVariableClassNames = [
  geist,
  geistMono,
  instrumentSerif,
  notoSansBengali,
  tiroBangla,
]
  .map((font) => font.variable)
  .join(" ");
