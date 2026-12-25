/**
 * Unit tests of the font files in the repository (TASKS T-460, MEMORY
 * K-114). The visual baselines were made with exactly these files, so a
 * changed file must fail here and not first as a few other pixels.
 */
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it, vi } from "vitest";

// The options of every localFont call, in the order of the calls.
const fontLoaderCalls = vi.hoisted(() => [] as FontLoaderOptions[]);

vi.mock("next/font/local", () => ({
  default: (options: FontLoaderOptions) => {
    fontLoaderCalls.push(options);
    return { variable: options.variable };
  },
}));

type FontLoaderOptions = {
  src: { path: string; weight: string; style?: string }[];
  style?: string;
  display: string;
  preload?: boolean;
  adjustFontFallback: string | false;
  fallback?: string[];
  variable?: string;
  declarations: { prop: string; value: string }[];
};

await import("@/app/fonts/font-definitions");

const fontsFolder = join(process.cwd(), "app", "fonts");

// SHA-256 of every font file, as in docs/UI_DESIGN.md §16.
const expectedFileHashes: Record<string, string> = {
  "geist/geist-cyrillic-ext.woff2":
    "b7a545bbb08256bd809f11cfe66d88da3e22d169ea4407737b1ef0ec1ed3d791",
  "geist/geist-cyrillic.woff2":
    "6129fc8571c3e0cb0a4c41f5160c974a843b055009dc4ad8858bd808e18a2d86",
  "geist/geist-vietnamese.woff2":
    "f689f638f29fff460a2d5749edb5d5c38d7bef0389f32032d871f23fc6ebb008",
  "geist/geist-latin-ext.woff2":
    "58a6b173d5ca1dec92166ea3c6cb1a84a4144556d10928ac14e8e6b40e4787bd",
  "geist/geist-latin.woff2":
    "9b6f5ff45b278c744b5f379a2c4ecbaf858a842b8eaf82ac8d21b699ca16c608",
  "geist-mono/geist-mono-cyrillic-ext.woff2":
    "e27f657e38d52887baa3b6b2f812bef93dfdd356f0810e40edd4ee284cc7e9f6",
  "geist-mono/geist-mono-cyrillic.woff2":
    "75b3bedbebc35f347c0ae3b416aa871941555357e7b0f83767eb5987875589ed",
  "geist-mono/geist-mono-symbols2.woff2":
    "d67e4a94ba498635f764ddca7d1ec4271f5642f032eb24b426764480f66f8497",
  "geist-mono/geist-mono-vietnamese.woff2":
    "16e1d48b6dd29eb240aec5db36184eb182933c082cd43de7f35af686d58087d2",
  "geist-mono/geist-mono-latin-ext.woff2":
    "745994b5cd950ec201b66526375f057d540847cccfc70f4f24f5f571d26d3923",
  "geist-mono/geist-mono-latin.woff2":
    "5f3d6ad60f29d6cb708414ec6887163d63bf197377ef5417d2483ff31ace6c3b",
  "instrument-serif/instrument-serif-italic-latin-ext.woff2":
    "a04fc7ed18a8037149ce0bfda58076709d8e0840e136ed00abbdc196b7992443",
  "instrument-serif/instrument-serif-italic-latin.woff2":
    "6ee678c33f388dd7ba59700ebea635deb98821baafd817b09891f7927177f702",
  "instrument-serif/instrument-serif-latin-ext.woff2":
    "a8c4bd7cd7073180e740d2d83a616b5cb0845579b73207eeafeae8532e70c901",
  "instrument-serif/instrument-serif-latin.woff2":
    "60c06664b5a95c7de6cc3e00d1f9034d78bd1e40b564016b241674449a067d4d",
  "noto-sans-bengali/noto-sans-bengali-bengali.woff2":
    "d8cebde0595ce46cfbf85911792fc7cb5525d8ba61e1a2f8979cb4389d40c948",
  "noto-sans-bengali/noto-sans-bengali-latin-ext.woff2":
    "85c9d29c51eac14ad63c004c90a538d5f231ffe3ee0755ea2b8c029ccf08a4ff",
  "noto-sans-bengali/noto-sans-bengali-latin.woff2":
    "58c6bc805295744df0cf1c11a2fab1f9aabc5edeabfd0cb32a5705e19967f006",
  "tiro-bangla/tiro-bangla-italic-bengali.woff2":
    "f0c28b95ce37f2ca0147dad28d0556bac42a7b615107c8033938819392c594c8",
  "tiro-bangla/tiro-bangla-italic-latin-ext.woff2":
    "f4b068e61629cd340aa6e9088204e0e573c9eac63686b4b31edf0433c19fa05f",
  "tiro-bangla/tiro-bangla-italic-latin.woff2":
    "92fe98104822bc7c54411151b984595d3bfc4715d40ce37fe9efb7f82360c8bf",
};

