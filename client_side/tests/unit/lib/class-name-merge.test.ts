/**
 * Tests for the class-name merge (`cn`) with the own Design System v1.1
 * tokens: a later class of the same group replaces an earlier one, and
 * classes of different groups both stay.
 */
import { describe, expect, it } from "vitest";

import { cn } from "@/lib/class-name-merge";

describe("cn", () => {
  it("test_merge_class_names_keeps_last_radius_when_token_radius_comes_first", () => {
    // Act
    const mergedClassNames = cn("rounded-button", "rounded-full").split(" ");

    // Assert: spec.md §5.4, rounded-button is a radius like rounded-full.
    expect(mergedClassNames).toEqual(["rounded-full"]);
  });

  it("test_merge_class_names_keeps_font_size_token_and_text_colour", () => {
    // Act
    const mergedClassNames = cn("text-small", "text-foreground").split(" ");

    // Assert: text-small is a font size, text-foreground a colour.
    expect(mergedClassNames).toEqual(["text-small", "text-foreground"]);
  });

  it("test_merge_class_names_keeps_last_shadow_when_both_are_tokens", () => {
    // Act
    const mergedClassNames = cn("shadow-menu", "shadow-float").split(" ");

    // Assert: spec.md §5.5, both are shadows.
    expect(mergedClassNames).toEqual(["shadow-float"]);
  });

  it("test_merge_class_names_treats_every_radius_token_as_radius", () => {
    // Arrange: every radius token of spec.md §5.4.
    const radiusTokens = [
      "checkbox",
      "button",
      "input",
      "menu-item",
      "chip",
      "alert",
      "card",
      "pill",
    ];

    for (const radiusToken of radiusTokens) {
      // Act
      const tokenAfterDefault = cn("rounded-lg", `rounded-${radiusToken}`);
      const defaultAfterToken = cn(`rounded-${radiusToken}`, "rounded-lg");

      // Assert: the later radius always wins.
      expect(tokenAfterDefault).toBe(`rounded-${radiusToken}`);
      expect(defaultAfterToken).toBe("rounded-lg");
    }
  });

  it("test_merge_class_names_treats_every_shadow_token_as_shadow", () => {
    // Arrange: every shadow token of spec.md §5.5.
    const shadowTokens = ["menu", "float"];

    for (const shadowToken of shadowTokens) {
      // Act
      const tokenAfterDefault = cn("shadow-md", `shadow-${shadowToken}`);
      const defaultAfterToken = cn(`shadow-${shadowToken}`, "shadow-md");

      // Assert: the later shadow always wins.
      expect(tokenAfterDefault).toBe(`shadow-${shadowToken}`);
      expect(defaultAfterToken).toBe("shadow-md");
    }
  });

  it("test_merge_class_names_treats_every_text_token_as_font_size", () => {
    // Arrange: every type token of Design System v2.1 spec.md §5.3.
    const fontSizeTokens = [
      "display",
      "h1",
      "h2",
      "h3",
      "lead",
      "body",
      "small",
      "caption",
      "button",
      "eyebrow",
    ];

    for (const fontSizeToken of fontSizeTokens) {
      // Act
      const tokenAfterDefault = cn("text-base", `text-${fontSizeToken}`);
      const tokenWithColour = cn(`text-${fontSizeToken}`, "text-foreground");

      // Assert: the later size wins; a text colour never removes it.
      expect(tokenAfterDefault).toBe(`text-${fontSizeToken}`);
      expect(tokenWithColour).toBe(`text-${fontSizeToken} text-foreground`);
    }
  });
});
