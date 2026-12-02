/**
 * Unit tests for the web app manifest (PRD P-01, P-02; UI_DESIGN §18.1).
 * Chrome offers install only when the manifest has a name, a start URL,
 * a standalone display and icons of 192 and 512 px.
 */
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import manifest from "@/app/manifest";

// Folder of the client app, so tests can read files like app/globals.css.
const clientSideFolder = path.resolve(__dirname, "../../..");

// Reads the value of one CSS custom property from app/globals.css.
function readCssTokenValue(tokenName: string): string | undefined {
  const globalsCss = readFileSync(path.join(clientSideFolder, "app/globals.css"), "utf8");
  const tokenMatch = globalsCss.match(new RegExp(`${tokenName}:\\s*(#[0-9A-Fa-f]{6});`));
  return tokenMatch?.[1];
}

describe("manifest", () => {
  it("test_manifest_has_app_name_short_name_and_description", () => {
    // Act
    const webAppManifest = manifest();

    // Assert
    expect(webAppManifest.name).toBe("Behördenbrief Assistant");
    expect(webAppManifest.short_name).toBe("Behördenbrief");
    expect(webAppManifest.description).toBeTruthy();
  });

  it("test_manifest_uses_root_as_id_start_url_and_scope", () => {
    // Act
    const webAppManifest = manifest();

    // Assert
    expect(webAppManifest.id).toBe("/");
    expect(webAppManifest.start_url).toBe("/");
    expect(webAppManifest.scope).toBe("/");
  });

  it("test_manifest_display_is_standalone", () => {
    // Act
    const webAppManifest = manifest();

    // Assert
    expect(webAppManifest.display).toBe("standalone");
  });

  it("test_manifest_language_is_english_left_to_right", () => {
    // Act
    const webAppManifest = manifest();

    // Assert
    expect(webAppManifest.lang).toBe("en");
    expect(webAppManifest.dir).toBe("ltr");
  });

  it("test_manifest_colours_match_primary_and_background_tokens", () => {
    // Arrange
    const primaryTokenValue = readCssTokenValue("--primary");
    const backgroundTokenValue = readCssTokenValue("--background");

    // Act
    const webAppManifest = manifest();

    // Assert
    expect(primaryTokenValue).toBe("#1D4ED8");
    expect(webAppManifest.theme_color).toBe(primaryTokenValue);
    expect(backgroundTokenValue).toBe("#F8FAFF");
    expect(webAppManifest.background_color).toBe(backgroundTokenValue);
  });

  it("test_manifest_lists_192_and_512_png_icons_for_any_purpose", () => {
    // Act
    const webAppManifest = manifest();

    // Assert
    expect(webAppManifest.icons).toContainEqual({
      src: "/icons/icon-192.png",
      sizes: "192x192",
      type: "image/png",
      purpose: "any",
    });
    expect(webAppManifest.icons).toContainEqual({
      src: "/icons/icon-512.png",
      sizes: "512x512",
      type: "image/png",
      purpose: "any",
    });
  });

  it("test_manifest_lists_512_png_maskable_icon", () => {
    // Act
    const webAppManifest = manifest();

    // Assert
    expect(webAppManifest.icons).toContainEqual({
      src: "/icons/icon-maskable-512.png",
      sizes: "512x512",
      type: "image/png",
      purpose: "maskable",
    });
  });

  it("test_manifest_icon_sources_each_have_a_route_file", () => {
    // Act
    const iconSources = (manifest().icons ?? []).map((icon) => icon.src);

    // Assert
    expect(iconSources).toHaveLength(3);
    for (const iconSource of iconSources) {
      expect(existsSync(path.join(clientSideFolder, "app", iconSource, "route.ts"))).toBe(true);
    }
  });
});