// The unicode range of each subset, the same for every font.
const unicodeRanges = {
  "cyrillic-ext":
    "U+460-52F, U+1C80-1C8A, U+20B4, U+2DE0-2DFF, U+A640-A69F, U+FE2E-FE2F",
  cyrillic: "U+301, U+400-45F, U+490-491, U+4B0-4B1, U+2116",
  symbols2: "U+2000-2001, U+2004-2008, U+200A, U+23B8-23BD, U+2500-259F",
  vietnamese:
    "U+102-103, U+110-111, U+128-129, U+168-169, U+1A0-1A1, U+1AF-1B0, " +
    "U+300-301, U+303-304, U+308-309, U+323, U+329, U+1EA0-1EF9, U+20AB",
  "latin-ext":
    "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+304, U+308, " +
    "U+329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, " +
    "U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
  latin:
    "U+??, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, " +
    "U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, " +
    "U+FEFF, U+FFFD",
  bengali:
    "U+951-952, U+964-965, U+980-9FE, U+1CD0, U+1CD2, U+1CD5-1CD6, U+1CD8, " +
    "U+1CE1, U+1CEA, U+1CED, U+1CF2, U+1CF5-1CF7, U+200C-200D, U+20B9, " +
    "U+25CC, U+A8F1, U+11DF0-11DF1",
};
type SubsetName = keyof typeof unicodeRanges;

// Each font of Design System v2.1 (spec.md §5.3; MEMORY D-298). The order
// of the subsets counts: where two ranges overlap, the later one wins.
const expectedFonts: {
  family: string;
  variable: string;
  fallback: string;
  subsets: SubsetName[];
  preloadedSubsets: SubsetName[];
  /** Weight and style of each file entry of one subset. */
  faces: string[];
}[] = [
  {
    family: "geist",
    variable: "--font-geist",
    fallback: "Geist Fallback",
    subsets: ["cyrillic-ext", "cyrillic", "vietnamese", "latin-ext", "latin"],
    preloadedSubsets: ["latin-ext", "latin"],
    faces: ["300 normal", "400 normal", "500 normal", "600 normal"],
  },
  {
    family: "geistMono",
    variable: "--font-geist-mono",
    fallback: "Geist Mono Fallback",
    subsets: [
      "cyrillic-ext",
      "cyrillic",
      "symbols2",
      "vietnamese",
      "latin-ext",
      "latin",
    ],
    preloadedSubsets: [],
    faces: ["400 normal", "500 normal"],
  },
  {
    family: "instrumentSerif",
    variable: "--font-instrument-serif",
    fallback: "Instrument Serif Fallback",
    subsets: ["latin-ext", "latin"],
    preloadedSubsets: ["latin-ext", "latin"],
    faces: ["400 italic", "400 normal"],
  },
  {
    family: "notoSansBengali",
    variable: "--font-noto-sans-bengali",
    fallback: "Noto Sans Bengali Fallback",
    subsets: ["bengali", "latin-ext", "latin"],
    preloadedSubsets: ["bengali"],
    faces: ["300 normal", "400 normal", "500 normal"],
  },
  {
    family: "tiroBangla",
    variable: "--font-tiro-bangla",
    fallback: "Tiro Bangla Fallback",
    subsets: ["bengali", "latin-ext", "latin"],
    preloadedSubsets: [],
    faces: ["400 italic"],
  },
];

function getDeclaration(call: FontLoaderOptions, prop: string) {
  return call.declarations.find((declaration) => declaration.prop === prop)
    ?.value;
}

/** List all files below a folder, with their paths from the folder. */
function listFilesBelow(folder: string): string[] {
  return readdirSync(folder, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name));
}

