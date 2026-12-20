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
  "--accent": "#1B223C",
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

// Reads the colour tokens of one theme block; both theme blocks also
// hold their shadows, which are not colours.
function readThemeColourTokens(blockPattern: RegExp): Record<string, string> {
  return Object.fromEntries(
    Object.entries(readBlockDeclarations(blockPattern)).filter(
      ([propertyName]) => !propertyName.startsWith("--theme-shadow-"),
    ),
  );
}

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

  it("test_globals_css_h1_is_28_on_36_px_from_768_px", () => {
    // Arrange
    const desktopDeclarations = readBlockDeclarations(desktopRootBlockPattern);

    // Act
    const headingOneSizes = {
      size: desktopDeclarations["--type-h1-size"],
      lineHeight: desktopDeclarations["--type-h1-line-height"],
    };

    // Assert: v1.1 spec.md §5.3, 28 px on 36 px (1rem = 16px).
    expect(headingOneSizes).toEqual({ size: "1.75rem", lineHeight: "2.25rem" });
  });

  it("test_globals_css_h2_is_22_on_30_and_h3_18_on_26_px_from_768_px", () => {
    // Arrange
    const desktopDeclarations = readBlockDeclarations(desktopRootBlockPattern);

    // Act
    const headingSizes = {
      headingTwoSize: desktopDeclarations["--type-h2-size"],
      headingTwoLineHeight: desktopDeclarations["--type-h2-line-height"],
      headingThreeSize: desktopDeclarations["--type-h3-size"],
      headingThreeLineHeight: desktopDeclarations["--type-h3-line-height"],
    };

    // Assert: v1.1 spec.md §5.3, h2 22 px on 30 px, h3 18 px on 26 px.
    expect(headingSizes).toEqual({
      headingTwoSize: "1.375rem",
      headingTwoLineHeight: "1.875rem",
      headingThreeSize: "1.125rem",
      headingThreeLineHeight: "1.625rem",
    });
  });

  it("test_globals_css_h1_stays_24_on_32_px_below_768_px", () => {
    // Arrange
    const rootDeclarations = readBlockDeclarations(rootBlockPattern);

    // Act
    const headingOneSizes = {
      size: rootDeclarations["--type-h1-size"],
      lineHeight: rootDeclarations["--type-h1-line-height"],
    };

    // Assert: spec.md §5.3, the phone size is unchanged (24 px on 32 px).
    expect(headingOneSizes).toEqual({ size: "1.5rem", lineHeight: "2rem" });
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
