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
const rootBlockPattern = /^:root \{([^}]*)\}/m;
const desktopRootBlockPattern = /@media \(min-width: 48rem\) \{\s*:root \{([^}]*)\}/;
const themeBlockPattern = /^@theme \{([^}]*)\}/m;
const themeInlineBlockPattern = /^@theme inline \{([^}]*)\}/m;

// A colour value written as "#RRGGBB".
const hexColourPattern = /^#[0-9A-Fa-f]{6}$/;

// Colour tokens of Design System v1.1 (docs/design/design-system/v1.1/spec.md §5.1, §5.2).
const expectedColourTokens: Record<string, string> = {
  "--background": "#F6F7FB",
  "--foreground": "#0B1220",
  "--card": "#FFFFFF",
  "--card-foreground": "#0B1220",
  "--popover": "#FFFFFF",
  "--popover-foreground": "#0B1220",
  "--primary": "#4338CA",
  "--primary-foreground": "#FFFFFF",
  "--primary-hover": "#3730A3",
  "--primary-pressed": "#312E81",
  "--secondary": "#ECEBFD",
  "--secondary-strong": "#DDDBFB",
  "--secondary-pressed": "#D0CDF9",
  "--secondary-foreground": "#312E81",
  "--muted": "#F1F2F7",
  "--muted-foreground": "#4A5368",
  "--accent": "#ECEBFD",
  "--accent-foreground": "#312E81",
  "--border": "#DDE1EC",
  "--input": "#5B6478",
  "--ring": "#4338CA",
  "--destructive": "#B42318",
  "--destructive-hover": "#912018",
  "--destructive-pressed": "#7A1A12",
  "--danger-background": "#FEF3F2",
  "--deadline": "#92400E",
  "--deadline-background": "#FEF3C7",
  "--success": "#067647",
  "--success-background": "#ECFDF3",
  "--info": "#3730A3",
  "--info-background": "#EEF0FF",
  "--disabled-foreground": "#94A3B8",
  "--midnight": "#0E1530",
  "--midnight-foreground": "#FFFFFF",
  "--midnight-muted": "#C7CCE0",
  "--glow": "#A5B4FC",
  "--focus-halo": "#E0E7FF",
};

// Text pairs (4.5:1) and UI parts (3:1) of spec.md §5, WCAG 2.2 AA.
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
  { foreground: "--midnight-foreground", background: "--midnight", minimumRatio: 4.5 },
  { foreground: "--midnight-muted", background: "--midnight", minimumRatio: 4.5 },
  { foreground: "--glow", background: "--midnight", minimumRatio: 4.5 },
  { foreground: "--input", background: "--card", minimumRatio: 3 },
  { foreground: "--input", background: "--background", minimumRatio: 3 },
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

// Reads the colour tokens ("#RRGGBB" values) of the first :root block.
function readRootColourTokens(): Record<string, string> {
  return Object.fromEntries(
    Object.entries(readBlockDeclarations(rootBlockPattern)).filter(([, tokenValue]) =>
      hexColourPattern.test(tokenValue),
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

  it("test_globals_css_colour_tokens_match_design_system_v1", () => {
    // Act
    const colourTokens = readRootColourTokens();

    // Assert: every colour of spec.md §5.1 and §5.2, and no other colour.
    expect(colourTokens).toEqual(expectedColourTokens);
  });

  it("test_globals_css_links_every_colour_token_to_a_tailwind_colour", () => {
    // Arrange
    const themeInlineDeclarations = readBlockDeclarations(themeInlineBlockPattern);

    // Act
    const unlinkedTokenNames = Object.keys(expectedColourTokens).filter(
      (tokenName) =>
        themeInlineDeclarations[`--color-${tokenName.slice(2)}`] !== `var(${tokenName})`,
    );

    // Assert: every colour has Tailwind classes, for example bg-midnight.
    expect(unlinkedTokenNames).toEqual([]);
  });

  it("test_globals_css_radius_tokens_match_design_system_v1", () => {
    // Act
    const radiusTokens = filterDeclarationsByPrefix(
      readBlockDeclarations(themeBlockPattern),
      "--radius-",
    );

    // Assert: spec.md §5.4, in the plain @theme block (rounded-card and others).
    expect(radiusTokens).toEqual({
      "--radius-checkbox": "6px",
      "--radius-button": "10px",
      "--radius-input": "10px",
      "--radius-alert": "12px",
      "--radius-card": "16px",
      "--radius-pill": "9999px",
    });
  });

  it("test_globals_css_shadow_tokens_match_design_system_v1", () => {
    // Act
    const shadowTokens = filterDeclarationsByPrefix(
      readBlockDeclarations(themeBlockPattern),
      "--shadow-",
    );

    // Assert: spec.md §5.5, in the plain @theme block (shadow-menu, shadow-float).
    expect(shadowTokens).toEqual({
      "--shadow-menu": "0 8px 24px rgb(14 21 48 / 0.12)",
      "--shadow-float": "0 12px 32px rgb(14 21 48 / 0.10)",
    });
  });

  it("test_globals_css_motion_tokens_match_design_system_v1", () => {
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
      "--ease-enter": "cubic-bezier(0, 0, 0.2, 1)",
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

  it("test_globals_css_text_colour_pairs_meet_wcag_aa_contrast", () => {
    // Arrange
    const colourTokens = readRootColourTokens();

    // Act
    const failingPairs = colourPairs
      .filter(({ foreground, background, minimumRatio }) => {
        const foregroundColour = colourTokens[foreground];
        const backgroundColour = colourTokens[background];
        return (
          foregroundColour === undefined ||
          backgroundColour === undefined ||
          calculateContrastRatio(foregroundColour, backgroundColour) < minimumRatio
        );
      })
      .map(({ foreground, background }) => `${foreground} on ${background}`);

    // Assert: WCAG 2.2 AA, 4.5:1 for text and 3:1 for UI parts (UI_DESIGN §12).
    expect(failingPairs).toEqual([]);
  });
});