describe("font definitions", () => {
  for (const expectedFont of expectedFonts) {
    it(`test_${expectedFont.family}_has_v2_1_weights_ranges_and_preload`, () => {
      const calls = fontLoaderCalls.filter(
        (call) => getDeclaration(call, "font-family") === expectedFont.family,
      );

      expect(calls.map((call) => getDeclaration(call, "unicode-range"))).toEqual(
        expectedFont.subsets.map((subset) => unicodeRanges[subset]),
      );
      calls.forEach((call, index) => {
        const subset = expectedFont.subsets[index];
        expect(
          call.src.map(({ weight, style }) => `${weight} ${style ?? call.style}`),
        ).toEqual(expectedFont.faces);
        for (const { path } of call.src) {
          expect(path.endsWith(`-${subset}.woff2`), path).toBe(true);
        }
        expect(call.display).toBe("swap");
        expect(call.preload ?? true).toBe(
          expectedFont.preloadedSubsets.includes(subset),
        );
        // The metrics come from fallback-fonts.css, not from next/font.
        expect(call.adjustFontFallback).toBe(false);
      });

      // Exactly one call of each font has the CSS variable.
      const callsWithVariable = calls.filter((call) => call.variable);
      expect(callsWithVariable).toHaveLength(1);
      expect(callsWithVariable[0].variable).toBe(expectedFont.variable);
      expect(callsWithVariable[0].fallback).toEqual([expectedFont.fallback]);
    });
  }

  it("test_font_definitions_use_every_font_file_and_no_other", () => {
    const usedPaths = fontLoaderCalls.flatMap((call) =>
      call.src.map(({ path }) => path.replace("./", "")),
    );
    const existingPaths = listFilesBelow(fontsFolder)
      .filter((path) => path.endsWith(".woff2"))
      .map((path) => path.slice(fontsFolder.length + 1).replaceAll("\\", "/"));

    expect([...new Set(usedPaths)].sort()).toEqual(
      Object.keys(expectedFileHashes).sort(),
    );
    expect(existingPaths.sort()).toEqual(Object.keys(expectedFileHashes).sort());
  });

  it("test_font_files_are_the_files_of_the_visual_baselines", () => {
    const fileHashes = Object.fromEntries(
      Object.keys(expectedFileHashes).map((path) => [
        path,
        createHash("sha256")
          .update(readFileSync(join(fontsFolder, path)))
          .digest("hex"),
      ]),
    );

    expect(fileHashes).toEqual(expectedFileHashes);
  });

  it("test_every_font_folder_has_its_open_font_license", () => {
    const fontFolders = readdirSync(fontsFolder, { withFileTypes: true }).filter(
      (entry) => entry.isDirectory(),
    );

    expect(fontFolders).toHaveLength(expectedFonts.length);
    for (const { name } of fontFolders) {
      const licensePath = join(fontsFolder, name, "OFL.txt");
      expect(existsSync(licensePath), licensePath).toBe(true);
      expect(readFileSync(licensePath, "utf8")).toMatch(
        /^Copyright 20\d\d The .+ Project Authors[^]+SIL OPEN FONT LICENSE Version 1\.1/,
      );
    }
  });

  it("test_fallback_fonts_keep_their_metrics", () => {
    const fallbackCss = readFileSync(
      join(fontsFolder, "fallback-fonts.css"),
      "utf8",
    );
    const metrics = [...fallbackCss.matchAll(/@font-face \{([^}]*)\}/g)].map(
      ([, body]) =>
        [
          ...body.matchAll(
            /(?:font-family|src|ascent-override|descent-override|line-gap-override|size-adjust): ([^;]+);/g,
          ),
        ].map(([, value]) => value.replaceAll('"', "")),
    );

    expect(metrics).toEqual([
      ["Geist Fallback", "local(Arial)", "95.94%", "28.16%", "0%", "104.76%"],
      ["Geist Mono Fallback", "local(Arial)", "74.67%", "21.92%", "0%", "134.59%"],
      [
        "Instrument Serif Fallback",
        "local(Times New Roman)",
        "117.94%",
        "36.93%",
        "0%",
        "83.94%",
      ],
      [
        "Noto Sans Bengali Fallback",
        "local(Arial)",
        "86.24%",
        "38.37%",
        "0%",
        "106.33%",
      ],
      [
        "Tiro Bangla Fallback",
        "local(Times New Roman)",
        "67.12%",
        "21.78%",
        "29.34%",
        "112.49%",
      ],
    ]);
  });

  it("test_no_source_file_loads_a_font_from_another_origin", () => {
    const sourceFiles = ["app", "components", "features", "lib"]
      .map((folder) => join(process.cwd(), folder))
      .flatMap(listFilesBelow)
      .filter((path) => /\.(tsx?|css)$/.test(path));

    const filesWithOutsideFonts = sourceFiles.filter((path) =>
      /next\/font\/google|fonts\.googleapis\.com|fonts\.gstatic\.com/.test(
        readFileSync(path, "utf8"),
      ),
    );

    expect(sourceFiles.length).toBeGreaterThan(100);
    expect(filesWithOutsideFonts).toEqual([]);
  });
});
