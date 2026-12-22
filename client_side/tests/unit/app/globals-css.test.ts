/**
 * Unit tests for rules in app/globals.css that a component test cannot
 * see, because the tests do not load the CSS.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { calculateContrastRatio } from "@/tests/support/colour-contrast";

// Folder of the client app, so the test can read app/globals.css.
const clientSideFolder = path.resolve(__dirname, "../../..");

// The rule that hides the password buttons of Microsoft Edge.
const edgePasswordButtonRulePattern =
  /input\[type="password"\]::-ms-reveal,\s*input\[type="password"\]::-ms-clear\s*\{\s*display:\s*none;\s*\}/;

// The blocks of app/globals.css that hold the design tokens.
const lightThemeBlockPattern = /^:root,\s*\.light \{([^}]*)\}/m;
const darkThemeBlockPattern = /^\.dark \{([^}]*)\}/m;
const rootBlockPattern = /^:root \{([^}]*)\}/m;
const desktopRootBlockPattern = /@media \(min-width: 48rem\) \{\s*:root \{([^}]*)\}/;
const themeBlockPattern = /^@theme \{([^}]*)\}/m;
const themeInlineBlockPattern = /^@theme inline \{([^}]*)\}/m;
const bengaliRootBlockPattern = /^:root:lang\(bn\) \{([^}]*)\}/m;
const bengaliDesktopRootBlockPattern =
  /@media \(min-width: 48rem\) \{\s*:root:lang\(bn\) \{([^}]*)\}/;

// Type values of Design System v2.1 (spec.md §5.3) as [size, line height]
// in px, phone first; from 768px only display, h1 and h2 change. The
// Bengali values below 1.6 in spec.md are raised to the next whole pixel
// at or above 1.6 (MEMORY D-297 Q3).
const expectedEnglishPhoneType: Record<string, number[]> = {
  display: [40, 44],
  h1: [32, 36],
  h2: [22, 26],
  h3: [16, 22],
  lead: [16, 24],
  body: [14, 20],
  small: [13, 18],
  caption: [12, 16],
  button: [15, 20],
  eyebrow: [11, 16],
};
const expectedEnglishDesktopType: Record<string, number[]> = {
  display: [60, 63],
  h1: [40, 44],
  h2: [26, 30],
};
const expectedBengaliPhoneType: Record<string, number[]> = {
  display: [32, 52],
  h1: [26, 42],
  h2: [20, 32],
  h3: [16, 26],
  lead: [16, 26],
  body: [14, 23],
  small: [13, 21],
  caption: [12, 20],
  button: [15, 24],
  eyebrow: [12, 20],
};
const expectedBengaliDesktopType: Record<string, number[]> = {
  display: [46, 74],
  h1: [32, 52],
  h2: [22, 36],
};

// A colour value written as "#RRGGBB".
const hexColourPattern = /^#[0-9A-Fa-f]{6}$/;

// Light colour tokens of Design System v2.1 (docs/design/design-system/v2.1/spec.md §5.1, §5.6).
const expectedLightColourTokens: Record<string, string> = {
  "--background": "#F5F6FA",
  "--foreground": "#0B1220",
  "--card": "#FFFFFF",
  "--card-foreground": "#0B1220",
  "--card-glass": "rgb(255 255 255 / 0.75)",
  "--glass": "rgb(255 255 255 / 0.72)",
  "--popover": "#FFFFFF",
  "--popover-foreground": "#0B1220",
  "--primary": "#4338CA",
  "--primary-foreground": "#FFFFFF",
  "--primary-highlight": "#3730A3",
  "--primary-hover": "#3730A3",
  "--primary-pressed": "#312E81",
  "--secondary": "#DCDBF3",
  "--secondary-strong": "#CECCEF",
  "--secondary-pressed": "#C0BDEC",
  "--secondary-foreground": "#312E81",
  "--muted": "#ECEEF5",
  "--muted-foreground": "#4A5368",
  "--subtle-foreground": "#5B6478",
  "--accent": "#E7E8ED",
  "--accent-foreground": "#0B1220",
  "--accent-text": "#4338CA",
  "--border": "rgb(11 18 32 / 0.08)",
  "--border-strong": "rgb(11 18 32 / 0.14)",
  "--input": "#737B90",
  "--input-background": "#FFFFFF",
  "--ring": "#4338CA",
  "--destructive": "#B42318",
  "--destructive-hover": "#912018",
  "--destructive-pressed": "#7A1A12",
  "--danger-background": "#EEE1E3",
  "--deadline": "#92400E",
  "--deadline-background": "#EBE4E2",
  "--success": "#067647",
  "--success-background": "#DDE9E8",
  "--info": "#3730A3",
  "--info-background": "#E2E2F1",
  "--disabled-foreground": "#8A92A6",
  "--focus-halo": "#CECCEF",
  // Brand tokens of logo v1.0 (logo spec.md §5).
  "--brand-indigo": "#4338CA",
  "--brand-sky": "#0284C7",
  "--brand-amber": "#B45309",
};

// Dark colour tokens of Design System v2.1 (spec.md §5.1, §5.6).
const expectedDarkColourTokens: Record<string, string> = {
  "--background": "#0E1530",
  "--foreground": "#ECEEF6",
  "--card": "#121A36",
  "--card-foreground": "#ECEEF6",
  "--card-glass": "rgb(255 255 255 / 0.04)",
  "--glass": "rgb(18 26 54 / 0.66)",
  "--popover": "#141C3A",
  "--popover-foreground": "#ECEEF6",
  "--primary": "#8E95FF",
  "--primary-foreground": "#0E1530",
  "--primary-highlight": "#B9BDFF",
  "--primary-hover": "#A5ABFF",
  "--primary-pressed": "#7C84F5",
  "--secondary": "#20274D",
  "--secondary-strong": "#2A315E",
  "--secondary-pressed": "#343B6E",
  "--secondary-foreground": "#E2E4FF",
  "--muted": "#131B3A",
  "--muted-foreground": "#A7AEC4",
  "--subtle-foreground": "#8A93AD",
  "--accent": "#242B44",
  "--accent-foreground": "#ECEEF6",
  "--accent-text": "#A5B4FC",
  "--border": "rgb(255 255 255 / 0.08)",
  "--border-strong": "rgb(255 255 255 / 0.14)",
  "--input": "#6B7598",
  "--input-background": "rgb(255 255 255 / 0.04)",
  "--ring": "#A5B4FC",
  "--destructive": "#FF8A80",
  "--destructive-hover": "#FFA39B",
  "--destructive-pressed": "#FFB8B2",
  "--danger-background": "#262138",
  "--deadline": "#F5B94A",
  "--deadline-background": "#252533",
  "--success": "#5BD08A",
  "--success-background": "#162839",
  "--info": "#AAB4FF",
  "--info-background": "#1E2545",
  "--disabled-foreground": "#5C6584",
  "--focus-halo": "#2F385D",
  // Brand tokens of logo v1.0 (logo spec.md §5).
  "--brand-indigo": "#8E95FF",
  "--brand-sky": "#38BDF8",
  "--brand-amber": "#F5B94A",
};

// Tokens of Design System v1.1 that v2.1 retires (spec.md §5.6).
const retiredTokenNames = ["--midnight", "--midnight-foreground", "--midnight-muted", "--glow"];

// The two theme blocks as [theme name, block pattern], for the tests that
// run once per theme; "%s" in a test name takes the theme name.
const themeColourBlocks: [string, RegExp][] = [
  ["light", lightThemeBlockPattern],
  ["dark", darkThemeBlockPattern],
];

// Text pairs (4.5:1) and UI parts (3:1) of spec.md §5.1 and §5.6, WCAG 2.2 AA.
const colourPairs = [
  { foreground: "--foreground", background: "--background", minimumRatio: 4.5 },
  { foreground: "--foreground", background: "--card", minimumRatio: 4.5 },
  { foreground: "--primary-foreground", background: "--primary", minimumRatio: 4.5 },
  { foreground: "--primary", background: "--card", minimumRatio: 4.5 },
  { foreground: "--primary", background: "--background", minimumRatio: 4.5 },
  { foreground: "--primary-foreground", background: "--primary-hover", minimumRatio: 4.5 },
  { foreground: "--primary-foreground", background: "--primary-pressed", minimumRatio: 4.5 },
  { foreground: "--secondary-foreground", background: "--secondary", minimumRatio: 4.5 },
  { foreground: "--secondary-foreground", background: "--secondary-strong", minimumRatio: 4.5 },
  { foreground: "--foreground", background: "--secondary-strong", minimumRatio: 4.5 },
  { foreground: "--secondary-foreground", background: "--secondary-pressed", minimumRatio: 4.5 },
  { foreground: "--secondary-foreground", background: "--card", minimumRatio: 4.5 },
  { foreground: "--accent-foreground", background: "--accent", minimumRatio: 4.5 },
  { foreground: "--foreground", background: "--accent", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--muted", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--card", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--background", minimumRatio: 4.5 },
  { foreground: "--info", background: "--info-background", minimumRatio: 4.5 },
  { foreground: "--primary-foreground", background: "--destructive", minimumRatio: 4.5 },
  { foreground: "--destructive", background: "--danger-background", minimumRatio: 4.5 },
  { foreground: "--primary-foreground", background: "--destructive-hover", minimumRatio: 4.5 },
  { foreground: "--primary-foreground", background: "--destructive-pressed", minimumRatio: 4.5 },
  { foreground: "--deadline", background: "--deadline-background", minimumRatio: 4.5 },
  { foreground: "--deadline", background: "--card", minimumRatio: 4.5 },
  { foreground: "--success", background: "--success-background", minimumRatio: 4.5 },
  { foreground: "--success", background: "--card", minimumRatio: 4.5 },
  { foreground: "--info", background: "--card", minimumRatio: 4.5 },
  { foreground: "--subtle-foreground", background: "--background", minimumRatio: 4.5 },
  { foreground: "--subtle-foreground", background: "--card", minimumRatio: 4.5 },
  { foreground: "--subtle-foreground", background: "--popover", minimumRatio: 4.5 },
  { foreground: "--accent-text", background: "--background", minimumRatio: 4.5 },
  { foreground: "--accent-text", background: "--card", minimumRatio: 4.5 },
  { foreground: "--popover-foreground", background: "--popover", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--popover", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--danger-background", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--deadline-background", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--success-background", minimumRatio: 4.5 },
  { foreground: "--muted-foreground", background: "--info-background", minimumRatio: 4.5 },
  { foreground: "--input", background: "--card", minimumRatio: 3 },
  { foreground: "--input", background: "--background", minimumRatio: 3 },
  { foreground: "--ring", background: "--background", minimumRatio: 3 },
  { foreground: "--ring", background: "--card", minimumRatio: 3 },
];

// Reads the declarations of the first block that the pattern finds,
// without comments, as a map from property name to value.
function readBlockDeclarations(blockPattern: RegExp): Record<string, string> {
  const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");
  const blockBody = (globalsCss.match(blockPattern)?.[1] ?? "").replace(/\/\*[\s\S]*?\*\//g, "");
  const declarations: Record<string, string> = {};
  for (const declarationMatch of blockBody.matchAll(/(--[\w-]+):\s*([^;]+);/g)) {
    declarations[declarationMatch[1]] = declarationMatch[2].trim();
  }
  return declarations;
}

// Keeps only the declarations whose name starts with the prefix.
function filterDeclarationsByPrefix(
  declarations: Record<string, string>,
  prefix: string,
): Record<string, string> {
  return Object.fromEntries(
    Object.entries(declarations).filter(([propertyName]) => propertyName.startsWith(prefix)),
  );
}

// Reads the size and line height of every type token of one block in px
// (1rem = 16px), as a map from token name to [size, line height].
function readTypeValuesInPixels(blockPattern: RegExp): Record<string, number[]> {
  const declarations = readBlockDeclarations(blockPattern);
  const convertRemToPixels = (remValue: string | undefined) =>
    Number.parseFloat(remValue ?? "") * 16;
  return Object.fromEntries(
    Object.keys(declarations)
      .filter((propertyName) => /^--type-.+-size$/.test(propertyName))
      .map((propertyName) => {
        const tokenName = propertyName.slice("--type-".length, -"-size".length);
        return [
          tokenName,
          [
            convertRemToPixels(declarations[propertyName]),
            convertRemToPixels(declarations[`--type-${tokenName}-line-height`]),
          ],
        ];
      }),
  );
}

// Reads the colour tokens of one theme block; both theme blocks also
// hold their shadows, which are not colours.
function readThemeColourTokens(blockPattern: RegExp): Record<string, string> {
  return Object.fromEntries(
    Object.entries(readBlockDeclarations(blockPattern)).filter(
      ([propertyName]) =>
        !propertyName.startsWith("--theme-shadow-") &&
        !auroraTokenNames.includes(propertyName),
    ),
  );
}

// The tokens of the aurora field (site-header v2.2 spec.md §6). Only the
// utility aurora-field reads them, so they have no Tailwind class.
const auroraTokenNames = ["--aurora-opacity", "--dot-grid"];

describe("globals.css", () => {
  it("test_globals_css_hides_edge_password_reveal_and_clear", () => {
    // Arrange
    const globalsCss = readFileSync(
      path.join(clientSideFolder, "app/globals.css"),
      "utf8",
    );

    // Act
    const edgeRuleMatch = globalsCss.match(edgePasswordButtonRulePattern);

    // Assert: our own show and hide button is the only one (UI_DESIGN §11).
    expect(edgeRuleMatch).not.toBeNull();
  });

  it("test_globals_css_light_colour_tokens_match_design_system_v2_1", () => {
    // Act
    const colourTokens = readThemeColourTokens(lightThemeBlockPattern);

    // Assert: every light colour of spec.md §5.1 and §5.6, and no other colour.
    expect(colourTokens).toEqual(expectedLightColourTokens);
  });

  it("test_globals_css_dark_colour_tokens_match_design_system_v2_1", () => {
    // Act
    const colourTokens = readThemeColourTokens(darkThemeBlockPattern);

    // Assert: every dark colour of spec.md §5.1 and §5.6, and no other colour.
    expect(colourTokens).toEqual(expectedDarkColourTokens);
  });

  it("test_globals_css_aurora_tokens_match_site_header_v2_2", () => {
    // Act
    const [lightAuroraTokens, darkAuroraTokens] = [
      lightThemeBlockPattern,
      darkThemeBlockPattern,
    ].map((blockPattern) => {
      const declarations = readBlockDeclarations(blockPattern);
      return auroraTokenNames.map((tokenName) => declarations[tokenName]);
    });

    // Assert: spec.md §6, light then dark.
    expect(lightAuroraTokens).toEqual(["0.55", "rgb(11 18 32 / 0.08)"]);
    expect(darkAuroraTokens).toEqual(["1", "rgb(255 255 255 / 0.10)"]);
  });

  it("test_globals_css_links_every_colour_token_to_a_tailwind_colour", () => {
    // Arrange
    const themeInlineDeclarations = readBlockDeclarations(themeInlineBlockPattern);

    // Act
    const unlinkedTokenNames = Object.keys(expectedLightColourTokens).filter(
      (tokenName) =>
        themeInlineDeclarations[`--color-${tokenName.slice(2)}`] !== `var(${tokenName})`,
    );

    // Assert: every colour has Tailwind classes, for example bg-accent-text.
    expect(unlinkedTokenNames).toEqual([]);
  });

  it("test_globals_css_has_no_retired_v1_1_tokens", () => {
    // Arrange
    const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");

    // Act
    const foundRetiredTokenNames = retiredTokenNames.filter((tokenName) =>
      new RegExp(`${tokenName}[:)]`).test(globalsCss),
    );

    // Assert: spec.md §5.6 retires them; their uses take the replacements.
    expect(foundRetiredTokenNames).toEqual([]);
  });

  it("test_globals_css_radius_tokens_match_design_system_v2_1", () => {
    // Act
    const radiusTokens = filterDeclarationsByPrefix(
      readBlockDeclarations(themeBlockPattern),
      "--radius-",
    );

    // Assert: spec.md §5.4 and §5.6, in the plain @theme block (rounded-card).
    expect(radiusTokens).toEqual({
      "--radius-checkbox": "6px",
      "--radius-button": "10px",
      "--radius-input": "10px",
      "--radius-menu-item": "8px",
      "--radius-chip": "8px",
      "--radius-alert": "10px",
      "--radius-card": "14px",
      "--radius-pill": "9999px",
    });
  });

  it("test_globals_css_shadow_tokens_match_design_system_v2_1", () => {
    // Act
    const shadowTokens = {
      light: filterDeclarationsByPrefix(
        readBlockDeclarations(lightThemeBlockPattern),
        "--theme-shadow-",
      ),
      dark: filterDeclarationsByPrefix(
        readBlockDeclarations(darkThemeBlockPattern),
        "--theme-shadow-",
      ),
      linked: filterDeclarationsByPrefix(
        readBlockDeclarations(themeInlineBlockPattern),
        "--shadow-",
      ),
      plainTheme: filterDeclarationsByPrefix(
        readBlockDeclarations(themeBlockPattern),
        "--shadow-",
      ),
    };

    // Assert: spec.md §5.6; each theme block holds its shadows, and
    // shadow-menu and shadow-float read them, so they follow the theme.
    expect(shadowTokens).toEqual({
      light: {
        "--theme-shadow-menu": "0 16px 40px -16px rgb(11 18 32 / 0.25)",
        "--theme-shadow-float": "0 30px 80px -30px rgb(11 18 32 / 0.35)",
      },
      dark: {
        "--theme-shadow-menu": "0 16px 40px -16px rgb(0 0 0 / 0.55)",
        "--theme-shadow-float": "0 30px 80px -30px rgb(0 0 0 / 0.55)",
      },
      linked: {
        "--shadow-menu": "var(--theme-shadow-menu)",
        "--shadow-float": "var(--theme-shadow-float)",
      },
      plainTheme: {},
    });
  });

  it("test_globals_css_motion_tokens_match_design_system_v2_1", () => {
    // Arrange
    const rootDeclarations = readBlockDeclarations(rootBlockPattern);
    const themeDeclarations = readBlockDeclarations(themeBlockPattern);

    // Act
    const motionTokens = {
      ...filterDeclarationsByPrefix(rootDeclarations, "--duration-"),
      "--motion-distance": rootDeclarations["--motion-distance"],
      ...filterDeclarationsByPrefix(themeDeclarations, "--ease-"),
    };

    // Assert: spec.md §5.6; the easings are Tailwind classes (ease-enter).
    expect(motionTokens).toEqual({
      "--duration-fast": "150ms",
      "--duration-base": "200ms",
      "--duration-slow": "300ms",
      "--motion-distance": "8px",
      "--ease-enter": "cubic-bezier(0.2, 0.7, 0.2, 1)",
      "--ease-exit": "cubic-bezier(0.4, 0, 1, 1)",
    });
  });

  it("test_globals_css_skeleton_shimmer_matches_design_system_v2_1", () => {
    // Arrange
    const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");
    const themeDeclarations = readBlockDeclarations(themeBlockPattern);

    // Act
    const shimmerKeyframesMatch = globalsCss.match(
      /@keyframes shimmer \{\s*to \{\s*background-position: -200% 0;\s*\}\s*\}/,
    );

    // Assert: design.html `.skel`, the band moves once in 1.4s, linear.
    expect(themeDeclarations["--animate-shimmer"]).toBe("shimmer 1.4s linear infinite");
    expect(shimmerKeyframesMatch).not.toBeNull();
  });

  it("test_globals_css_glass_hairline_matches_design_html", () => {
    // Arrange
    const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");

    // Act
    const glassHairlineStart = globalsCss.indexOf("@utility glass-hairline {");
    const glassHairlineRule = globalsCss.slice(glassHairlineStart);

    // Assert: design.html `.ghair`, a 1px gradient ring (indigo, clear,
    // amber) cut out of the inside, one gradient for each theme.
    expect(glassHairlineStart).toBeGreaterThan(-1);
    for (const expectedDeclaration of [
      "padding: 1px;",
      "border-radius: inherit;",
      "pointer-events: none;",
      "mask-composite: exclude;",
      "background: linear-gradient(140deg, rgb(67 56 202 / 0.45), " +
        "rgb(11 18 32 / 0.06) 35%, rgb(11 18 32 / 0.05) 65%, " +
        "rgb(146 64 14 / 0.35));",
      "background: linear-gradient(140deg, rgb(165 180 252 / 0.55), " +
        "rgb(255 255 255 / 0.06) 35%, rgb(255 255 255 / 0.04) 65%, " +
        "rgb(245 185 74 / 0.45));",
    ]) {
      expect(glassHairlineRule).toContain(expectedDeclaration);
    }
  });

  it("test_globals_css_accent_word_matches_design_html", () => {
    // Arrange
    const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");

    // Act: the rule up to its closing brace.
    const accentWordStart = globalsCss.indexOf("@utility accent-word {");
    const accentWordRule = globalsCss.slice(
      accentWordStart,
      globalsCss.indexOf("\n}\n", accentWordStart),
    );

    // Assert: S-03 v2.1 design.html `accent-word`, italic gradient text.
    expect(accentWordStart).toBeGreaterThan(-1);
    for (const expectedDeclaration of [
      "font-style: italic;",
      "padding-right: 0.06em;",
      "line-height: 1;",
      "background: linear-gradient(100deg, var(--accent-text), var(--deadline) 140%);",
      "background-clip: text;",
      "color: transparent;",
    ]) {
      expect(accentWordRule).toContain(expectedDeclaration);
    }
  });

  it("test_globals_css_button_sweep_runs_once_and_stops_with_reduce_motion", () => {
    // Arrange
    const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");

    // Act: the rule up to its closing brace.
    const buttonSweepStart = globalsCss.indexOf("@utility btn-sweep {");
    const buttonSweepRule = globalsCss.slice(
      buttonSweepStart,
      globalsCss.indexOf("\n}\n", buttonSweepStart),
    );

    // Assert: one sweep of 3.5s, so it ends before 5s (DESIGN_HANDOFF §5),
    // and none on a disabled button or with reduce motion.
    expect(buttonSweepStart).toBeGreaterThan(-1);
    expect(buttonSweepRule).toContain(
      "animation: button-sweep 3.5s var(--ease-enter) 1;",
    );
    expect(buttonSweepRule).toMatch(
      /&:is\(:disabled, \[data-disabled\]\)::after \{\s*animation: none;/,
    );
    expect(buttonSweepRule).toMatch(
      /@media \(prefers-reduced-motion: reduce\) \{\s*&::after \{\s*animation: none;/,
    );
    expect(globalsCss).toMatch(
      /@keyframes button-sweep \{\s*60%,\s*100% \{\s*transform: translateX\(100%\);/,
    );
  });

  it("test_globals_css_english_type_values_match_spec_on_phone", () => {
    // Arrange
    const rootDeclarations = readBlockDeclarations(rootBlockPattern);

    // Act
    const typeValues = readTypeValuesInPixels(rootBlockPattern);
    const titleAndWeightValues = {
      titleFamily: rootDeclarations["--type-title-family"],
      titleWeight: rootDeclarations["--type-title-weight"],
      titleLetterSpacing: rootDeclarations["--type-title-letter-spacing"],
      headingThreeWeight: rootDeclarations["--type-h3-weight"],
      captionWeight: rootDeclarations["--type-caption-weight"],
      eyebrowLetterSpacing: rootDeclarations["--type-eyebrow-letter-spacing"],
      eyebrowTransform: rootDeclarations["--type-eyebrow-transform"],
    };

    // Assert: spec.md §5.3, English, phone.
    expect(typeValues).toEqual(expectedEnglishPhoneType);
    expect(titleAndWeightValues).toEqual({
      titleFamily:
        "var(--font-instrument-serif), var(--font-noto-sans-bengali), serif",
      titleWeight: "400",
      titleLetterSpacing: "-0.02em",
      headingThreeWeight: "500",
      captionWeight: "400",
      eyebrowLetterSpacing: "0.12em",
      eyebrowTransform: "uppercase",
    });
  });

  it("test_globals_css_english_type_values_match_spec_from_768_px", () => {
    // Act
    const typeValues = readTypeValuesInPixels(desktopRootBlockPattern);

    // Assert: spec.md §5.3, English, from 768px.
    expect(typeValues).toEqual(expectedEnglishDesktopType);
  });

  it("test_globals_css_bengali_type_values_match_spec_on_phone", () => {
    // Arrange
    const bengaliDeclarations = readBlockDeclarations(bengaliRootBlockPattern);

    // Act
    const typeValues = readTypeValuesInPixels(bengaliRootBlockPattern);
    const titleAndWeightValues = {
      titleFamily: bengaliDeclarations["--type-title-family"],
      titleWeight: bengaliDeclarations["--type-title-weight"],
      titleLetterSpacing: bengaliDeclarations["--type-title-letter-spacing"],
      headingThreeWeight: bengaliDeclarations["--type-h3-weight"],
      captionWeight: bengaliDeclarations["--type-caption-weight"],
      eyebrowLetterSpacing: bengaliDeclarations["--type-eyebrow-letter-spacing"],
      eyebrowTransform: bengaliDeclarations["--type-eyebrow-transform"],
    };

    // Assert: spec.md §5.3, Bengali, phone; Noto Sans Bengali titles with
    // normal letter spacing and no uppercase eyebrow (MEMORY D-298).
    expect(typeValues).toEqual(expectedBengaliPhoneType);
    expect(titleAndWeightValues).toEqual({
      titleFamily:
        "var(--font-geist), var(--font-noto-sans-bengali), system-ui, sans-serif",
      titleWeight: "300",
      titleLetterSpacing: "normal",
      headingThreeWeight: "400",
      captionWeight: "300",
      eyebrowLetterSpacing: "normal",
      eyebrowTransform: "none",
    });
  });

  it("test_globals_css_bengali_type_values_match_spec_from_768_px", () => {
    // Act
    const typeValues = readTypeValuesInPixels(bengaliDesktopRootBlockPattern);

    // Assert: spec.md §5.3, Bengali, from 768px.
    expect(typeValues).toEqual(expectedBengaliDesktopType);
  });

  it("test_globals_css_bengali_line_heights_are_at_least_1_6", () => {
    // Arrange
    const bengaliTypeValuesByWidth = {
      phone: readTypeValuesInPixels(bengaliRootBlockPattern),
      fromTablet: readTypeValuesInPixels(bengaliDesktopRootBlockPattern),
    };

    // Act: every token whose line height is not at least 1.6 times its
    // size; a missing value counts as too tight.
    const tooTightTokens = Object.entries(bengaliTypeValuesByWidth).flatMap(
      ([widthName, typeValues]) =>
        Object.entries(typeValues)
          .filter(([, [size, lineHeight]]) => !(lineHeight / size >= 1.6))
          .map(([tokenName]) => `${widthName} ${tokenName}`),
    );

    // Assert: all ten tokens on the phone, the three titles from 768px,
    // and none below 1.6 (DESIGN_HANDOFF §3.6, §5; MEMORY D-294).
    expect(Object.keys(bengaliTypeValuesByWidth.phone)).toHaveLength(10);
    expect(Object.keys(bengaliTypeValuesByWidth.fromTablet)).toHaveLength(3);
    expect(tooTightTokens).toEqual([]);
  });

  it("test_globals_css_font_stacks_read_the_v2_1_font_variables", () => {
    // Arrange
    const themeInlineDeclarations = readBlockDeclarations(themeInlineBlockPattern);

    // Act
    const fontStacks = {
      sans: themeInlineDeclarations["--font-sans"],
      serif: themeInlineDeclarations["--font-serif"],
      mono: themeInlineDeclarations["--font-mono"],
    };

    // Assert: spec.md §5.3, the variables that app/layout.tsx sets.
    expect(fontStacks).toEqual({
      sans: "var(--font-geist), var(--font-noto-sans-bengali), system-ui, sans-serif",
      serif: "var(--font-instrument-serif), var(--font-noto-sans-bengali), serif",
      mono: "var(--font-geist-mono), ui-monospace, monospace",
    });
  });

  it("test_globals_css_text_tokens_read_the_type_values", () => {
    // Arrange
    const themeInlineDeclarations = readBlockDeclarations(themeInlineBlockPattern);
    const tokenNames = Object.keys(expectedEnglishPhoneType);

    // Act
    const textTokens = Object.fromEntries(
      tokenNames.map((tokenName) => [
        tokenName,
        [
          themeInlineDeclarations[`--text-${tokenName}`],
          themeInlineDeclarations[`--text-${tokenName}--line-height`],
          themeInlineDeclarations[`--text-${tokenName}--font-weight`],
        ],
      ]),
    );

    // Assert: size and line height come from the :root blocks; the
    // weights are those of spec.md §5.3.
    const expectedWeights: Record<string, string> = {
      display: "var(--type-title-weight)",
      h1: "var(--type-title-weight)",
      h2: "var(--type-title-weight)",
      h3: "var(--type-h3-weight)",
      lead: "300",
      body: "300",
      small: "300",
      caption: "var(--type-caption-weight)",
      button: "400",
      eyebrow: "400",
    };
    expect(textTokens).toEqual(
      Object.fromEntries(
        tokenNames.map((tokenName) => [
          tokenName,
          [
            `var(--type-${tokenName}-size)`,
            `var(--type-${tokenName}-line-height)`,
            expectedWeights[tokenName],
          ],
        ]),
      ),
    );
  });

  it.each(themeColourBlocks)(
    "test_globals_css_%s_text_colour_pairs_meet_wcag_aa_contrast",
    (_themeName, blockPattern) => {
      // Arrange: only solid "#RRGGBB" colours have a fixed contrast.
      const colourTokens = readThemeColourTokens(blockPattern);

      // Act
      const failingPairs = colourPairs
        .filter(({ foreground, background, minimumRatio }) => {
          const foregroundColour = colourTokens[foreground];
          const backgroundColour = colourTokens[background];
          return (
            foregroundColour === undefined ||
            backgroundColour === undefined ||
            !hexColourPattern.test(foregroundColour) ||
            !hexColourPattern.test(backgroundColour) ||
            calculateContrastRatio(foregroundColour, backgroundColour) < minimumRatio
          );
        })
        .map(({ foreground, background }) => `${foreground} on ${background}`);

      // Assert: WCAG 2.2 AA, 4.5:1 for text and 3:1 for UI parts (UI_DESIGN §12).
      expect(failingPairs).toEqual([]);
    },
  );
});
